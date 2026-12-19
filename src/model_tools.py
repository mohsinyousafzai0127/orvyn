"""Tools for the user's own 3D models: load files from this computer, analyze them, make them realistic.

Unlike save_scene and export_model, import_models may read outside Orvyn's folders, because the user's
models live anywhere. So it only accepts a full path on a local drive, only model files, and it shows the
user the exact files and asks first. The files are only read: every change happens in the open Blender scene.
"""
import os
import re
from pathlib import Path

from langchain_core.tools import tool

from src import approval
from src.blender.client import get_client
from src.scene_tools import blender_only, run_command, scene_object_names

MODEL_FORMATS = (".blend", ".fbx", ".obj", ".glb", ".gltf", ".stl", ".ply")   # the same list as in the add-on
MAX_FILES = 40
MAX_TOTAL_MB = 800
LOCAL_PATH = re.compile(r"^[A-Za-z]:[\\/]")
OLD_ADDON = ("ERROR: The Orvyn Bridge add-on in Blender is an older version without this feature. Install "
             "blender_addon/orvyn_bridge.py from the Orvyn folder again (Edit > Preferences > Add-ons > Install "
             "from Disk) and restart Blender.")


def find_models(path: str, only: str = "") -> list:
    """The model files at this path (one file, or everything directly inside a folder).
    Raises ValueError with a reason the user can understand."""
    text = (path or "").strip().strip("\"'").strip()
    if not (LOCAL_PATH.match(text) or (os.name != "nt" and re.match(r"/(?!/)", text))):   # no \\server\share
        raise ValueError("Give the full path of a folder or file on this computer, for example D:\\Models\\Parts.")
    place = Path(text)
    try:
        if place.is_file():
            found = [place]
        elif place.is_dir():
            found = sorted(p for p in place.iterdir() if p.is_file() and p.suffix.lower() in MODEL_FORMATS)
        else:
            raise ValueError(f"There is no folder or file at {text}.")
    except OSError as exc:
        raise ValueError(f"Windows did not allow reading {text} ({type(exc).__name__}).") from exc
    found = [p.resolve() for p in found if p.suffix.lower() in MODEL_FORMATS]
    wanted = [name.strip().lower() for name in (only or "").split(",") if name.strip()]
    if found and wanted:
        chosen = [p for p in found if any(name in (p.name.lower(), p.stem.lower()) for name in wanted)]
        if not chosen:
            raise ValueError(f"None of those files are there. Models in the folder: {', '.join(p.name for p in found[:30])}.")
        found = chosen
    if not found:
        raise ValueError(f"There are no model files there. Orvyn can load: {', '.join(MODEL_FORMATS)}.")
    if len(found) > MAX_FILES:
        raise ValueError(f"There are {len(found)} models there and at most {MAX_FILES} can be loaded at once. "
                         "Name the files to load.")
    if sum(p.stat().st_size for p in found) > MAX_TOTAL_MB * 1_000_000:
        raise ValueError(f"These models are larger than {MAX_TOTAL_MB} MB together. Name fewer files.")
    return found


def run_model_command(command: str, **args) -> str:
    result = run_command(command, **args)
    return OLD_ADDON if "Unknown command" in result else result


@tool
def import_models(path: str, files: str = "") -> str:
    """Load the user's OWN 3D models from a folder or file on this computer into Blender. Use it whenever the
    user gives a path such as D:\\Models\\Parts. path: the full path exactly as the user wrote it.
    files: optional, comma-separated file names to load only some of a folder. Reads .blend, .fbx, .obj, .glb,
    .gltf, .stl and .ply. Each file becomes a group with the file's name, in its original position. The user
    must approve; the original files are never changed."""
    refused = blender_only("import_models")
    if refused:
        return refused
    try:
        found = find_models(path, files)
    except ValueError as exc:
        return f"ERROR: {exc}"
    connected = get_client().send("ping")   # before asking, so the user is not asked for nothing
    if not connected.get("ok"):
        return f"ERROR: {connected.get('error', 'Blender is not connected.')}"
    size = sum(p.stat().st_size for p in found) / 1_000_000
    listed = ", ".join(p.name for p in found)
    if not approval.request_approval(f"Orvyn wants to LOAD {len(found)} model file{'s' * (len(found) != 1)} "
                                     f"({size:.1f} MB) from {found[0].parent} into the Blender scene: {listed}. "
                                     "Your original files are only read, not changed."):
        return "ERROR: The user did not approve loading the files, so nothing was loaded."
    lines, failed = [], 0
    for model in found:
        result = run_model_command("import_model", path=str(model))
        if result == OLD_ADDON:
            return result
        failed += result.startswith("ERROR:")
        lines.append(f"{model.name}: {result[6:].strip()}" if result.startswith("ERROR:") else result)
    start = "ERROR: No file could be loaded. " if failed == len(found) else (
        f"{len(found) - failed} of {len(found)} files loaded. ")
    return start + " ".join(lines)


