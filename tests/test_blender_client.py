"""Tests for the socket client (src/blender/client.py). Blender is NOT needed.

Most tests talk to the REAL add-on server code (blender_addon/orvyn_bridge.py) on a free port,
with a helper thread playing Blender's main-thread timer and a fake run function instead of bpy.
"""
import importlib.util
import socket
import threading
import time
from pathlib import Path

import pytest

from src.blender import client as client_module
from src.blender.client import SceneClient

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("orvyn_bridge_for_client", ROOT / "blender_addon" / "orvyn_bridge.py")
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)


def fake_run(request):
    """Stands in for Blender: answers a few commands like the real add-on would."""
    command, args = request.get("command"), request.get("args", {})
    if command == "ping":
        return {"ok": True, "result": {"blender": "5.2.0", "objects": 0}}
    if command == "add_object":
        return {"ok": True, "result": f"Added {args['kind']} '{args['name']}'."}
    return {"ok": False, "error": f"Unknown command '{command}'."}


@pytest.fixture
def blender():
    """A running bridge server plus a fake main thread. Yields the server (with .requests)."""
    requests = []
    server = bridge.BridgeServer(port=0, run=lambda r: (requests.append(r), fake_run(r))[1])
    server.start()
    server.requests = requests
    stop = threading.Event()

    def main_thread():
        while not stop.is_set():
            server.process_jobs()
            stop.wait(0.01)

    pump = threading.Thread(target=main_thread, daemon=True)
    pump.start()
    yield server
    stop.set()
    pump.join(timeout=2)
    server.stop()


def free_port() -> int:
    """A port where nothing is listening."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# ---------- normal use ----------
def test_ping_round_trip(blender):
    reply = SceneClient(port=blender.port).ping()
    assert reply == {"ok": True, "result": {"blender": "5.2.0", "objects": 0}}


def test_command_and_arguments_are_sent_as_json(blender):
    reply = SceneClient(port=blender.port).send("add_object", kind="cube", name="box", size=1.5)
    assert reply["ok"] is True and "box" in reply["result"]
    assert blender.requests == [{"command": "add_object", "args": {"kind": "cube", "name": "box", "size": 1.5}}]


def test_error_reply_from_blender_is_passed_on(blender):
    reply = SceneClient(port=blender.port).send("run_python", code="import os")
    assert reply == {"ok": False, "error": "Unknown command 'run_python'."}


# ---------- problems become plain error replies, never exceptions ----------
def test_blender_not_running_gives_a_clear_message():
    reply = SceneClient(port=free_port()).ping()
    assert reply["ok"] is False
    assert "Blender is not connected" in reply["error"] and "Orvyn tab" in reply["error"]


def test_app_name_is_used_in_messages():
    reply = SceneClient(port=free_port(), app_name="Unity").ping()
    assert reply["error"].startswith("Unity is not connected")


def test_slow_blender_times_out():
    server = bridge.BridgeServer(port=0, run=fake_run)  # no main thread: the job is never run
    server.start()
    try:
        reply = SceneClient(port=server.port, reply_timeout=0.3).ping()
    finally:
        server.stop()
    assert reply["ok"] is False and "did not answer in time" in reply["error"]


@pytest.mark.parametrize("raw_reply", [b"hello\n", b"[1, 2]\n", b'{"result": "no ok field"}\n', b""])
def test_unreadable_reply_is_reported(raw_reply):
    """A server that answers nonsense (or nothing) must not crash Orvyn."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def answer_once():
        conn, _ = listener.accept()
        with conn:
            conn.recv(4096)
            conn.sendall(raw_reply)

    thread = threading.Thread(target=answer_once, daemon=True)
    thread.start()
    try:
        reply = SceneClient(port=listener.getsockname()[1]).ping()
    finally:
        thread.join(timeout=2)
        listener.close()
    assert reply == {"ok": False, "error": "Blender sent an answer Orvyn could not read."}


def test_arguments_that_are_not_json_are_refused_without_sending(monkeypatch):
    monkeypatch.setattr(client_module.socket, "create_connection",
                        lambda *a, **k: pytest.fail("nothing should be sent"))
    reply = SceneClient(port=9876).send("add_object", name=object())
    assert reply["ok"] is False and "could not be sent" in reply["error"]


# ---------- one command at a time ----------
def test_parallel_tool_calls_are_sent_one_at_a_time(monkeypatch):
    """LangChain may run several tool calls at once; the lock makes them queue up."""
    active, most_active = [0], [0]

    class SlowSocket:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            active[0] -= 1

        def settimeout(self, value):
            pass

        def sendall(self, data):
            pass

        def recv(self, size):
            time.sleep(0.05)
            return b'{"ok": true, "result": "done"}\n'

    def fake_connect(address, timeout=None):
        active[0] += 1
        most_active[0] = max(most_active[0], active[0])
        return SlowSocket()

    monkeypatch.setattr(client_module.socket, "create_connection", fake_connect)
    scene = SceneClient(port=9876)
    threads = [threading.Thread(target=scene.ping) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
    assert most_active[0] == 1


# ---------- settings and the shared client ----------
@pytest.mark.parametrize("value, expected", [("9999", 9999), ("abc", 9876), ("80", 9876), ("70000", 9876)])
def test_port_setting(monkeypatch, value, expected):
    monkeypatch.setenv("ORVYN_BLENDER_PORT", value)
    assert client_module.get_port() == expected


def test_default_port_without_setting(monkeypatch):
    monkeypatch.delenv("ORVYN_BLENDER_PORT", raising=False)
    assert client_module.get_port() == 9876


def test_shared_client_can_be_replaced():
    original = client_module.get_client()
    try:
        replacement = SceneClient(port=12345, app_name="Unity")
        client_module.set_client(replacement)
        assert client_module.get_client() is replacement
    finally:
        client_module.set_client(original)
