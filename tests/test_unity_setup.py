"""Tests for setting up Unity automatically. Unity and Unity Hub are replaced by fakes; the files are real."""
import io
import json
import os
import tarfile

import pytest

from src import approval, config, game_tools, unity_setup

OFFLINE = {"ok": False, "error": "Unity is not connected. Open Unity."}


class FakeUnity:
    """Not connected until the editor was started."""

    def __init__(self):
        self.open, self.sent = False, []

    def send(self, command, **args):
        self.sent.append(command)
        return {"ok": True, "result": f"did {command}."} if self.open else OFFLINE


class Process:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


def add_editor(root, version, windows=True, template=False):
    exe = root / version / "Editor" / "Unity.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    if windows:
        (exe.parent / "Data" / "PlaybackEngines" / "windowsstandalonesupport").mkdir(parents=True)
    if template:
        folder = exe.parent / "Data" / "Resources" / "PackageManager" / "ProjectTemplates"
        folder.mkdir(parents=True)
        with tarfile.open(folder / "com.unity.template.3d-8.1.3.tgz", "w:gz") as archive:
            for name in ("ProjectSettings/QualitySettings.asset", "Library/big", "ProjectSettings/ProjectVersion.txt"):
                info = tarfile.TarInfo(f"package/ProjectData~/{name}")
                info.size = 4
                archive.addfile(info, io.BytesIO(b"data"))
    return exe


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """A computer with one Unity editor, a folder for projects and a user who says yes."""
    unity, editors = FakeUnity(), tmp_path / "editors"
    add_editor(editors, "2022.3.62f3", template=True)
    monkeypatch.setattr(unity_setup, "editor_folders", lambda: [editors])
    monkeypatch.setattr(unity_setup, "client_for", lambda app: unity)
    monkeypatch.setattr(unity_setup.time, "sleep", lambda seconds: None)
    unity.started, unity.asked, unity.editors = [], [], editors
    unity.games = tmp_path / "Games"
    unity.games.mkdir()

    def start(command, cwd=None):
        unity.started.append(command)
        unity.open = command[0].endswith("Unity.exe")
        return Process()
    monkeypatch.setattr(unity_setup, "_start", start)
    monkeypatch.setattr(unity_setup, "licence_service_runs", lambda: True)
    approval.set_approver(lambda text: unity.asked.append(text) or True)
    yield unity
    approval.clear_approver()


def test_a_new_project_is_made_opened_and_connected(pc):
    result = unity_setup.setup_unity_project.invoke({"folder": str(pc.games), "name": "Car: Race!"})
    project = pc.games / "Car Race"
    assert result == f"Created the Unity project {project} and connected to it."
    assert (project / "Assets" / "Orvyn" / "Editor" / "OrvynBridge.cs").exists()
    assert (project / "Assets" / "Orvyn" / "GameKit" / "OrvynPlayer.cs").exists()
    assert unity_setup.project_version(project) == "2022.3.62f3"
    assert (project / "ProjectSettings" / "QualitySettings.asset").read_text() == "data"
    packages = json.loads((project / "Packages" / "manifest.json").read_text())["dependencies"]
    assert "com.unity.modules.physics" in packages and "com.unity.modules.imgui" in packages
    (command,) = pc.started
    assert command[1:3] == ["-projectPath", str(project)]
    assert len(pc.asked) == 1 and f"CREATE a Unity 2022.3.62f3 project in '{project}'" in pc.asked[0]


def test_make_game_opens_unity_and_only_asks_for_the_folder(pc):
    picked = []
    unity_setup.set_folder_picker(lambda: picked.append(1) or str(pc.games))
    level = {"title": "Coin Run", "mode": "collect", "colors": ["blue"], "floor": {"width": 10, "length": 20},
             "objects": [{"type": "coin", "x": 0, "y": 0}]}
    result = game_tools.make_game.invoke({"level_json": json.dumps(level)})
    assert result.startswith("Created the Unity project") and result.endswith("did build_game.")
    assert picked == [1] and (pc.games / "Coin Run" / "Assets").is_dir()
    game_tools.make_game.invoke({"level_json": json.dumps(level)})       # Unity is open now: nothing is asked again
    assert picked == [1] and len(pc.started) == 1


def test_without_a_folder_window_orvyn_asks_in_the_chat(pc):
    assert unity_setup.setup("", "Game") == unity_setup.ASK_FOLDER
    unity_setup.set_folder_picker(lambda: None)
    assert "closed the folder window" in unity_setup.setup("", "Game")
    assert pc.started == [] and pc.asked == []


