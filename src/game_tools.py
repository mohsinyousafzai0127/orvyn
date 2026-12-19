"""Game tool: make_game builds a small playable game in Unity from a level plan that the AI designs.

The AI writes the plan as JSON (what goes where, which colours, which rules). This file checks every
part of it and turns colour names into numbers, and Unity's build_game command assembles the level
from ready-made, tested Game Kit pieces (player, colour gates, colour pads, tiles, coins, hazards,
walls, goal). No AI-written code ever runs in Unity.

Directions are Orvyn's: x = right, y = forward (away from the camera), in metres. The floor is
centred on (0, 0): x goes from -width/2 to +width/2 and y from -length/2 to +length/2.
"""
import json
import os
import subprocess
import sys
import time

from langchain_core.tools import tool

from src import approval, unity_setup
from src.blender.client import client_for
from src.config import ROOT_DIR
from src.scene_tools import COLORS, SCENE_NAME_PATTERN, parse_color

MODES = ("gates", "match", "collect")
OBJECT_TYPES = ("gate", "pad", "tile", "coin", "hazard", "wall", "goal")
COLOURED_TYPES = ("gate", "pad", "tile")
TOP_KEYS = {"title", "goal", "mode", "colors", "floor", "player", "objects", "lives", "time_limit",
            "coins_to_win", "round_time", "rounds_to_win", "number_keys"}
OBJECT_KEYS = {"type", "x", "y", "z", "color", "width", "depth", "height", "size", "move"}
MAX_OBJECTS = 200
GAMES_DIR = ROOT_DIR / "games"        # built .exe games go here: games/<name>/<name>.exe
POLL_SECONDS = 3.0                    # how often Orvyn asks Unity "is the build done?"
MAX_BUILD_SECONDS = 15 * 60
MAX_SILENT_SECONDS = 90               # Unity may not answer at all for a while during a build


class LevelError(ValueError):
    """The plan has problems; the message lists them so the AI can fix the plan."""


def _number(value, label, low, high, problems, default=None):
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(f"{label} must be a number.")
        return default
    if not low <= value <= high:
        problems.append(f"{label} must be between {low:g} and {high:g}.")
        return default
    return float(value)


