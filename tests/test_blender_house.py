"""Tests for building houses (add_house, add_box and groups). Blender is NOT needed.

The house plan (where every wall, door and window goes) is plain Python, so we can check it with
normal maths. The argument checks run before any bpy code. The Orvyn tools are tested against a
FakeScene that pretends to be Blender.
"""
import importlib.util
from pathlib import Path

import pytest

from src import approval, scene_tools
from src.blender import client as client_module

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("orvyn_bridge_house", ROOT / "blender_addon" / "orvyn_bridge.py")
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)


# ---------- wall_pieces: cutting holes in one wall ----------
def test_a_wall_without_openings_is_one_piece():
    assert bridge.wall_pieces(5, 2.8, []) == [(0.0, 5, 0.0, 2.8)]


def test_a_door_leaves_a_gap_down_to_the_floor():
    pieces = bridge.wall_pieces(4, 2.8, [(2, 1, 0.0, 2.1)])
    assert (0.0, 1.5, 0.0, 2.8) in pieces          # wall left of the door
    assert (2.5, 4, 0.0, 2.8) in pieces            # wall right of the door
    assert (1.5, 2.5, 2.1, 2.8) in pieces          # the piece above the door
    assert not any(a == 1.5 and z0 == 0.0 and z1 <= 2.1 for a, b, z0, z1 in pieces)  # nothing in the doorway


def test_a_window_has_wall_below_and_above():
    pieces = bridge.wall_pieces(4, 2.8, [(2, 1.2, 0.9, 2.1)])
    assert (1.4, 2.6, 0.0, 0.9) in pieces          # below the window
    assert (1.4, 2.6, 2.1, 2.8) in pieces          # above the window
    assert len(pieces) == 4


# ---------- house_plan: the whole house ----------
def _inside(point, box):
    px, py, pz = point
    sx, sy, sz, x, y, z = box
    return abs(px - x) < sx / 2 and abs(py - y) < sy / 2 and z < pz < z + sz


@pytest.mark.parametrize("rooms, width", [(1, 4), (2, 8), (3, 9), (6, 12)])
def test_rooms_are_evenly_spaced_and_centred(rooms, width):
    plan = bridge.house_plan(rooms, width, 6, 2.8)
    xs = [x for x, _ in plan["rooms"]]
    assert len(xs) == rooms
    assert sum(xs) == pytest.approx(0, abs=1e-6)                       # centred on the house origin
    gaps = {round(b - a, 3) for a, b in zip(xs, xs[1:])}
    assert gaps <= {round(width / rooms, 3)}


@pytest.mark.parametrize("rooms, width, depth", [(1, 4, 4), (3, 9, 6), (6, 12, 8)])
def test_every_box_stays_inside_the_footprint(rooms, width, depth):
    plan = bridge.house_plan(rooms, width, depth, 2.8)
    for sx, sy, sz, x, y, z in plan["floor"] + plan["walls"]:
        assert sx > 0 and sy > 0 and sz > 0
        assert abs(x) + sx / 2 <= width / 2 + 1e-6
        assert abs(y) + sy / 2 <= depth / 2 + 1e-6
        assert z >= 0


def test_the_front_door_is_open_and_room_2_is_reachable():
    plan = bridge.house_plan(3, 9, 6, 2.8)
    room1_x = plan["rooms"][0][0]
    front_door = (room1_x, -3 + 0.1, 1.0)                 # 1 m up, in the middle of the front wall
    assert not any(_inside(front_door, box) for box in plan["walls"])
    inner_door = (room1_x + 1.5, 0.0, 1.0)                # the wall between room 1 and room 2
    assert not any(_inside(inner_door, box) for box in plan["walls"])
    solid_wall = (room1_x + 1.5, 1.5, 1.0)                # same inner wall, away from the door
    assert any(_inside(solid_wall, box) for box in plan["walls"])


def test_the_roof_overhangs_and_sits_on_the_walls():
    plan = bridge.house_plan(2, 8, 6, 2.8)
    roof = plan["roof"]
    assert roof["x0"] < -4 and roof["x1"] > 4 and roof["y0"] < -3 and roof["y1"] > 3
    assert roof["z"] == pytest.approx(plan["floor_top"] + 2.8)
    assert roof["ridge"] > 0


