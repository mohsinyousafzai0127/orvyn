# Present so pytest adds the project root to sys.path (lets tests import `src`).
import pytest


@pytest.fixture(autouse=True)
def _clean_orvyn_settings(monkeypatch):
    """Every test starts from Orvyn's defaults, whatever is set in your shell (for example
    $env:ORVYN_3D_APP = "unity" from a Unity session). Tests that need a setting set it themselves."""
    for name in ("ORVYN_3D_APP", "ORVYN_BLENDER_PORT", "ORVYN_ALLOW_SCRIPTS"):
        monkeypatch.delenv(name, raising=False)