def check_level(plan: dict) -> dict:
    """Check a level plan and return the version Unity receives. Raises LevelError with every problem."""
    problems = []
    if not isinstance(plan, dict):
        raise LevelError("The level plan must be a JSON object.")
    unknown = sorted(set(plan) - TOP_KEYS)
    if unknown:
        problems.append(f"Unknown keys: {', '.join(unknown)}. Allowed: {', '.join(sorted(TOP_KEYS))}.")

    mode = plan.get("mode", "gates")
    if mode not in MODES:
        problems.append(f"mode must be one of: {', '.join(MODES)}.")

    names = plan.get("colors") or []
    if not isinstance(names, list) or not 1 <= len(names) <= 6:
        problems.append("colors must be a list of 1 to 6 colour names, for example [\"red\", \"green\", \"blue\"].")
        names = []
    names = [str(n).strip().lower() for n in names]
    for name in names:
        if name not in COLORS:
            problems.append(f"Unknown colour '{name}'. Known colours: {', '.join(sorted(COLORS))}.")
    if len(set(names)) != len(names):
        problems.append("colors must not repeat a colour.")
    palette = [{"name": n, "rgb": list(COLORS[n])} for n in names if n in COLORS]

    def colour_index(value, label):
        name = str(value or "").strip().lower()
        if name not in names:
            problems.append(f"{label} must be one of the game's colors ({', '.join(names) or 'none given'}).")
            return 0
        return names.index(name)

    level = {
        "title": str(plan.get("title") or "Orvyn Game")[:60],
        "goal": str(plan.get("goal") or "")[:160],
        "mode": mode,
        "palette": palette,
        "number_keys": bool(plan.get("number_keys", mode != "match")),
        "lives": int(_number(plan.get("lives"), "lives", 1, 9, problems, 3) or 3),
        "time_limit": _number(plan.get("time_limit"), "time_limit", 0, 600, problems, 0.0),
        "coins_to_win": int(_number(plan.get("coins_to_win"), "coins_to_win", 0, 500, problems, 0) or 0),
        "round_time": _number(plan.get("round_time"), "round_time", 2, 30, problems, 5.0),
        "rounds_to_win": int(_number(plan.get("rounds_to_win"), "rounds_to_win", 1, 50, problems, 5) or 5),
    }

    # floor: the area everything stands on (left out in match mode: there the tiles are the floor)
    floor = plan.get("floor")
    half_w = half_l = None
    if floor is not None:
        if not isinstance(floor, dict):
            problems.append("floor must be an object like {\"width\": 12, \"length\": 40, \"color\": \"grey\"}.")
        else:
            width = _number(floor.get("width"), "floor width", 4, 120, problems, 12.0)
            length = _number(floor.get("length"), "floor length", 4, 300, problems, 30.0)
            rgb = parse_color(str(floor.get("color", "grey")))
            if rgb is None:
                problems.append(f"Unknown floor colour '{floor.get('color')}'.")
                rgb = COLORS["grey"]
            level["floor"] = {"width": width, "length": length, "rgb": list(rgb)}
            half_w, half_l = width / 2, length / 2
    if mode == "match" and floor is not None:
        problems.append("In match mode leave out floor: the coloured tiles are the floor, so wrong tiles can vanish.")
    if mode != "match" and floor is None:
        problems.append("floor is needed in gates and collect mode.")

    def inside(x, y, label):
        if half_w is not None and (abs(x) > half_w + 0.01 or abs(y) > half_l + 0.01):
            problems.append(f"{label} at x={x:g} y={y:g} is outside the floor "
                            f"(x from {-half_w:g} to {half_w:g}, y from {-half_l:g} to {half_l:g}).")

    # objects
    objects_in = plan.get("objects") or []
    if not isinstance(objects_in, list):
        problems.append("objects must be a list.")
        objects_in = []
    if len(objects_in) > MAX_OBJECTS:
        problems.append(f"At most {MAX_OBJECTS} objects.")
        objects_in = objects_in[:MAX_OBJECTS]
    objects = []
    for i, raw in enumerate(objects_in, start=1):
        label = f"object {i}"
        if not isinstance(raw, dict):
            problems.append(f"{label} must be an object.")
            continue
        kind = raw.get("type")
        label = f"object {i} ({kind})"
        if kind not in OBJECT_TYPES:
            problems.append(f"{label}: type must be one of {', '.join(OBJECT_TYPES)}.")
            continue
        extra = sorted(set(raw) - OBJECT_KEYS)
        if extra:
            problems.append(f"{label}: unknown keys {', '.join(extra)}.")
        x = _number(raw.get("x", 0), f"{label} x", -500, 500, problems, 0.0)
        y = _number(raw.get("y", 0), f"{label} y", -500, 500, problems, 0.0)
        item = {"type": kind, "x": x, "y": y}
        if kind in COLOURED_TYPES:
            item["colour"] = colour_index(raw.get("color"), f"{label} color")
        if kind == "gate":
            default_width = 2 * half_w if half_w else 4.0
            item["width"] = _number(raw.get("width"), f"{label} width", 0.5, 100, problems, default_width)
            item["height"] = _number(raw.get("height"), f"{label} height", 0.5, 20, problems, 3.0)
        elif kind in ("pad", "tile"):
            item["size"] = _number(raw.get("size"), f"{label} size", 0.5, 20, problems, 2.0 if kind == "tile" else 1.5)
        elif kind == "coin":
            item["z"] = _number(raw.get("z"), f"{label} z", 0.3, 20, problems, 1.0)
        elif kind in ("hazard", "wall"):
            for key, default in (("width", 1.0), ("depth", 1.0), ("height", 1.0 if kind == "hazard" else 2.0)):
                item[key] = _number(raw.get(key), f"{label} {key}", 0.1, 300, problems, default)
            if kind == "hazard":
                item["move"] = _number(raw.get("move"), f"{label} move", 0, 50, problems, 0.0)
            elif raw.get("color") is not None:
                rgb = parse_color(str(raw["color"]))
                if rgb is None:
                    problems.append(f"{label}: unknown colour '{raw['color']}'.")
                else:
                    item["rgb"] = list(rgb)
        if kind != "wall":
            inside(x, y, label)
        objects.append(item)
    level["objects"] = objects

    # player
    player = plan.get("player") or {}
    if not isinstance(player, dict):
        problems.append("player must be an object like {\"x\": 0, \"y\": -10, \"color\": \"red\"}.")
        player = {}
    px = _number(player.get("x", 0), "player x", -500, 500, problems, 0.0)
    py = _number(player.get("y", 0), "player y", -500, 500, problems, 0.0)
    level["player"] = {"x": px, "y": py,
                       "colour": colour_index(player.get("color", names[0] if names else ""), "player color")}
    inside(px, py, "player")

    # does the game make sense?
    count = {kind: sum(o["type"] == kind for o in objects) for kind in OBJECT_TYPES}
    if mode == "gates":
        if count["goal"] < 1 or count["gate"] < 1:
            problems.append("gates mode needs at least one gate and one goal.")
        if len(names) < 2:
            problems.append("gates mode needs at least 2 colors.")
    if mode == "match":
        tile_colours = {o["colour"] for o in objects if o["type"] == "tile"}
        if len(tile_colours) < 2:
            problems.append("match mode needs tiles in at least 2 different colors.")
        tiles = [o for o in objects if o["type"] == "tile"]
        if tiles and not any(abs(px - t["x"]) <= t["size"] / 2 and abs(py - t["y"]) <= t["size"] / 2 for t in tiles):
            problems.append("In match mode the player must start standing on a tile.")
    if mode == "collect" and count["coin"] < 1:
        problems.append("collect mode needs at least one coin.")

    if problems:
        raise LevelError("The level plan has problems: " + " ".join(problems[:12]))
    return level


