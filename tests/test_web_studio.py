"""Tests for the Orvyn Studio features of the web UI (src/web_studio.py and its hooks in web_server.py).
No Gemini, Blender, Unity, microphone or browser: small fakes stand in for all of them."""
import json
import threading
import time

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from src import approval, game_tools, picture_tools, scene_tools, web_studio  # noqa: E402
from src.blender.client import set_client  # noqa: E402
from src.errors import MESSAGES  # noqa: E402
from src.web_server import OrvynSession, create_app  # noqa: E402

LEVEL = {"title": "Chameleon Gate", "mode": "gates", "colors": ["red", "blue"], "floor": {"width": 10, "length": 30},
         "player": {"x": 0, "y": -12, "color": "red"},
         "objects": [{"type": "gate", "x": 0, "y": 0, "color": "blue"}, {"type": "coin", "x": 1, "y": 3},
                     {"type": "goal", "x": 0, "y": 12}]}


class FakeOrvyn:
    def __init__(self):
        self.history, self.last_tool_calls, self.asked = [], [], []

    def reset(self):
        self.history = []

    def ask(self, text, on_step=None):
        self.asked.append(text)
        if "delete" in text:
            return "Deleted." if approval.request_approval("Orvyn wants to DELETE the object 'chair'") else "Kept."
        return f"Done: {text}"


class FakeScene:
    """Stands in for the socket client of Blender or Unity."""

    def __init__(self, replies=None):
        self.sent = []
        self.replies = {"ping": {"blender": "5.2.0", "unity": "6000.1"}, "list_objects": [
            {"name": "chair", "kind": "chair", "location": [0, 0, 0], "top": 0.9, "size": [0.45, 0.45, 0.9], "parent": None}],
            **(replies or {})}

    def send(self, command, **args):
        self.sent.append(command)
        reply = self.replies.get(command, "ok")
        return {"ok": False, "error": "not connected"} if reply is None else {"ok": True, "result": reply}


class FakeVoice(web_studio.Voice):
    def __init__(self, *heard):
        super().__init__()
        self.heard, self.spoken = list(heard), []

    def can_speak(self):
        return True

    def listen(self, for_answer=False):
        return self.heard.pop(0) if self.heard else None

    def speak(self, text):
        self.spoken.append(text)


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(scene_tools, "EXPORTS_DIR", tmp_path / "exports")
    monkeypatch.setattr(scene_tools, "SCENES_DIR", tmp_path / "scenes")
    monkeypatch.setattr(game_tools, "GAMES_DIR", tmp_path / "games")
    monkeypatch.setenv("ORVYN_3D_APP", "blender")   # put back after tests that switch
    yield
    set_client(None)


def make_session(**options):
    events = []
    session = OrvynSession(events.append, orvyn_factory=FakeOrvyn, approval_timeout=2, **options)
    return session, events


def connect(tmp_path, **options):
    app = create_app(orvyn_factory=FakeOrvyn, dist_dir=tmp_path / "dist", approval_timeout=2, **options)
    return TestClient(app), app.state.session


def read_until(ws, kind, limit=30):
    for _ in range(limit):
        event = ws.receive_json()
        if event["type"] == kind:
            return event
    raise AssertionError(f"no {kind} event")


def wait_for(check):
    for _ in range(200):
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("it did not happen in time")


# ----- buttons -----
def test_button_runs_the_tool_after_approval(tmp_path):
    client, session = connect(tmp_path)
    scene = FakeScene()
    set_client(scene)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "action", "name": "clear_scene"})
        assert read_until(ws, "user")["text"] == "Clear scene"
        question = read_until(ws, "approval_request")
        assert "clear_scene" not in scene.sent   # nothing happens before the yes
        ws.send_json({"type": "approval", "id": question["id"], "allow": True})
        answer = read_until(ws, "answer")
    assert answer["problem"] is False and "clear_scene" in scene.sent
    assert "Clear scene" in session.orvyn.history[0][1]   # Orvyn knows about the button


