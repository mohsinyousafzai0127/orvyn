"""Build one of the example games in Unity without the AI (a manual test tool, no Gemini quota used).

Run from the project folder while Unity is open with the Orvyn Bridge listening (PowerShell):
    python scripts\\unity_demo_game.py gates     # Chameleon Gate
    python scripts\\unity_demo_game.py match     # Match the Colour
    python scripts\\unity_demo_game.py gates --exe   # ...and also build games\\Chameleon_Gate\\Chameleon_Gate.exe
The plan is the same example that the AI sees in its Unity instructions, checked by make_game's checker.
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src.blender.client import SceneClient  # noqa: E402
from src import game_tools  # noqa: E402
from src.blender import client as client_module  # noqa: E402
from src.game_tools import check_level  # noqa: E402


def example(mode: str) -> dict:
    found = dict(re.findall(r"^Example \((\w+)\): (\{.*\})$", config.UNITY_NOTE, flags=re.M))
    if mode not in found:
        raise SystemExit(f"Unknown example '{mode}'. Use one of: {', '.join(found)}.")
    return json.loads(found[mode])


def build_exe(title: str, client) -> str:
    """Build the game now in Unity as a .exe, the same way Orvyn's build_game_exe tool does."""
    os.environ["ORVYN_3D_APP"] = "unity"
    original = client_module.get_client()
    client_module.set_client(client)
    try:
        return game_tools.build_game_exe.func(title.replace(" ", "_"), title)
    finally:
        client_module.set_client(original)


def main(argv, client=None) -> int:
    want_exe = "--exe" in argv
    argv = [a for a in argv if a != "--exe"]
    mode = argv[0] if argv else "gates"
    plan = example(mode)
    level = check_level(plan)
    client = client or SceneClient(port=9877, app_name="Unity")
    reply = client.send("build_game", level=level)
    print(reply.get("result") if reply.get("ok") else "ERROR: " + str(reply.get("error")))
    if not reply.get("ok"):
        return 1
    if want_exe:
        print("Building the .exe (1 to 3 minutes, Unity is busy meanwhile)...")
        result = build_exe(plan["title"], client)
        print(result)
        return 1 if result.startswith("ERROR:") else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
