"""Tests for AI-written Blender scripts (run_blender_script) and model export (export_model).

Blender is NOT needed. check_script() only reads code, and execute_script() can run plain-Python
scripts (math, print) without Blender. The Orvyn tools are tested against a FakeScene.
"""
import importlib.util
from pathlib import Path

import pytest

from src import approval, scene_tools
from src.blender import client as client_module
from src.voice.tts import clean_for_speech

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("orvyn_bridge_script", ROOT / "blender_addon" / "orvyn_bridge.py")
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)

GOOD_SCRIPT = """import bpy
import math
from mathutils import Vector

body = None
for i in range(4):
    angle = math.radians(90 * i)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=0.2, location=(math.cos(angle), math.sin(angle), 0.3))
    wheel = bpy.context.active_object
    wheel.name = f"car_wheel_{i}"
mat = bpy.data.materials.new("car_red")
mat.diffuse_color = (1, 0, 0, 1)
print("built", Vector((0, 0, 1)).length)
"""


# ---------- check_script: reading the code without running it ----------
def test_a_normal_modelling_script_passes():
    assert bridge.check_script(GOOD_SCRIPT) == []


@pytest.mark.parametrize("code, reason", [
    ("import os\nos.remove('x')", "importing 'os'"),
    ("import subprocess", "importing 'subprocess'"),
    ("from bpy import ops", "importing 'ops'"),
    ("import bpy.ops as o", "importing 'bpy.ops'"),
    ("from bpy.ops import wm", "importing from 'bpy.ops'"),
    ("open('secrets.txt').read()", "'open' is not allowed"),
    ("eval('1+1')", "'eval' is not allowed"),
    ("exec('x=1')", "'exec' is not allowed"),
    ("__import__('os')", "'__import__' is not allowed"),
    ("getattr(bpy, 'ops')", "'getattr' is not allowed"),
    ("().__class__.__bases__", "hidden attributes"),
    ("bpy.ops.wm.quit_blender()", "'.wm' is not allowed"),
    ("bpy.ops.wm.save_as_mainfile(filepath='x.blend')", "'.wm' is not allowed"),
    ("bpy.ops.text.run_script()", "only bpy.ops."),
    ("bpy.ops.export_scene.fbx(filepath='x.fbx')", "only bpy.ops."),
    ("o = bpy.ops\no.script.reload()", "only bpy.ops."),
    ("bpy.app.handlers.load_post.append(print)", "'.app' is not allowed"),
    ("bpy.utils.register_class(X)", "'.utils' is not allowed"),
    ("bpy.data.texts.new('evil')", "'.texts' is not allowed"),
    ("bpy.data.libraries.load('x.blend')", "'.libraries' is not allowed"),
    ("bpy.context.preferences.addons", "'.preferences' is not allowed"),
])
def test_dangerous_code_is_refused(code, reason):
    problems = bridge.check_script(code)
    assert problems, code
    assert any(reason in problem for problem in problems), problems


@pytest.mark.parametrize("code, reason", [
    ("", "empty"),
    ("x = (", "Syntax error"),
    ("x = 1\n" * 250, "too long"),
])
def test_empty_broken_or_long_scripts_are_refused(code, reason):
    assert reason in " ".join(bridge.check_script(code))


# ---------- execute_script: running with limited built-ins ----------
def test_a_plain_script_runs_and_its_print_output_comes_back():
    assert bridge.execute_script("import math\nprint('area', round(math.pi * 2 ** 2, 2))") == "area 12.57"


def test_a_refused_script_never_runs():
    with pytest.raises(bridge.CommandError, match="refused"):
        bridge.execute_script("import os\nprint('ran')")


def test_errors_report_the_script_line():
    with pytest.raises(bridge.CommandError, match="line 2: ZeroDivisionError"):
        bridge.execute_script("x = 1\ny = x / 0")


def test_builtins_outside_the_safe_list_do_not_exist():
    # 'hash' is harmless and not blocked by the checker, but it is not in SAFE_BUILTINS either
    with pytest.raises(bridge.CommandError, match="NameError"):
        bridge.execute_script("hash(1)")


def test_an_endless_loop_is_stopped(monkeypatch):
    monkeypatch.setattr(bridge, "SCRIPT_TIME_LIMIT", 0.3)
    with pytest.raises(bridge.CommandError, match="TimeoutError"):
        bridge.execute_script("while True:\n    pass")


def test_run_script_command_checks_before_touching_blender():
    reply = bridge.run_request({"command": "run_script", "args": {"code": "import os"}})
    assert reply["ok"] is False and "importing 'os'" in reply["error"]


@pytest.mark.parametrize("path, message", [
    ("C:/x/model.exe", "as .fbx, .obj or .glb only"),
    ("/no/such/folder/model.fbx", "does not exist"),
])
def test_export_model_checks_the_path_before_blender(path, message):
    reply = bridge.run_request({"command": "export_model", "args": {"path": path}})
    assert reply["ok"] is False and message in reply["error"]


