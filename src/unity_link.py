"""Blender to Unity in one step: send_to_unity puts a Blender model into the Unity game.

Blender and Unity are both open and each has its own bridge, so this tool talks to both of them, no matter
which one Orvyn is building in right now:
    Blender  --export .fbx-->  exports/to_unity/  --place_model-->  Unity (the player or an obstacle)
If Unity has no game yet, a small starter game is built first, so the model can be played right away.
"""
import re

from langchain_core.tools import tool

from src import approval, scene_tools
from src.blender.client import APPS, SceneClient, get_client, get_port
from src.config import get_3d_app
from src.game_tools import check_level

ROLES = ("player", "obstacle")
OLD_ADDON = ("ERROR: Blender is running an older version of the Orvyn Bridge add-on. Ask the user to install "
             "blender_addon/orvyn_bridge.py from the Orvyn folder again (Edit > Preferences > Add-ons > Install "
             "from Disk) and restart Blender.")
OLD_BRIDGE = ("ERROR: Unity has an older version of the Orvyn Bridge. Ask the user to copy the Editor and GameKit folders "
              "from Orvyn's unity_bridge folder into the Unity project again, replacing the old files.")
PLAYER_SIZE = {"width": 1.6, "depth": 2.0, "height": 1.9, "min_size": 2.0}   # metres the player's model must fit in
STARTER_LEVEL = {
    "title": "Model Run", "goal": "Collect 6 coins, avoid the obstacles and reach the green flag.", "mode": "collect",
    "colors": ["blue"], "floor": {"width": 12, "length": 40, "color": "grey"}, "player": {"x": 0, "y": -17, "color": "blue"},
    "objects": [{"type": "coin", "x": x, "y": y} for x, y in ((-3, -11), (3, -8), (-4, -3), (4, 3), (-3, 8), (3, 11))]
    + [{"type": "goal", "x": 0, "y": 17}],
    "coins_to_win": 6, "lives": 3,
}


def client_for(app: str):
    """The shared client when Orvyn is already using this app, or else a second connection."""
    if get_3d_app() == app:
        return get_client()
    return SceneClient(port=get_port(app), app_name=APPS[app]["name"])


def pick_model(objects: list, name: str):
    """The Blender object to send, or an 'ERROR: ...' text. A single model does not need a name."""
    shown = [obj for obj in objects if not obj.get("parent") and obj.get("kind") not in ("camera", "light")]
    names = ", ".join(obj["name"] for obj in shown[:30])
    if not shown:
        return "ERROR: The Blender scene is empty. Build or load a model first."
    if not name:
        return shown[0] if len(shown) == 1 else f"ERROR: Say which model to send: {names}."
    matches = [obj for obj in objects if obj["name"].lower() == name.lower()]
    exact = [obj for obj in matches if obj["name"] == name]
    return (exact or matches or [f"ERROR: There is no object called '{name}' in Blender. Models: {names}."])[0]


def play_area(objects: list):
    """(x from, x to, y from, y to) of the game's floor, or of its tiles in match mode."""
    ground = [o for o in objects if o["name"] == "Floor"] or [o for o in objects if o["name"].startswith("tile_")]
    if not ground:
        return -6.0, 6.0, -15.0, 15.0
    xs = [o["location"][0] + side * o["size"][0] / 2 for o in ground for side in (-1, 1)]
    ys = [o["location"][1] + side * o["size"][1] / 2 for o in ground for side in (-1, 1)]
    return min(xs), max(xs), min(ys), max(ys)


def free_spot(objects: list, width: float, depth: float):
    """An empty place on the floor for an obstacle: near the middle, away from the start and the goal."""
    x0, x1, y0, y1 = play_area(objects)
    blocks = []
    for obj in objects:
        size, name = obj.get("size") or [0, 0, 0], obj["name"]
        if name in ("OrvynGame", "Floor") or name.startswith("tile_") or max(size) <= 0:
            continue
        extra = 2.5 if name == "Player" or name.startswith("goal") else 0.0   # never block the start or the goal
        blocks.append((obj["location"][0], obj["location"][1], size[0] / 2 + extra, size[1] / 2 + extra))

    def space(x, y):    # distance to the nearest thing; negative = overlapping
        return min((max(abs(x - bx) - bw - width / 2, abs(y - by) - bd - depth / 2) for bx, by, bw, bd in blocks),
                   default=9.0)

    best, spot = None, (0.0, 0.0)
    for step in range(1, 20):
        for share in (0.5, 0.35, 0.65, 0.2, 0.8):
            x = min(max(x0 + (x1 - x0) * share, x0 + width / 2), x1 - width / 2) if x1 - x0 > width else (x0 + x1) / 2
            y = y0 + (y1 - y0) * step / 20
            score = min(space(x, y), 1.5) - abs(share - 0.5) - abs(step - 10) * 0.02   # enough space, then the middle
            if best is None or score > best + 1e-9:
                best, spot = score, (round(x, 2), round(y, 2))
    return spot


