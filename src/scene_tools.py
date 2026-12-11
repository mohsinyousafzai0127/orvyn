"""3D scene tools: the actions Orvyn can do in Blender (later also Unity).

Every tool sends ONE allowlisted command through the socket client (src/blender/client.py).
The model chooses the tool and its arguments; it can never send code.
Like the other tools, these never raise: on failure they return text starting with 'ERROR:'.
Destructive tools (delete_object, clear_scene, and save_scene when the file exists) ask the user
first through src/approval.py, exactly like write_file. No approver means no.

Directions, in metres: x = right (negative x = left), y = away from the viewer (back), z = up.
Objects stand on their bottom: z is the height of the object's BOTTOM, so to put something on
a table, use the table's 'top' from list_objects as z.
"""
import re

from langchain_core.tools import tool

from src import approval
from src.blender.client import get_client
from src.config import ROOT_DIR

SCENES_DIR = ROOT_DIR / "scenes"   # save_scene can only write .blend files in this folder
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


def resolve_scene_path(filename: str):
    """Return the full path of a .blend file inside SCENES_DIR, or raise ValueError with a reason."""
    name = (filename or "").strip()
    if name.lower().endswith(".blend"):
        name = name[:-6].strip()
    if not SCENE_NAME_PATTERN.match(name):
        raise ValueError("Use a simple file name with letters, numbers, spaces, - or _ (no folders), "
                         "for example 'dining_room'.")
    if name.upper() in RESERVED_NAMES:
        raise ValueError("That file name is reserved by Windows.")
    root = SCENES_DIR.resolve()
    path = (root / f"{name}.blend").resolve()
    if path.parent != root:
        raise ValueError("Scenes can only be saved in the scenes folder.")
    return path


def describe_objects(objects) -> str:
    """Turn the list from the 3D app into short readable lines."""
    if not objects:
        return "The scene is empty."
    lines = []
    for obj in objects:
        x, y, z = obj.get("location", [0, 0, 0])
        sx, sy, sz = obj.get("size", [0, 0, 0])
        part_of = f", part of {obj['parent']}" if obj.get("parent") else ""
        lines.append(f"{obj.get('name')} ({obj.get('kind')}{part_of}) at x={x:g} y={y:g} z={z:g}, "
                     f"size {sx:g} x {sy:g} x {sz:g} m, top at z={obj.get('top', 0):g}")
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


@tool
def save_scene(filename: str) -> str:
    """Save the scene as a .blend file in the Orvyn scenes folder, for example 'dining_room'.
    Overwriting an existing file needs the user's approval."""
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


SCENE_TOOLS = [add_object, add_box, add_house, list_objects, set_color, move_object, rotate_object, scale_object,
               delete_object, clear_scene, save_scene]
