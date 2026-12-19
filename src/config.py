"""Configuration: environment variables, paths and prompt loading."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Normally the project folder. In the packaged desktop app it is the folder that holds Orvyn Studio.exe.
FROZEN = getattr(sys, "frozen", False)
ROOT_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT_DIR / "prompts"
LOG_DIR = ROOT_DIR / "logs"

load_dotenv(ROOT_DIR / ".env")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
PROMPT_VERSION = os.getenv("ORVYN_PROMPT_VERSION", "v3")
MAX_INPUT_CHARS = 2000

# Voice mode settings (used by `python -m src.main --voice` and the /voice command).
WAKE_WORD_MODEL = ROOT_DIR / "models" / "hey_orvyn.onnx"
DEFAULT_WAKE_THRESHOLD = 0.60


class ConfigError(Exception):
    """Raised when Orvyn is not configured correctly (e.g. missing API key)."""


def get_api_key() -> str:
    """Return the Google API key from the environment or raise ConfigError."""
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not key or key == "your-api-key-here":
        raise ConfigError(
            "No Google API key found. Copy .env.example to .env and set "
            "GOOGLE_API_KEY (free key: https://aistudio.google.com/apikey)."
        )
    return key


def get_model_name() -> str:
    """Return the Gemini model name (override with ORVYN_MODEL)."""
    return os.getenv("ORVYN_MODEL", DEFAULT_MODEL)


def get_wake_threshold() -> float:
    """Return the wake-word score needed to wake Orvyn (override with ORVYN_WAKE_THRESHOLD, 0.1 to 0.99)."""
    try:
        value = float(os.getenv("ORVYN_WAKE_THRESHOLD", DEFAULT_WAKE_THRESHOLD))
    except ValueError:
        return DEFAULT_WAKE_THRESHOLD
    return value if 0.1 <= value <= 0.99 else DEFAULT_WAKE_THRESHOLD


# Added to the prompt in Blender mode, followed by the same rules for games as in Unity mode.
BLENDER_GAMES_NOTE = """

Current 3D app: BLENDER. You can make Unity games from here too; only the game tools and send_to_unity use Unity.
For "make a car and a game with it": build the car in Blender first, then make_game, then send_to_unity, then build_game_exe.
A new make_game removes sent models, so send them again after it.
"""

# Added to the prompt when Orvyn talks to Unity instead of Blender (ORVYN_3D_APP=unity).
UNITY_NOTE = """

Current 3D app: UNITY (not Blender). Keep using the same directions (x right, y back, z up, z = bottom height);
Orvyn converts them for Unity. In Unity you can use add_object with cube, sphere, cylinder, capsule or plane,
add_box, list_objects, set_color, move_object, rotate_object, scale_object, delete_object, clear_scene and
save_scene. The presets (table, chair, lamp, goblet), cones, add_house, run_blender_script, export_model, import_models, analyze_models, make_realistic and build_from_picture
only work in Blender: say so plainly and build the thing from boxes and simple shapes instead.

The user's Blender models can be in the game: send_to_unity(name, role) makes one the player or an obstacle, and it works in
Unity mode too. When the user asks for a game with their own model, call make_game first, then send_to_unity, then
build_game_exe. A new make_game removes the models, so send them again after it.
"""

GAMES_NOTE = """
Opening Unity: you never need the user to open Unity, make a project or copy files. make_game and send_to_unity do all of
that when Unity is closed, so just call them. Only when the user names a folder for the project, or asks only for a Unity
project, call setup_unity_project(folder, name) first. If a tool result says a folder is needed, ask for the folder and
nothing else. Setting up takes 1 to 5 minutes.

Games (make_game): when the user asks for a game, design ONE level plan and call make_game once.
- Pick the mode that fits: colour gates and "chameleon" ideas -> gates; "match the colour", "colour floor" -> match;
  coins, treasure, dodging -> collect. Invent a fitting title and a one-sentence goal.
- The player starts at one end (y near -length/2 + 2) and the goal is at the other end. Space gates 6 to 10 m apart.
  Gates fill the floor's width when you leave out their width. Put each gate colour in colors.
