"""Tests for the building helpers that every AI-written script gets: group() and part().

Blender is NOT needed. The colour and size checks are plain Python, and the example car in prompt v3
is run with fake group() and part() functions that record what the script asked for.
"""
import importlib.util
from pathlib import Path

import pytest

from src import scene_tools

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("orvyn_bridge_helpers", ROOT / "blender_addon" / "orvyn_bridge.py")
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)


def example_script():
    """The example car script, cut out of prompts/system_v3.md."""
    lines = (ROOT / "prompts" / "system_v3.md").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("- Example for")) + 1
    code = []
    for line in lines[start:]:
        if not line.startswith("  "):
            break
        code.append(line[2:])
    return "\n".join(code)


# ---------- colours ----------
def test_blender_and_orvyn_know_the_same_colour_names():
    assert bridge.COLOR_NAMES == scene_tools.COLORS


@pytest.mark.parametrize("value, rgb", [
    ("red", (0.8, 0.05, 0.05)),
    (" Light Blue ", (0.4, 0.7, 1.0)),
    ("#ff0000", (1.0, 0.0, 0.0)),
    ((0.1, 0.2, 0.3), (0.1, 0.2, 0.3)),
    ((0.1, 0.2, 0.3, 1.0), (0.1, 0.2, 0.3)),
    (None, None),
])
def test_colours_can_be_names_hex_or_numbers(value, rgb):
    result = bridge.resolve_color(value)
    assert result == (pytest.approx(rgb) if rgb else None)


@pytest.mark.parametrize("value", ["sparkly", "#gg0000", (2, 0, 0), (0.5, 0.5), 7])
def test_bad_colours_are_refused(value):
    with pytest.raises(bridge.CommandError):
        bridge.resolve_color(value)


# ---------- sizes ----------
def test_one_number_means_the_same_size_on_every_side():
    assert bridge.part_dimensions(0.5) == (0.5, 0.5, 0.5)
    assert bridge.part_dimensions([4, 1.8, 0.6]) == (4.0, 1.8, 0.6)


@pytest.mark.parametrize("size", [0, -1, (1, 1), (1, 1, 500), "big"])
def test_bad_sizes_are_refused(size):
    with pytest.raises(bridge.CommandError):
        bridge.part_dimensions(size)


# ---------- the example car in the prompt ----------
def run_example_with_fakes():
    calls = {"groups": [], "parts": []}

    def fake_group(name, location=(0, 0, 0)):
        calls["groups"].append(name)
        return name

    def fake_part(name, shape, size, location=(0, 0, 0), rotation=(0, 0, 0), color=None, parent=None, bevel=0.0):
        bridge.resolve_color(color)            # the real checks still run
        dims = bridge.part_dimensions(size)
        assert shape in bridge.PART_SHAPES
        calls["parts"].append({"name": name, "dims": dims, "location": location, "rotation": rotation,
                               "parent": parent})

    bridge.execute_script(example_script(), {"group": fake_group, "part": fake_part})
    return calls


def test_the_example_script_passes_the_safety_check():
    assert bridge.check_script(example_script()) == []


def test_the_example_builds_a_grouped_car_with_wheels():
    calls = run_example_with_fakes()
    assert calls["groups"] == ["car"]
    names = [p["name"] for p in calls["parts"]]
    assert len(names) == 10 and len(set(names)) == 10
    assert all(name.startswith("car_") for name in names)
    assert all(p["parent"] == "car" for p in calls["parts"])
    assert sum(name.startswith("car_wheel_") for name in names) == 4


def test_the_example_car_stands_on_the_ground():
    for p in run_example_with_fakes()["parts"]:
        height = p["dims"][1] if abs(p["rotation"][0]) == 90 else p["dims"][2]  # a wheel is turned on its side
        bottom = p["location"][2] - height / 2
        assert bottom >= -0.01, p["name"]
