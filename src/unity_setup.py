"""Sets Unity up without any clicks in Unity: makes a project, adds the Orvyn Bridge, opens it and waits.

    1. find the newest Unity editor that Unity Hub installed
    2. ask the user for a folder (a normal Windows "choose a folder" window), then for approval
    3. write a small 3D project there, with unity_bridge (Editor + GameKit) inside its Assets
    4. start Unity Hub in the background (the free Personal licence only works while the Hub is signed in)
    5. start the editor with that project and wait until its bridge answers on 127.0.0.1:9877

make_game and send_to_unity do this by themselves (send_to_open_unity) when Unity is not open.
A folder that already is a Unity project is opened as it is; only the Orvyn files in it are added or updated.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Callable, Optional

from langchain_core.tools import tool

from src import approval
from src.blender.client import client_for
from src.config import ROOT_DIR

logger = logging.getLogger("orvyn")

BRIDGE_DIR = ROOT_DIR / "unity_bridge"
BRIDGE_PARTS = ("Editor", "GameKit")
HUB_APP_ID = "UnityTechnologies.UnityHub_2vrhnee42bhxm!UnityHub"     # Unity Hub from the Microsoft Store
HUB_WAIT_SECONDS = 40
OPEN_WAIT_SECONDS = 12 * 60        # the first start of a project imports everything
POLL_SECONDS = 2.0
LOG_NAME = "orvyn_unity.log"
# Parts of Unity the games use. All of them come with the editor, so nothing is downloaded.
MODULES = ("ai", "animation", "assetbundle", "audio", "imageconversion", "imgui", "jsonserialize", "particlesystem",
           "physics", "physics2d", "screencapture", "terrain", "ui", "uielements", "unitywebrequest")
NO_EDITOR = ("ERROR: No Unity editor was found on this computer. Ask the user to install one in Unity Hub "
             "(Installs > Install Editor, with Windows Build Support), then try again.")
NO_LICENCE = ("ERROR: Unity has no active licence right now. Ask the user to sign in to Unity Hub (the free Personal "
              "licence is enough), keep the Hub open and try again. The project is ready in {project}.")
ASK_FOLDER = ("ERROR: Unity is not open and Orvyn needs a folder for the new project. Ask the user only this: in which "
              "folder should the Unity project be saved? Then call setup_unity_project with that folder and continue.")

_pick_folder: Optional[Callable[[], Optional[str]]] = None


def set_folder_picker(func) -> None:
    """The desktop app registers a "choose a folder" window here. Without one, Orvyn asks in the chat."""
    global _pick_folder
    _pick_folder = func


# ---------- finding Unity ----------
def version_key(version: str) -> tuple:
    """'6000.0.85f2' -> (6000, 0, 85, 1, 2), so newer versions are larger and finished (f) beats beta."""
    match = re.match(r"(\d+)\.(\d+)\.(\d+)([abfp])(\d+)", version)
    if not match:
        return (0,)
    year, major, minor, stage, number = match.groups()
    return int(stage in "fp"), int(year), int(major), int(minor), int(number)


def editor_folders() -> list:
    """Folders in which Unity Hub installs editors: the normal one, and the one chosen in the Hub's settings."""
    folders = [Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Unity" / "Hub" / "Editor"]
    try:
        chosen = json.loads((Path(os.environ["APPDATA"]) / "UnityHub" / "secondaryInstallPath.json").read_text("utf-8"))
        if isinstance(chosen, str) and chosen:
            folders.append(Path(chosen))
    except (KeyError, OSError, ValueError):
        pass
    return folders


def find_editor(version: str = "") -> Optional[Path]:
    """Unity.exe of the wanted version, or of the newest one that can build Windows games."""
    found = [exe for folder in editor_folders() for exe in folder.glob("*/Editor/Unity.exe")]
    if version:
        return next((exe for exe in found if editor_version(exe) == version), None)

    def rank(exe):
        builds = (exe.parent / "Data" / "PlaybackEngines" / "windowsstandalonesupport").is_dir()
        return builds, version_key(editor_version(exe))
    return max(found, key=rank, default=None)


def editor_version(exe: Path) -> str:
    return exe.parent.parent.name


# ---------- the project's files ----------
def is_project(folder: Path) -> bool:
    return (folder / "Assets").is_dir() and (folder / "ProjectSettings").is_dir()


def project_version(folder: Path) -> str:
    try:
        text = (folder / "ProjectSettings" / "ProjectVersion.txt").read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    match = re.search(r"m_EditorVersion:\s*(\S+)", text)
    return match.group(1) if match else ""


def add_bridge(project: Path) -> None:
    """Put the Orvyn Bridge and Game Kit into the project, or update the copies that are there already."""
    home = next((script.parent.parent for script in (project / "Assets").rglob("OrvynBridge.cs")
                 if script.parent.name == "Editor"), project / "Assets" / "Orvyn")
    for part in BRIDGE_PARTS:
        target = home / part
        target.mkdir(parents=True, exist_ok=True)
        for script in (BRIDGE_DIR / part).glob("*.cs"):
            shutil.copy2(script, target / script.name)


def write_project(project: Path, editor: Path) -> None:
    """A small new 3D project. Unity fills in everything else when it opens it."""
    settings = project / "ProjectSettings"
    (project / "Packages").mkdir(parents=True)
    settings.mkdir()
    _copy_template_settings(editor, settings)
    (settings / "ProjectVersion.txt").write_text(f"m_EditorVersion: {editor_version(editor)}\n", "utf-8")
    modules = {f"com.unity.modules.{name}": "1.0.0" for name in MODULES}
    (project / "Packages" / "manifest.json").write_text(json.dumps({"dependencies": modules}, indent=2), "utf-8")
    add_bridge(project)


def _copy_template_settings(editor: Path, settings: Path) -> None:
    """Use the settings of Unity's own 3D template (good colours and light). Unity has defaults if it is missing."""
    folder = editor.parent / "Data" / "Resources" / "PackageManager" / "ProjectTemplates"
    template = next(iter(sorted(folder.glob("com.unity.template.3d-*.tgz"))), None)
    if template is None:
        return
    try:
        with tarfile.open(template) as archive:
            for member in archive:
                if member.isfile() and "/ProjectData~/ProjectSettings/" in member.name and member.name.endswith(".asset"):
                    (settings / Path(member.name).name).write_bytes(archive.extractfile(member).read())
    except (OSError, tarfile.TarError):
        logger.warning("Unity's 3D template could not be read; its default settings are used")


# ---------- starting the programs ----------
def _start(command: list, cwd: Path = None):
    """Start a program that keeps running when Orvyn closes. The Gemini key is not passed on to it."""
    env = {key: value for key, value in os.environ.items() if key != "GOOGLE_API_KEY"}
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    return subprocess.Popen(command, cwd=cwd, env=env, creationflags=flags, close_fds=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def licence_service_runs() -> bool:
    """Unity Hub's licence service listens on a named pipe; the editor gets its licence from it."""
    try:
        name = f"LicenseClient-{os.getenv('USERNAME', '')}"
        return any(pipe.endswith(name) for pipe in os.listdir(r"\\.\pipe"))     # its name starts with "Unity-" today
    except OSError:
        return False


def start_hub() -> None:
    """Open Unity Hub and wait for its licence service. Without a Hub, Unity says itself what is missing."""
    if licence_service_runs():
        return
    classic = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Unity Hub" / "Unity Hub.exe"
    try:
        _start([str(classic)] if classic.exists() else ["explorer.exe", rf"shell:AppsFolder\{HUB_APP_ID}"])
    except OSError:
        logger.warning("Unity Hub could not be started")
        return
    end = time.monotonic() + HUB_WAIT_SECONDS
    while time.monotonic() < end:
        time.sleep(1)
        if licence_service_runs():
            time.sleep(3)      # let the Hub pass its sign-in to the service
            return


def is_open(project: Path) -> bool:
    """Is this project open in a Unity editor? Unity keeps its lock file in use for as long as it is."""
    lock = project / "Temp" / "UnityLockfile"
    try:
        with open(lock, "r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def start_editor(editor: Path, project: Path):
    log = project / "Logs" / LOG_NAME
    log.parent.mkdir(exist_ok=True)
    log.unlink(missing_ok=True)
    return _start([str(editor), "-projectPath", str(project), "-logFile", str(log)], cwd=project)


def read_problem(project: Path) -> str:
    """What Unity's log says went wrong: 'licence', a compile error, or '' when nothing is wrong."""
    try:
        text = (project / "Logs" / LOG_NAME).read_text("utf-8", errors="replace")
    except OSError:
        return ""
    if "No valid Unity Editor license found" in text:
        return "licence"
    match = re.search(r"^Assets[^\n]*error CS\d+:[^\n]*", text, re.MULTILINE)
    return match.group(0)[:300] if match else ""


def wait_for_bridge(process, project: Path) -> str:
    """Wait until the bridge answers. Returns '' or an 'ERROR: ...' text."""
    unity = client_for("unity")
    end = time.monotonic() + OPEN_WAIT_SECONDS
    while time.monotonic() < end:
        if unity.send("ping").get("ok"):
            return ""
        problem = read_problem(project)
        if problem == "licence":
            return NO_LICENCE.format(project=project)
        if problem:
            return f"ERROR: Unity opened the project, but a script in it has an error: {problem}"
        if process is not None and process.poll() is not None:
            return (f"ERROR: Unity closed again before it was ready. Details are in {project / 'Logs' / LOG_NAME}. "
                    "Ask the user to open the project once from Unity Hub.")
        time.sleep(POLL_SECONDS)
    return (f"ERROR: Unity did not get ready in {OPEN_WAIT_SECONDS // 60} minutes. Look at the Unity window: a question "
            "there may be waiting for an answer. Then try again.")


# ---------- the whole setup ----------
def project_folder(folder: str, name: str) -> Path:
    """The project's own folder: the chosen folder itself if it is a project already, or else a new one inside it."""
    text = os.path.expandvars((folder or "").strip().strip('"'))
    known = {"desktop": "Desktop", "documents": "Documents", "my documents": "Documents"}
    base = Path.home() / known[text.lower()] if text.lower() in known else Path(text)
    if not base.is_absolute():
        raise ValueError("Use a full folder path, for example E:\\Games.")
    if not Path(base.anchor).exists():
        raise ValueError(f"The drive {base.anchor} does not exist.")
    if is_project(base):
        return base
    if any(is_project(parent) for parent in base.parents):
        raise ValueError("That folder is inside another Unity project. Choose a different folder.")
    clean = re.sub(r"[^A-Za-z0-9 _-]+", "", name or "").strip()[:40] or "Orvyn Game"
    project, number = base / clean, 2
    while project.exists():       # never write into something that is already there
        project, number = base / f"{clean} {number}", number + 1
    return project


def setup(folder: str, name: str) -> str:
    """Do all the steps. Returns a sentence about the project, or an 'ERROR: ...' text."""
    if not find_editor():
        return NO_EDITOR
    if not (folder or "").strip():
        if _pick_folder is None:
            return ASK_FOLDER
        folder = _pick_folder()
        if not folder:
            return "ERROR: The user closed the folder window, so no Unity project was made."
    try:
        project = project_folder(folder, name)
    except (ValueError, OSError) as exc:
        return f"ERROR: {exc}"

    existing = is_project(project)
    editor = find_editor(project_version(project)) if existing else find_editor()
    if editor is None:
        return (f"ERROR: This project was made with Unity {project_version(project)}, which is not installed. "
                "Choose another folder, or install that version in Unity Hub.")
    what = (f"OPEN the Unity project '{project}' and add the Orvyn Bridge to it" if existing
            else f"CREATE a Unity {editor_version(editor)} project in '{project}' and open it")
    if not approval.request_approval(f"Orvyn wants to {what}."):
        return "ERROR: The user did not approve, so no Unity project was made or opened."
    try:
        add_bridge(project) if existing else write_project(project, editor)
        if existing and is_open(project):
            return ("ERROR: That project is already open in Unity, and the Orvyn files were added to it. Ask the user to "
                    "click on the Unity window once, wait until it has finished loading, and try again.")
        start_hub()
        process = start_editor(editor, project)
    except OSError as exc:
        return f"ERROR: The Unity project could not be prepared ({type(exc).__name__}: {exc.strerror})."
    problem = wait_for_bridge(process, project)
    if problem:
        return problem
    return f"{'Opened' if existing else 'Created'} the Unity project {project} and connected to it."


def send_to_open_unity(project_name: str, command: str, **args) -> tuple:
    """Send one command to Unity. When Unity is not open, set it up first and send the command again.
    Returns (the reply, a sentence about the new project or '')."""
    unity = client_for("unity")
    reply = unity.send(command, **args)
    if reply.get("ok") or "is not connected" not in str(reply.get("error")):
        return reply, ""
    made = setup("", project_name)
    if made.startswith("ERROR:"):
        return {"ok": False, "error": made[6:].strip()}, ""
    return unity.send(command, **args), made


@tool
def setup_unity_project(folder: str = "", name: str = "") -> str:
    """Create a new Unity project by itself and open it: finds Unity, makes the project, adds the Orvyn Bridge and
    Game Kit, opens Unity and waits until it is connected (1 to 5 minutes). Works in Blender and Unity mode.
    folder: where to save it, exactly as the user wrote it. Leave it empty when the user gave no folder: the app then
    shows a folder window. A folder that is already a Unity project is opened instead.
    name: a short project name, such as the game's title. The user approves it in Orvyn."""
    if client_for("unity").send("ping").get("ok"):
        return "Unity is already open and connected, so its project is used. Close Unity first to make a new one."
    return setup(folder, name)


UNITY_SETUP_TOOLS = [setup_unity_project]