- Make it fun but fair: 3 to 6 gates or 8 to 16 coins, a few hazards (move 2 to 4 makes them slide), lives 3.
- Match mode: no floor; a grid of tiles (size 3, centres 3 m apart) with every colour used several times,
  and the player starting on a tile.
- After make_game succeeds, also call build_game_exe once (name from the title, e.g. chameleon_gate; title = the
  game title) so the user gets a .exe that plays without Unity, unless they said they do not want one.
  The build takes 1 to 3 minutes. If it fails, say why; the game still works with Play in Unity.
- Then tell the user to press Play in Unity or double-click the .exe, and how to play (the reply lists the keys).
  play_game opens a built game when the user asks to play it.
Example (gates): {"title": "Chameleon Gate", "goal": "Change colour with keys 1-3 to pass each gate and reach the green flag.", "mode": "gates", "colors": ["red", "green", "blue"], "floor": {"width": 10, "length": 44, "color": "grey"}, "player": {"x": 0, "y": -19, "color": "red"}, "objects": [{"type": "gate", "x": 0, "y": -10, "color": "blue"}, {"type": "gate", "x": 0, "y": -2, "color": "green"}, {"type": "coin", "x": 3, "y": 2}, {"type": "gate", "x": 0, "y": 6, "color": "red"}, {"type": "hazard", "x": 0, "y": 11, "width": 2, "depth": 1, "move": 3}, {"type": "gate", "x": 0, "y": 15, "color": "blue"}, {"type": "goal", "x": 0, "y": 19}], "lives": 3, "time_limit": 90}
Example (match): {"title": "Match the Colour", "goal": "Stand on the shown colour before time runs out. Survive 6 rounds.", "mode": "match", "colors": ["red", "yellow", "blue", "green"], "player": {"x": -1.5, "y": -1.5}, "objects": [{"type": "tile", "x": -4.5, "y": -4.5, "color": "red", "size": 3}, {"type": "tile", "x": -4.5, "y": -1.5, "color": "blue", "size": 3}, {"type": "tile", "x": -4.5, "y": 1.5, "color": "yellow", "size": 3}, {"type": "tile", "x": -4.5, "y": 4.5, "color": "green", "size": 3}, {"type": "tile", "x": -1.5, "y": -4.5, "color": "yellow", "size": 3}, {"type": "tile", "x": -1.5, "y": -1.5, "color": "green", "size": 3}, {"type": "tile", "x": -1.5, "y": 1.5, "color": "blue", "size": 3}, {"type": "tile", "x": -1.5, "y": 4.5, "color": "red", "size": 3}, {"type": "tile", "x": 1.5, "y": -4.5, "color": "blue", "size": 3}, {"type": "tile", "x": 1.5, "y": -1.5, "color": "red", "size": 3}, {"type": "tile", "x": 1.5, "y": 1.5, "color": "green", "size": 3}, {"type": "tile", "x": 1.5, "y": 4.5, "color": "yellow", "size": 3}, {"type": "tile", "x": 4.5, "y": -4.5, "color": "green", "size": 3}, {"type": "tile", "x": 4.5, "y": -1.5, "color": "yellow", "size": 3}, {"type": "tile", "x": 4.5, "y": 1.5, "color": "red", "size": 3}, {"type": "tile", "x": 4.5, "y": 4.5, "color": "blue", "size": 3}], "round_time": 5, "rounds_to_win": 6, "lives": 3}
"""
UNITY_NOTE += GAMES_NOTE


def get_3d_app() -> str:
    """'blender' (default) or 'unity', from ORVYN_3D_APP."""
    app = os.getenv("ORVYN_3D_APP", "blender").strip().lower()
    return app if app in ("blender", "unity") else "blender"


def load_system_prompt(version: str = PROMPT_VERSION) -> str:
    """Load a versioned system prompt from the prompts/ folder (plus the Unity note when using Unity)."""
    path = PROMPTS_DIR / f"system_{version}.md"
    if not path.exists():
        raise ConfigError(f"System prompt file not found: {path.name}")
    text = path.read_text(encoding="utf-8")
    return text + (UNITY_NOTE if get_3d_app() == "unity" else BLENDER_GAMES_NOTE + GAMES_NOTE)
