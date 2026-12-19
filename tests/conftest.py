"""Rules for every test: no test may start Unity or Unity Hub, or reach a Unity that is open on this computer."""
import pytest

from src import unity_setup
from src.blender import client as client_module


@pytest.fixture(autouse=True)
def no_real_unity(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("A test tried to start a real program.")

    real_connect = client_module.socket.create_connection

    def connect(address, *args, **kwargs):
        if address[1] == 9877:
            raise ConnectionRefusedError("real Unity is off limits in tests")
        return real_connect(address, *args, **kwargs)

    monkeypatch.setattr(unity_setup, "_start", refuse)
    monkeypatch.setattr(client_module.socket, "create_connection", connect)
    unity_setup.set_folder_picker(None)