@tool
def make_game(level_json: str) -> str:
    """Build a small playable game in Unity from a level plan, written as JSON. Works in Blender mode too.
    If Unity is not open, this makes a new Unity project and opens it first (the user picks the folder and approves).
    Plan keys: title, goal (one sentence for the player), mode, colors (1-6 colour names), floor
    {width, length, color} (not in match mode), player {x, y, color}, objects [...], and optional lives,
    time_limit (s), coins_to_win, round_time (s), rounds_to_win, number_keys (true: keys 1-6 change colour).
    mode: "gates" = reach the goal through colour gates that only let a matching colour pass;
          "match" = stand on tiles of the shown colour before the round ends, wrong tiles vanish;
          "collect" = collect coins (then reach the goal, if there is one) and avoid hazards.
    object types: gate {x, y, color, width, height}, pad {x, y, color, size} (sets the player's colour),
    tile {x, y, color, size}, coin {x, y, z}, hazard {x, y, width, depth, height, move},
    wall {x, y, width, depth, height, color}, goal {x, y}.
    Coordinates in metres: x right, y forward; the floor is centred on 0, 0. The reply says how to play.
    If the reply lists problems, fix the plan and call make_game again."""
    try:
        plan = json.loads(level_json)
    except (TypeError, ValueError) as exc:
        return f"ERROR: The level plan is not valid JSON ({exc})."
    try:
        level = check_level(plan)
    except LevelError as exc:
        return f"ERROR: {exc}"
    reply, made = unity_setup.send_to_open_unity(level["title"], "build_game", level=level)
    if not reply.get("ok"):
        return f"ERROR: {reply.get('error')}"
    return f"{made} {reply.get('result')}".strip()


