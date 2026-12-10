"""Tests for the 3D scene tools (src/scene_tools.py). No Blender, no API key.

A FakeScene client replaces the socket client and records every command, so we can check exactly
what Orvyn would send to Blender. The last tests drive the REAL agent graph with a scripted model.
"""
import socket

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from src import scene_tools, tools
from src.agent import Orvyn
from src.blender import client as client_module
from src.blender.client import SceneClient


class FakeScene:
    """Pretends to be Blender. Records commands and answers like the add-on would."""

    def __init__(self, objects=None, fail_with=None):
        self.sent = []
        self.objects = objects or []
        self.fail_with = fail_with

    def send(self, command, **args):
        self.sent.append((command, args))
        if self.fail_with:
            return {"ok": False, "error": self.fail_with}
        if command == "list_objects":
            return {"ok": True, "result": self.objects}
        return {"ok": True, "result": f"did {command}"}


@pytest.fixture
def scene():
    """Install a FakeScene as the shared client, and put the real one back afterwards."""
    original = client_module.get_client()
    fake = FakeScene()
    client_module.set_client(fake)
    yield fake
    client_module.set_client(original)


# ---------- colours ----------
@pytest.mark.parametrize("text, expected", [
    ("red", (0.8, 0.05, 0.05)), ("  Light Blue ", (0.4, 0.7, 1.0)), ("#ff8000", (1.0, 0.502, 0.0)),
    ("00ff00", (0.0, 1.0, 0.0)), ("rainbow", None), ("#12345", None), ("#gg0000", None), ("", None),
])
def test_parse_color(text, expected):
    assert scene_tools.parse_color(text) == expected


def test_set_color_sends_rgb_numbers(scene):
    assert scene_tools.set_color.invoke({"name": "lamp", "color": "yellow"}) == "did set_color"
    assert scene.sent == [("set_color", {"name": "lamp", "r": 1.0, "g": 0.85, "b": 0.0})]


def test_unknown_colour_is_refused_without_sending(scene):
    result = scene_tools.set_color.invoke({"name": "lamp", "color": "rainbow"})
    assert result.startswith("ERROR:") and "Known colours" in result
    assert scene.sent == []


# ---------- each tool sends exactly one allowlisted command ----------
def test_add_object_sends_all_arguments(scene):
    scene_tools.add_object.invoke({"kind": "sphere", "name": "ball", "z": 1.0, "size": 0.5})
    assert scene.sent == [("add_object", {"kind": "sphere", "name": "ball", "x": 0.0, "y": 0.0, "z": 1.0, "size": 0.5})]


@pytest.mark.parametrize("tool, args, command", [
    (scene_tools.move_object, {"name": "box", "x": 1, "y": 2, "z": 0}, "move_object"),
    (scene_tools.rotate_object, {"name": "box", "z": 90}, "rotate_object"),
    (scene_tools.scale_object, {"name": "box", "factor": 2}, "scale_object"),
])
def test_transform_tools(scene, tool, args, command):
    assert tool.invoke(args) == f"did {command}"
    assert scene.sent[0][0] == command and scene.sent[0][1]["name"] == "box"


def test_blender_error_becomes_error_text(scene):
    scene.fail_with = "There is no object called 'ghost'."
    result = scene_tools.move_object.invoke({"name": "ghost", "x": 0, "y": 0, "z": 0})
    assert result == "ERROR: There is no object called 'ghost'."


def test_list_objects_is_readable(scene):
    scene.objects = [{"name": "table", "kind": "cube", "location": [0, 0, 0], "size": [2, 1, 0.8], "top": 0.8}]
    result = scene_tools.list_objects.invoke({})
    assert result == "Objects in the scene: table (cube) at x=0 y=0 z=0, size 2 x 1 x 0.8 m, top at z=0.8"


def test_empty_scene(scene):
    assert scene_tools.list_objects.invoke({}) == "The scene is empty."


def test_blender_not_running_gives_error_text():
    """The real client, pointed at a port where nothing listens."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    original = client_module.get_client()
    client_module.set_client(SceneClient(port=port))
    try:
        result = scene_tools.add_object.invoke({"kind": "cube", "name": "box"})
    finally:
        client_module.set_client(original)
    assert result.startswith("ERROR: Blender is not connected")


def test_scene_tools_are_registered_with_the_agent():
    names = {t.name for t in tools.TOOLS}
    assert {t.name for t in scene_tools.SCENE_TOOLS} <= names
    assert "open_app" in names and "get_weather" in names  # old tools are kept


# ---------- the real agent graph, a scripted model and the fake scene ----------
class FakeToolModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def make_orvyn(*scripted):
    agent = create_agent(model=FakeToolModel(messages=iter(scripted)), tools=tools.TOOLS, system_prompt="test")
    return Orvyn(agent=agent, retry_delay=0)


def call(name, args, call_id):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def test_add_then_colour_is_traced_step_by_step(scene):
    orvyn = make_orvyn(
        call("add_object", {"kind": "cube", "name": "box"}, "c1"),
        call("set_color", {"name": "box", "color": "red"}, "c2"),
        AIMessage(content="Added a red box."),
    )
    events = []
    reply = orvyn.ask("add a box and make it red", on_step=events.append)
    assert reply == "Added a red box."
    assert [(e["type"], e["name"]) for e in events] == [
        ("tool_call", "add_object"), ("tool_result", "add_object"),
        ("tool_call", "set_color"), ("tool_result", "set_color"),
    ]
    assert [command for command, _ in scene.sent] == ["add_object", "set_color"]
    assert orvyn.last_tool_calls == ["add_object", "set_color"]


def test_two_tool_calls_in_one_step_both_reach_blender(scene):
    both = AIMessage(content="", tool_calls=[
        {"name": "add_object", "args": {"kind": "cube", "name": "table"}, "id": "c1"},
        {"name": "add_object", "args": {"kind": "sphere", "name": "ball", "z": 1}, "id": "c2"},
    ])
    orvyn = make_orvyn(both, AIMessage(content="Done."))
    orvyn.ask("add a table and a ball")
    assert sorted(args["name"] for _, args in scene.sent) == ["ball", "table"]


def test_failed_scene_command_is_shown_as_an_error_step(scene):
    scene.fail_with = "Blender is not connected. Open Blender and check that the Orvyn tab says 'Listening'."
    orvyn = make_orvyn(call("add_object", {"kind": "cube", "name": "box"}, "c1"),
                       AIMessage(content="Blender is not connected."))
    events = []
    orvyn.ask("add a box", on_step=events.append)
    assert events[1]["content"].startswith("ERROR: Blender is not connected")
