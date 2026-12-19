"""Tests for rebuilding a picture as a 3D scene. Gemini and Blender are replaced by fakes."""
import json

import pytest

from src import approval, picture_tools, scene_tools
from src.blender import client as client_module

PLAN = {"title": "A small <b>yard</b>", "objects": [
    {"name": "House", "at": [0, 1, 0], "turn": 90, "parts": [
        {"name": "walls", "shape": "cube", "size": [4, 3, 2.5], "at": [0, 0, 0], "color": "#ffffff"},
        {"name": "top", "shape": "roof", "size": [4.4, 3.4, 1.2], "at": [0, 0], "bottom": 2.5, "axis": "y", "color": "#ff0000"}]},
    {"name": "car", "at": [5, 0, 0], "parts": [
        {"name": "wheel", "shape": "cylinder", "size": [0.6, 0.2, 0.6], "at": [0, 0, 0], "axis": "y", "color": "black"},
        {"name": "wheel", "shape": "cylinder", "size": [0.6, 0.2, 0.6], "at": [1, 0, 0], "axis": "y"}]}]}


class FakeBlender:
    def __init__(self, objects=()):
        self.sent, self.objects, self.bad = [], list(objects), ()

    def send(self, command, **args):
        self.sent.append((command, args))
        if command == "list_objects":
            return {"ok": True, "result": self.objects}
        if command == "run_script" and any(f'group("{name}"' in args["code"] for name in self.bad):
            return {"ok": False, "error": "It broke."}
        return {"ok": True, "result": "done"}

    def scripts(self):
        return [args["code"] for command, args in self.sent if command == "run_script"]


@pytest.fixture
def blender(monkeypatch):
    original, fake = client_module.get_client(), FakeBlender()
    client_module.set_client(fake)
    monkeypatch.delenv("ORVYN_3D_APP", raising=False)
    monkeypatch.setattr(picture_tools, "ask_for_plan", lambda url, wish: json.dumps(PLAN))
    picture_tools.set_picture("data:image/png;base64,AAAA")
    asked = []
    approval.set_approver(lambda text: asked.append(text) or True)
    fake.asked = asked
    yield fake
    approval.clear_approver()
    picture_tools.set_picture("")
    client_module.set_client(original)


def build(wish=""):
    return picture_tools.build_from_picture.invoke({"wish": wish})


# ---------- building ----------
def test_one_approval_then_every_object_is_built(blender):
    result = build()
    assert result == "Built A small byardb from the picture: house, car."
    (question,) = blender.asked
    assert "BUILD 2 objects (4 parts)" in question and "house, car" in question
    assert len(blender.scripts()) == 2


def test_the_scripts_pass_the_addons_own_safety_check(blender):
    build()
    for code in blender.scripts():
        assert scene_tools.check_script(code) == []


def test_parts_stand_on_their_bottom_and_lie_down_correctly(blender):
    build()
    house, car = blender.scripts()
    assert '"cube", (4.0, 3.0, 2.5), (0.0, 0.0, 1.25)' in house          # centre = bottom + half the height
    assert '"roof", (3.4, 4.4, 1.2), (0.0, 0.0, 3.1), rotation=(0, 0, 90)' in house   # ridge along y
    assert "math.radians(90.0)" in house
    assert '"cylinder", (0.6, 0.6, 0.2), (0.0, 0.0, 0.3), rotation=(90, 0, 0)' in car  # a wheel
    assert '"car_wheel"' in car and '"car_wheel_2"' in car


@pytest.mark.parametrize("approver", [None, lambda text: False])
def test_nothing_is_built_without_a_yes(blender, approver):
    approval.clear_approver()
    if approver:
        approval.set_approver(approver)
    assert "did not approve" in build()
    assert blender.scripts() == []


def test_it_needs_a_picture_blender_and_blender_mode(blender, monkeypatch):
    monkeypatch.setattr(picture_tools, "ask_for_plan", lambda *a: pytest.fail("Gemini was asked for nothing"))
    blender.send = lambda command, **args: {"ok": False, "error": "Blender is not connected."}
    assert build() == "ERROR: Blender is not connected."
    picture_tools.set_picture("")
    assert "No picture is attached" in build()
    monkeypatch.setenv("ORVYN_3D_APP", "unity")
    assert "only works in Blender" in build()


def test_existing_objects_keep_their_name_and_place(blender):
    blender.objects = [{"name": "house", "kind": "model", "location": [10, 0, 0], "size": [2, 2, 2], "parent": None}]
    assert "house_2, car" in build()
    house, car = blender.scripts()
    assert 'group("house_2", location=(15.2, ' in house     # 11 (right side) + 2 (gap) + 2.2 (half the roof)
    assert 'group("car", location=(20.2, ' in car