def test_denied_button_changes_nothing(tmp_path):
    client, _ = connect(tmp_path)
    scene = FakeScene()
    set_client(scene)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "action", "name": "delete_object", "args": {"name": "chair"}})
        question = read_until(ws, "approval_request")
        ws.send_json({"type": "approval", "id": question["id"], "allow": False})
        answer = read_until(ws, "answer")
    assert answer["problem"] is True and "delete_object" not in scene.sent


@pytest.mark.parametrize("name", ["run_blender_script", "write_file", "open_app", None, ["x"]])
def test_only_listed_tools_have_a_button(tmp_path, name):
    client, _ = connect(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "action", "name": name, "args": {"code": "x"}})
        assert read_until(ws, "info")["text"] == "Unknown button."


def test_bad_button_arguments_do_not_leave_orvyn_busy(tmp_path):
    client, session = connect(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "action", "name": "delete_object", "args": {}})
        assert read_until(ws, "answer")["problem"] is True
    assert session.busy is False


def test_other_websites_cannot_connect(tmp_path):
    client, _ = connect(tmp_path)
    for origin in ("https://evil.example", "http://127.0.0.1.evil.example", "null"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"origin": origin}):
                pass
    with client.websocket_connect("/ws", headers={"origin": "http://127.0.0.1:8765"}) as ws:
        assert ws.receive_json()["type"] == "status"


