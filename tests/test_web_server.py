"""Tests for the web UI server (src/web_server.py). No Gemini, no Blender/Unity, no browser:
a fake Orvyn stands in for the agent and FastAPI's TestClient plays the browser."""
import os
import threading

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from src import approval  # noqa: E402
from src.config import ConfigError  # noqa: E402
from src.errors import MESSAGES  # noqa: E402
from src.web_server import OrvynSession, create_app  # noqa: E402


class FakeOrvyn:
    """Behaves like src.agent.Orvyn: reports steps through on_step and asks for approval."""

    def __init__(self):
        self.last_tool_calls = []
        self.resets = 0
        self.gate = None  # a threading.Event that keeps ask() busy until the test sets it

    def ask(self, text, on_step=None):
        if self.gate is not None:
            self.gate.wait(5)
        if "delete" in text:
            on_step({"type": "tool_call", "name": "delete_object", "args": {"name": "Cube"}})
            allowed = approval.request_approval("Delete the object 'Cube'")
            on_step({"type": "tool_result", "name": "delete_object",
                     "content": "Deleted Cube" if allowed else "Not deleted", "elapsed": 0.1})
            self.last_tool_calls = ["delete_object"]
            return "Cube deleted." if allowed else "OK, I kept the cube."
        on_step({"type": "tool_call", "name": "add_object", "args": {"shape": "cube"}})
        on_step({"type": "tool_result", "name": "add_object", "content": "Added Cube", "elapsed": 0.2})
        self.last_tool_calls = ["add_object"]
        return f"Done: {text}"

    def reset(self):
        self.resets += 1


def make_client(tmp_path, orvyn=None, **kwargs):
    fake = orvyn or FakeOrvyn()
    app = create_app(orvyn_factory=lambda: fake, dist_dir=tmp_path, **kwargs)
    return TestClient(app), fake


def read_until(ws, kind, limit=20):
    """Read events until one of this type arrives; return (that event, everything read)."""
    seen = []
    for _ in range(limit):
        event = ws.receive_json()
        seen.append(event)
        if event["type"] == kind:
            return event, seen
    raise AssertionError(f"no {kind} event in {seen}")


def test_status_lists_app_model_and_tools(tmp_path):
    client, _ = make_client(tmp_path)
    status = client.get("/api/status").json()
    assert status["app"] == "blender"
    assert status["busy"] is False and status["error"] is None
    names = [tool["name"] for tool in status["tools"]]
    assert "add_object" in names and "make_game" in names


def test_fallback_page_when_react_page_not_built(tmp_path):
    client, _ = make_client(tmp_path)
    page = client.get("/")
    assert page.status_code == 200
    assert "npm run build" in page.text


def test_built_page_is_served(tmp_path):
    (tmp_path / "index.html").write_text("<h1>Orvyn React</h1>", encoding="utf-8")
    client, _ = make_client(tmp_path)
    assert "Orvyn React" in client.get("/").text


def test_ask_streams_steps_then_answer(tmp_path):
    client, _ = make_client(tmp_path)
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status"
        ws.send_json({"type": "ask", "text": "add a cube"})
        answer, seen = read_until(ws, "answer")
    kinds = [event["type"] for event in seen]
    assert kinds.index("user") < kinds.index("tool_call") < kinds.index("tool_result") < kinds.index("answer")
    assert answer["text"] == "Done: add a cube"
    assert answer["tools"] == ["add_object"] and answer["problem"] is False


@pytest.mark.parametrize("allow, reply", [(True, "Cube deleted."), (False, "OK, I kept the cube.")])
def test_approval_buttons_decide(tmp_path, allow, reply):
    client, _ = make_client(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "ask", "text": "delete the cube"})
        question, _ = read_until(ws, "approval_request")
        assert "Cube" in question["description"]
        ws.send_json({"type": "approval", "id": question["id"], "allow": allow})
        closed, _ = read_until(ws, "approval_closed")
        answer, _ = read_until(ws, "answer")
    assert closed["allowed"] is allow
    assert answer["text"] == reply


def test_approval_times_out_as_no(tmp_path):
    client, _ = make_client(tmp_path, approval_timeout=0.2)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "ask", "text": "delete the cube"})
        closed, _ = read_until(ws, "approval_closed")
        answer, _ = read_until(ws, "answer")
    assert closed["allowed"] is False and closed["timed_out"] is True
    assert answer["text"] == "OK, I kept the cube."


def test_only_a_real_true_approves():
    session = OrvynSession(lambda event: None, orvyn_factory=FakeOrvyn, approval_timeout=1)
    results = []
    worker = threading.Thread(target=lambda: results.append(session.ask_browser("Delete it")))
    worker.start()
    for _ in range(100):  # wait until the question is open
        if session._pending:
            break
        threading.Event().wait(0.01)
    approval_id = next(iter(session._pending))
    assert session.answer_approval(approval_id, "yes") is True  # a string is not True
    worker.join(2)
    assert results == [False]
    assert session.answer_approval("gone", True) is False


def test_second_ask_while_busy_is_refused(tmp_path):
    fake = FakeOrvyn()
    fake.gate = threading.Event()
    client, _ = make_client(tmp_path, orvyn=fake)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "ask", "text": "first"})
        read_until(ws, "user")
        ws.send_json({"type": "ask", "text": "second"})
        info, _ = read_until(ws, "info")
        assert "still working" in info["text"]
        fake.gate.set()
        answer, _ = read_until(ws, "answer")
    assert answer["text"] == "Done: first"


def test_clear_resets_conversation(tmp_path):
    client, fake = make_client(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "clear"})
        read_until(ws, "cleared")
    assert fake.resets == 1


def test_switch_to_unity_and_back(tmp_path, monkeypatch):
    monkeypatch.setenv("ORVYN_3D_APP", "blender")  # restored after the test
    client, _ = make_client(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "set_app", "app": "unity"})
        status, _ = read_until(ws, "status")
        assert status["app"] == "unity" and os.environ["ORVYN_3D_APP"] == "unity"
        ws.send_json({"type": "set_app", "app": "maya"})
        info, _ = read_until(ws, "info")
        assert "Unknown 3D app" in info["text"]
        assert read_until(ws, "status")[0]["app"] == "unity"  # unchanged
        ws.send_json({"type": "set_app", "app": "blender"})
        status, _ = read_until(ws, "status")
        assert status["app"] == "blender"


def test_missing_api_key_is_shown_not_crashed(tmp_path):
    def no_key():
        raise ConfigError("No Google API key found.")

    app = create_app(orvyn_factory=no_key, dist_dir=tmp_path)
    client = TestClient(app)
    assert "API key" in client.get("/api/status").json()["error"]
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "ask", "text": "hello"})
        answer, _ = read_until(ws, "answer")
    assert answer["problem"] is True and "API key" in answer["text"]


def test_friendly_error_reply_is_marked_as_problem(tmp_path):
    class Broken(FakeOrvyn):
        def ask(self, text, on_step=None):
            return MESSAGES["rate_limit"]

    client, _ = make_client(tmp_path, orvyn=Broken())
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "ask", "text": "hello"})
        answer, _ = read_until(ws, "answer")
    assert answer["problem"] is True


def test_approver_is_removed_after_each_question(tmp_path):
    client, _ = make_client(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "ask", "text": "add a cube"})
        read_until(ws, "answer")
    assert approval.request_approval("anything") is False  # back to "no approver = NO"
