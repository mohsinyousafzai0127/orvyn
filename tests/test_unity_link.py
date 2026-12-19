"""Tests for sending a Blender model into the Unity game. Both programs are replaced by fakes."""
import pytest

from src import approval, scene_tools, unity_link, unity_setup, web_studio
from src.blender import client as client_module
from src.config import ROOT_DIR
from src.game_tools import check_level

CAR = {"name": "car", "kind": "model", "location": [0, 0, 0], "size": [4, 1.8, 1.4], "parent": None}
GAME = [{"name": "OrvynGame", "location": [0, 0, 0], "size": [12, 40, 3]}, {"name": "Floor", "location": [0, 0, 0], "size": [12, 40, 0.2]},
        {"name": "Player", "location": [0, -17, 0], "size": [1, 1, 2]}, {"name": "goal_1", "location": [0, 17, 0], "size": [2.5, 2.5, 0]},
        {"name": "coin_1", "location": [0, 0, 1], "size": [0.6, 0.1, 0.6]}]


class FakeApp:
    def __init__(self, **replies):
        self.sent, self.replies = [], replies

    def send(self, command, **args):
        self.sent.append((command, args))
        reply = self.replies.get(command, {"ok": True, "result": f"did {command}."})
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        return reply

    def calls(self, command):
        return [args for name, args in self.sent if name == command]


def ok(result):
    return {"ok": True, "result": result}


def bad(error):
    return {"ok": False, "error": error}


@pytest.fixture
def apps(monkeypatch, tmp_path):
    pair = {"blender": FakeApp(list_objects=ok([CAR])), "unity": FakeApp(list_objects=ok(GAME), place_model=ok("Placed."))}
    monkeypatch.setattr(unity_link, "client_for", pair.get)
    monkeypatch.setattr(unity_setup, "client_for", pair.get)
    monkeypatch.setattr(scene_tools, "EXPORTS_DIR", tmp_path)
    approval.clear_approver()
    yield pair
    approval.clear_approver()


def send(**args):
    return unity_link.send_to_unity.invoke(args)


def test_the_model_becomes_the_player(apps, tmp_path):
    result = send()
    assert result.startswith("Placed. Press Play in Unity")
    (export,), (place,) = apps["blender"].calls("export_model"), apps["unity"].calls("place_model")
    assert export == {"path": str(tmp_path / "to_unity" / "car.fbx"), "name": "car", "embed": True}
    assert place["path"] == export["path"] and place["role"] == "player" and place["overwrite"] is False
    assert (tmp_path / "to_unity").is_dir() and not apps["unity"].calls("build_game")


def test_an_obstacle_gets_a_free_place_on_the_floor(apps):
    send(name="CAR", role="Obstacle", dangerous=False, move=3)
    (place,) = apps["unity"].calls("place_model")
    assert place["dangerous"] is False and place["move"] == 3 and place["width"] == pytest.approx(5.4)
    x, y = place["x"], place["y"]
    assert abs(x) + 2 <= 6 and -12 < y < 12
    assert abs(x) >= 2 + 0.3 or abs(y) >= 0.9 + 0.05      # not on top of the coin


def test_obstacles_are_spread_out():
    first = unity_link.free_spot(GAME, 2, 2)
    second = unity_link.free_spot(GAME + [{"name": "obstacle_car", "location": [*first, 0], "size": [2, 2, 2]}], 2, 2)
    assert max(abs(first[0] - second[0]), abs(first[1] - second[1])) >= 2
    tiles = [{"name": f"tile_{i}", "location": [i * 3, 0, 0], "size": [3, 3, 0.2]} for i in range(5)]
    assert unity_link.play_area(tiles) == (-1.5, 13.5, -1.5, 1.5)


def test_a_starter_game_is_built_when_unity_has_none(apps):
    apps["unity"].replies["place_model"] = [bad("NOGAME: There is no game."), ok("Placed.")]
    result = send()
    assert "starter game was built" in result
    (game,) = apps["unity"].calls("build_game")
    assert game["level"] == check_level(unity_link.STARTER_LEVEL)
    card = web_studio.GameCard()
    card.on_result("send_to_unity", result)
    assert card.data["title"] == "Model Run" and card.data["scene"] is True


def test_replacing_a_sent_model_needs_approval(apps):
    apps["unity"].replies["place_model"] = [bad("EXISTS: car.fbx already exists.")]
    assert "did not approve" in send()
    assert len(apps["unity"].calls("place_model")) == 1
    asked = []
    approval.set_approver(lambda text: asked.append(text) or True)
    apps["unity"].replies["place_model"] = [bad("EXISTS: car.fbx already exists."), ok("Placed.")]
    assert send().startswith("Placed.")
    assert "REPLACE the model 'car'" in asked[0] and apps["unity"].calls("place_model")[-1]["overwrite"] is True


def test_unity_is_checked_before_anything_is_exported(apps, monkeypatch):
    monkeypatch.setattr(unity_setup, "find_editor", lambda version="": ROOT_DIR / "Unity.exe")   # also without Unity
    apps["unity"].replies["ping"] = bad("Unity is not connected.")
    assert send() == unity_setup.ASK_FOLDER      # no folder window here, so Orvyn asks for the folder in the chat
    assert not apps["blender"].calls("export_model")
    apps["blender"].replies["list_objects"] = bad("Blender is not connected.")
    assert send() == "ERROR: Blender is not connected."


def test_wrong_role_name_or_empty_scene(apps):
    assert "role must be" in send(role="boss")
    assert "no object called 'tree'" in send(name="tree")
    apps["blender"].replies["list_objects"] = ok([CAR, {**CAR, "name": "tree"}])
    assert "Say which model to send: car, tree" in send()
    apps["blender"].replies["list_objects"] = ok([{**CAR, "kind": "light"}])
    assert "empty" in send()


def test_old_bridges_are_explained(apps):
    apps["unity"].replies["place_model"] = bad("Unknown command 'place_model' in Unity.")
    assert "Editor and GameKit folders" in send()
    apps["blender"].replies["export_model"] = bad("Wrong arguments for export_model: ... 'embed'")
    assert "older version of the Orvyn Bridge add-on" in send()


@pytest.mark.parametrize("app", ["blender", "unity"])
def test_both_apps_are_reached_from_either_mode(monkeypatch, app):
    monkeypatch.setenv("ORVYN_3D_APP", app)
    monkeypatch.setattr(client_module, "get_client", lambda: "shared")
    other = "unity" if app == "blender" else "blender"
    assert unity_link.client_for(app) == "shared"
    assert unity_link.client_for(other).app_name.lower() == other


def test_the_button_and_the_csharp_side_match():
    assert web_studio.action_label("send_to_unity", {"name": "car", "role": "player"}) == "Send to Unity: car as player"
    editor = ROOT_DIR / "unity_bridge" / "Editor"
    commands = (editor / "OrvynCommands.cs").read_text(encoding="utf-8")
    line = next(row for row in commands.splitlines() if '{ "place_model",' in row)
    for key in ("path", "name", "role", "overwrite", "turn", *unity_link.PLAYER_SIZE, "x", "y", "dangerous", "move"):
        assert f'"{key}"' in line
    models = (editor / "OrvynModels.cs").read_text(encoding="utf-8")
    assert '$"EXISTS:' in models and '"NOGAME:' in models
