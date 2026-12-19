"""Orvyn Bridge: a small Blender add-on that lets Orvyn build 3D scenes.

How it works, in three parts:
  1. A background thread listens on 127.0.0.1:9876 (this computer only).
     Each connection sends ONE line of JSON, for example
         {"command": "add_object", "args": {"kind": "cube", "name": "box"}}
  2. That thread never touches Blender. It puts the request in a queue and waits.
  3. A Blender timer runs on Blender's MAIN thread every 0.1 s. It takes requests from the
     queue, runs them and hands the answer back to the waiting thread.
     bpy is only safe on the main thread, which is why the queue exists.

Only the commands in COMMANDS can run. One of them, run_script, runs a short Python script that
Orvyn's AI wrote, but only after check_script() has read the code without running it, the user
has approved it in Orvyn, and then only with a small set of built-in functions (see SCRIPT RULES).
Every reply is one line of JSON: {"ok": true, "result": ...} or {"ok": false, "error": "..."}.
Objects stand on their origin: z is the height of the object's BOTTOM, so "put the ball on
the box" means z = the box's top (list_objects reports "top" for every object).
"""
import ast
import builtins
import json
import math
import os
import queue
import socket
import sys
import threading
import time

try:
    import bmesh
    import bpy
    from mathutils import Vector
except ImportError:  # running under pytest, outside Blender
    bmesh = bpy = Vector = None

bl_info = {
    "name": "Orvyn Bridge",
    "author": "Orvyn",
    "version": (1, 7, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar (N) > Orvyn",
    "description": "Lets the Orvyn assistant add and edit objects through a local socket",
    "category": "Interface",
}

HOST = "127.0.0.1"         # local only: other computers cannot connect
PORT = 9876
TIMER_INTERVAL = 0.1       # seconds between queue checks on the main thread
REPLY_TIMEOUT = 15.0       # how long the socket thread waits for the main thread
SLOW_REPLY_TIMEOUT = 120.0 # the same for loading and improving big models
MAX_REQUEST_BYTES = 65_536
MAX_NAME_CHARS = 60        # Blender names can be at most 63 bytes
MAX_COORD = 1000.0
PRIMITIVES = ("cube", "sphere", "cylinder", "cone", "plane")

# Presets are RECIPES: a list of simple parts that are joined into ONE object, so colour, move,
# rotate and scale work on the whole thing. Sizes are real-life metres for size=1.
#   ("box", width_x, depth_y, height_z, x, y, z_bottom)
#   ("cylinder", radius_bottom, radius_top, height, x, y, z_bottom)   (radius_top 0 = cone)
WOOD = (0.55, 0.35, 0.17)
PRESETS = {
    "table": {"color": WOOD, "parts": [
        ("box", 1.4, 0.8, 0.05, 0, 0, 0.70),                      # table top
        ("box", 0.06, 0.06, 0.70, 0.62, 0.32, 0), ("box", 0.06, 0.06, 0.70, -0.62, 0.32, 0),
        ("box", 0.06, 0.06, 0.70, 0.62, -0.32, 0), ("box", 0.06, 0.06, 0.70, -0.62, -0.32, 0),
    ]},
    "chair": {"color": WOOD, "parts": [
        ("box", 0.45, 0.45, 0.05, 0, 0, 0.40),                    # seat
        ("box", 0.04, 0.04, 0.40, 0.19, 0.19, 0), ("box", 0.04, 0.04, 0.40, -0.19, 0.19, 0),
        ("box", 0.04, 0.04, 0.40, 0.19, -0.19, 0), ("box", 0.04, 0.04, 0.40, -0.19, -0.19, 0),
        ("box", 0.45, 0.04, 0.45, 0, 0.205, 0.45),                # backrest (at the back, +y)
    ]},
    "lamp": {"color": (1.0, 0.8, 0.4), "parts": [
        ("cylinder", 0.12, 0.12, 0.03, 0, 0, 0),                  # base
        ("cylinder", 0.015, 0.015, 0.35, 0, 0, 0.03),             # pole
        ("cylinder", 0.18, 0.09, 0.20, 0, 0, 0.35),               # shade
    ]},
    "goblet": {"color": (1.0, 0.7, 0.1), "parts": [
        ("cylinder", 0.07, 0.07, 0.015, 0, 0, 0),                 # foot
        ("cylinder", 0.012, 0.012, 0.12, 0, 0, 0.015),            # stem
        ("cylinder", 0.025, 0.08, 0.06, 0, 0, 0.135),             # lower bowl, widening
        ("cylinder", 0.08, 0.085, 0.10, 0, 0, 0.195),             # upper bowl
    ]},
}
KINDS = PRIMITIVES + tuple(PRESETS)


def preset_height(kind: str) -> float:
    """Height in metres of a preset at size 1 (the top of its highest part)."""
    return max(part[6] + part[3] for part in PRESETS[kind]["parts"])


class CommandError(Exception):
    """A request that cannot be done. The message is sent back to Orvyn."""


# ---------- houses: the plan is plain Python (testable without Blender) ----------
WALL_THICKNESS = 0.2
FLOOR_THICKNESS = 0.1
DOOR = {"width": 1.0, "bottom": 0.0, "top": 2.1}         # front door
INNER_DOOR = {"width": 0.9, "bottom": 0.0, "top": 2.1}   # doors between rooms
WINDOW = {"width": 1.2, "bottom": 0.9, "top": 2.1}
ROOF_OVERHANG = 0.3
HOUSE_COLORS = {"floor": WOOD, "walls": (0.9, 0.85, 0.75), "roof": (0.45, 0.12, 0.08)}


def wall_pieces(length, height, openings):
    """Split one straight wall into solid pieces around its openings (doors and windows).

    openings: list of (centre, width, bottom, top), measured along the wall from its start.
    Returns a list of (start, end, z_bottom, z_top) pieces: the wall between openings, and the
    parts below a window and above a door or window.
    """
    pieces, cursor = [], 0.0
    for centre, width, bottom, top in sorted(openings):
        start, end = centre - width / 2, centre + width / 2
        if start > cursor:
            pieces.append((cursor, start, 0.0, height))
        if bottom > 0:
            pieces.append((start, end, 0.0, bottom))
        if top < height:
            pieces.append((start, end, top, height))
        cursor = end
    if cursor < length:
        pieces.append((cursor, length, 0.0, height))
    return pieces


def _opening(centre, kind):
    return (centre, kind["width"], kind["bottom"], kind["top"])


def house_plan(rooms, width, depth, wall_height):
    """Everything needed to build a house, as boxes (sx, sy, sz, x, y, z_bottom) around (0, 0, 0).

    Rooms are side by side along x. Room 1 has the front door; the other rooms have a front window.
    Every room has a back window, the end walls have a window, and inner walls have a door.
    """
    t, f, half_w, half_d = WALL_THICKNESS, FLOOR_THICKNESS, width / 2, depth / 2
    room_w = width / rooms
    centres = [-half_w + (i + 0.5) * room_w for i in range(rooms)]   # x of each room centre
    walls = []

    def along_x(y, openings):        # a wall from x=-half_w to x=+half_w at this y
        for a, b, z0, z1 in wall_pieces(width, wall_height, openings):
            walls.append((b - a, t, z1 - z0, -half_w + (a + b) / 2, y, f + z0))

    def along_y(x, openings):        # a wall between the front and back walls at this x
        inner = depth - 2 * t
        for a, b, z0, z1 in wall_pieces(inner, wall_height, openings):
            walls.append((t, b - a, z1 - z0, x, -half_d + t + (a + b) / 2, f + z0))

    front = [_opening(centres[0] + half_w, DOOR)] + [_opening(c + half_w, WINDOW) for c in centres[1:]]
    along_x(-half_d + t / 2, front)
    along_x(half_d - t / 2, [_opening(c + half_w, WINDOW) for c in centres])
    middle = (depth - 2 * t) / 2
    along_y(-half_w + t / 2, [_opening(middle, WINDOW)])
    along_y(half_w - t / 2, [_opening(middle, WINDOW)])
    for i in range(1, rooms):
        along_y(-half_w + i * room_w, [_opening(middle, INNER_DOOR)])

    o = ROOF_OVERHANG
    return {
        "floor": [(width, depth, f, 0.0, 0.0, 0.0)],
        "walls": walls,
        "roof": {"x0": -half_w - o, "x1": half_w + o, "y0": -half_d - o, "y1": half_d + o,
                 "z": f + wall_height, "ridge": round(depth * 0.25, 3)},
        "rooms": [(round(c, 3), 0.0) for c in centres],
        "floor_top": f,
    }


# ---------- SCRIPT RULES: what an AI-written script may do (plain Python, no bpy) ----------
SCRIPT_MAX_CHARS = 8000
SCRIPT_MAX_LINES = 200
SCRIPT_TIME_LIMIT = 8.0   # seconds; a script that runs longer is stopped
ALLOWED_MODULES = {"bpy", "bmesh", "math", "mathutils", "random"}
BLOCKED_NAMES = {          # built-in functions that could reach files, the network or other code
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "help", "exit", "quit",
    "globals", "locals", "vars", "dir", "getattr", "setattr", "delattr", "memoryview", "type", "super",
}
BLOCKED_ATTRIBUTES = {     # parts of Blender that save, quit, load add-ons or run other code
    "wm", "script", "preferences", "extensions", "file", "handlers", "timers", "utils",
    "libraries", "texts", "driver_namespace", "app", "path", "system", "window_manager",
    "screen", "render", "sequencer", "sound", "text", "console",
}
ALLOWED_OPS = {"object", "mesh", "curve", "material", "transform"}   # bpy.ops.<these> only
SAFE_BUILTINS = (
    "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "int", "isinstance",
    "len", "list", "map", "max", "min", "pow", "range", "reversed", "round", "set", "sorted", "str",
    "sum", "tuple", "zip", "True", "False", "None", "Exception", "ValueError", "TypeError",
    "KeyError", "IndexError", "ZeroDivisionError", "RuntimeError",
)


def check_script(code):
    """Read an AI-written script WITHOUT running it and return a list of problems ([] means OK).

    This is a filter, not a perfect sandbox: the user's approval in Orvyn is the main guard.
    """
    if not isinstance(code, str) or not code.strip():
        return ["The script is empty."]
    if len(code) > SCRIPT_MAX_CHARS or code.count("\n") >= SCRIPT_MAX_LINES:
        return [f"The script is too long (at most {SCRIPT_MAX_LINES} lines)."]
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"Syntax error on line {exc.lineno}: {exc.msg}."]
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    problems = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_MODULES and not alias.name.startswith(("mathutils.", "bmesh.")):
                    problems.append(f"Line {line}: importing '{alias.name}' is not allowed.")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level or not (module in ALLOWED_MODULES or module.startswith(("mathutils.", "bmesh."))):
                problems.append(f"Line {line}: importing from '{module}' is not allowed.")
            for alias in node.names:
                if alias.name == "*" or alias.name == "ops" or alias.name in BLOCKED_ATTRIBUTES:
                    problems.append(f"Line {line}: importing '{alias.name}' is not allowed.")
        elif isinstance(node, ast.Attribute) and node.attr == "ops":
            parent = parents.get(node)
            if not (isinstance(parent, ast.Attribute) and parent.value is node and parent.attr in ALLOWED_OPS):
                problems.append(f"Line {line}: only bpy.ops.{{{', '.join(sorted(ALLOWED_OPS))}}} operators are allowed.")
        elif isinstance(node, ast.Name) and (node.id in BLOCKED_NAMES or node.id.startswith("__")):
            problems.append(f"Line {line}: '{node.id}' is not allowed.")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                problems.append(f"Line {line}: hidden attributes like '{node.attr}' are not allowed.")
            elif node.attr in BLOCKED_ATTRIBUTES or node.attr.startswith(("import_", "export_")):
                problems.append(f"Line {line}: '.{node.attr}' is not allowed (it can save, load or run other code).")
        elif isinstance(node, (ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.Await)):
            problems.append(f"Line {line}: '{type(node).__name__}' is not allowed.")
    return list(dict.fromkeys(problems))  # each problem once