def test_game_chip_switches_to_unity_first(tmp_path):
    client, _ = connect(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ask", "text": "make a game", "app": "unity"})
        read_until(ws, "cleared")
        assert read_until(ws, "status")["app"] == "unity"
        assert read_until(ws, "answer")["text"] == "Done: make a game"


# ----- recent chats -----
def test_refresh_replays_the_chat(tmp_path):
    client, _ = connect(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ask", "text": "a lamp"})
        read_until(ws, "answer")
    with client.websocket_connect("/ws") as ws:
        replay = read_until(ws, "replay")
    assert [e["type"] for e in replay["events"]] == ["user", "answer"]
    assert replay["seq"] == replay["events"][-1]["seq"]


def test_open_question_is_in_the_replay():
    session, _ = make_session()
    worker = threading.Thread(target=session.ask_browser, args=("Delete it",))
    worker.start()
    wait_for(lambda: session._pending)
    question = session.replay()["approval"]
    assert question["description"] == "Delete it" and 0 < question["timeout"] <= 2
    session.deny_all_pending()
    worker.join(2)
    assert session.replay()["approval"] is None


def test_recent_chat_survives_a_restart_and_is_remembered(tmp_path):
    file = tmp_path / "chats.json"
    session, _ = make_session(state_file=file)
    session.send({"type": "user", "text": "add a red lamp"})
    session.send({"type": "answer", "text": "Added it.", "problem": False})
    again, _ = make_session(state_file=file)
    (chat,) = again.status()["recent"]
    assert chat["title"] == "add a red lamp" and again.replay()["events"] == []   # starts with an empty chat
    assert again.open_chat(chat["id"]) is None
    assert again.orvyn.history == [("user", "add a red lamp"), ("assistant", "Added it.")]
    assert again.open_chat("nope") == "That chat is no longer available."


def test_damaged_chat_file_is_ignored(tmp_path):
    file = tmp_path / "chats.json"
    for text in ("{not json", "[]"):
        file.write_text(text, encoding="utf-8")
        session, _ = make_session(state_file=file)
        assert session.status()["recent"] == []


def test_activity_matches_results_to_calls():
    store = web_studio.ChatStore()
    for name in ("a", "b"):
        store.record({"type": "tool_call", "name": "add_object", "args": {"name": name}})
    store.record({"type": "tool_result", "name": "add_object", "content": "Added a", "elapsed": 0.1})
    store.record({"type": "tool_result", "name": "add_object", "content": "ERROR: no", "elapsed": 0.1})
    rows = {row["args"]["name"]: (row["state"], row["result"]) for row in store.activity()}
    assert rows == {"a": ("ok", "Added a"), "b": ("failed", "ERROR: no")}


# ----- live preview -----
def test_scene_event_has_version_and_colours():
    session, _ = make_session(watcher=web_studio.SceneWatcher(lambda app: FakeScene()))
    session.send({"type": "tool_call", "name": "set_color", "args": {"name": "chair", "color": "red"}})
    session.send({"type": "tool_result", "name": "set_color", "content": "ok"})
    scene = session.scene()
    assert scene["connected"] and scene["version"] == "5.2.0"
    assert scene["objects"][0]["color"] == list(scene_tools.COLORS["red"])


def test_scene_not_connected():
    watcher = web_studio.SceneWatcher(lambda app: FakeScene({"ping": None, "list_objects": None}))
    scene = watcher.poll("blender")
    assert scene["connected"] is False and scene["objects"] == []


def test_unity_is_left_alone_while_it_builds():
    fake = FakeScene({"build_status": {"state": "building"}})
    assert web_studio.SceneWatcher(lambda app: fake).poll("unity")["connected"] is True
    assert fake.sent == ["build_status"]


def test_group_colour_script_parts_and_cameras():
    looks = web_studio.Looks()
    objects = [{"name": "car", "kind": "group"}, {"name": "car_wheel_2", "kind": "part", "parent": "car"},
               {"name": "Camera", "kind": "camera"}]
    code = 'for i in range(4):\n    part(f"car_wheel_{i + 1}", "cylinder", (1, 1, 1), (0, 0, 0), color="black", parent=car)'
    looks.observe("run_blender_script", {"code": code}, "The script ran.", objects)
    wheel = looks.decorate(objects)[1]
    assert wheel["shape"] == "cylinder" and wheel["color"] == list(scene_tools.COLORS["black"])
    looks.observe("set_color", {"name": "car", "color": "blue"}, "ok", objects)
    assert looks.decorate(objects)[1]["color"] == list(scene_tools.COLORS["blue"])
    assert len(looks.decorate(objects)) == 2   # the camera is not an object to show
    looks.observe("set_color", {"name": "car", "color": "red"}, "ERROR: not connected", objects)
    assert looks.decorate(objects)[1]["color"] == list(scene_tools.COLORS["blue"])


# ----- game card and files -----
def test_game_card_follows_the_build():
    card = web_studio.GameCard()
    assert card.view() == {"play": None}
    card.on_call("make_game", {"level_json": json.dumps(LEVEL)})
    card.on_result("make_game", "Built the game")
    card.on_call("build_game_exe", {"name": "chameleon gate"})
    view = card.view()
    assert view["title"] == "Chameleon Gate" and view["counts"] == {"gate": 1, "coin": 1, "goal": 1}
    assert view["spec"] and view["scene"] and view["exe"] == "building" and view["play"] is None
    exe = game_tools.GAMES_DIR / "chameleon_gate" / "chameleon_gate.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"x")
    (exe.parent / "UnityCrashHandler64.exe").write_bytes(b"x")
    card.on_result("build_game_exe", "Built it")
    assert card.view()["exe"] == "done" and card.view()["play"] == "chameleon_gate"
    assert [game["name"] for game in web_studio.list_files()["games"]] == ["chameleon_gate"]


def test_game_card_with_a_broken_plan():
    card = web_studio.GameCard()
    for plan in ("not json", "[]", "{}", None):
        card.on_call("make_game", {"level_json": plan})
        card.on_result("make_game", "ERROR: problems")
        assert card.view()["spec"] is False and card.view()["scene"] is False


def test_only_orvyns_folders_open():
    assert web_studio.open_folder("../..") == "Unknown folder."


# ----- voice -----
def test_spoken_request_is_asked(tmp_path):
    client, session = connect(tmp_path, voice=FakeVoice("add a lamp"), voice_replies=True)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "listen"})
        assert read_until(ws, "user")["text"] == "add a lamp"
        assert read_until(ws, "answer")["text"] == "Done: add a lamp"
        wait_for(lambda: session.voice.spoken)
    assert session.voice.spoken == ["Done: add a lamp"]


