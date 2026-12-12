"""Build one of the example games in Unity without the AI (a manual test tool, no Gemini quota used).

Run from the project folder while Unity is open with the Orvyn Bridge listening (PowerShell):
    python scripts\\unity_demo_game.py gates     # Chameleon Gate
    python scripts\\unity_demo_game.py match     # Match the Colour
The plan is the same example that the AI sees in its Unity instructions, checked by make_game's checker.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src.blender.client import SceneClient  # noqa: E402
from src.game_tools import check_level  # noqa: E402


def example(mode: str) -> dict:
    found = dict(re.findall(r"^Example \((\w+)\): (\{.*\})$", config.UNITY_NOTE, flags=re.M))
    if mode not in found:
        raise SystemExit(f"Unknown example '{mode}'. Use one of: {', '.join(found)}.")
    return json.loads(found[mode])


def main(argv, client=None) -> int:
    mode = argv[0] if argv else "gates"
    level = check_level(example(mode))
    client = client or SceneClient(port=9877, app_name="Unity")
    reply = client.send("build_game", level=level)
    print(reply.get("result") if reply.get("ok") else "ERROR: " + str(reply.get("error")))
    return 0 if reply.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
