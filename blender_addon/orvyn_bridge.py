"""Orvyn Bridge: a small Blender add-on that lets Orvyn build 3D scenes.

How it works, in three parts:
  1. A background thread listens on 127.0.0.1:9876 (this computer only).
     Each connection sends ONE line of JSON, for example
         {"command": "add_object", "args": {"kind": "cube", "name": "box"}}
  2. That thread never touches Blender. It puts the request in a queue and waits.
  3. A Blender timer runs on Blender's MAIN thread every 0.1 s. It takes requests from the
     queue, runs them and hands the answer back to the waiting thread.
     bpy is only safe on the main thread, which is why the queue exists.

Only the commands in COMMANDS can run. There is no way to run free Python code.
Every reply is one line of JSON: {"ok": true, "result": ...} or {"ok": false, "error": "..."}.
Objects stand on their origin: z is the height of the object's BOTTOM, so "put the ball on
the box" means z = the box's top (list_objects reports "top" for every object).
"""
import json
import math
import os
import queue
import socket
import threading

try:
    import bmesh
    import bpy
    from mathutils import Vector
except ImportError:  # running under pytest, outside Blender
    bmesh = bpy = Vector = None

bl_info = {
    "name": "Orvyn Bridge",
    "author": "Orvyn",
    "version": (1, 2, 1),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar (N) > Orvyn",
    "description": "Lets the Orvyn assistant add and edit objects through a local socket",
    "category": "Interface",
}

HOST = "127.0.0.1"         # local only: other computers cannot connect
PORT = 9876
TIMER_INTERVAL = 0.1       # seconds between queue checks on the main thread
REPLY_TIMEOUT = 15.0       # how long the socket thread waits for the main thread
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


def _top_and_size(obj):
    """World-space top height and size of an object (works after rotate and scale)."""
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    size = [max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(3)]
    return max(c.z for c in corners), size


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
            "location": [round(v, 3) for v in obj.location],
            "top": round(top, 3),
            "size": [round(v, 3) for v in size],
        })
    return objects


def set_color(name, r, g, b):
    """Give an object one solid colour. r, g and b go from 0 to 1."""
    obj = _find(name)
    if obj.type != "MESH":
        raise CommandError(f"'{obj.name}' is a {obj.type.lower()} and cannot be coloured.")
    rgb = (_number(r, "r", 0, 1), _number(g, "g", 0, 1), _number(b, "b", 0, 1))
    _apply_color(obj, rgb)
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


def delete_object(name):
    """Delete one object. Orvyn asks the user for approval BEFORE it sends this command."""
    obj = _find(name)
    deleted = obj.name
    bpy.data.objects.remove(obj, do_unlink=True)
    return f"Deleted '{deleted}'."


def clear_scene():
    """Delete every mesh object; cameras and lights stay. Orvyn asks the user for approval first."""
    meshes = [obj for obj in _scene().objects if obj.type == "MESH"]
    for obj in meshes:
        bpy.data.objects.remove(obj, do_unlink=True)
    return f"Deleted {len(meshes)} objects. Cameras and lights were kept."


def save_scene(path):
    """Save a copy of the scene as a .blend file. Orvyn chooses the folder and asks before overwriting."""
    path = str(path or "").strip()
    if not path.lower().endswith(".blend") or len(path) > 250:
        raise CommandError("Only .blend files can be saved.")
    if not os.path.isdir(os.path.dirname(path)):
        raise CommandError(f"The folder for {path} does not exist.")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, check_existing=False)
    return f"Saved the scene to {path}."


COMMANDS = {
    "ping": ping,
    "add_object": add_object,
    "list_objects": list_objects,
    "set_color": set_color,
    "move_object": move_object,
    "rotate_object": rotate_object,
    "scale_object": scale_object,
    "delete_object": delete_object,
    "clear_scene": clear_scene,
    "save_scene": save_scene,
}
READ_ONLY = {"ping", "list_objects"}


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
            reply = answer.get(timeout=REPLY_TIMEOUT)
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