@pytest.mark.parametrize("args, message", [
    ({"rooms": 7}, "rooms must be between 1 and 6"),
    ({"rooms": 4, "width": 6}, "at least 8 m wide"),
    ({"wall_height": 2}, "wall_height must be between"),
    ({"width": "big"}, "width must be a number"),
])
def test_bad_house_arguments_are_refused_before_blender(args, message):
    reply = bridge.run_request({"command": "add_house", "args": args})
    assert reply["ok"] is False and message in reply["error"]


def test_bad_box_sizes_are_refused_before_blender():
    reply = bridge.run_request({"command": "add_box", "args": {"name": "bed", "width": 0, "depth": 2, "height": 0.5}})
    assert reply["ok"] is False and "width must be between" in reply["error"]


# ---------- the Orvyn tools ----------
class FakeScene:
    """Pretends to be Blender with a house (a group with 3 parts) and a lamp."""

    def __init__(self):
        self.objects = [{"name": "house", "kind": "house", "parent": None},
                        {"name": "house_floor", "kind": "part", "parent": "house"},
                        {"name": "house_walls", "kind": "part", "parent": "house"},
                        {"name": "house_roof", "kind": "part", "parent": "house"},
                        {"name": "lamp", "kind": "lamp", "parent": None}]
        self.sent = []

    def send(self, command, **args):
        self.sent.append((command, args))
        if command == "list_objects":
            return {"ok": True, "result": [dict(o, location=[0, 0, 0], size=[1, 1, 1], top=1) for o in self.objects]}
        return {"ok": True, "result": f"did {command}"}


@pytest.fixture
def scene():
    original = client_module.get_client()
    fake = FakeScene()
    client_module.set_client(fake)
    approval.clear_approver()
    yield fake
    approval.clear_approver()
    client_module.set_client(original)


def test_add_house_sends_every_setting(scene):
    result = scene_tools.add_house.invoke({"name": "cottage", "rooms": 3, "width": 9, "roof": False})
    assert result == "did add_house"
    command, args = scene.sent[-1]
    assert command == "add_house"
    assert args == {"name": "cottage", "rooms": 3, "width": 9.0, "depth": 6.0, "wall_height": 2.8,
                    "x": 0.0, "y": 0.0, "z": 0.0, "roof": False}


def test_add_box_sends_parent_only_when_given(scene):
    scene_tools.add_box.invoke({"name": "bed", "width": 1.6, "depth": 2, "height": 0.5})
    assert "parent" not in scene.sent[-1][1]
    scene_tools.add_box.invoke({"name": "bed", "width": 1.6, "depth": 2, "height": 0.5, "parent": "house"})
    assert scene.sent[-1][1]["parent"] == "house"


def test_list_objects_shows_which_group_a_part_belongs_to(scene):
    text = scene_tools.list_objects.invoke({})
    assert "house_roof (part, part of house)" in text
    assert "lamp (lamp) at" in text


def test_deleting_a_house_names_its_parts_in_the_approval_question(scene):
    asked = []
    approval.set_approver(lambda description: asked.append(description) or True)
    scene_tools.delete_object.invoke({"name": "house"})
    assert "together with its 3 parts" in asked[0] and "house_roof" in asked[0]
    assert scene.sent[-1] == ("delete_object", {"name": "house"})


def test_deleting_a_house_without_approval_deletes_nothing(scene):
    approval.set_approver(lambda description: False)
    result = scene_tools.delete_object.invoke({"name": "house"})
    assert result.startswith("ERROR:")
    assert "delete_object" not in [command for command, _ in scene.sent]


def test_deleting_one_part_asks_about_that_part_only(scene):
    asked = []
    approval.set_approver(lambda description: asked.append(description) or True)
    scene_tools.delete_object.invoke({"name": "house_roof"})
    assert "together with" not in asked[0] and "'house_roof'" in asked[0]