# ---------- building helpers that every script gets: group() and part() ----------
# The same colour names as Orvyn's COLORS (src/scene_tools.py); a test keeps the two lists equal.
COLOR_NAMES = {
    "red": (0.8, 0.05, 0.05), "dark red": (0.4, 0.0, 0.0), "orange": (1.0, 0.4, 0.0),
    "yellow": (1.0, 0.85, 0.0), "gold": (1.0, 0.7, 0.1), "green": (0.1, 0.6, 0.1),
    "dark green": (0.0, 0.3, 0.05), "lime": (0.5, 1.0, 0.0), "blue": (0.05, 0.2, 0.9),
    "light blue": (0.4, 0.7, 1.0), "navy": (0.0, 0.05, 0.35), "cyan": (0.0, 0.8, 0.9),
    "purple": (0.45, 0.1, 0.7), "pink": (1.0, 0.45, 0.7), "brown": (0.4, 0.22, 0.08),
    "wood": (0.55, 0.35, 0.17), "beige": (0.9, 0.8, 0.6), "white": (1.0, 1.0, 1.0),
    "silver": (0.75, 0.75, 0.78), "grey": (0.5, 0.5, 0.5), "gray": (0.5, 0.5, 0.5),
    "dark grey": (0.15, 0.15, 0.15), "black": (0.02, 0.02, 0.02),
}
PART_SHAPES = ("cube", "sphere", "cylinder", "cone", "roof")


def resolve_color(value):
    """A colour name, a hex code like '#ff8800', or (r, g, b) from 0 to 1 -> (r, g, b). None stays None."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip().lower()
        if text in COLOR_NAMES:
            return COLOR_NAMES[text]
        if len(text) == 7 and text.startswith("#"):
            try:
                return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))
            except ValueError:
                pass
        raise CommandError(f"Unknown colour '{value}'. Use a name such as {', '.join(list(COLOR_NAMES)[:8])}, "
                           "or a hex code like '#ff8800'.")
    try:
        rgb = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        raise CommandError("A colour must be a name, a hex code or three numbers from 0 to 1.")
    if len(rgb) not in (3, 4) or not all(0 <= v <= 1 for v in rgb[:3]):
        raise CommandError("A colour must be three numbers from 0 to 1.")
    return rgb[:3]


def part_dimensions(size):
    """A part's size: one number (all sides) or (x, y, z) in metres, each 0.005 to 100."""
    if isinstance(size, (int, float)):
        size = (size, size, size)
    try:
        dims = tuple(float(v) for v in size)
    except (TypeError, ValueError):
        raise CommandError("A part's size must be a number or (x, y, z) in metres.")
    if len(dims) != 3 or not all(0.005 <= v <= 100 for v in dims):
        raise CommandError("A part's size must be three numbers between 0.005 and 100 metres.")
    return dims


def _vector3(value, label, low=-MAX_COORD, high=MAX_COORD):
    try:
        numbers = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        raise CommandError(f"{label} must be three numbers (x, y, z).")
    if len(numbers) != 3 or not all(low <= v <= high for v in numbers):
        raise CommandError(f"{label} must be three numbers between {low:g} and {high:g}.")
    return numbers


def _resolve_parent(parent):
    if parent is None or parent == "":
        return None
    return parent if not isinstance(parent, str) else _find(parent)


def script_group(name, location=(0, 0, 0)):
    """group("car"): an empty handle for a model. Parts with parent=it move, turn and export with it.
    location is where the model's bottom centre stands. Re-using a name replaces the old model."""
    name = _name(name)
    old = bpy.data.objects.get(name)
    if old is not None:
        _remove_with_parts(old)  # a retried script replaces the model instead of making a second one
    group = bpy.data.objects.new(name, None)
    group.empty_display_type = "PLAIN_AXES"
    _scene().collection.objects.link(group)
    group.location = _vector3(location, "location")
    group["orvyn_kind"] = "model"
    return group


