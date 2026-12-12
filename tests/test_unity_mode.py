"""Tests for Unity mode (ORVYN_3D_APP=unity). Unity is NOT needed.

The Unity bridge (unity_bridge/Editor/*.cs) speaks the same JSON protocol as Blender, so on the Orvyn
side only a few things change: the port and name, the prompt note, the banner, the Blender-only tools,
and how scenes are saved. A FakeUnity stands in for the Unity Editor.
"""
import io
import socket

import pytest
from rich.console import Console

from src import approval, config, scene_tools, tools
from src.blender import client as client_module
from src.ui import ConsoleUI

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def unity(monkeypatch):
    monkeypatch.setenv("ORVYN_3D_APP", "unity")
    original = client_module.get_client()
    approval.clear_approver()
    yield monkeypatch
    approval.clear_approver()
    client_module.set_client(original)


class FakeUnity:
    def __init__(self, existing_scenes=()):
        self.scenes = set(existing_scenes)
        self.sent = []

    def send(self, command, **args):
        self.sent.append((command, args))
        if command == "save_scene":
            if args["name"] in self.scenes and not args.get("overwrite"):
                return {"ok": False, "error": f"EXISTS: Assets/Scenes/{args['name']}.unity already exists."}
            self.scenes.add(args["name"])
            return {"ok": True, "result": f"Saved a copy of the scene as Assets/Scenes/{args['name']}.unity."}
        return {"ok": True, "result": f"did {command}"}


# ---------- choosing the app ----------
@pytest.mark.parametrize("value, app", [("unity", "unity"), (" Unity ", "unity"), ("blender", "blender"),
                                        ("maya", "blender"), ("", "blender")])
def test_the_3d_app_setting(monkeypatch, value, app):
    monkeypatch.setenv("ORVYN_3D_APP", value)
    assert config.get_3d_app() == app == client_module.get_app()


def test_unity_uses_port_9877_and_says_unity_when_not_connected(unity):
    with socket.socket() as probe:          # find a port where nothing is listening
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    unity.setenv("ORVYN_UNITY_PORT", str(free_port))
    client_module.set_client(None)
    client = client_module.get_client()
    assert client.port == free_port and client.app_name == "Unity"
    reply = client.send("ping")
    assert reply["ok"] is False and "Unity is not connected" in reply["error"] and "Console" in reply["error"]
    unity.delenv("ORVYN_UNITY_PORT")
    client_module.set_client(None)
    assert client_module.get_client().port == 9877


# ---------- prompt and banner ----------
def test_the_prompt_gets_the_unity_note_only_in_unity_mode(unity):
    assert "Current 3D app: UNITY" in config.load_system_prompt()
    unity.setenv("ORVYN_3D_APP", "blender")
    assert "Current 3D app: UNITY" not in config.load_system_prompt()


def test_the_banner_names_the_target(unity):
    out = io.StringIO()
    ConsoleUI(console=Console(file=out, width=120, force_terminal=False)).banner("gemini-test", "v3", tools.TOOLS)
    assert "3D modelling in Unity" in out.getvalue() and "Target: Unity" in out.getvalue()


# ---------- Blender-only tools ----------
@pytest.mark.parametrize("tool, args", [
    (scene_tools.add_house, {"rooms": 2}),
    (scene_tools.run_blender_script, {"code": "import bpy", "purpose": "a car"}),
    (scene_tools.export_model, {"filename": "car"}),
])
def test_blender_only_tools_refuse_in_unity_without_sending(unity, tool, args):
    fake = FakeUnity()
    client_module.set_client(fake)
    asked = []
    approval.set_approver(lambda description: asked.append(description) or True)
    result = tool.invoke(args)
    assert result.startswith("ERROR:") and "only works in Blender" in result
    assert fake.sent == [] and asked == []


def test_normal_tools_are_sent_to_unity_unchanged(unity):
    fake = FakeUnity()
    client_module.set_client(fake)
    scene_tools.add_object.invoke({"kind": "cube", "name": "box", "x": 1, "y": 2, "z": 0.5})
    scene_tools.add_box.invoke({"name": "wall", "width": 4, "depth": 0.2, "height": 2.5})
    assert fake.sent == [
        ("add_object", {"kind": "cube", "name": "box", "x": 1.0, "y": 2.0, "z": 0.5, "size": 1.0}),
        ("add_box", {"name": "wall", "width": 4.0, "depth": 0.2, "height": 2.5, "x": 0.0, "y": 0.0, "z": 0.0}),
    ]


# ---------- saving a Unity scene ----------
def test_a_new_unity_scene_is_saved_without_asking(unity):
    fake = FakeUnity()
    client_module.set_client(fake)
    result = scene_tools.save_scene.invoke({"filename": "level1.unity"})
    assert result == "Saved a copy of the scene as Assets/Scenes/level1.unity."
    assert fake.sent == [("save_scene", {"name": "level1"})]


def test_overwriting_a_unity_scene_needs_approval(unity):
    fake = FakeUnity(existing_scenes={"level1"})
    client_module.set_client(fake)
    asked = []
    approval.set_approver(lambda description: asked.append(description) or True)
    result = scene_tools.save_scene.invoke({"filename": "level1"})
    assert "OVERWRITE the Unity scene Assets/Scenes/level1.unity" in asked[0]
    assert result.startswith("Saved") and fake.sent[-1] == ("save_scene", {"name": "level1", "overwrite": True})


def test_a_refused_overwrite_saves_nothing(unity):
    fake = FakeUnity(existing_scenes={"level1"})
    client_module.set_client(fake)
    approval.set_approver(lambda description: False)
    assert scene_tools.save_scene.invoke({"filename": "level1"}).startswith("ERROR:")
    assert all(not args.get("overwrite") for _, args in fake.sent)


@pytest.mark.parametrize("name", ["../evil", "C:/x", ""])
def test_bad_unity_scene_names_are_refused(unity, name):
    fake = FakeUnity()
    client_module.set_client(fake)
    assert scene_tools.save_scene.invoke({"filename": name}).startswith("ERROR:")
    assert fake.sent == []


# ---------- the manual test script ----------
def _load_send_script():
    spec = importlib.util.spec_from_file_location("blender_send_script", ROOT / "scripts" / "blender_send.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("argv, port", [(["ping"], 9876), (["--unity", "ping"], 9877), (["--port", "9999", "ping"], 9999)])
def test_blender_send_can_talk_to_unity(monkeypatch, argv, port):
    module = _load_send_script()
    used = []
    monkeypatch.setattr(module, "send", lambda command, args, port=9876: used.append((command, port)) or {"ok": True})
    assert module.main(argv) == 0
    assert used == [("ping", port)]


# ---------- the C# files exist and keep the protocol's command names ----------
def test_unity_bridge_files_and_commands():
    folder = ROOT / "unity_bridge" / "Editor"
    commands = (folder / "OrvynCommands.cs").read_text(encoding="utf-8")
    for name in ("ping", "list_objects", "add_object", "add_box", "set_color", "move_object", "rotate_object",
                 "scale_object", "delete_object", "clear_scene", "save_scene"):
        assert f'{{ "{name}",' in commands
    bridge = (folder / "OrvynBridge.cs").read_text(encoding="utf-8")
    assert "IPAddress.Loopback" in bridge and "Port = 9877" in bridge   # this computer only
