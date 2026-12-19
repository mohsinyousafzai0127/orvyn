"""Tests for the Blender add-on's socket server, job queue and allowlist.

Blender is NOT needed: the add-on file imports bpy only when it exists. A helper thread plays
the part of Blender's main-thread timer by calling process_jobs() in a loop.
"""
import importlib.util
import json
import socket
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load(relative_path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bridge = load("blender_addon/orvyn_bridge.py", "orvyn_bridge")
sender = load("scripts/blender_send.py", "blender_send")


def send_raw(port, data: bytes) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(data)
        reply = b""
        while not reply.endswith(b"\n"):
            chunk = sock.recv(4096)
            if not chunk:
                break
            reply += chunk
    return json.loads(reply.decode("utf-8"))


class FakeMainThread:
    """Calls server.process_jobs() again and again, like Blender's timer does."""

    def __init__(self, server):
        self.server = server
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="fake-main", daemon=True)

    def _loop(self):
        while not self.stop.is_set():
            self.server.process_jobs()
            self.stop.wait(0.01)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join(timeout=2)


@pytest.fixture
def server():
    """A real server on a free local port. Requests are answered by a fake run function."""
    seen = []

    def fake_run(request):
        seen.append((request, threading.current_thread().name))
        return {"ok": True, "result": f"did {request['command']}"}

    srv = bridge.BridgeServer(port=0, run=fake_run)
    srv.start()
    srv.seen = seen
    yield srv
    srv.stop()


# ---------- the allowlist (no socket) ----------
def test_only_allowlisted_commands_exist():
    assert set(bridge.COMMANDS) == {"ping", "add_object", "list_objects", "set_color", "move_object",
                                    "rotate_object", "scale_object", "delete_object", "clear_scene", "save_scene",
                                    "add_box", "add_house",
                                    "run_script", "export_model",
                                    "import_model", "analyze_models", "make_realistic"}


def test_unknown_command_is_refused():
    reply = bridge.run_request({"command": "run_python", "args": {"code": "import os"}})
    assert reply["ok"] is False and "Unknown command" in reply["error"]


@pytest.mark.parametrize("request_data", [["add_object"], "ping", None, 42])
def test_request_must_be_an_object(request_data):
    assert bridge.run_request(request_data)["ok"] is False


def test_args_must_be_an_object():
    assert bridge.run_request({"command": "ping", "args": [1, 2]})["ok"] is False


def test_command_errors_become_error_replies(monkeypatch):
    def refuse(**args):
        raise bridge.CommandError("There is no object called 'x'.")

    def crash(**args):
        raise RuntimeError("bpy exploded")

    monkeypatch.setitem(bridge.COMMANDS, "refuse", refuse)
    monkeypatch.setitem(bridge.COMMANDS, "crash", crash)
    assert bridge.run_request({"command": "refuse"}) == {"ok": False, "error": "There is no object called 'x'."}
    reply = bridge.run_request({"command": "crash"})
    assert reply["ok"] is False and "could not do that" in reply["error"]


def test_wrong_argument_names_are_reported(monkeypatch):
    monkeypatch.setitem(bridge.COMMANDS, "needs_name", lambda name: name)
    reply = bridge.run_request({"command": "needs_name", "args": {"colour": "red"}})
    assert reply["ok"] is False and "Wrong arguments" in reply["error"]


@pytest.mark.parametrize("value", ["abc", None, float("nan"), 5000, -5000])
def test_bad_numbers_are_refused(value):
    with pytest.raises(bridge.CommandError):
        bridge._coord(value, "x")


@pytest.mark.parametrize("value", ["", "   ", None, "x" * 61])
def test_bad_names_are_refused(value):
    with pytest.raises(bridge.CommandError):
        bridge._name(value)


# ---------- the socket server and the queue ----------
def test_server_listens_on_localhost_only(server):
    assert server.host == "127.0.0.1" and server.running


def test_request_is_run_on_the_main_thread_not_the_socket_thread(server):
    with FakeMainThread(server):
        reply = send_raw(server.port, b'{"command": "ping"}\n')
    assert reply == {"ok": True, "result": "did ping"}
    assert server.seen == [({"command": "ping"}, "fake-main")]


def test_requests_wait_in_the_queue_until_the_main_thread_runs():
    srv = bridge.BridgeServer(port=0, run=lambda request: {"ok": True, "result": "late"})
    srv.start()
    try:
        results = []
        client = threading.Thread(target=lambda: results.append(send_raw(srv.port, b'{"command": "ping"}\n')))
        client.start()
        client.join(timeout=0.5)
        assert results == []          # nothing answers while the "main thread" is busy
        with FakeMainThread(srv):
            client.join(timeout=5)
        assert results == [{"ok": True, "result": "late"}]
    finally:
        srv.stop()


def test_invalid_json_gets_an_error_reply(server):
    reply = send_raw(server.port, b"this is not json\n")
    assert reply["ok"] is False and "not valid JSON" in reply["error"]
    assert server.seen == []


def test_busy_blender_times_out_with_an_error(server, monkeypatch):
    monkeypatch.setattr(bridge, "REPLY_TIMEOUT", 0.2)
    reply = send_raw(server.port, b'{"command": "ping"}\n')  # no FakeMainThread: nobody runs the job
    assert reply["ok"] is False and "busy" in reply["error"]


def test_server_stops_cleanly_and_frees_the_port():
    srv = bridge.BridgeServer(port=0, run=lambda request: {"ok": True})
    srv.start()
    port = srv.port
    srv.stop()
    assert not srv.running
    again = bridge.BridgeServer(port=port, run=lambda request: {"ok": True})
    again.start()  # would raise OSError if the port were still taken
    again.stop()


# ---------- the manual test script ----------
def test_send_script_parses_key_value_pairs():
    assert sender.parse_pairs(["kind=cube", "x=-2", "name=box1"]) == {"kind": "cube", "x": -2.0, "name": "box1"}


def test_send_script_round_trip(server):
    with FakeMainThread(server):
        reply = sender.send("list_objects", {}, port=server.port)
    assert reply == {"ok": True, "result": "did list_objects"}