def script_part(name, shape, size, location=(0, 0, 0), rotation=(0, 0, 0), color=None, parent=None,
                bevel=0.0, smooth=None):
    """part("car_wheel_1", "cylinder", (0.7, 0.7, 0.3), (1.3, 0.9, 0.35), rotation=(90, 0, 0), color="black",
    parent=car, bevel=0.03): one coloured part. size is its real (x, y, z) size in metres; location is its
    CENTRE (measured from the parent, if any); rotation is in degrees; bevel rounds the edges (metres)."""
    name = _name(name)
    if shape not in PART_SHAPES:
        raise CommandError(f"Unknown part shape '{shape}'. Use one of: {', '.join(PART_SHAPES)}.")
    dims = part_dimensions(size)
    location = _vector3(location, "location")
    rotation = _vector3(rotation, "rotation", -360, 360)
    rgb = resolve_color(color)
    bevel = min(_number(bevel, "bevel", 0, 10), min(dims) * 0.45)  # too big a bevel is made smaller, not refused
    parent_obj = _resolve_parent(parent)
    old = bpy.data.objects.get(name)
    if old is not None:
        _remove_with_parts(old)
    bm = bmesh.new()
    if shape == "cube":
        bmesh.ops.create_cube(bm, size=1.0)
    elif shape == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.5)
    elif shape == "roof":  # a gable roof; its ridge runs along x before rotation
        a, b, c, d = (bm.verts.new((x, y, -0.5)) for x, y in ((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)))
        p, q = bm.verts.new((-0.5, 0, 0.5)), bm.verts.new((0.5, 0, 0.5))
        for face in ((d, c, b, a), (a, b, q, p), (c, d, p, q), (b, c, q), (d, a, p)):
            bm.faces.new(face)
    else:  # cylinder, or cone (top radius 0); the axis is z before rotation
        bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=0.5,
                              radius2=0.0 if shape == "cone" else 0.5, depth=1.0)
    bmesh.ops.scale(bm, vec=dims, verts=bm.verts)  # real size in the mesh, so bevels stay even
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth is None:
        smooth = shape not in ("cube", "roof")   # round shapes look better smooth; boxes keep sharp faces
    if smooth:
        for polygon in mesh.polygons:
            polygon.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    _scene().collection.objects.link(obj)
    obj.parent = parent_obj
    obj.location = location
    obj.rotation_euler = [math.radians(d) for d in rotation]
    obj["orvyn_kind"] = "part" if parent_obj else "model"
    obj["orvyn_shape"] = shape
    if bevel > 0:
        modifier = obj.modifiers.new("Bevel", "BEVEL")
        modifier.width = bevel
        modifier.segments = 3
        modifier.limit_method = "ANGLE"
    _apply_color(obj, rgb or COLOR_NAMES["grey"])
    return obj


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name.split(".")[0] not in ALLOWED_MODULES:
        raise ImportError(f"importing '{name}' is not allowed")
    return __import__(name, globals, locals, fromlist, level)


def _time_limit_tracer(deadline):
    """A tracer that stops the script once its time is up (it is checked on every line)."""
    def tracer(frame, event, arg):
        if time.monotonic() > deadline:
            raise TimeoutError(f"the script ran longer than {SCRIPT_TIME_LIMIT:g} seconds")
        return tracer
    return tracer


def execute_script(code, extra_globals=None):
    """Check a script, then run it with only SAFE_BUILTINS and a time limit. Returns printed text."""
    problems = check_script(code)
    if problems:
        raise CommandError("The script was refused: " + " ".join(problems[:5]))
    printed = []
    safe = {name: getattr(builtins, name) for name in SAFE_BUILTINS}
    safe["__import__"] = _safe_import
    safe["print"] = lambda *values, **_: printed.append(" ".join(str(v) for v in values))
    env = {"__builtins__": safe, "__name__": "orvyn_script"}
    env.update(extra_globals or {})
    old_tracer = sys.gettrace()
    sys.settrace(_time_limit_tracer(time.monotonic() + SCRIPT_TIME_LIMIT))
    try:
        exec(compile(code, "<orvyn script>", "exec"), env)
    except Exception as exc:
        tb = exc.__traceback__
        line = None
        while tb is not None:            # find the line of the script (not of Blender) that failed
            if tb.tb_frame.f_code.co_filename == "<orvyn script>":
                line = tb.tb_lineno
            tb = tb.tb_next
        where = f" on line {line}" if line else ""
        raise CommandError(f"The script failed{where}: {type(exc).__name__}: {exc}")
    finally:
        sys.settrace(old_tracer)
    return "\n".join(printed)[-1000:]


# ---------- checking arguments ----------
def _name(value) -> str:
    name = str(value or "").strip()
    if not name:
        raise CommandError("An object name is needed.")
    if len(name) > MAX_NAME_CHARS:
        raise CommandError(f"Object names can be at most {MAX_NAME_CHARS} characters.")
    return name


def _number(value, label: str, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise CommandError(f"{label} must be a number.")
    if math.isnan(number) or not low <= number <= high:
        raise CommandError(f"{label} must be between {low:g} and {high:g}.")
    return number


def _coord(value, label: str) -> float:
    return _number(value, label, -MAX_COORD, MAX_COORD)


def _find(name):
    obj = bpy.data.objects.get(_name(name))
    if obj is None:
        raise CommandError(f"There is no object called '{name}'. Use list_objects to see the names.")
    return obj


def _scene():
    return bpy.context.scene


# ---------- building meshes ----------
def _build_preset(bm, kind: str, size: float) -> None:
    """Add every part of a preset recipe to the bmesh, then scale the whole thing by size."""
    for shape, a, b, c, x, y, z in PRESETS[kind]["parts"]:
        if shape == "box":
            verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
            bmesh.ops.scale(bm, vec=(a, b, c), verts=verts)
        else:  # cylinder (or cone when the top radius is 0)
            verts = bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=a, radius2=b, depth=c)["verts"]
        bmesh.ops.translate(bm, vec=(x, y, z + c / 2), verts=verts)  # parts are made centred; c is the height
    bmesh.ops.scale(bm, vec=(size, size, size), verts=bm.verts)  # the origin is at the bottom, so it stays on the floor


def _build_mesh(kind: str, size: float, name: str):
    """Make a mesh of the given kind and size, with its origin at the bottom centre."""
    half = size / 2
    bm = bmesh.new()
    if kind in PRESETS:
        _build_preset(bm, kind, size)
    elif kind == "cube":
        bmesh.ops.create_cube(bm, size=size)
    elif kind == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=half)
    elif kind == "cylinder":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=half, radius2=half, depth=size)
    elif kind == "cone":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=half, radius2=0.0, depth=size)
    else:  # plane: four corners and one face, lying flat
        corners = [bm.verts.new((x, y, 0.0)) for x, y in ((-half, -half), (half, -half), (half, half), (-half, half))]
        bm.faces.new(corners)
    if kind in PRIMITIVES and kind != "plane":  # lift the mesh so the origin sits at the bottom, not the middle
        bmesh.ops.translate(bm, vec=(0.0, 0.0, half), verts=bm.verts)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _world_corners(obj):
    """Corners of the object's box in world space. A group (an empty) uses all of its parts."""
    if obj.type == "MESH":
        return [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    corners = []
    for child in obj.children_recursive:
        if child.type == "MESH":
            corners += [child.matrix_world @ Vector(corner) for corner in child.bound_box]
    return corners or [obj.matrix_world.translation.copy()]


def _top_and_size(obj):
    """World-space top height and size of an object (works after rotate and scale)."""
    corners = _world_corners(obj)
    size = [max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(3)]
    return max(c.z for c in corners), size


def _remove_with_parts(obj) -> int:
    """Delete an object and every part under it. Returns how many objects were deleted."""
    doomed = list(obj.children_recursive) + [obj]
    for item in doomed:
        bpy.data.objects.remove(item, do_unlink=True)
    return len(doomed)


def _mesh_from_boxes(name, boxes):
    """One mesh made of boxes (sx, sy, sz, x, y, z_bottom)."""
    bm = bmesh.new()
    for sx, sy, sz, x, y, z in boxes:
        verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=verts)
        bmesh.ops.translate(bm, vec=(x, y, z + sz / 2), verts=verts)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _mesh_from_roof(name, roof):
    """A gable roof: a long triangular prism with its ridge along x."""
    bm = bmesh.new()
    y_mid, z, top = (roof["y0"] + roof["y1"]) / 2, roof["z"], roof["z"] + roof["ridge"]
    ends = []
    for x in (roof["x0"], roof["x1"]):
        ends.append([bm.verts.new((x, roof["y0"], z)), bm.verts.new((x, roof["y1"], z)), bm.verts.new((x, y_mid, top))])
    (a0, b0, c0), (a1, b1, c1) = ends
    for face in ((a0, c0, b0), (a1, b1, c1), (a0, a1, c1, c0), (b0, c0, c1, b1), (a0, b0, b1, a1)):
        bm.faces.new(face)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _add_part(name, mesh, parent, rgb):
    """Add a mesh as a part of a group: it moves, turns and scales with its parent."""
    obj = bpy.data.objects.new(name, mesh)
    _scene().collection.objects.link(obj)
    obj.parent = parent
    obj["orvyn_kind"] = "part"
    _apply_color(obj, rgb)
    return obj


