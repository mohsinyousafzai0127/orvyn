"""3D scene tools: the actions Orvyn can do in Blender (later also Unity).

Every tool sends ONE allowlisted command through the socket client (src/blender/client.py).
The model chooses the tool and its arguments. The one exception is run_blender_script: the model
may write a short Python script, which is checked here AND in Blender, shown to the user, and only
runs if the user approves it.
Like the other tools, these never raise: on failure they return text starting with 'ERROR:'.
Destructive tools (delete_object, clear_scene, run_blender_script, and save_scene or export_model
when the file exists) ask the user first through src/approval.py, exactly like write_file.
No approver means no.

Directions, in metres: x = right (negative x = left), y = away from the viewer (back), z = up.
Objects stand on their bottom: z is the height of the object's BOTTOM, so to put something on
a table, use the table's 'top' from list_objects as z.
"""
import importlib.util
import os
import re

from langchain_core.tools import tool

from src import approval
from src.blender.client import get_client
from src.config import ROOT_DIR, get_3d_app

SCENES_DIR = ROOT_DIR / "scenes"   # save_scene can only write .blend files in this folder
EXPORTS_DIR = ROOT_DIR / "exports"  # export_model can only write .fbx/.obj/.glb files in this folder
EXPORT_FORMATS = ("fbx", "obj", "glb")
ADDON_FILE = ROOT_DIR / "blender_addon" / "orvyn_bridge.py"
SCENE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,59}$")
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}

# Colour names are turned into red, green and blue values from 0 to 1 HERE, in Orvyn,
# so every 3D app (Blender now, Unity later) receives exactly the same numbers.
COLORS = {
    "red": (0.8, 0.05, 0.05), "dark red": (0.4, 0.0, 0.0), "orange": (1.0, 0.4, 0.0),
    "yellow": (1.0, 0.85, 0.0), "gold": (1.0, 0.7, 0.1), "green": (0.1, 0.6, 0.1),
    "dark green": (0.0, 0.3, 0.05), "lime": (0.5, 1.0, 0.0), "blue": (0.05, 0.2, 0.9),
    "light blue": (0.4, 0.7, 1.0), "navy": (0.0, 0.05, 0.35), "cyan": (0.0, 0.8, 0.9),
    "purple": (0.45, 0.1, 0.7), "pink": (1.0, 0.45, 0.7), "brown": (0.4, 0.22, 0.08),
    "wood": (0.55, 0.35, 0.17), "beige": (0.9, 0.8, 0.6), "white": (1.0, 1.0, 1.0),
    "silver": (0.75, 0.75, 0.78), "grey": (0.5, 0.5, 0.5), "gray": (0.5, 0.5, 0.5),
    "dark grey": (0.15, 0.15, 0.15), "black": (0.02, 0.02, 0.02),
}


def parse_color(color: str):
    """Return (r, g, b) from 0 to 1 for a colour name or a hex code like '#ff8800', or None."""
    text = (color or "").strip().lower()
    if text in COLORS:
        return COLORS[text]
    hex_digits = text.lstrip("#")
    if len(hex_digits) == 6:
        try:
            return tuple(round(int(hex_digits[i:i + 2], 16) / 255, 3) for i in (0, 2, 4))
        except ValueError:
            return None
    return None


def run_command(command: str, **args) -> str:
    """Send one command and turn the reply into text for the model."""
    reply = get_client().send(command, **args)
    if not reply.get("ok"):
        return f"ERROR: {reply.get('error', 'The 3D app could not do that.')}"
    result = reply.get("result")
    return result if isinstance(result, str) else str(result)


def scene_objects():
    """The object list from the 3D app, or an 'ERROR: ...' text if it cannot be reached."""
    reply = get_client().send("list_objects")
    if not reply.get("ok"):
        return f"ERROR: {reply.get('error', 'Could not list the objects.')}"
    return reply.get("result") or []


def scene_object_names():
    """Names of the objects in the scene, or an 'ERROR: ...' text if the 3D app cannot be reached."""
    objects = scene_objects()
    if isinstance(objects, str):
        return objects
    return [obj.get("name") for obj in objects]