def describe_analysis(facts: dict) -> str:
    """Turn the numbers from Blender into findings the model can explain."""
    models = facts.get("models", [])
    lines = [f"{facts['meshes']} meshes with {facts['faces']:,} faces and {facts['material_count']} materials. Models: "
             + "; ".join(f"{m['name']} ({m['meshes']} meshes, {m['faces']:,} faces, "
                         f"{' x '.join(f'{v:g}' for v in m['size'])} m)" for m in models[:20])
             + (f" and {len(models) - 20} more." if len(models) > 20 else ".")]
    total, problems = facts["meshes"], []
    if facts["flat"]:
        problems.append(f"{facts['flat']} of {total} meshes have flat shading, so round parts look faceted")
    if facts["no_bevel"]:
        problems.append(f"{facts['no_bevel']} of {total} meshes have perfectly sharp edges that catch no light")
    if facts["plain"]:
        problems.append(f"{facts['plain']} of {facts['material_count']} materials have no surface detail")
    if facts["no_material"]:
        problems.append(f"{facts['no_material']} meshes have no material")
    if facts["missing_images"]:
        problems.append(f"these texture pictures are missing: {', '.join(facts['missing_images'])}")
    if not facts["lights"]:
        problems.append("the scene has no lights")
    if not facts["sky"]:
        problems.append("there is no sky for natural light and reflections")
    lines.append("What makes it look less real: " + "; ".join(problems) + "." if problems else "No problems found.")
    if facts["materials"]:
        lines.append("Materials by type: " + "; ".join(f"{kind}: {', '.join(names)}"
                                                       for kind, names in facts["materials"].items()) + ".")
    if facts["done"]:
        lines.append(f"{facts['done']} materials were already improved by make_realistic.")
    return " ".join(lines)


@tool
def analyze_models(name: str = "") -> str:
    """Analyze the models in the Blender scene: size, faces, shading, edges, materials, missing textures and
    lighting, and what makes them look less realistic. Changes nothing. name: one object or group, or empty
    for everything. Use it after import_models and before make_realistic."""
    refused = blender_only("analyze_models")
    if refused:
        return refused
    reply = get_client().send("analyze_models", name=name)
    if not reply.get("ok"):
        error = str(reply.get("error", "Blender could not do that."))
        return OLD_ADDON if "Unknown command" in error else f"ERROR: {error}"
    return describe_analysis(reply["result"])


@tool
def make_realistic(name: str = "", lighting: bool = True) -> str:
    """Make models in the Blender scene look more realistic in one step: real-looking materials (glass, metal,
    wood, concrete, plaster, grass and so on, chosen from each material's name, keeping its colours and
    pictures), smooth round surfaces, slightly rounded edges, and sunlight with a sky. name: one object or
    group, or empty for everything. lighting=False leaves the lights alone. The user must approve."""
    refused = blender_only("make_realistic")
    if refused:
        return refused
    names = scene_object_names()
    if isinstance(names, str):
        return names
    if not names:
        return "ERROR: The scene is empty. Load or build something first."
    if name and name not in names:
        return f"ERROR: There is no object called '{name}'. Use list_objects to see the names."
    what = f"'{name}'" if name else f"ALL {len(names)} objects in the Blender scene"
    light = ", and add sunlight and a sky if there are none" if lighting else ""
    if not approval.request_approval(f"Orvyn wants to CHANGE the materials, shading and edges of {what}{light}. "
                                     "Ctrl+Z in Blender undoes it, and your original files are not changed."):
        return "ERROR: The user did not approve the changes, so nothing was changed."
    return run_model_command("make_realistic", name=name, lighting=lighting)


MODEL_TOOLS = [import_models, analyze_models, make_realistic]