def obstacle_args(objects: list, size: list, dangerous: bool, move: float) -> dict:
    """Where the obstacle goes and how big it may be. It never fills the floor, so you can walk around it."""
    x0, x1, _, _ = play_area(objects)
    widest, tallest = round(max(1.0, (x1 - x0) * 0.45), 2), 4.0
    width, depth, height = (max(0.1, float(v)) for v in size)
    scale = min(1.0, widest / max(width, depth), tallest / height)
    x, y = free_spot(objects, width * scale, depth * scale)
    return {"x": x, "y": y, "width": widest, "depth": widest, "height": tallest, "min_size": 1.0,
            "dangerous": bool(dangerous), "move": max(0.0, min(50.0, float(move or 0)))}


@tool
def send_to_unity(name: str = "", role: str = "player", dangerous: bool = True, move: float = 0.0,
                  turn: float = 0.0) -> str:
    """Send a model from Blender straight into the Unity game, as the player or as an obstacle. Needs Blender AND
    Unity open, each with its Orvyn Bridge. Works whichever of the two Orvyn is using now.
    name: the Blender object or group, such as 'car' (may be empty when there is only one model).
    role: 'player' (the model replaces the look of the player) or 'obstacle' (it stands in the player's way).
    dangerous: an obstacle costs a life when touched; False makes it a solid block instead. move: metres an
    obstacle slides to each side (0 = stands still). turn: extra degrees around z if it faces the wrong way.
    If Unity has no game yet, a small starter game is built first. Replacing a model that was sent before
    needs the user's approval."""
    role = (role or "").strip().lower()
    if role not in ROLES:
        return "ERROR: role must be 'player' or 'obstacle'."
    blender, unity = client_for("blender"), client_for("unity")
    reply = blender.send("list_objects")
    if not reply.get("ok"):
        return f"ERROR: {reply.get('error')}"
    model = pick_model(reply.get("result") or [], (name or "").strip())
    if isinstance(model, str):
        return model
    reply = unity.send("ping")       # check Unity before doing any work
    if not reply.get("ok"):
        return f"ERROR: {reply.get('error')}"

    clean = re.sub(r"[^A-Za-z0-9]+", "_", model["name"]).strip("_")[:40] or "model"
    path = scene_tools.EXPORTS_DIR / "to_unity" / f"{clean}.fbx"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"ERROR: Could not create the exports folder ({type(exc).__name__})."
    reply = blender.send("export_model", path=str(path), name=model["name"], embed=True)
    if not reply.get("ok"):
        error = str(reply.get("error"))
        return OLD_ADDON if "Wrong arguments" in error else f"ERROR: {error}"

    starter, overwrite = "", False
    for _ in range(3):      # at most: ask to replace once, build the starter game once, then place it
        if role == "obstacle":
            listed = unity.send("list_objects")
            place = obstacle_args((listed.get("result") or []) if listed.get("ok") else [], model["size"], dangerous, move)
        else:
            place = PLAYER_SIZE
        reply = unity.send("place_model", path=str(path), name=clean, role=role, overwrite=overwrite,
                           turn=max(-360.0, min(360.0, float(turn or 0))), **place)
        error = "" if reply.get("ok") else str(reply.get("error"))
        if error.startswith("EXISTS:") and not overwrite:
            if not approval.request_approval(f"Orvyn wants to REPLACE the model '{clean}' in your Unity project."):
                return "ERROR: The user did not approve replacing the model, so Unity was not changed."
            overwrite = True
        elif error.startswith("NOGAME:") and not starter:
            made = unity.send("build_game", level=check_level(STARTER_LEVEL))
            if not made.get("ok"):
                return f"ERROR: {made.get('error')}"
            starter = " Unity had no game yet, so a small starter game was built: collect the coins and reach the flag."
        else:
            break
    if not reply.get("ok"):
        return OLD_BRIDGE if "Unknown command" in error else f"ERROR: {error}"
    return (f"{reply.get('result')}{starter} Press Play in Unity (Ctrl+P) to try it: WASD or arrows move, "
            "Space jumps, R restarts.")


UNITY_LINK_TOOLS = [send_to_unity]