def resolve_scene_path(filename: str, folder=None, extension: str = "blend"):
    """Return the full path of a file inside the scenes folder (or another folder), or raise
    ValueError with a reason. Only simple names are allowed, so the file can never escape the folder."""
    name = (filename or "").strip()
    if name.lower().endswith("." + extension):
        name = name[:-len(extension) - 1].strip()
    if not SCENE_NAME_PATTERN.match(name):
        raise ValueError("Use a simple file name with letters, numbers, spaces, - or _ (no folders), "
                         "for example 'dining_room'.")
    if name.upper() in RESERVED_NAMES:
        raise ValueError("That file name is reserved by Windows.")
    root = (folder or SCENES_DIR).resolve()
    path = (root / f"{name}.{extension}").resolve()
    if path.parent != root:
        raise ValueError(f"Files can only be saved in the {root.name} folder.")
    return path


_script_checker = None


def check_script(code: str):
    """Use the SAME check_script() as the Blender add-on, so a script that Blender would refuse is
    refused before the user is even asked. Returns a list of problems ([] means OK)."""
    global _script_checker
    if _script_checker is None:
        spec = importlib.util.spec_from_file_location("orvyn_bridge_rules", ADDON_FILE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # safe: without Blender the add-on only defines functions
        _script_checker = module.check_script
    return _script_checker(code)


def blender_only(what: str):
    """An 'ERROR: ...' text when Orvyn is talking to Unity, because this tool only exists in Blender."""
    if get_3d_app() == "unity":
        return (f"ERROR: {what} only works in Blender. Orvyn is connected to Unity "
                "(ORVYN_3D_APP=unity); build it from add_box and simple shapes instead.")
    return None


def scripts_enabled() -> bool:
    """Scripts can be switched off with ORVYN_ALLOW_SCRIPTS=0 (for example for a strict demo)."""
    return os.getenv("ORVYN_ALLOW_SCRIPTS", "1").strip().lower() not in ("0", "false", "no", "off")


def describe_objects(objects) -> str:
    """Turn the list from the 3D app into short readable lines."""
    if not objects:
        return "The scene is empty."
    hidden = {}
    if len(objects) > 60:   # loaded models can have hundreds of parts: list the groups and count their parts
        for obj in objects:
            if obj.get("parent"):
                hidden[obj["parent"]] = hidden.get(obj["parent"], 0) + 1
        objects = [obj for obj in objects if not obj.get("parent") and obj.get("kind") != "light"]
    lines = []
    for obj in objects:
        x, y, z = obj.get("location", [0, 0, 0])
        sx, sy, sz = obj.get("size", [0, 0, 0])
        part_of = f", part of {obj['parent']}" if obj.get("parent") else ""
        lines.append(f"{obj.get('name')} ({obj.get('kind')}{part_of}) at x={x:g} y={y:g} z={z:g}, "
                     f"size {sx:g} x {sy:g} x {sz:g} m, top at z={obj.get('top', 0):g}"
                     + (f", {hidden[obj.get('name')]} parts" if obj.get("name") in hidden else ""))
    return "Objects in the scene: " + "; ".join(lines)


# ---------- the tools the model can call ----------
@tool
def add_object(kind: str, name: str, x: float = 0.0, y: float = 0.0, z: float = 0.0, size: float = 1.0) -> str:
    """Add a 3D object to the scene. kind: a shape (cube, sphere, cylinder, cone, plane) or a ready-made
    preset (table, chair, lamp, goblet). Use a preset whenever the user asks for one of those things.
    name: a short, unique, lowercase name such as 'table' or 'red_ball' (re-using a name replaces that object).
    x, y, z: where the object's bottom centre goes, in metres (z = height of its bottom; to put it ON another
    object use that object's top). size: for shapes, the size in metres; for presets, a scale where 1 is
    normal real-life size (default 1). The reply tells you the new object's top height."""
    return run_command("add_object", kind=kind, name=name, x=x, y=y, z=z, size=size)


@tool
def add_box(name: str, width: float, depth: float, height: float, x: float = 0.0, y: float = 0.0,
            z: float = 0.0, parent: str = "") -> str:
    """Add a box with its own width (x), depth (y) and height (z) in metres, for things no preset covers:
    a bed, a sofa, a shelf, a wall, a door, a step. x, y, z: where its bottom centre goes.
    parent: optional name of a group such as 'house'; then the box becomes part of that group, moves with
    it, and x, y, z are measured from the group's origin. Re-using a name replaces that object."""
    args = dict(name=name, width=width, depth=depth, height=height, x=x, y=y, z=z)
    if parent:
        args["parent"] = parent
    return run_command("add_box", **args)


@tool
def add_house(name: str = "house", rooms: int = 2, width: float = 8.0, depth: float = 6.0,
              wall_height: float = 2.8, x: float = 0.0, y: float = 0.0, z: float = 0.0,
              roof: bool = True) -> str:
    """Build a whole house in one step: floor, outer walls with a front door and windows, inner walls
    with doorways between the rooms, and a sloping roof. rooms: 1 to 6, side by side along x.
    width (x) and depth (y) in metres, at least 2 m of width per room. x, y, z: where the house stands.
    roof=False leaves the roof off so you can see inside. The house is one group: its parts are
    NAME_floor, NAME_walls and NAME_roof, which can be coloured or deleted on their own. The reply gives
    each room's centre and the floor height, so you can put furniture inside the rooms."""
    refused = blender_only("add_house")
    if refused:
        return refused
    return run_command("add_house", name=name, rooms=rooms, width=width, depth=depth,
                       wall_height=wall_height, x=x, y=y, z=z, roof=roof)


@tool
def list_objects() -> str:
    """List the objects in the 3D scene with their names, positions, sizes and top heights."""
    reply = get_client().send("list_objects")
    if not reply.get("ok"):
        return f"ERROR: {reply.get('error', 'Could not list the objects.')}"
    return describe_objects(reply.get("result") or [])


@tool
def set_color(name: str, color: str) -> str:
    """Colour an object. color: a name such as red, blue, gold, wood or white, or a hex code like '#ff8800'."""
    rgb = parse_color(color)
    if rgb is None:
        return f"ERROR: Unknown colour '{color}'. Known colours: {', '.join(sorted(COLORS))}, or a hex code like #ff8800."
    return run_command("set_color", name=name, r=rgb[0], g=rgb[1], b=rgb[2])


@tool
def move_object(name: str, x: float, y: float, z: float) -> str:
    """Move an object so its bottom centre is at x, y, z (metres). For a relative move, read its position with list_objects first."""
    return run_command("move_object", name=name, x=x, y=y, z=z)


@tool
def rotate_object(name: str, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> str:
    """Set an object's rotation in degrees around the x, y and z axes. Turning left or right is the z axis."""
    return run_command("rotate_object", name=name, x=x, y=y, z=z)


@tool
def scale_object(name: str, factor: float) -> str:
    """Make an object bigger or smaller: factor 2 doubles its size, 0.5 halves it."""
    return run_command("scale_object", name=name, factor=factor)


@tool
def delete_object(name: str) -> str:
    """Delete one object from the scene. Deleting a group such as a house also deletes its parts.
    The user must approve every delete."""
    objects = scene_objects()
    if isinstance(objects, str):
        return objects
    names = [obj.get("name") for obj in objects]
    if name not in names:
        return f"ERROR: There is no object called '{name}'. Objects in the scene: {', '.join(names) or 'none'}."
    parts = [obj.get("name") for obj in objects if obj.get("parent") == name]
    with_parts = f" together with its {len(parts)} parts ({', '.join(parts)})" if parts else ""
    if not approval.request_approval(f"Orvyn wants to DELETE the object '{name}'{with_parts} from the Blender scene."):
        return "ERROR: The user did not approve the delete, so nothing was deleted."
    return run_command("delete_object", name=name)


@tool
def clear_scene() -> str:
    """Delete ALL objects from the scene (cameras and lights stay). The user must approve."""
    names = scene_object_names()
    if isinstance(names, str):
        return names
    if not names:
        return "The scene is already empty."
    listed = ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")
    if not approval.request_approval(f"Orvyn wants to DELETE ALL {len(names)} objects from the Blender scene: {listed}."):
        return "ERROR: The user did not approve clearing the scene, so nothing was deleted."
    return run_command("clear_scene")


def save_unity_scene(filename: str) -> str:
    """Unity keeps scenes in its project (Assets/Scenes). Unity answers 'EXISTS: ...' if the scene is
    already there; then the user is asked, and only a 'yes' sends overwrite=True."""
    name = (filename or "").strip()
    if name.lower().endswith(".unity"):
        name = name[:-6].strip()
    if not SCENE_NAME_PATTERN.match(name):
        return "ERROR: Use a simple scene name with letters, numbers, spaces, - or _ (no folders)."
    result = run_command("save_scene", name=name)
    if not result.startswith("ERROR: EXISTS:"):
        return result
    if not approval.request_approval(f"Orvyn wants to OVERWRITE the Unity scene Assets/Scenes/{name}.unity."):
        return "ERROR: The user did not approve overwriting the scene, so nothing was saved."
    return run_command("save_scene", name=name, overwrite=True)


@tool
def save_scene(filename: str) -> str:
    """Save the scene as a .blend file in the Orvyn scenes folder, for example 'dining_room'.
    Overwriting an existing file needs the user's approval."""
    if get_3d_app() == "unity":
        return save_unity_scene(filename)
    try:
        path = resolve_scene_path(filename)
    except ValueError as exc:
        return f"ERROR: {exc}"
    if path.exists() and not approval.request_approval(f"Orvyn wants to OVERWRITE scenes/{path.name}."):
        return "ERROR: The user did not approve overwriting the file, so nothing was saved."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"ERROR: Could not create the scenes folder ({type(exc).__name__})."
    result = run_command("save_scene", path=str(path))
    return result if result.startswith("ERROR:") else f"Saved the scene to scenes/{path.name}."


@tool
def run_blender_script(code: str, purpose: str) -> str:
    """Write and run a short Blender Python script, ONLY for things the other tools cannot make
    (for example a car, a tree, a robot or a spiral staircase). purpose: a few words such as
    'a low-poly red car'. Every script already has two helpers (no import needed):
      g = group("car", location=(0, 0, 0))   -> the model's handle; location = where its bottom stands
      part(name, shape, size, location, rotation=(0, 0, 0), color=None, parent=g, bevel=0.0)
        shape: cube, sphere, cylinder or cone (axis along z before rotation); size: real (x, y, z)
        size in metres; location: the part's CENTRE, measured from the group; rotation in degrees;
        color: a colour name or '#rrggbb'; bevel: rounds the edges, in metres.
    Build with group() and part() whenever you can. Other allowed imports: bpy, bmesh, math, mathutils,
    random. Not allowed: files, other modules, bpy.ops other than object/mesh/curve/material/transform,
    names starting with _ . At most 80 lines. The user must approve every script. If it fails, read the
    error, fix the script and try once more."""
    refused = blender_only("run_blender_script")
    if refused:
        return refused
    if not scripts_enabled():
        return "ERROR: Running scripts is switched off (ORVYN_ALLOW_SCRIPTS=0). Use the other 3D tools."
    try:
        problems = check_script(code)
    except Exception as exc:  # the add-on file is missing or broken
        return f"ERROR: Could not check the script ({type(exc).__name__})."
    if problems:
        return "ERROR: The script was refused before running: " + " ".join(problems[:5])
    lines = code.strip().count("\n") + 1
    question = (f"Orvyn wants to RUN a {lines}-line Blender Python script to make: {purpose.strip() or 'a model'}.\n"
                f"```python\n{code.strip()}\n```")
    if not approval.request_approval(question):
        return "ERROR: The user did not approve the script, so nothing was run."
    return run_command("run_script", code=code)


@tool
def export_model(filename: str, name: str = "", format: str = "fbx") -> str:
    """Export a model as a file for Unity or other 3D programs, into the Orvyn exports folder.
    filename: a simple name such as 'car'. name: the object or group to export (for example 'house');
    leave it empty to export the whole scene. format: fbx (best for Unity, the default), obj or glb.
    Overwriting an existing file needs the user's approval."""
    refused = blender_only("export_model")
    if refused:
        return refused
    fmt = (format or "fbx").strip().lower().lstrip(".")
    if fmt not in EXPORT_FORMATS:
        return f"ERROR: Unknown format '{format}'. Use one of: {', '.join(EXPORT_FORMATS)}."
    try:
        path = resolve_scene_path(filename, folder=EXPORTS_DIR, extension=fmt)
    except ValueError as exc:
        return f"ERROR: {exc}"
    if name:
        names = scene_object_names()
        if isinstance(names, str):
            return names
        if name not in names:
            return f"ERROR: There is no object called '{name}'. Objects in the scene: {', '.join(names) or 'none'}."
    if path.exists() and not approval.request_approval(f"Orvyn wants to OVERWRITE exports/{path.name}."):
        return "ERROR: The user did not approve overwriting the file, so nothing was exported."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"ERROR: Could not create the exports folder ({type(exc).__name__})."
    result = run_command("export_model", path=str(path), name=name)
    if result.startswith("ERROR:"):
        return result
    what = f"'{name}'" if name else "the whole scene"
    return f"Exported {what} to exports/{path.name}. It can be dragged into a Unity project's Assets folder."


SCENE_TOOLS = [add_object, add_box, add_house, list_objects, set_color, move_object, rotate_object, scale_object,
               delete_object, clear_scene, save_scene, run_blender_script, export_model]