def test_a_second_try_replaces_only_the_first_try(blender, monkeypatch):
    build()
    blender.objects = [{"name": n, "kind": "model", "location": [0, 0, 0], "size": [1, 1, 1], "parent": None}
                       for n in ("house", "car")]
    blender.sent.clear()
    monkeypatch.setattr(picture_tools, "ask_for_plan", lambda url, wish: json.dumps({"objects": PLAN["objects"][:1]}))
    assert "house" in build("without the car")
    assert "replaces the first try" in blender.asked[-1]
    assert ("delete_object", {"name": "car"}) in blender.sent and 'group("house", location=(0.0, ' in blender.scripts()[0]


def test_failed_objects_are_reported(blender):
    blender.bad = ("car",)
    assert "Built" in build() and "car (It broke.)" in build()
    blender.bad = ("car", "house")
    assert build().startswith("ERROR: Nothing could be built")


def test_a_broken_answer_is_asked_once_more(blender, monkeypatch):
    answers = ["sorry, no", f"```json\n{json.dumps(PLAN)}\n```"]
    monkeypatch.setattr(picture_tools, "ask_for_plan", lambda *a: answers.pop(0))
    assert build().startswith("Built")
    monkeypatch.setattr(picture_tools, "ask_for_plan", lambda *a: "[]")
    assert "No objects were recognised" in build()


def test_ai_errors_become_a_readable_message(blender, monkeypatch):
    def fail(*args):
        raise TimeoutError("504")
    monkeypatch.setattr(picture_tools, "ask_for_plan", fail)
    assert build().startswith("ERROR: ") and blender.scripts() == []


# ---------- the plan from the AI is not trusted ----------
def test_hostile_and_wrong_values_never_reach_the_script():
    plan = picture_tools.check_plan(json.dumps({"objects": [
        {"name": 'x"); import os #', "at": ["1", 2], "bottom": "up", "turn": "9", "parts": [
            {"name": '")\nimport os', "shape": "cube", "size": [1, 1, 1], "color": "__import__", "at": [1e9, 0, 0]},
            {"shape": "cube", "size": [1, 1]}, {"shape": "torus", "size": [1, 1, 1]}, "text", {"size": None}]},
        {"name": "empty", "parts": []}, 5]}))
    (obj,) = plan["objects"]
    assert obj["name"] == "x_import_os" and obj["at"] == (0.0, 0.0, 0.0) and len(obj["parts"]) == 1
    code = picture_tools.plan_script(obj)
    assert code.count("\n") == 1 and "(200.0, 0.0, 0.5)" in code
    assert scene_tools.check_script(code) == []


def plan_parts(*parts):
    (obj,) = picture_tools.check_plan(json.dumps({"objects": [{"name": "thing", "parts": list(parts)}]}))["objects"]
    return {part["name"]: part["at"] for part in obj["parts"]}


def test_wheels_in_the_middle_go_to_both_sides():
    body = {"name": "body", "shape": "cube", "size": [4, 1.8, 0.6], "at": [0, 0, 0.3]}
    wheel = {"name": "wheel", "shape": "cylinder", "axis": "y", "size": [0.6, 0.2, 0.6], "at": [1.2, 0, 0]}
    assert plan_parts(body, wheel) == {"body": (0, 0, 0.3), "wheel": (1.2, -0.9, 0), "wheel_b": (1.2, 0.9, 0)}
    both = [{**wheel, "at": [1.2, side, 0]} for side in (-0.9, 0.9)]
    assert len(plan_parts(body, *both)) == 3                              # already right: nothing is added
    assert len(plan_parts({**body, "size": [1, 0.1, 0.6]}, wheel)) == 2   # a bicycle


def test_floating_parts_are_lowered():
    trunk = {"name": "trunk", "shape": "cylinder", "size": [0.3, 0.3, 1.4], "at": [0, 0, 0]}
    leaves = {"name": "leaves", "shape": "sphere", "size": [1, 1, 1], "at": [0, 0, 1.6]}
    assert plan_parts(trunk, leaves)["leaves"][2] == pytest.approx(1.35)
    assert plan_parts(trunk, {**leaves, "at": [0, 0, 1.2]})["leaves"][2] == 1.2
    assert plan_parts({**leaves, "at": [0, 0, 2]})["leaves"][2] == 2      # a lamp or clock may hang alone


def test_the_biggest_plan_fits_the_addons_script_limits():
    part = {"name": "p" * 60, "shape": "cylinder", "axis": "x", "size": [1.2345] * 3, "at": [123.456] * 3, "color": "#123456"}
    plan = picture_tools.check_plan(json.dumps({"objects": [{"name": "n" * 60, "turn": 45.678, "parts": [part] * 90}] * 40}))
    assert len(plan["objects"]) <= picture_tools.MAX_OBJECTS
    assert sum(len(o["parts"]) for o in plan["objects"]) == picture_tools.MAX_PARTS
    for obj in plan["objects"]:
        assert scene_tools.check_script(picture_tools.plan_script(obj)) == []
        assert all(len(f"{obj['name']}_{part['name']}") <= 60 for part in obj["parts"])