def _apply_color(obj, rgb) -> None:
    """Give a mesh object one material with this colour (Solid view and Material/Rendered view)."""
    rgba = (rgb[0], rgb[1], rgb[2], 1.0)
    material = bpy.data.materials.get("Orvyn_" + obj.name) or bpy.data.materials.new("Orvyn_" + obj.name)
    material.diffuse_color = rgba  # colour in Solid view
    try:
        _set_base_color(material, rgba)
    except Exception:  # the Solid view colour is already set; do not fail the whole command
        pass
    obj.data.materials.clear()
    obj.data.materials.append(material)


def _set_base_color(material, rgba) -> None:
    """Colour used by Material Preview and Rendered view (Principled BSDF node)."""
    if getattr(material, "node_tree", None) is None and hasattr(material, "use_nodes"):
        material.use_nodes = True  # older Blender; newer versions already have nodes
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return
    for node in tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = rgba


# ---------- the allowlisted commands (they run on the main thread only) ----------
def ping():
    """Check that Blender is listening."""
    return {"blender": bpy.app.version_string, "objects": len(_scene().objects)}


def add_object(kind, name, x=0, y=0, z=0, size=1.0):
    """Add a primitive or a preset. If the name already exists the object is replaced, never duplicated.

    For primitives size is in metres. For presets size is a scale: 1 = normal real-life size.
    """
    kind = str(kind or "").strip().lower()
    if kind not in KINDS:
        raise CommandError(f"Unknown kind '{kind}'. Allowed kinds: {', '.join(KINDS)}.")
    name = _name(name)
    if kind in PRESETS:
        size = _number(size, "size", 0.1, 10.0)
    else:
        size = _number(size, "size", 0.01, 100.0)
    location = (_coord(x, "x"), _coord(y, "y"), _coord(z, "z"))

    mesh = _build_mesh(kind, size, name)
    obj = bpy.data.objects.get(name)
    if obj is not None and obj.type == "MESH":  # same name again (for example after a retry)
        old_mesh = obj.data
        obj.data = mesh
        if old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
        action = "Replaced"
    elif obj is not None:
        raise CommandError(f"'{name}' is already used by a {obj.type.lower()}. Choose another name.")
    else:
        obj = bpy.data.objects.new(name, mesh)
        _scene().collection.objects.link(obj)
        action = "Added"
    obj.location = location
    obj["orvyn_kind"] = kind
    if kind in PRESETS:
        _apply_color(obj, PRESETS[kind]["color"])
    bpy.context.view_layer.update()  # so the top height below is up to date
    top, dims = _top_and_size(obj)
    return (f"{action} {kind} '{obj.name}' standing at ({location[0]:g}, {location[1]:g}, {location[2]:g}), "
            f"size {dims[0]:.2f} x {dims[1]:.2f} x {dims[2]:.2f} m, top at z={top:.2f}.")


def list_objects():
    """Name, kind, position, top height and size of every object in the scene."""
    objects = []
    for obj in _scene().objects:
        top, size = _top_and_size(obj)
        objects.append({
            "name": obj.name,
            "kind": obj.get("orvyn_kind", obj.type.lower()),
            "location": [round(v, 3) for v in obj.matrix_world.translation],  # world position
            "top": round(top, 3),
            "size": [round(v, 3) for v in size],
            "parent": obj.parent.name if obj.parent else None,
        })
        if obj.get("orvyn_kind") == "part" and _model_color(obj) is not None:
            objects[-1]["color"] = _model_color(obj)   # for Orvyn's preview
        if obj.type == "EMPTY" and obj.children:
            objects[-1]["shape"] = "group"             # only its parts can be seen
        elif "orvyn_shape" in obj:
            sideways = obj["orvyn_shape"] == "roof" and abs(math.sin(obj.matrix_world.to_euler().z)) > 0.7
            objects[-1]["shape"] = "roof_y" if sideways else obj["orvyn_shape"]
    return objects


def _model_color(obj):
    """The plain colour of a part's first material, from 0 to 1, or None."""
    if obj.type != "MESH":
        return None
    material = next((m for m in obj.data.materials if m), None)
    if material is None:
        return None
    shader = _principled(material)
    color = shader.inputs["Base Color"].default_value if shader else material.diffuse_color
    return [round(v, 3) for v in color[:3]]


def set_color(name, r, g, b):
    """Give an object one solid colour. r, g and b go from 0 to 1."""
    obj = _find(name)
    rgb = (_number(r, "r", 0, 1), _number(g, "g", 0, 1), _number(b, "b", 0, 1))
    targets = [obj] if obj.type == "MESH" else [c for c in obj.children_recursive if c.type == "MESH"]
    if not targets:
        raise CommandError(f"'{obj.name}' is a {obj.type.lower()} and cannot be coloured.")
    for target in targets:  # a group (like a house) colours all of its parts
        _apply_color(target, rgb)
    return f"'{obj.name}' is now coloured ({rgb[0]:g}, {rgb[1]:g}, {rgb[2]:g})."


def move_object(name, x, y, z):
    """Move an object so its bottom centre is at (x, y, z)."""
    obj = _find(name)
    obj.location = (_coord(x, "x"), _coord(y, "y"), _coord(z, "z"))
    return f"Moved '{obj.name}' to ({obj.location.x:g}, {obj.location.y:g}, {obj.location.z:g})."


def rotate_object(name, x=0, y=0, z=0):
    """Set an object's rotation in degrees around the x, y and z axes."""
    obj = _find(name)
    degrees = (_number(x, "x", -360, 360), _number(y, "y", -360, 360), _number(z, "z", -360, 360))
    obj.rotation_euler = [math.radians(d) for d in degrees]
    return f"Rotated '{obj.name}' to ({degrees[0]:g}, {degrees[1]:g}, {degrees[2]:g}) degrees."


def scale_object(name, factor):
    """Make an object bigger or smaller: factor 2 doubles it, 0.5 halves it."""
    obj = _find(name)
    factor = _number(factor, "factor", 0.05, 20)
    new_scale = [v * factor for v in obj.scale]
    if not all(0.01 <= abs(v) <= 100 for v in new_scale):
        raise CommandError("That would make the object too small or too big.")
    obj.scale = new_scale
    return f"Scaled '{obj.name}' by {factor:g}."


def add_box(name, width, depth, height, x=0, y=0, z=0, parent=None):
    """A box with its own width (x), depth (y) and height (z), standing on (x, y, z).

    With a parent, the box becomes a part of that group and x, y, z are measured from the
    group's origin, so the box moves with the group.
    """
    name = _name(name)
    sizes = [_number(v, label, 0.01, 100) for v, label in ((width, "width"), (depth, "depth"), (height, "height"))]
    location = (_coord(x, "x"), _coord(y, "y"), _coord(z, "z"))
    parent_obj = _find(parent) if parent else None
    old = bpy.data.objects.get(name)
    if old is not None:
        _remove_with_parts(old)  # same name again: replace, never duplicate
    obj = bpy.data.objects.new(name, _mesh_from_boxes(name, [(*sizes, 0.0, 0.0, 0.0)]))
    _scene().collection.objects.link(obj)
    obj.parent = parent_obj
    obj.location = location
    obj["orvyn_kind"] = "box"
    bpy.context.view_layer.update()
    top, _ = _top_and_size(obj)
    group = f" as a part of '{parent_obj.name}'" if parent_obj else ""
    return (f"Added box '{obj.name}' ({sizes[0]:g} x {sizes[1]:g} x {sizes[2]:g} m){group}, "
            f"top at z={top:.2f}.")


