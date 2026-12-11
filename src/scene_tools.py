"""3D scene tools: the actions Orvyn can do in Blender (later also Unity).

Every tool sends ONE allowlisted command through the socket client (src/blender/client.py).
The model chooses the tool and its arguments; it can never send code.
Like the other tools, these never raise: on failure they return text starting with 'ERROR:'.

Directions, in metres: x = right (negative x = left), y = away from the viewer (back), z = up.
Objects stand on their bottom: z is the height of the object's BOTTOM, so to put something on
a table, use the table's 'top' from list_objects as z.
"""
from langchain_core.tools import tool

from src.blender.client import get_client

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


def describe_objects(objects) -> str:
    """Turn the list from the 3D app into short readable lines."""
    if not objects:
        return "The scene is empty."
    lines = []
    for obj in objects:
        x, y, z = obj.get("location", [0, 0, 0])
        sx, sy, sz = obj.get("size", [0, 0, 0])
        lines.append(f"{obj.get('name')} ({obj.get('kind')}) at x={x:g} y={y:g} z={z:g}, "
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


SCENE_TOOLS = [add_object, list_objects, set_color, move_object, rotate_object, scale_object]
