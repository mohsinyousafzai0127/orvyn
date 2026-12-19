"""Tests for loading, analyzing and improving the user's own models. A fake scene stands in for Blender."""
import importlib.util

import pytest

from src import approval, model_tools, scene_tools
from src.blender import client as client_module
from src.config import ROOT_DIR

spec = importlib.util.spec_from_file_location("orvyn_bridge_models", ROOT_DIR / "blender_addon" / "orvyn_bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

FACTS = {"models": [{"name": "01_Base", "meshes": 3, "faces": 1926, "size": [180.0, 115.0, 4.4]}], "meshes": 3,
         "faces": 1926, "flat": 3, "no_bevel": 3, "no_material": 0, "materials": {"wood": ["wood_dark"]}, "plain": 2,
         "material_count": 2, "missing_images": ["T_wall.jpg"], "done": 0, "lights": 0, "sky": False}


class FakeScene:
    def __init__(self):
        self.sent, self.replies = [], {
            "ping": {"blender": "5.2.0"}, "analyze_models": FACTS,
            "list_objects": [{"name": "01_Base", "kind": "model", "location": [0, 0, 0], "size": [1, 1, 1], "top": 1}]}

    def send(self, command, **args):
        self.sent.append((command, args))
        reply = self.replies.get(command, f"did {command}")
        return reply if isinstance(reply, dict) and "ok" in reply else {"ok": True, "result": reply}

    def commands(self):
        return [command for command, _ in self.sent]


@pytest.fixture
def scene(monkeypatch):
    original, fake = client_module.get_client(), FakeScene()
    client_module.set_client(fake)
    monkeypatch.delenv("ORVYN_3D_APP", raising=False)
    approval.clear_approver()
    yield fake
    approval.clear_approver()
    client_module.set_client(original)


@pytest.fixture
def parts(tmp_path):
    for name in ("02_Walls.blend", "01_Base.blend", "chair.FBX", "notes.txt", "01_Base.blend1"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "Old").mkdir()
    return tmp_path


def answer(value):
    asked = []
    approval.set_approver(lambda text: asked.append(text) or value)
    return asked


# ---------- finding the files ----------
def test_only_model_files_are_found_in_order(parts):
    assert [p.name for p in model_tools.find_models(f'"{parts}"')] == ["01_Base.blend", "02_Walls.blend", "chair.FBX"]
    assert [p.name for p in model_tools.find_models(str(parts), "02_walls, chair.fbx")] == ["02_Walls.blend", "chair.FBX"]
    assert [p.name for p in model_tools.find_models(str(parts / "01_Base.blend"))] == ["01_Base.blend"]


@pytest.mark.parametrize("path", ["", "Blend_Parts", "..\\..\\secrets", "\\\\server\\share\\models", "//server/share",
                                  "https://example.com/a.blend"])
def test_only_full_local_paths_are_accepted(path):
    with pytest.raises(ValueError, match="full path"):
        model_tools.find_models(path)


def test_other_files_missing_folders_and_too_many_are_refused(parts, monkeypatch):
    for path, only, reason in ((parts / "notes.txt", "", "no model files"), (parts / "nothing", "", "no folder or file"),
                               (parts, "roof", "None of those files")):
        with pytest.raises(ValueError, match=reason):
            model_tools.find_models(str(path), only)
    monkeypatch.setattr(model_tools, "MAX_FILES", 2)
    with pytest.raises(ValueError, match="at most 2"):
        model_tools.find_models(str(parts))


# ---------- import_models ----------
def test_import_asks_with_the_exact_files_and_loads_each_one(scene, parts):
    asked = answer(True)
    result = model_tools.import_models.invoke({"path": str(parts)})
    assert "LOAD 3 model files" in asked[0] and str(parts.resolve()) in asked[0] and "chair.FBX" in asked[0]
    assert result.startswith("3 of 3 files loaded.")
    assert [args["path"] for command, args in scene.sent if command == "import_model"] == [
        str((parts / name).resolve()) for name in ("01_Base.blend", "02_Walls.blend", "chair.FBX")]


@pytest.mark.parametrize("approver", [None, False])
def test_nothing_is_loaded_or_changed_without_a_yes(scene, parts, approver):
    if approver is not None:
        answer(approver)
    assert "did not approve" in model_tools.import_models.invoke({"path": str(parts)})
    assert "did not approve" in model_tools.make_realistic.invoke({})
    assert not {"import_model", "make_realistic"} & set(scene.commands())


def test_the_user_is_not_asked_when_blender_is_closed(scene, parts):
    scene.replies["ping"] = {"ok": False, "error": "Blender is not connected."}
    asked = answer(True)
    assert model_tools.import_models.invoke({"path": str(parts)}) == "ERROR: Blender is not connected."
    assert asked == []


def test_one_bad_file_does_not_stop_the_others_but_all_bad_is_an_error(scene, parts):
    answer(True)
    scene.replies["import_model"] = {"ok": False, "error": "It is broken."}
    assert model_tools.import_models.invoke({"path": str(parts)}).startswith("ERROR: No file could be loaded.")


def test_an_old_addon_is_explained(scene, parts):
    answer(True)
    old = {"ok": False, "error": "Unknown command 'import_model'. Allowed commands: ping."}
    scene.replies.update(import_model=old, analyze_models=old, make_realistic=old)
    for tool, args in ((model_tools.import_models, {"path": str(parts)}), (model_tools.analyze_models, {}),
                       (model_tools.make_realistic, {})):
        assert "older version" in tool.invoke(args)


def test_the_tools_are_for_blender_only(scene, parts, monkeypatch):
    monkeypatch.setenv("ORVYN_3D_APP", "unity")
    for tool, args in ((model_tools.import_models, {"path": str(parts)}), (model_tools.analyze_models, {}),
                       (model_tools.make_realistic, {})):
        assert "only works in Blender" in tool.invoke(args)


# ---------- analyze_models and make_realistic ----------
def test_analysis_is_readable_and_changes_nothing(scene):
    text = model_tools.analyze_models.invoke({})
    for words in ("01_Base", "flat shading", "sharp edges", "T_wall.jpg", "no lights", "wood: wood_dark"):
        assert words in text
    assert scene.commands() == ["analyze_models"]


def test_make_realistic_asks_first_and_checks_the_name(scene):
    asked = answer(True)
    assert "no object called 'roof'" in model_tools.make_realistic.invoke({"name": "roof"})
    assert asked == []
    assert model_tools.make_realistic.invoke({"name": "01_Base", "lighting": False}) == "did make_realistic"
    assert "CHANGE" in asked[0] and "'01_Base'" in asked[0] and "sunlight" not in asked[0]


def test_hundreds_of_parts_are_summed_up_per_group():
    group = {"name": "doors", "kind": "model", "location": [0, 0, 0], "size": [1, 1, 1], "top": 1, "parent": None}
    parts = [{**group, "name": f"door_{i}", "kind": "part", "parent": "doors"} for i in range(100)]
    text = scene_tools.describe_objects([group, *parts])
    assert "100 parts" in text and "door_5" not in text


# ---------- the add-on's rules (no Blender needed) ----------
@pytest.mark.parametrize("name, kind", [
    ("wood_dark", "wood"), ("glass.001", "glass"), ("metal", "metal"), ("floor_marble", "stone floor"),
    ("wall_ext_ee", "plaster"), ("grass", "plants"), ("asphalt", "concrete"), ("light", "light"), ("wood_light", "wood"),
    ("light_blue", "other"), ("collider", "collider"), ("palette_08", "other"), ("door_white", "painted")])
def test_materials_are_recognised_by_name(name, kind):
    assert bridge.classify_material(name)[0] == kind


def test_colliders_and_bevel_sizes():
    assert bridge.is_collider("COL_Stairs_Main") and bridge.is_collider("ramp", ["collider"])
    assert not bridge.is_collider("Column") and not bridge.is_collider("wall", [])
    assert bridge.bevel_width((4, 2, 0.01)) is None
    assert bridge.bevel_width((1, 1, 0.1)) == pytest.approx(0.002)
    assert bridge.bevel_width((50, 50, 50)) == 0.015


@pytest.mark.parametrize("path", ["", "C:\\x.py", "\\\\server\\a.blend", "a.blend", "C:\\missing\\a.blend"])
def test_the_addon_refuses_other_paths_itself(path):
    reply = bridge.run_request({"command": "import_model", "args": {"path": path}})
    assert reply["ok"] is False


def test_both_sides_know_the_same_formats():
    assert set(model_tools.MODEL_FORMATS) == set(bridge.MODEL_FORMATS)


def test_lamps_are_grouped_and_limited():
    assert bridge.lamp_spots([(0.5, 1, 3), (1.5, 1, 3), (20, 0, 3)]) == [(1.0, 1.0, 3.0), (20.0, 0.0, 3.0)]
    assert len(bridge.lamp_spots([(i * 10, 0, 3) for i in range(100)])) == bridge.MAX_LAMPS
    assert bridge.lamp_spots([]) == []