def add_house(name="house", rooms=2, width=8, depth=6, wall_height=2.8, x=0, y=0, z=0, roof=True):
    """A house as one group: floor, walls (with doors and windows) and an optional roof.

    The group is an empty object; its parts are 'NAME_floor', 'NAME_walls' and 'NAME_roof', so
    the whole house moves, turns and is deleted as one, and each part can be coloured on its own.
    """
    name = _name(name)
    rooms = int(_number(rooms, "rooms", 1, 6))
    width = _number(width, "width", 3, 40)
    depth = _number(depth, "depth", 3, 40)
    wall_height = _number(wall_height, "wall_height", 2.4, 6)
    if width / rooms < 2:
        raise CommandError(f"{rooms} rooms need a house at least {2 * rooms} m wide.")
    location = (_coord(x, "x"), _coord(y, "y"), _coord(z, "z"))
    old = bpy.data.objects.get(name)
    if old is not None:
        _remove_with_parts(old)  # same name again: rebuild it, never duplicate

    plan = house_plan(rooms, width, depth, wall_height)
    group = bpy.data.objects.new(name, None)  # an empty: the handle that holds the parts together
    group.empty_display_type = "PLAIN_AXES"
    _scene().collection.objects.link(group)
    group.location = location
    group["orvyn_kind"] = "house"
    parts = [_add_part(f"{name}_floor", _mesh_from_boxes(f"{name}_floor", plan["floor"]), group, HOUSE_COLORS["floor"]),
             _add_part(f"{name}_walls", _mesh_from_boxes(f"{name}_walls", plan["walls"]), group, HOUSE_COLORS["walls"])]
    if str(roof).lower() not in ("false", "0", "no"):
        parts.append(_add_part(f"{name}_roof", _mesh_from_roof(f"{name}_roof", plan["roof"]), group, HOUSE_COLORS["roof"]))
    rooms_text = "; ".join(f"room {i + 1} centre x={location[0] + cx:g} y={location[1] + cy:g}"
                           for i, (cx, cy) in enumerate(plan["rooms"]))
    floor_top = location[2] + plan["floor_top"]
    return (f"Added house '{name}' ({width:g} x {depth:g} m, {rooms} rooms, walls {wall_height:g} m high) "
            f"made of: {', '.join(p.name for p in parts)}. {rooms_text}. "
            f"To furnish a room, place objects at its centre with z={floor_top:g} (the floor top).")


def run_script(code):
    """Run a short Python script that Orvyn's AI wrote, after check_script() and the user's approval.

    Reports which objects the script added, so the AI can talk about them by name.
    """
    problems = check_script(code)  # check first, before Blender is touched at all
    if problems:
        raise CommandError("The script was refused: " + " ".join(problems[:5]))
    before = {obj.as_pointer() for obj in bpy.data.objects}
    printed = execute_script(code, {"group": script_group, "part": script_part})
    bpy.context.view_layer.update()
    added = [obj for obj in _scene().objects if obj.as_pointer() not in before]
    for obj in added:
        if "orvyn_kind" not in obj:
            obj["orvyn_kind"] = "script"
    tops = [obj for obj in added if obj.parent is None]
    summary = ", ".join(f"'{obj.name}' (top at z={_top_and_size(obj)[0]:.2f})" for obj in tops[:15]) or "none"
    result = f"The script ran. New top-level objects: {summary}."
    if len(added) > len(tops):
        result += f" ({len(added)} objects in total, including parts.)"
    if printed:
        result += f" It printed: {printed}"
    return result


EXPORT_FORMATS = {".fbx", ".obj", ".glb"}


def export_model(path, name="", embed=False):
    """Export one object (with its parts) or the whole scene as .fbx, .obj or .glb for Unity and others.

    Orvyn chooses the folder and asks before overwriting. embed packs the texture pictures into an .fbx.
    """
    path = str(path or "").strip()
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXPORT_FORMATS or len(path) > 250:
        raise CommandError("Models can be exported as .fbx, .obj or .glb only.")
    if not os.path.isdir(os.path.dirname(path)):
        raise CommandError(f"The folder for {path} does not exist.")
    targets = None
    if name:
        obj = _find(name)
        targets = [obj] + list(obj.children_recursive)
    view_layer = bpy.context.view_layer
    old_selected = [obj for obj in view_layer.objects if obj.select_get()]
    old_active = view_layer.objects.active
    try:
        for obj in view_layer.objects:
            obj.select_set(targets is None or obj in targets)
        if targets:
            view_layer.objects.active = targets[0]
        only_selected = targets is not None
        if ext == ".fbx":
            bpy.ops.export_scene.fbx(filepath=path, use_selection=only_selected, apply_scale_options="FBX_SCALE_ALL",
                                     path_mode="COPY" if embed else "AUTO", embed_textures=bool(embed))
        elif ext == ".glb":
            bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=only_selected)
        else:
            bpy.ops.wm.obj_export(filepath=path, export_selected_objects=only_selected)
    finally:
        for obj in view_layer.objects:
            obj.select_set(obj in old_selected)
        view_layer.objects.active = old_active
    what = f"'{name}' and its parts" if name else "the whole scene"
    return f"Exported {what} to {path}."


def delete_object(name):
    """Delete one object. Orvyn asks the user for approval BEFORE it sends this command."""
    obj = _find(name)
    deleted = obj.name
    count = _remove_with_parts(obj)  # a group is deleted together with its parts
    return f"Deleted '{deleted}'" + (f" and its {count - 1} parts." if count > 1 else ".")


def clear_scene():
    """Delete every mesh object; cameras and lights stay. Orvyn asks the user for approval first."""
    doomed = [obj for obj in _scene().objects if obj.type == "MESH" or "orvyn_kind" in obj]
    for obj in doomed:
        bpy.data.objects.remove(obj, do_unlink=True)
    return f"Deleted {len(doomed)} objects. Cameras and lights were kept."


def save_scene(path):
    """Save a copy of the scene as a .blend file. Orvyn chooses the folder and asks before overwriting."""
    path = str(path or "").strip()
    if not path.lower().endswith(".blend") or len(path) > 250:
        raise CommandError("Only .blend files can be saved.")
    if not os.path.isdir(os.path.dirname(path)):
        raise CommandError(f"The folder for {path} does not exist.")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, check_existing=False)
    return f"Saved the scene to {path}."


# ---------- the user's own models: load, analyze and make realistic ----------
MODEL_FORMATS = (".blend", ".fbx", ".obj", ".glb", ".gltf", ".stl", ".ply")
BEVEL_MAX_FACES = 20_000   # bigger meshes keep their edges: a bevel would make Blender slow
SHARP_ANGLE = 52             # degrees: flatter corners become smooth, so 8-sided columns and tree tops look round
SUN_STRENGTH = 5.0
MAX_LAMPS = 40               # real lights placed at the model's own lamps
SKY_STRENGTH = 0.045         # the sky is very bright by itself; more would wash out the sun's shadows
COLLIDER_PREFIXES = ("col_", "ucx_", "ubx_", "usp_", "collider")   # invisible helpers of game engines

# How real materials look. words: found in the material's name ("wood_dark" -> wood). The first match wins.
# roughness 0 = mirror, 1 = dull; bump = surface relief in metres; scale = size of the pattern (bigger = finer);
# vary = how much lighter and darker the colour gets.
REAL_MATERIALS = (
    ("glass", ("glass", "window", "windscreen"), {"roughness": 0.03, "glass": True}),
    ("metal", ("metal", "steel", "chrome", "iron", "aluminium", "aluminum", "silver", "gold", "brass", "copper",
               "bronze"), {"roughness": 0.28, "metallic": 1.0, "bump": 0.0004, "scale": 60, "vary": 0.06}),
    ("wood", ("wood", "oak", "pine", "walnut", "timber", "plank", "parquet"),
     {"roughness": 0.45, "bump": 0.0015, "scale": 9, "vary": 0.22, "grain": True}),
    ("stone floor", ("marble", "tile", "tiles", "terrazzo", "terr", "ceramic", "porcelain", "granite", "floor"),
     {"roughness": 0.22, "bump": 0.0003, "scale": 5, "vary": 0.07}),
    ("brick", ("brick", "bricks"), {"roughness": 0.9, "bump": 0.004, "scale": 22, "vary": 0.18}),
    ("concrete", ("concrete", "cement", "asphalt", "road", "stone", "rock", "plinth", "path", "pavement", "sidewalk",
                  "gravel"), {"roughness": 0.92, "bump": 0.005, "scale": 18, "vary": 0.2}),
    ("plants", ("grass", "lawn", "leaf", "leaves", "foliage", "tree", "bush", "hedge", "plant"),
     {"roughness": 0.95, "bump": 0.03, "scale": 14, "vary": 0.45}),
    ("plaster", ("wall", "walls", "plaster", "ceiling", "trim", "stucco", "band", "roof"),
     {"roughness": 0.88, "bump": 0.0015, "scale": 30, "vary": 0.08}),
    ("fabric", ("fabric", "cloth", "carpet", "rug", "sofa", "cushion", "curtain", "leather"),
     {"roughness": 0.95, "bump": 0.002, "scale": 90, "vary": 0.12}),
    ("painted", ("frame", "paint", "painted", "door", "plastic", "rubber", "black", "white"),
     {"roughness": 0.42, "bump": 0.0003, "scale": 40, "vary": 0.04}),
)
LIGHT_WORDS = {"light", "lights", "lamp", "bulb", "led", "neon", "tube", "lightbulb", "emission", "glow"}
OTHER = {"roughness": None, "bump": 0.0005, "scale": 25, "vary": 0.08}   # None = keep the material's own value


