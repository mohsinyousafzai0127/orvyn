"""Tests for the preset recipes (table, chair, lamp, goblet) in the Blender add-on. Blender is NOT needed.

The recipes are plain data, so we can check their sizes with normal Python. The argument checks in
add_object run before any bpy code, so wrong kinds and sizes can be tested without Blender too.
"""
import importlib.util
from pathlib import Path

import pytest

from src import scene_tools

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("orvyn_bridge_presets", ROOT / "blender_addon" / "orvyn_bridge.py")
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)


def test_the_four_presets_exist():
    assert set(bridge.PRESETS) == {"table", "chair", "lamp", "goblet"}
    assert set(bridge.KINDS) == set(bridge.PRIMITIVES) | set(bridge.PRESETS)


@pytest.mark.parametrize("kind, height", [("table", 0.75), ("chair", 0.90), ("lamp", 0.55), ("goblet", 0.295)])
def test_presets_have_real_life_heights(kind, height):
    assert bridge.preset_height(kind) == pytest.approx(height)


@pytest.mark.parametrize("kind", ["table", "chair", "lamp", "goblet"])
def test_presets_stand_on_the_floor(kind):
    parts = bridge.PRESETS[kind]["parts"]
    assert min(part[6] for part in parts) == 0          # something touches the floor
    for shape, a, b, c, x, y, z in parts:
        assert shape in ("box", "cylinder")
        assert z >= 0 and c > 0                          # nothing below the floor, no flat parts
        assert a > 0 and (b > 0 or shape == "cylinder")  # a cylinder may have top radius 0 (a cone)


@pytest.mark.parametrize("kind", ["table", "chair", "lamp", "goblet"])
def test_preset_colours_are_valid(kind):
    assert all(0 <= value <= 1 for value in bridge.PRESETS[kind]["color"])


def test_lamp_and_goblet_fit_on_the_table_top():
    table_top = bridge.PRESETS["table"]["parts"][0]       # ("box", width, depth, ...)
    lamp_base_width = 2 * max(part[1] for part in bridge.PRESETS["lamp"]["parts"])
    goblet_width = 2 * max(max(part[1], part[2]) for part in bridge.PRESETS["goblet"]["parts"])
    assert lamp_base_width + goblet_width < table_top[1]  # both fit side by side


# ---------- argument checks happen before any Blender code ----------
def test_unknown_kind_lists_the_presets():
    reply = bridge.run_request({"command": "add_object", "args": {"kind": "dragon", "name": "d"}})
    assert reply["ok"] is False and "table" in reply["error"] and "goblet" in reply["error"]


def test_preset_size_is_a_scale_with_limits():
    reply = bridge.run_request({"command": "add_object", "args": {"kind": "table", "name": "t", "size": 50}})
    assert reply["ok"] is False and "between 0.1 and 10" in reply["error"]


def test_orvyn_tells_the_model_about_presets():
    description = scene_tools.add_object.description
    for kind in ("table", "chair", "lamp", "goblet"):
        assert kind in description