@pytest.mark.parametrize("heard, allowed", [("yes, delete it", True), ("no", False)])
def test_mic_answers_an_open_question(heard, allowed):
    session, _ = make_session(voice=FakeVoice(heard))
    results = []
    worker = threading.Thread(target=lambda: results.append(session.ask_browser("Delete it")))
    worker.start()
    wait_for(lambda: session._pending)
    assert session.listen() is None
    worker.join(2)
    assert results == [allowed]


def test_unclear_speech_never_approves():
    session, events = make_session(voice=FakeVoice("yes but maybe not"))
    results = []
    worker = threading.Thread(target=lambda: results.append(session.ask_browser("Delete it")))
    worker.start()
    wait_for(lambda: session._pending)
    session.listen()
    assert session._pending   # still waiting
    worker.join(4)
    assert results == [False] and any("clear yes or no" in e.get("text", "") for e in events)


def test_spoken_request_gets_a_spoken_approval():
    session, _ = make_session(voice=FakeVoice("yes"), voice_replies=True)
    assert session.try_start()
    assert session.run_ask("delete the chair", by_voice=True)["text"] == "Deleted."
    assert "permission" in session.voice.spoken[0]


def test_typed_request_does_not_open_the_microphone():
    session, _ = make_session(voice=FakeVoice("yes"), voice_replies=True)
    assert session.try_start()
    assert session.run_ask("delete the chair")["text"] == "Kept."   # nobody clicked: timed out as NO
    assert session.voice.heard == ["yes"]


def test_cancelled_microphone_is_ignored():
    session, events = make_session(voice=FakeVoice("add a lamp"))
    listen = session.voice.listen
    session.voice.listen = lambda for_answer=False: (session.stop_listening(), listen())[1]
    assert session.listen() is None
    assert events[-1] == {"type": "voice", "state": "idle", "heard": None}


# ----- reference image -----
def test_a_picture_alone_means_rebuild_it(tmp_path, monkeypatch):
    monkeypatch.setattr(web_studio, "describe_image", lambda url: "a red chair")
    client, session = connect(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ask", "text": " ", "image": "data:image/png;base64,AAAA"})
        read_until(ws, "answer")
    assert session.orvyn.asked[0].startswith("Rebuild this picture as a 3D scene.")


def test_reference_image_is_described_within_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(web_studio, "describe_image", lambda url: "a red chair " * 400)
    client, session = connect(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ask", "text": "build this", "image": "data:image/png;base64,AAAA"})
        read_until(ws, "answer")
        ws.send_json({"type": "ask", "text": "build this", "image": "https://example.com/a.png"})
        assert "PNG" in read_until(ws, "info")["text"]
    assert picture_tools.has_picture()      # for build_from_picture
    session.clear()
    assert not picture_tools.has_picture()
    (asked,) = session.orvyn.asked
    assert asked.startswith("build this") and "a red chair" in asked and len(asked) <= 2000


@pytest.mark.parametrize("ping, hint", [(None, True), ({"blender": "5.2.0"}, False)])
def test_ai_error_also_says_when_blender_is_not_connected(ping, hint):
    session, _ = make_session(watcher=web_studio.SceneWatcher(lambda app: FakeScene({"ping": ping})))
    session.orvyn.ask = lambda text, on_step=None: MESSAGES["slow"]
    session.scene()
    answer = session.run_ask("build a chair")
    assert answer["problem"] is True and answer["text"].startswith(MESSAGES["slow"])
    assert ("Blender isn't connected either" in answer["text"]) is hint