def _words(name):
    word, words = "", []
    for char in str(name).lower() + " ":
        if char.isalpha():
            word += char
        elif word:
            words.append(word)
            word = ""
    return words


def classify_material(name):
    """What a material is, from its name: ('wood', settings), ('light', {...}), ('collider', {}) or ('other', ...)."""
    words = _words(name)
    if "collider" in words or "collision" in words:
        return "collider", {}
    if words and all(word in LIGHT_WORDS for word in words):   # 'light' glows, 'wood_light' and 'light_blue' do not
        return "light", {"glow": 4.0}
    for kind, names, settings in REAL_MATERIALS:
        if any(word in names for word in words):
            return kind, settings
    return "other", OTHER


def is_collider(name, material_names=()):
    return str(name).lower().startswith(COLLIDER_PREFIXES) or (
        bool(material_names) and all(classify_material(m)[0] == "collider" for m in material_names))


def bevel_width(dimensions):
    """A small rounded edge that fits the object: 2% of its thinnest side, 2 mm to 15 mm. None = too thin to bevel."""
    thinnest = min(dimensions)
    return None if thinnest < 0.02 else min(0.015, max(0.002, thinnest * 0.02))


def _import_file(path, ext):
    """Bring the objects of one file into the scene and return them."""
    if ext == ".blend":   # append: only the objects and what they need. Scripts inside the file are not run.
        with bpy.data.libraries.load(path, link=False) as (source, target):
            target.objects = list(source.objects)
        found = [obj for obj in target.objects if obj is not None]
        for obj in found:
            if obj.type in ("CAMERA", "LIGHT"):
                bpy.data.objects.remove(obj, do_unlink=True)
        found = [obj for obj in bpy.data.objects if obj in set(_alive(found))]
        for obj in found:
            _scene().collection.objects.link(obj)
        return found
    before = set(bpy.data.objects)
    operators = {".fbx": lambda: bpy.ops.import_scene.fbx(filepath=path),
                 ".glb": lambda: bpy.ops.import_scene.gltf(filepath=path),
                 ".gltf": lambda: bpy.ops.import_scene.gltf(filepath=path),
                 ".obj": lambda: bpy.ops.wm.obj_import(filepath=path),
                 ".stl": lambda: bpy.ops.wm.stl_import(filepath=path),
                 ".ply": lambda: bpy.ops.wm.ply_import(filepath=path)}
    operators[ext]()
    return [obj for obj in bpy.data.objects if obj not in before]


def _alive(objects):
    """Leave out objects that have just been removed (touching those is an error in Blender)."""
    alive = []
    for obj in objects:
        try:
            obj.name
        except ReferenceError:
            continue
        alive.append(obj)
    return alive


def import_model(path):
    """Load one model file as a group named after the file. The file itself is only read, never changed.

    Orvyn asks the user for approval BEFORE it sends this command.
    """
    path = str(path or "").strip()
    ext = os.path.splitext(path)[1].lower()
    if ext not in MODEL_FORMATS:
        raise CommandError(f"Only these model files can be loaded: {', '.join(MODEL_FORMATS)}.")
    if path.startswith(("\\\\", "//")) or not os.path.isabs(path) or not os.path.isfile(path):
        raise CommandError("The file was not found on this computer.")
    for obj in _scene().objects:
        if obj.get("orvyn_source") == path:
            return f"'{obj.name}' is already loaded."
    stem = os.path.splitext(os.path.basename(path))[0][:MAX_NAME_CHARS - 4].strip() or "model"
    objects = _import_file(path, ext)
    if not objects:
        raise CommandError(f"{os.path.basename(path)} has no objects in it.")
    group = bpy.data.objects.new(stem, None)   # its place is (0, 0, 0), so parts of one building still fit together
    group.empty_display_type = "PLAIN_AXES"
    _scene().collection.objects.link(group)
    group["orvyn_kind"] = "model"
    group["orvyn_source"] = path
    inside = set(objects)
    for obj in objects:
        if obj.parent not in inside:
            obj.parent = group
        obj["orvyn_kind"] = "part"
        if is_collider(obj.name, [m.name for m in getattr(obj.data, "materials", None) or [] if m]):
            obj.hide_render = True
            obj.hide_set(True)
    bpy.context.view_layer.update()
    _show(_model_meshes([group]))
    size = _top_and_size(group)[1]
    meshes = sum(obj.type == "MESH" for obj in objects)
    return (f"Loaded '{group.name}': {meshes} meshes, {_face_count(objects):,} faces, "
            f"{size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} m.")


def _face_count(objects):
    return sum(len(obj.data.polygons) for obj in objects if obj.type == "MESH")


def _model_meshes(objects):
    """The visible meshes among these objects and their parts (game colliders are left out)."""
    found = []
    for top in objects:
        for obj in [top, *top.children_recursive]:
            if obj.type == "MESH" and obj not in found and not is_collider(
                    obj.name, [m.name for m in obj.data.materials if m]):
                found.append(obj)
    return found


def _targets(name):
    """The meshes of one object or group, or of the whole scene when name is empty."""
    meshes = _model_meshes([_find(name)] if name else [o for o in _scene().objects if o.parent is None])
    if not meshes:
        raise CommandError("There are no meshes to work on." if not name else f"'{name}' has no meshes.")
    return meshes


def _materials(meshes):
    found = []
    for obj in meshes:
        for material in obj.data.materials:
            if material is not None and material not in found:
                found.append(material)
    return found


def _principled(material):
    tree = getattr(material, "node_tree", None)
    return next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if tree else None


def _missing_images(materials):
    names = set()
    for material in materials:
        for node in (material.node_tree.nodes if material.node_tree else ()):
            image = getattr(node, "image", None)
            if image is not None and image.source == "FILE" and not image.packed_file and not os.path.exists(
                    bpy.path.abspath(image.filepath, library=image.library)):
                names.add(image.name)
    return sorted(names)


def analyze_models(name=""):
    """Facts about the models that decide how realistic they look. Changes nothing."""
    meshes = _targets(name)
    materials = _materials(meshes)
    tops = {}
    for obj in meshes:
        top = obj
        while top.parent is not None and not (name and top.name == name):
            top = top.parent
        tops.setdefault(top.name, []).append(obj)
    kinds = {}
    for material in materials:
        kinds.setdefault(classify_material(material.name)[0], set()).add(material.name.split(".")[0])
    return {
        "models": [{"name": top, "meshes": len(objs), "faces": _face_count(objs),
                    "size": [round(v, 2) for v in _top_and_size(bpy.data.objects[top])[1]]} for top, objs in tops.items()],
        "meshes": len(meshes), "faces": _face_count(meshes),
        "flat": sum(not any(p.use_smooth for p in obj.data.polygons) for obj in meshes),
        "no_bevel": sum(not any(m.type in ("BEVEL", "SUBSURF") for m in obj.modifiers) for obj in meshes),
        "no_material": sum(not any(obj.data.materials) for obj in meshes),
        "materials": {kind: sorted(names)[:8] for kind, names in sorted(kinds.items())},
        "plain": sum(1 for m in materials if _principled(m) and not _principled(m).inputs["Normal"].is_linked),
        "material_count": len(materials), "missing_images": _missing_images(materials)[:10],
        "done": sum(1 for m in materials if m.get("orvyn_real")),
        "lights": sum(obj.type == "LIGHT" for obj in _scene().objects), "sky": _world_is_set(),
    }