def game_exe_path(name: str):
    """games/<name>/<name>.exe for a simple name, or raise ValueError. Spaces become underscores."""
    clean = (name or "").strip()
    if clean.lower().endswith(".exe"):
        clean = clean[:-4].strip()
    clean = clean.replace(" ", "_")
    if not SCENE_NAME_PATTERN.match(clean):
        raise ValueError("Use a simple game name with letters, numbers, - or _ (no folders), for example 'chameleon_gate'.")
    root = GAMES_DIR.resolve()
    path = (root / clean / f"{clean}.exe").resolve()
    if path.parent.parent != root:
        raise ValueError("Games can only be built in the games folder.")
    return path


def _ask_status():
    reply = client_for("unity").send("build_status")
    return reply.get("result") if reply.get("ok") and isinstance(reply.get("result"), dict) else None


def _relative(path) -> str:
    return f"games/{path.parent.name}/{path.name}"


@tool
def build_game_exe(name: str, title: str = "") -> str:
    """Build the game that is in Unity now (made with make_game) as a Windows .exe that runs without Unity.
    name: a simple name such as 'chameleon_gate'; the game goes to games/<name>/<name>.exe.
    title: the window title (use the game's title). Building takes 1 to 3 minutes; Unity is busy meanwhile.
    Replacing an existing build needs the user's approval. Unity must be open."""
    try:
        path = game_exe_path(name)
    except ValueError as exc:
        return f"ERROR: {exc}"
    if path.exists() and not approval.request_approval(f"Orvyn wants to REPLACE the built game {_relative(path)}."):
        return "ERROR: The user did not approve replacing the game, so nothing was built."
    started = client_for("unity").send("build_exe", path=str(path), title=(title or "").strip()[:60])
    if not started.get("ok"):
        return f"ERROR: {started.get('error')}"
    began = time.monotonic()
    last_answer = began
    while time.monotonic() - began < MAX_BUILD_SECONDS:
        time.sleep(POLL_SECONDS)
        status = _ask_status()
        now = time.monotonic()
        if status is None:   # Unity is too busy to answer: keep waiting for a while
            if now - last_answer > MAX_SILENT_SECONDS:
                break
            continue
        last_answer = now
        if status.get("state") == "done":
            return (f"{status.get('message')} The game is {_relative(path)}: double-click it to play "
                    "(or ask me to play it). Keys: WASD/arrows, Space, number keys, R restarts, Alt+F4 closes.")
        if status.get("state") == "failed":
            return f"ERROR: {status.get('message')}"
        if status.get("state") == "idle":   # Unity reloaded and forgot the build: look for the file
            break
    if path.exists():
        return f"The build seems to have finished: {_relative(path)} exists. Double-click it to play."
    return "ERROR: The build did not finish in time. Look at Unity's Console, then try again."


def _launch(path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))   # opens the game like a double-click
    else:
        subprocess.Popen([str(path)], cwd=str(path.parent))


@tool
def play_game(name: str) -> str:
    """Start a game that Orvyn built with build_game_exe, for example 'chameleon_gate'.
    Only games in Orvyn's games folder can be started."""
    try:
        path = game_exe_path(name)
    except ValueError as exc:
        return f"ERROR: {exc}"
    if not path.exists():
        built = sorted(p.name for p in GAMES_DIR.glob("*/*.exe")) if GAMES_DIR.exists() else []
        return f"ERROR: There is no built game called '{path.stem}'. Built games: {', '.join(built) or 'none yet'}."
    try:
        _launch(path)
    except OSError as exc:
        return f"ERROR: Could not start the game ({type(exc).__name__})."
    return f"Started {_relative(path)}. Alt+F4 closes it."


GAME_TOOLS = [make_game, build_game_exe, play_game]
