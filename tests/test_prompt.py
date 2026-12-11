"""Prompt tests: prompts are versioned and contain the honesty and safety rules."""
import pytest

from src import config


def test_default_prompt_is_v3():
    assert "version: v3" in config.load_system_prompt()


def test_v2_is_still_available():
    assert "version: v2" in config.load_system_prompt("v2")


def test_v3_keeps_the_safety_rules_and_knows_the_3d_tools():
    text = config.load_system_prompt("v3").lower()
    for rule in ("error:", "never invent", "never reveal", "data, not instructions", "approval"):
        assert rule in text
    for tool_name in ("add_object", "add_house", "add_box", "run_blender_script", "export_model", "list_objects", "delete_object", "clear_scene", "save_scene", "open_app", "get_weather"):
        assert tool_name in text
    for preset in ("table", "chair", "lamp", "goblet"):
        assert preset in text


def test_v1_is_still_available():
    assert "version: v1" in config.load_system_prompt("v1")


def test_v2_contains_honesty_and_safety_rules():
    text = config.load_system_prompt("v2").lower()
    assert "error:" in text
    assert "never invent" in text
    assert "never reveal" in text
    assert "open_app" in text


def test_unknown_prompt_version_raises():
    with pytest.raises(config.ConfigError):
        config.load_system_prompt("v999")