# ---------- the Orvyn tools ----------
class FakeScene:
    def __init__(self):
        self.names = ["house", "table"]
        self.sent = []

    def send(self, command, **args):
        self.sent.append((command, args))
        if command == "list_objects":
            return {"ok": True, "result": [{"name": n, "kind": "cube", "location": [0, 0, 0],
                                            "size": [1, 1, 1], "top": 1} for n in self.names]}
        if command == "export_model":
            Path(args["path"]).write_text("fake model")
        return {"ok": True, "result": f"did {command}"}

    def commands(self):
        return [command for command, _ in self.sent]


@pytest.fixture
def scene(tmp_path, monkeypatch):
    original = client_module.get_client()
    fake = FakeScene()
    client_module.set_client(fake)
    monkeypatch.setattr(scene_tools, "EXPORTS_DIR", tmp_path / "exports")
    monkeypatch.delenv("ORVYN_ALLOW_SCRIPTS", raising=False)
    approval.clear_approver()
    yield fake
    approval.clear_approver()
    client_module.set_client(original)


def approve_and_record(answer):
    asked = []
    approval.set_approver(lambda description: asked.append(description) or answer)
    return asked


def test_an_approved_script_is_shown_then_sent(scene):
    asked = approve_and_record(True)
    result = scene_tools.run_blender_script.invoke({"code": GOOD_SCRIPT, "purpose": "a red car"})
    assert result == "did run_script"
    assert "RUN a 13-line Blender Python script to make: a red car" in asked[0]
    assert "car_wheel_" in asked[0]                      # the user sees the code itself
    assert scene.sent == [("run_script", {"code": GOOD_SCRIPT})]


def test_the_spoken_question_skips_the_code(scene):
    asked = approve_and_record(True)
    scene_tools.run_blender_script.invoke({"code": GOOD_SCRIPT, "purpose": "a red car"})
    spoken = clean_for_speech(asked[0], max_chars=200)
    assert "a red car" in spoken and "primitive" not in spoken


def test_a_script_that_is_not_approved_never_reaches_blender(scene):
    approve_and_record(False)
    result = scene_tools.run_blender_script.invoke({"code": GOOD_SCRIPT, "purpose": "a car"})
    assert result.startswith("ERROR:") and scene.sent == []


def test_no_approver_means_no_script(scene):
    assert scene_tools.run_blender_script.invoke({"code": GOOD_SCRIPT, "purpose": "a car"}).startswith("ERROR:")
    assert scene.sent == []


def test_a_dangerous_script_is_refused_without_even_asking(scene):
    asked = approve_and_record(True)
    result = scene_tools.run_blender_script.invoke({"code": "import os\nos.remove('x')", "purpose": "cleanup"})
    assert result.startswith("ERROR: The script was refused") and "os" in result
    assert asked == [] and scene.sent == []


def test_scripts_can_be_switched_off(scene, monkeypatch):
    monkeypatch.setenv("ORVYN_ALLOW_SCRIPTS", "0")
    asked = approve_and_record(True)
    result = scene_tools.run_blender_script.invoke({"code": GOOD_SCRIPT, "purpose": "a car"})
    assert "switched off" in result and asked == [] and scene.sent == []


def test_export_one_object_as_fbx(scene, tmp_path):
    result = scene_tools.export_model.invoke({"filename": "my house", "name": "house"})
    assert result.startswith("Exported 'house' to exports/my house.fbx")
    command, args = scene.sent[-1]
    assert command == "export_model" and args["name"] == "house"
    assert Path(args["path"]) == (tmp_path / "exports" / "my house.fbx").resolve()


def test_export_the_whole_scene_as_glb(scene):
    result = scene_tools.export_model.invoke({"filename": "street.glb", "format": "glb"})
    assert "the whole scene" in result and result.endswith("Assets folder.")
    assert scene.sent[-1][1]["path"].endswith("street.glb") and scene.sent[-1][1]["name"] == ""


@pytest.mark.parametrize("args, message", [
    ({"filename": "car", "format": "stl"}, "Unknown format"),
    ({"filename": "../../Windows/car"}, "simple file name"),
    ({"filename": "C:/temp/car"}, "simple file name"),
    ({"filename": "car", "name": "spaceship"}, "no object called 'spaceship'"),
])
def test_bad_exports_are_refused(scene, args, message):
    result = scene_tools.export_model.invoke(args)
    assert result.startswith("ERROR:") and message in result
    assert "export_model" not in scene.commands()


def test_overwriting_an_export_needs_approval(scene):
    scene_tools.export_model.invoke({"filename": "car"})             # first time: no question
    asked = approve_and_record(False)
    result = scene_tools.export_model.invoke({"filename": "car"})
    assert "OVERWRITE exports/car.fbx" in asked[0] and result.startswith("ERROR:")
    assert scene.commands().count("export_model") == 1