def _world_is_set():
    world = _scene().world
    tree = getattr(world, "node_tree", None) if world else None
    return bool(tree and any(n.type in ("TEX_SKY", "TEX_ENVIRONMENT") for n in tree.nodes))


def _make_material_real(material):
    """Set how shiny a material is and add fine relief and colour variation. Its colour and pictures stay."""
    kind, look = classify_material(material.name)
    shader = _principled(material)
    if shader is None or kind == "collider" or material.get("orvyn_real"):
        return None
    tree, inputs = material.node_tree, shader.inputs
    material["orvyn_real"] = kind
    if kind == "light":
        base = inputs["Base Color"].default_value
        inputs["Emission Color"].default_value = base
        inputs["Emission Strength"].default_value = look["glow"]
        return kind
    if kind == "other" and (inputs["Alpha"].default_value < 0.6 or inputs["Transmission Weight"].default_value > 0.5):
        kind, look = "glass", REAL_MATERIALS[0][2]
    if look.get("roughness") is not None and not inputs["Roughness"].is_linked:
        inputs["Roughness"].default_value = look["roughness"]
    if look.get("metallic") and not inputs["Metallic"].is_linked:
        inputs["Metallic"].default_value = look["metallic"]
    if look.get("glass"):
        if not inputs["Alpha"].is_linked:
            inputs["Alpha"].default_value = min(inputs["Alpha"].default_value, 0.35)
        inputs["Specular IOR Level"].default_value = 1.0
        return kind
    if inputs["Normal"].is_linked:   # the artist already made a surface: keep it
        return kind
    place = tree.nodes.new("ShaderNodeTexCoord")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = look["scale"]
    noise.inputs["Detail"].default_value = 6.0
    if look.get("grain"):   # stretch the pattern along z, so wood gets long fibres
        stretch = tree.nodes.new("ShaderNodeMapping")
        stretch.inputs["Scale"].default_value = (4.0, 4.0, 0.35)
        tree.links.new(place.outputs["Object"], stretch.inputs["Vector"])
        tree.links.new(stretch.outputs["Vector"], noise.inputs["Vector"])
    else:
        tree.links.new(place.outputs["Object"], noise.inputs["Vector"])
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.6
    bump.inputs["Distance"].default_value = look["bump"]
    tree.links.new(noise.outputs[0], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], inputs["Normal"])
    shade = tree.nodes.new("ShaderNodeMapRange")   # noise 0.3 to 0.7 -> darker to full colour
    shade.inputs["From Min"].default_value, shade.inputs["From Max"].default_value = 0.3, 0.7
    shade.inputs["To Min"].default_value, shade.inputs["To Max"].default_value = 1.0 - look["vary"], 1.0
    tree.links.new(noise.outputs[0], shade.inputs["Value"])
    mix = tree.nodes.new("ShaderNodeVectorMath")
    mix.operation = "MULTIPLY"
    color = inputs["Base Color"]
    if color.is_linked:
        tree.links.new(color.links[0].from_socket, mix.inputs[0])
    else:
        mix.inputs[0].default_value = color.default_value[:3]
    tree.links.new(shade.outputs["Result"], mix.inputs[1])
    tree.links.new(mix.outputs["Vector"], color)
    for index, node in enumerate((place, noise, bump, shade, mix)):   # tidy: a row left of the shader
        node.location = (shader.location.x - 900 + index * 170, shader.location.y - 420)
        node.label = "Orvyn"
    return kind


def _make_mesh_real(obj):
    """Smooth round surfaces, keep sharp corners, and round the edges a little so they catch the light."""
    mesh, done = obj.data, []
    if not any(p.use_smooth for p in mesh.polygons):
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.set_sharp_from_angle(angle=math.radians(SHARP_ANGLE))
        mesh.update()
        done.append("smooth")
    scale = obj.matrix_world.to_scale()
    width = bevel_width(obj.dimensions)
    if (width and len(mesh.polygons) <= BEVEL_MAX_FACES and not str(obj.name).lower().startswith(("sign", "text"))
            and not any(m.type in ("BEVEL", "SUBSURF", "ARMATURE") for m in obj.modifiers)):
        bevel = obj.modifiers.new("Orvyn bevel", "BEVEL")
        bevel.width = width / max(0.001, max(abs(v) for v in scale))
        bevel.segments = 2
        bevel.limit_method = "ANGLE"
        bevel.angle_limit = math.radians(SHARP_ANGLE)
        bevel.harden_normals = True
        done.append("bevel")
    return done


def _add_daylight(meshes):
    """A sun and a sky, unless the scene already has them. Returns what was added."""
    added, scene = [], _scene()
    if not any(obj.type == "LIGHT" and obj.data.type == "SUN" for obj in scene.objects):
        sun = bpy.data.objects.new("Orvyn_Sun", bpy.data.lights.new("Orvyn_Sun", "SUN"))
        sun.data.energy = SUN_STRENGTH
        sun.data.angle = math.radians(1.0)          # slightly soft shadows, like the real sun
        sun.data.color = (1.0, 0.95, 0.87)
        sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(35))
        sun.location = (0, 0, max(_top_and_size(obj)[0] for obj in meshes) + 10)
        scene.collection.objects.link(sun)
        added.append("sunlight")
    if not _world_is_set():
        world = bpy.data.worlds.new("Orvyn Sky")
        if getattr(world, "node_tree", None) is None:
            world.use_nodes = True
        tree = world.node_tree
        background = next((n for n in tree.nodes if n.type == "BACKGROUND"), None)
        if background is not None:
            sky = tree.nodes.new("ShaderNodeTexSky")
            sky.sun_disc = False                     # the sun lamp already makes the direct light
            sky.sun_elevation = math.radians(42)
            sky.sun_rotation = math.radians(145)
            soften = tree.nodes.new("ShaderNodeHueSaturation")   # less blue, or everything in the shade turns blue
            soften.inputs["Saturation"].default_value = 0.55
            tree.links.new(sky.outputs["Color"], soften.inputs["Color"])
            tree.links.new(soften.outputs["Color"], background.inputs["Color"])
            background.inputs["Strength"].default_value = SKY_STRENGTH
            scene.world = world                      # the old world stays in the file
            added.append("a sky")
    lamps = _add_lamps(meshes)
    if lamps:
        added.append(f"{lamps} lights at the lamps")
    return added


def lamp_spots(points, spacing=4.0, most=MAX_LAMPS):
    """Where to put real lights: the middle of each cluster of glowing faces, the biggest clusters first."""
    cells = {}
    for point in points:
        cells.setdefault(tuple(math.floor(value / spacing) for value in point), []).append(point)
    biggest = sorted(cells.values(), key=len, reverse=True)[:most]
    return [tuple(sum(p[i] for p in cell) / len(cell) for i in range(3)) for cell in biggest]


def _add_lamps(meshes):
    """A warm light at every lamp of the model, because a glowing surface alone lights nothing in EEVEE."""
    if any(obj.name.startswith("Orvyn_Lamp") for obj in _scene().objects):
        return 0
    points = []
    for obj in meshes:
        glowing = {i for i, m in enumerate(obj.data.materials) if m and classify_material(m.name)[0] == "light"}
        if glowing:
            points += [tuple(obj.matrix_world @ face.center) for face in obj.data.polygons
                       if face.material_index in glowing]
    spots = lamp_spots(points)
    if not spots:
        return 0
    lamp = bpy.data.lights.new("Orvyn_Lamp", "POINT")   # one shared light: change it once, all lamps change
    lamp.energy, lamp.color, lamp.shadow_soft_size = 90.0, (1.0, 0.88, 0.72), 0.3
    lamp.use_shadow = False                              # many shadows would be slow on a laptop
    lamp.use_custom_distance, lamp.cutoff_distance = True, 9.0
    for x, y, z in spots:
        obj = bpy.data.objects.new("Orvyn_Lamp", lamp)
        obj.location = (x, y, z - 0.35)
        obj["orvyn_kind"] = "light"   # so clear_scene removes them together with the models
        _scene().collection.objects.link(obj)
    return len(spots)


def _viewports():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                yield area.spaces.active


