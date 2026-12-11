"""Tests for the destructive scene tools: delete_object, clear_scene and save_scene.

They must go through src/approval.py exactly like write_file: no approver or a "no" means nothing
is deleted or overwritten. A FakeScene stands in for Blender; scenes are saved in a temp folder.
"""
import importlib.util
from pathlib import Path

import pytest

from src import approval, scene_tools
from src.blender import client as client_module

ROOT = Path(__file__).resolve().parent.parent


class FakeScene:
    """Pretends to be Blender with a few objects. Records every command."""

    def __init__(self, names=("table", "lamp")):
        self.names = list(names)
        self.sent = []
        self.connected = True

    def send(self, command, **args):
        self.sent.append((command, args))
        if not self.connected:
            return {"ok": False, "error": "Blender is not connected."}
        if command == "list_objects":
            return {"ok": True, "result": [{"name": n, "kind": "cube", "location": [0, 0, 0],
                                            "size": [1, 1, 1], "top": 1} for n in self.names]}
        if command == "delete_object":
            self.names.remove(args["name"])
        if command == "clear_scene":
            self.names = []
        return {"ok": True, "result": f"did {command}"}

    def commands(self):
        return [command for command, _ in self.sent]


@pytest.fixture
def scene(tmp_path, monkeypatch):
    original = client_module.get_client()
    fake = FakeScene()
    client_module.set_client(fake)
    monkeypatch.setattr(scene_tools, "SCENES_DIR", tmp_path / "scenes")
    approval.clear_approver()
    yield fake
    approval.clear_approver()
    client_module.set_client(original)


def approve_and_record(answer):
    asked = []
    approval.set_approver(lambda description: asked.append(description) or answer)
    return asked


# ---------- delete_object ----------
def test_approved_delete_removes_the_object(scene):
    asked = approve_and_record(True)
    assert scene_tools.delete_object.invoke({"name": "lamp"}) == "did delete_object"
    assert "DELETE the object 'lamp'" in asked[0]
    assert scene.names == ["table"]


def test_denied_delete_changes_nothing(scene):
    approve_and_record(False)
    result = scene_tools.delete_object.invoke({"name": "lamp"})
    assert result.startswith("ERROR:") and "did not approve" in result
    assert "delete_object" not in scene.commands() and scene.names == ["table", "lamp"]


def test_delete_is_denied_when_no_approver_is_registered(scene):
    assert scene_tools.delete_object.invoke({"name": "lamp"}).startswith("ERROR:")
    assert "delete_object" not in scene.commands()


def test_deleting_a_missing_object_never_asks(scene):
    asked = approve_and_record(True)
    result = scene_tools.delete_object.invoke({"name": "ghost"})
    assert result.startswith("ERROR: There is no object called 'ghost'") and "table, lamp" in result
    assert asked == []


def test_delete_when_blender_is_closed_never_asks(scene):
    asked = approve_and_record(True)
    scene.connected = False
    assert scene_tools.delete_object.invoke({"name": "lamp"}) == "ERROR: Blender is not connected."
    assert asked == []


# ---------- clear_scene ----------
def test_approved_clear_lists_what_will_be_deleted(scene):
    asked = approve_and_record(True)
    assert scene_tools.clear_scene.invoke({}) == "did clear_scene"
    assert "ALL 2 objects" in asked[0] and "table, lamp" in asked[0]
    assert scene.names == []


def test_denied_clear_changes_nothing(scene):
    approve_and_record(False)
    assert "did not approve" in scene_tools.clear_scene.invoke({})
    assert "clear_scene" not in scene.commands()


def test_clearing_an_empty_scene_never_asks(scene):
    asked = approve_and_record(True)
    scene.names = []
    assert scene_tools.clear_scene.invoke({}) == "The scene is already empty."
    assert asked == []


# ---------- save_scene ----------
def test_new_file_is_saved_without_asking(scene, tmp_path):
    asked = approve_and_record(False)  # even a "no" approver is not consulted for a new file
    assert scene_tools.save_scene.invoke({"filename": "dining room"}) == "Saved the scene to scenes/dining room.blend."
    assert asked == []
    command, args = scene.sent[-1]
    assert command == "save_scene"
    assert Path(args["path"]) == (tmp_path / "scenes" / "dining room.blend").resolve()


def test_blend_extension_is_optional(scene, tmp_path):
    scene_tools.save_scene.invoke({"filename": "room.blend"})
    assert scene.sent[-1][1]["path"].endswith("room.blend")


def test_overwrite_needs_approval(scene, tmp_path):
    (tmp_path / "scenes").mkdir()
    (tmp_path / "scenes" / "room.blend").write_bytes(b"old")
    asked = approve_and_record(False)
    result = scene_tools.save_scene.invoke({"filename": "room"})
    assert result.startswith("ERROR:") and "nothing was saved" in result
    assert "OVERWRITE scenes/room.blend" in asked[0]
    assert scene.sent == []


def test_approved_overwrite_is_saved(scene, tmp_path):
    (tmp_path / "scenes").mkdir()
    (tmp_path / "scenes" / "room.blend").write_bytes(b"old")
    approve_and_record(True)
    assert scene_tools.save_scene.invoke({"filename": "room"}).startswith("Saved")


@pytest.mark.parametrize("name", ["../outside", "..\\outside", "C:/Windows/x", "folder/room", "~/room",
                                  "", "   ", "con", "room.py", ".hidden", "x" * 61])
def test_unsafe_scene_names_are_refused(scene, name):
    asked = approve_and_record(True)
    assert scene_tools.save_scene.invoke({"filename": name}).startswith("ERROR:")
    assert scene.sent == [] and asked == []


# ---------- the add-on side ----------
def test_addon_refuses_to_save_anything_but_blend_files():
    spec = importlib.util.spec_from_file_location("orvyn_bridge_save", ROOT / "blender_addon" / "orvyn_bridge.py")
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    reply = bridge.run_request({"command": "save_scene", "args": {"path": "C:/Windows/system.ini"}})
    assert reply == {"ok": False, "error": "Only .blend files can be saved."}
