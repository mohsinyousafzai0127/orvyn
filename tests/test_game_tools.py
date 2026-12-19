"""Tests for make_game: checking the AI's level plan before Unity builds the game. Unity is NOT needed."""
import json
import re
from pathlib import Path

import pytest

from src import approval, config, game_tools, unity_setup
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


def test_make_game_also_works_from_blender_mode(monkeypatch):
    monkeypatch.setenv("ORVYN_3D_APP", "blender")
    sent = []

    class Unity:
        def send(self, command, **args):
            sent.append(command)
            return {"ok": True, "result": "Built it."}
    monkeypatch.setattr(unity_setup, "client_for", lambda app: Unity() if app == "unity" else None)
    assert game_tools.make_game.invoke({"level_json": json.dumps(gates_plan())}) == "Built it."
    assert sent == ["build_game"]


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


# ---------- the Windows .exe (build_game_exe / play_game) ----------
class FakeBuilder:
    """Answers build_exe once, then each build_status from a list (None = Unity too busy to answer)."""

    def __init__(self, statuses, start_reply=None):
        self.statuses = list(statuses)
        self.start_reply = start_reply or {"ok": True, "result": "Building..."}
        self.sent = []

    def send(self, command, **args):
        self.sent.append((command, args))
        if command == "build_exe":
            return self.start_reply
        status = self.statuses.pop(0) if self.statuses else {"state": "building"}
        if status is None:
            return {"ok": False, "error": "Unity did not answer."}
        return {"ok": True, "result": status}


@pytest.fixture
def builder(monkeypatch, tmp_path):
    """Unity mode, a temporary games folder, no real waiting, and approval answered 'yes'."""
    monkeypatch.setenv("ORVYN_3D_APP", "unity")
    monkeypatch.setattr(game_tools, "GAMES_DIR", tmp_path / "games")
    clock = {"now": 0.0}
    monkeypatch.setattr(game_tools.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(game_tools.time, "sleep", lambda s: clock.__setitem__("now", clock["now"] + s))
    original = client_module.get_client()
    asked = []
    approval.set_approver(lambda text: asked.append(text) or True)

    def use(statuses, **kw):
        fake = FakeBuilder(statuses, **kw)
        client_module.set_client(fake)
        return fake

    use.asked = asked
    use.games = tmp_path / "games"
    yield use
    client_module.set_client(original)
    approval.clear_approver()


def build(name="chameleon_gate", title="Chameleon Gate"):
    return game_tools.build_game_exe.invoke({"name": name, "title": title})


def test_game_exe_path_is_inside_the_games_folder(builder):
    path = game_tools.game_exe_path("Chameleon Gate")
    assert path == (builder.games / "Chameleon_Gate" / "Chameleon_Gate.exe").resolve()
    assert game_tools.game_exe_path("match.exe").name == "match.exe"
    for bad in ("", "../evil", "C:\\Windows\\x", "a/b"):
        with pytest.raises(ValueError):
            game_tools.game_exe_path(bad)


def test_build_waits_until_unity_says_done(builder):
    fake = builder([{"state": "building"}, None, {"state": "done", "message": "Built in 40 s."}])
    result = build()
    assert result.startswith("Built in 40 s.") and "games/chameleon_gate/chameleon_gate.exe" in result
    command, args = fake.sent[0]
    assert command == "build_exe" and args["title"] == "Chameleon Gate"
    assert args["path"].endswith("chameleon_gate.exe")
    assert [c for c, _ in fake.sent[1:]] == ["build_status"] * 3


def test_build_failure_is_reported(builder):
    builder([{"state": "failed", "message": "Build failed: Windows Build Support is not installed."}])
    assert build() == "ERROR: Build failed: Windows Build Support is not installed."


def test_build_start_error_stops_at_once(builder):
    fake = builder([], start_reply={"ok": False, "error": "There is no game in the scene. Use make_game first."})
    assert build().startswith("ERROR: There is no game") and len(fake.sent) == 1


def test_silent_unity_with_the_file_present_counts_as_finished(builder):
    exe = builder.games / "chameleon_gate" / "chameleon_gate.exe"
    builder([None] * 100)
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    builder.asked.clear()
    approval.set_approver(lambda text: True)
    assert "seems to have finished" in build()


def test_silent_unity_without_a_file_times_out(builder):
    builder([None] * 100)
    assert build().startswith("ERROR: The build did not finish in time")


def test_replacing_a_build_needs_approval(builder):
    exe = builder.games / "chameleon_gate" / "chameleon_gate.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    fake = builder([{"state": "done", "message": "Built."}])
    approval.set_approver(lambda text: False)
    assert "did not approve" in build() and fake.sent == []


def test_build_game_exe_also_works_from_blender_mode(builder, monkeypatch):
    fake = builder([{"state": "done", "message": "Built."}])
    monkeypatch.setenv("ORVYN_3D_APP", "blender")
    monkeypatch.setattr(game_tools, "client_for", {"unity": fake}.get)
    assert "Built." in build()


def test_play_game_starts_only_built_games(builder, monkeypatch):
    started = []
    monkeypatch.setattr(game_tools, "_launch", started.append)
    result = game_tools.play_game.invoke({"name": "match"})
    assert result.startswith("ERROR: There is no built game called 'match'") and "none yet" in result
    exe = builder.games / "match" / "match.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    assert game_tools.play_game.invoke({"name": "match"}).startswith("Started games/match/match.exe")
    assert started == [exe.resolve()]
    assert game_tools.play_game.invoke({"name": "..\\x"}).startswith("ERROR:")


def test_unity_knows_build_exe_and_build_status():
    commands = (ROOT / "unity_bridge" / "Editor" / "OrvynCommands.cs").read_text(encoding="utf-8")
    assert '{ "build_exe",' in commands and '{ "build_status",' in commands
    builder_cs = (ROOT / "unity_bridge" / "Editor" / "OrvynExeBuilder.cs").read_text(encoding="utf-8")
    assert "BuildPipeline.BuildPlayer" in builder_cs and "EditorApplication.update += next" in builder_cs and "delayCall +=" not in builder_cs


def test_the_prompt_asks_for_an_exe_after_make_game():
    assert "build_game_exe" in config.UNITY_NOTE and "play_game" in config.UNITY_NOTE


def test_the_demo_script_can_also_build_the_exe(builder, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("unity_demo_game", ROOT / "scripts" / "unity_demo_game.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fake = FakeBuilder([{"state": "done", "message": "Built."}])
    fake.start_reply = {"ok": True, "result": "Building..."}
    original_send = fake.send
    fake.send = lambda command, **args: ({"ok": True, "result": "Built the game."} if command == "build_game"
                                         else original_send(command, **args))
    assert module.main(["gates", "--exe"], client=fake) == 0
    assert [c for c, _ in fake.sent] == ["build_exe", "build_status"]
    assert fake.sent[0][1]["path"].endswith("Chameleon_Gate.exe")
