"""Tests for make_game: checking the AI's level plan before Unity builds the game. Unity is NOT needed."""
import json
import re
from pathlib import Path

import pytest

from src import config, game_tools
from src.blender import client as client_module

ROOT = Path(__file__).resolve().parent.parent


def prompt_examples():
    """The two example plans in the Unity prompt note."""
    found = re.findall(r"^Example \((\w+)\): (\{.*\})$", config.UNITY_NOTE, flags=re.M)
    return {mode: json.loads(text) for mode, text in found}


def gates_plan(**changes):
    plan = json.loads(json.dumps(prompt_examples()["gates"]))
    plan.update(changes)
    return plan


class FakeUnity:
    def __init__(self):
        self.sent = []

    def send(self, command, **args):
        self.sent.append((command, args))
        return {"ok": True, "result": "Built the game."}


@pytest.fixture
def unity(monkeypatch):
    monkeypatch.setenv("ORVYN_3D_APP", "unity")
    original = client_module.get_client()
    fake = FakeUnity()
    client_module.set_client(fake)
    yield fake
    client_module.set_client(original)


# ---------- the examples the AI copies are valid ----------
def test_the_prompt_has_both_examples():
    assert set(prompt_examples()) == {"gates", "match"}


@pytest.mark.parametrize("mode", ["gates", "match"])
def test_the_prompt_examples_pass_the_check(mode):
    level = game_tools.check_level(prompt_examples()[mode])
    assert level["mode"] == mode and level["palette"]


def test_colour_names_become_numbers_and_indexes():
    level = game_tools.check_level(gates_plan())
    assert level["palette"][0] == {"name": "red", "rgb": [0.8, 0.05, 0.05]}
    gates = [o for o in level["objects"] if o["type"] == "gate"]
    assert [g["colour"] for g in gates] == [2, 1, 0, 2]          # blue, green, red, blue
    assert all(g["width"] == 10 for g in gates)                  # gates fill the floor's width
    assert level["player"] == {"x": 0.0, "y": -19.0, "colour": 0}


# ---------- problems the AI must fix ----------
@pytest.mark.parametrize("changes, message", [
    ({"mode": "racing"}, "mode must be one of"),
    ({"colors": ["red", "sparkly"]}, "Unknown colour 'sparkly'"),
    ({"colors": ["red", "red"]}, "must not repeat"),
    ({"colors": []}, "1 to 6 colour names"),
    ({"floor": None}, "floor is needed"),
    ({"player": {"x": 50, "y": 0}}, "player at x=50"),
    ({"objects": [{"type": "gate", "x": 0, "y": 0, "color": "purple"}, {"type": "goal", "x": 0, "y": 19}]},
     "must be one of the game's colors"),
    ({"objects": [{"type": "dragon", "x": 0, "y": 0}]}, "type must be one of"),
    ({"objects": [{"type": "goal", "x": 0, "y": 19}]}, "at least one gate and one goal"),
    ({"objects": [{"type": "coin", "x": 0, "y": 0, "speed": 3}]}, "unknown keys speed"),
    ({"lives": 0}, "lives must be between 1 and 9"),
    ({"time_limit": "long"}, "time_limit must be a number"),
    ({"cheats": True}, "Unknown keys: cheats"),
])
def test_bad_plans_list_their_problems(changes, message):
    with pytest.raises(game_tools.LevelError, match=re.escape(message)):
        game_tools.check_level(gates_plan(**changes))


def test_match_mode_rules():
    plan = prompt_examples()["match"]
    with pytest.raises(game_tools.LevelError, match="leave out floor"):
        game_tools.check_level(dict(plan, floor={"width": 12, "length": 12}))
    with pytest.raises(game_tools.LevelError, match="must start standing on a tile"):
        game_tools.check_level(dict(plan, player={"x": 30, "y": 30}))
    one_colour = dict(plan, objects=[dict(o, color="red") for o in plan["objects"]])
    with pytest.raises(game_tools.LevelError, match="at least 2 different colors"):
        game_tools.check_level(one_colour)


def test_collect_mode_needs_coins():
    plan = {"mode": "collect", "colors": ["red"], "floor": {"width": 10, "length": 10}, "objects": []}
    with pytest.raises(game_tools.LevelError, match="needs at least one coin"):
        game_tools.check_level(plan)
    plan["objects"] = [{"type": "coin", "x": 1, "y": 1}, {"type": "hazard", "x": 0, "y": 3, "move": 2}]
    assert game_tools.check_level(plan)["objects"][1]["move"] == 2


# ---------- the tool ----------
def test_make_game_sends_the_checked_level_to_unity(unity):
    result = game_tools.make_game.invoke({"level_json": json.dumps(gates_plan())})
    assert result == "Built the game."
    command, args = unity.sent[0]
    assert command == "build_game" and args["level"]["title"] == "Chameleon Gate"


def test_a_bad_plan_is_not_sent(unity):
    result = game_tools.make_game.invoke({"level_json": json.dumps(gates_plan(mode="racing"))})
    assert result.startswith("ERROR: The level plan has problems") and unity.sent == []


def test_broken_json_is_reported(unity):
    result = game_tools.make_game.invoke({"level_json": "{'mode': gates"})
    assert result.startswith("ERROR: The level plan is not valid JSON") and unity.sent == []


def test_make_game_is_unity_only(monkeypatch):
    monkeypatch.setenv("ORVYN_3D_APP", "blender")
    original = client_module.get_client()
    fake = FakeUnity()
    client_module.set_client(fake)
    try:
        assert "only works in Unity" in game_tools.make_game.invoke({"level_json": json.dumps(gates_plan())})
        assert fake.sent == []
    finally:
        client_module.set_client(original)


def test_unity_knows_build_game_and_the_game_kit_exists():
    commands = (ROOT / "unity_bridge" / "Editor" / "OrvynCommands.cs").read_text(encoding="utf-8")
    assert '{ "build_game",' in commands
    kit = ROOT / "unity_bridge" / "GameKit"
    for piece in ("OrvynGameManager", "OrvynPlayer", "OrvynColorGate", "OrvynColorPad", "OrvynColorTile",
                  "OrvynCoin", "OrvynHazard", "OrvynGoal", "OrvynCameraFollow", "OrvynInput"):
        text = (kit / f"{piece}.cs").read_text(encoding="utf-8")
        assert f" {piece}" in text            # Unity needs the class name to match the file name


# ---------- the manual demo script ----------
@pytest.mark.parametrize("mode", ["gates", "match"])
def test_the_demo_script_sends_a_checked_example(mode):
    import importlib.util
    spec = importlib.util.spec_from_file_location("unity_demo_game", ROOT / "scripts" / "unity_demo_game.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fake = FakeUnity()
    assert module.main([mode], client=fake) == 0
    command, args = fake.sent[0]
    assert command == "build_game" and args["level"]["mode"] == mode