def test_nothing_is_written_without_approval(pc):
    approval.clear_approver()
    assert "did not approve" in unity_setup.setup(str(pc.games), "Game")
    assert list(pc.games.iterdir()) == [] and pc.started == []


def test_existing_things_are_never_overwritten(pc):
    (pc.games / "Game").mkdir()
    assert unity_setup.project_folder(str(pc.games), "Game") == pc.games / "Game 2"
    assert unity_setup.project_folder(str(pc.games), "../..\\evil").parent == pc.games
    assert unity_setup.project_folder(str(pc.games), "???").name == "Orvyn Game"


@pytest.mark.parametrize("folder", ["Games", "..\\Games"])
def test_the_folder_must_be_a_full_path(pc, folder):
    assert "full folder path" in unity_setup.setup(folder, "Game")


def test_an_existing_project_is_opened_with_its_own_version(pc):
    project = pc.games / "Mine"
    old = project / "Assets" / "Tools" / "Editor" / "OrvynBridge.cs"
    old.parent.mkdir(parents=True)
    old.write_text("old")
    (project / "ProjectSettings").mkdir()
    version = project / "ProjectSettings" / "ProjectVersion.txt"
    version.write_text("m_EditorVersion: 2021.3.1f1\n")
    assert "Unity 2021.3.1f1, which is not installed" in unity_setup.setup(str(project), "Game")
    add_editor(pc.editors, "2021.3.1f1")
    assert unity_setup.setup(str(project), "Game").startswith("Opened the Unity project")
    assert "2021.3.1f1" in pc.started[0][0] and "OPEN the Unity project" in pc.asked[0]
    assert "class OrvynBridge" in old.read_text(encoding="utf-8")          # updated where it was, not added twice
    assert not (project / "Assets" / "Orvyn").exists() and version.read_text() == "m_EditorVersion: 2021.3.1f1\n"
    with pytest.raises(ValueError):
        unity_setup.project_folder(str(project / "Assets"), "Game")


def test_the_newest_editor_that_can_build_games_is_used(pc):
    add_editor(pc.editors, "6000.0.9f1")
    add_editor(pc.editors, "6000.0.85f2")
    add_editor(pc.editors, "6000.5.0b3")
    add_editor(pc.editors, "6000.6.1f1", windows=False)
    assert unity_setup.editor_version(unity_setup.find_editor()) == "6000.0.85f2"


def test_no_editor(pc, monkeypatch):
    monkeypatch.setattr(unity_setup, "editor_folders", lambda: [])
    assert unity_setup.setup(str(pc.games), "Game") == unity_setup.NO_EDITOR


@pytest.mark.parametrize("log, code, message", [
    ("No valid Unity Editor license found. Please activate", None, "sign in to Unity Hub"),
    ("Assets\\Mine.cs(1,2): error CS1002: ; expected", None, "error CS1002"),
    ("", 1, "closed again"),
])
def test_problems_while_unity_opens_are_explained(pc, monkeypatch, log, code, message):
    def start(editor, project):
        (project / "Logs").mkdir()
        (project / "Logs" / unity_setup.LOG_NAME).write_text(log)
        return Process(code)
    monkeypatch.setattr(unity_setup, "start_editor", start)
    result = unity_setup.setup(str(pc.games), "Game")
    assert result.startswith("ERROR:") and message in result


def test_unity_that_never_answers_ends_with_a_message(pc, monkeypatch):
    clock = iter(range(0, 100000, 100))
    monkeypatch.setattr(unity_setup.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(unity_setup, "start_editor", lambda editor, project: Process())
    assert "did not get ready" in unity_setup.setup(str(pc.games), "Game")


def test_the_gemini_key_is_not_passed_to_unity(monkeypatch):
    seen = {}
    monkeypatch.undo()      # the real _start, with a fake Popen
    monkeypatch.setattr(unity_setup.subprocess, "Popen", lambda command, **options: seen.update(options))
    monkeypatch.setenv("GOOGLE_API_KEY", "secret")
    unity_setup._start(["Unity.exe"])
    assert "GOOGLE_API_KEY" not in seen["env"] and os.environ["GOOGLE_API_KEY"] == "secret"


@pytest.mark.parametrize("app", ["blender", "unity"])
def test_the_prompt_explains_games_in_both_modes(monkeypatch, app):
    monkeypatch.setenv("ORVYN_3D_APP", app)
    prompt = config.load_system_prompt()
    assert "setup_unity_project" in prompt and "Games (make_game)" in prompt