def _show(meshes):
    """Move the 3D view back so the whole model is visible (a building does not fit the normal view)."""
    corners = [corner for obj in meshes for corner in _world_corners(obj)]
    if not corners:
        return
    low = Vector(min(c[i] for c in corners) for i in range(3))
    high = Vector(max(c[i] for c in corners) for i in range(3))
    for space in _viewports():
        view = space.region_3d
        view.view_location = (low + high) / 2
        view.view_distance = max(2.0, (high - low).length * 1.1)
        if view.view_perspective == "CAMERA":
            view.view_perspective = "PERSP"
        space.clip_end = max(space.clip_end, (high - low).length * 6)


def make_realistic(name="", lighting=True):
    """Better materials, smooth shading, small bevels and daylight. Orvyn asks the user first; Ctrl+Z undoes it."""
    meshes = _targets(name)
    kinds, smooth, bevels, seen = {}, 0, 0, set()
    for material in _materials(meshes):
        kind = _make_material_real(material)
        if kind:
            kinds[kind] = kinds.get(kind, 0) + 1
    for obj in meshes:
        if obj.data.library is not None:   # linked from another file: cannot be changed here
            continue
        done = _make_mesh_real(obj)
        smooth += "smooth" in done and obj.data.name not in seen
        seen.add(obj.data.name)
        bevels += "bevel" in done
    added = _add_daylight(meshes) if str(lighting).lower() not in ("false", "0", "no") else []
    for space in _viewports():             # Solid view shows no materials, so nothing would seem to change
        if space.shading.type in ("SOLID", "WIREFRAME"):
            space.shading.type = "MATERIAL"
        space.shading.use_scene_lights = space.shading.use_scene_world = True
    if not (kinds or smooth or bevels or added):
        return "These models were already improved, so nothing was changed."
    surfaces = ", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items())) or "none"
    return (f"Improved {len(meshes)} meshes: materials made realistic: {surfaces}; smooth shading on {smooth} meshes; "
            f"rounded edges on {bevels}; lighting added: {', '.join(added) or 'none'}. "
            "Blender now shows the materials. Ctrl+Z in Blender undoes it.")


COMMANDS = {
    "ping": ping,
    "add_object": add_object,
    "list_objects": list_objects,
    "set_color": set_color,
    "move_object": move_object,
    "rotate_object": rotate_object,
    "scale_object": scale_object,
    "delete_object": delete_object,
    "add_box": add_box,
    "add_house": add_house,
    "run_script": run_script,
    "export_model": export_model,
    "clear_scene": clear_scene,
    "save_scene": save_scene,
    "import_model": import_model,
    "analyze_models": analyze_models,
    "make_realistic": make_realistic,
}
READ_ONLY = {"ping", "list_objects", "export_model", "analyze_models"}
SLOW = {"import_model", "make_realistic", "analyze_models", "export_model"}   # big files may take longer than REPLY_TIMEOUT


def _fail(message: str) -> dict:
    return {"ok": False, "error": message}


def _undo_push(command: str) -> None:
    """Add an undo step so Ctrl+Z in Blender undoes Orvyn's last change."""
    try:
        bpy.ops.ed.undo_push(message=f"Orvyn: {command}")
    except Exception:  # undo is a nice extra; never fail a command because of it
        pass


def run_request(request) -> dict:
    """Run one request on the MAIN thread and return the reply. Never raises."""
    if not isinstance(request, dict):
        return _fail("The request must be a JSON object.")
    command = request.get("command")
    args = request.get("args") or {}
    if command not in COMMANDS:
        return _fail(f"Unknown command '{command}'. Allowed commands: {', '.join(sorted(COMMANDS))}.")
    if not isinstance(args, dict):
        return _fail("args must be a JSON object.")
    try:
        result = COMMANDS[command](**args)
    except CommandError as exc:
        return _fail(str(exc))
    except TypeError as exc:  # missing or unknown argument names
        return _fail(f"Wrong arguments for {command}: {exc}")
    except Exception as exc:
        return _fail(f"Blender could not do that ({type(exc).__name__}: {exc}).")
    if command not in READ_ONLY:
        _undo_push(command)
    return {"ok": True, "result": result}


# ---------- the socket thread and the job queue (no bpy here) ----------
class BridgeServer:
    """Listens on a local socket. Requests wait in `jobs` until process_jobs() runs them."""

    def __init__(self, host: str = HOST, port: int = PORT, run=None):
        self.host = host
        self.port = port
        self.run = run or run_request
        self.jobs = queue.Queue()
        self._sock = None
        self._thread = None
        self._stop = threading.Event()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start listening. Raises OSError if the port is already in use."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(5)
        sock.settimeout(0.5)  # wake up twice a second to check whether we should stop
        self.port = sock.getsockname()[1]  # the real port (tests ask for port 0 = any free port)
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve, name="OrvynBridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self._sock is not None:
            self._sock.close()
        self._sock = self._thread = None

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:  # the socket was closed by stop()
                break
            with conn:
                try:
                    self._handle(conn)
                except OSError:  # Orvyn hung up early; nobody to answer
                    pass

    def _handle(self, conn) -> None:
        conn.settimeout(5)
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
            if len(data) > MAX_REQUEST_BYTES:
                return self._send(conn, _fail("The request is too large."))
        try:
            request = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self._send(conn, _fail("The request is not valid JSON."))

        answer = queue.Queue(maxsize=1)
        self.jobs.put((request, answer))  # the main thread picks this up in process_jobs()
        try:
            slow = isinstance(request, dict) and request.get("command") in tuple(SLOW)
            reply = answer.get(timeout=SLOW_REPLY_TIMEOUT if slow else REPLY_TIMEOUT)
        except queue.Empty:
            reply = _fail("Blender is busy and did not answer in time.")
        self._send(conn, reply)

    @staticmethod
    def _send(conn, reply: dict) -> None:
        conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))

    def process_jobs(self) -> None:
        """Run every waiting request. Blender calls this on the MAIN thread through the timer."""
        while True:
            try:
                request, answer = self.jobs.get_nowait()
            except queue.Empty:
                return
            answer.put(self.run(request))


# ---------- Blender glue: timer, start/stop buttons, sidebar panel ----------
_server = None
_last_error = ""


def _timer():
    if _server is not None:
        _server.process_jobs()
    return TIMER_INTERVAL  # ask Blender to call us again in 0.1 s


def start_bridge() -> None:
    global _server, _last_error
    if _server is not None and _server.running:
        return
    server = BridgeServer()
    server.start()  # may raise OSError (port in use)
    _server, _last_error = server, ""
    if not bpy.app.timers.is_registered(_timer):
        bpy.app.timers.register(_timer, first_interval=TIMER_INTERVAL, persistent=True)


def stop_bridge() -> None:
    global _server
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    if _server is not None:
        _server.stop()
        _server = None


if bpy is not None:

    class ORVYN_OT_start_bridge(bpy.types.Operator):
        """Start listening for Orvyn"""
        bl_idname = "orvyn.start_bridge"
        bl_label = "Start Orvyn Bridge"

        def execute(self, context):
            global _last_error
            try:
                start_bridge()
            except OSError as exc:
                _last_error = f"Port {PORT} is busy ({exc.strerror})"
                self.report({"ERROR"}, _last_error)
                return {"CANCELLED"}
            self.report({"INFO"}, f"Orvyn Bridge listening on {HOST}:{PORT}")
            return {"FINISHED"}

    class ORVYN_OT_stop_bridge(bpy.types.Operator):
        """Stop listening for Orvyn"""
        bl_idname = "orvyn.stop_bridge"
        bl_label = "Stop Orvyn Bridge"

        def execute(self, context):
            stop_bridge()
            return {"FINISHED"}

    class ORVYN_PT_panel(bpy.types.Panel):
        bl_label = "Orvyn Bridge"
        bl_space_type = "VIEW_3D"
        bl_region_type = "UI"
        bl_category = "Orvyn"

        def draw(self, context):
            layout = self.layout
            if _server is not None and _server.running:
                layout.label(text=f"Listening on {HOST}:{PORT}", icon="CHECKMARK")
                layout.operator("orvyn.stop_bridge")
            else:
                layout.label(text="Stopped", icon="ERROR")
                if _last_error:
                    layout.label(text=_last_error)
                layout.operator("orvyn.start_bridge")

    CLASSES = (ORVYN_OT_start_bridge, ORVYN_OT_stop_bridge, ORVYN_PT_panel)


def register():
    global _last_error
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    try:
        start_bridge()
    except OSError as exc:
        _last_error = f"Port {PORT} is busy ({exc.strerror})"


def unregister():
    stop_bridge()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
