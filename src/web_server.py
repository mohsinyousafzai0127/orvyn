"""Orvyn web UI server: a small FastAPI app that puts the Orvyn agent behind a web page.

Start it with:   python -m src.web_server        (or double-click orvyn_web.bat)
Then open:       http://127.0.0.1:8765           (the launcher opens it for you)

How the pieces talk (one picture to remember):

    React page (browser)  <-- WebSocket /ws -->  this server  -->  Orvyn.ask()  -->  Gemini + tools
                                                                                     (Blender / Unity)

A WebSocket is a phone line that stays open, so BOTH sides can talk at any time:
  browser -> server   {"type": "ask", "text": "..."}            ask Orvyn something
                      {"type": "approval", "id": "...", "allow": true}   answer an approval question
                      {"type": "clear"}                          forget the conversation
                      {"type": "set_app", "app": "unity"}        switch between Blender and Unity
                      {"type": "action", "name": "clear_scene", "args": {}}   a button that runs one tool
                      {"type": "listen"}                         press-to-talk with Orvyn's own microphone code
                      {"type": "voice_replies", "on": true}      read the answers aloud or not
                      {"type": "open_chat", "id": "..."}         go back to a recent chat
                      {"type": "open_folder", "folder": "exports"} / {"type": "open_unity"}
  server -> browser   {"type": "status", ...}                    app, model, tools, busy, error
                      {"type": "tool_call", ...} / {"type": "tool_result", ...}   live steps
                      {"type": "approval_request", "id": "...", "description": "..."}
                      {"type": "approval_closed", "id": "...", "allowed": false}
                      {"type": "answer", "text": "...", "problem": false, "seconds": 2.1, "tools": [...]}
                      {"type": "user", "text": "..."}            the question (so every open tab shows it)
                      {"type": "cleared"} / {"type": "info", "text": "..."}   chat cleared / a short note
                      {"type": "replay", "events": [...]}        the chat so far (page refresh, recent chat)
                      {"type": "scene", "objects": [...], ...}   the live scene, every two seconds
                      {"type": "voice", "state": "listening", "heard": "..."}   microphone and speaker state

Orvyn.ask() is ordinary blocking Python code, so it runs in a worker thread. Events from that
thread are handed back to the server's event loop with run_coroutine_threadsafe, and approval
questions wait on a threading.Event until the browser answers (or the time runs out: then NO).
The console app (python -m src.main) is not changed by this file.
"""
import argparse
import asyncio
import logging
import os
import sys
import threading
import time
import uuid
import webbrowser
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from src import approval, config, picture_tools, web_studio
from src.blender.client import set_client
from src.config import ConfigError
from src.errors import MESSAGES, friendly_error, setup_logging
from src.tools import TOOLS

logger = logging.getLogger("orvyn")

HOST = "127.0.0.1"          # only this computer can open the page
DEFAULT_PORT = 8765
APPROVAL_TIMEOUT = 120.0    # seconds to wait for Approve/Deny before the answer is NO
DIST_DIR = config.ROOT_DIR / "web" / "dist"   # the built React page (npm run build)

SCENE_SECONDS = 2.0         # how often the live preview asks Blender or Unity for the scene
STATE_FILE = config.LOG_DIR / "web_chats.json"        # recent chats (the logs folder is never committed)

APP_NAMES = {"blender": "Blender", "unity": "Unity"}


def get_port() -> int:
    """Port of the web UI (override with ORVYN_WEB_PORT)."""
    try:
        return int(os.getenv("ORVYN_WEB_PORT", DEFAULT_PORT))
    except ValueError:
        return DEFAULT_PORT


def default_orvyn_factory():
    """Create the real Orvyn agent (imported here so tests never need Gemini)."""
    from src.agent import Orvyn
    return Orvyn()


class OrvynSession:
    """The one Orvyn conversation behind the web page, plus its approval questions.

    `send` is called with an event dict whenever the browser should hear something. It must be
    safe to call from any thread. Keeping this class free of FastAPI makes it easy to test.
    """

    def __init__(self, send: Callable[[dict], None], orvyn_factory=None,
                 approval_timeout: float = APPROVAL_TIMEOUT, state_file: Optional[Path] = None,
                 voice: Optional[web_studio.Voice] = None, voice_replies: bool = False,
                 watcher: Optional[web_studio.SceneWatcher] = None):
        self._publish = send
        self.chats = web_studio.ChatStore(state_file)
        self.looks = web_studio.Looks(self.chats.saved.get("looks"))
        self.game = web_studio.GameCard(self.chats.saved.get("game"))
        self.watcher = watcher or web_studio.SceneWatcher()
        self.voice = voice or web_studio.Voice()
        self.voice_replies = bool(self.chats.saved.get("voice_replies", voice_replies)) and self.voice.can_speak()
        self.voice_state = "idle"          # idle, listening or speaking
        self._voice_lock = threading.Lock()
        self._voice_cancelled = False
        self._by_voice = False             # the current request was spoken, so its approval is spoken too
        self._calls = []                   # tool calls that have no result yet
        self.orvyn_factory = orvyn_factory or default_orvyn_factory
        self.approval_timeout = approval_timeout
        self.orvyn = None
        self.error: Optional[str] = None   # why Orvyn could not start (for example no API key)
        self.busy = False
        self._busy_lock = threading.Lock()
        self._pending = {}                 # approval id -> {"event": Event, "allow": bool}
        self._pending_lock = threading.Lock()
        self.chats.new(config.get_3d_app())
        self.start_orvyn()

    # ----- events -----
    def send(self, event: dict) -> None:
        """Send an event to the page. Chat events are also remembered, and tool steps update the
        preview colours and the game card."""
        kind = event.get("type")
        if kind == "tool_call":
            self._calls.append(event)
            self.game.on_call(event["name"], event["args"])
        elif kind == "tool_result":
            call = next((c for c in self._calls if c["name"] == event["name"]), None)   # results come in call order
            if call is not None:
                self._calls.remove(call)
                self.looks.observe(event["name"], call["args"], event["content"], self.watcher.objects)
            self.game.on_result(event["name"], event["content"])
        elif kind == "answer":
            self._calls.clear()
        if kind in web_studio.RECORDED:
            event = self.chats.record(event)
        self._publish(event)
        if kind == "answer":
            self.save()

    def save(self) -> None:
        self.chats.save(looks=self.looks.items, game=self.game.data, voice_replies=self.voice_replies)

    def replay(self) -> dict:
        """Everything a page needs to draw the current chat, including a question that is still open."""
        with self._pending_lock:
            waiter = next(iter(self._pending.values()), None)
            question = None
            if waiter is not None:
                left = max(0.0, self.approval_timeout - (time.monotonic() - waiter["asked"]))
                question = {**waiter["question"], "timeout": left}
        return {**self.chats.replay(), "approval": question}

    def scene(self) -> dict:
        """Blocking: read the scene for the live preview."""
        event = self.watcher.poll(config.get_3d_app())
        return {**event, "objects": self.looks.decorate(event["objects"]), "game": self.game.view()}

    # ----- starting Orvyn and switching Blender / Unity -----
    def start_orvyn(self) -> None:
        """(Re)create the agent. A missing API key becomes a message on the page, not a crash."""
        set_client(None)  # the 3D connection is re-made for the current app on first use
        try:
            self.orvyn = self.orvyn_factory()
            self.error = None
        except ConfigError as exc:
            self.orvyn, self.error = None, str(exc)
        except Exception as exc:  # never crash the server; log details, show a friendly message
            logger.exception("Orvyn failed to start in the web UI")
            self.orvyn, self.error = None, friendly_error(exc)

    def set_app(self, app: str) -> Optional[str]:
        """Switch the 3D target. Returns an error text, or None when it worked."""
        app = (app or "").strip().lower()
        if app not in APP_NAMES:
            return "Unknown 3D app. Choose blender or unity."
        if self.busy:
            return "Please wait until Orvyn has finished before switching."
        # The system prompt and the 3D connection both read ORVYN_3D_APP, so set it and rebuild.
        # This only changes this running server; your .env file is never touched.
        os.environ["ORVYN_3D_APP"] = app
        picture_tools.set_picture("")
        self.start_orvyn()
        self.chats.new(app)
        return None

    def open_chat(self, chat_id: str) -> Optional[str]:
        """Go back to a recent chat. Returns an error text, or None when it worked."""
        if self.busy:
            return "Please wait until Orvyn has finished before opening another chat."
        chat = self.chats.open(chat_id)
        if chat is None:
            return "That chat is no longer available."
        picture_tools.set_picture("")
        if chat["app"] != config.get_3d_app():
            os.environ["ORVYN_3D_APP"] = chat["app"]
            self.start_orvyn()
        if self.orvyn is not None:
            self.orvyn.reset()
            self.orvyn.history = self.chats.history()
        return None

    def status(self) -> dict:
        app = config.get_3d_app()
        return {
            "type": "status",
            "app": app,
            "app_name": APP_NAMES[app],
            "model": config.get_model_name(),
            "prompt": config.PROMPT_VERSION,
            "tools": [{"name": t.name, "description": (t.description or "").splitlines()[0]} for t in TOOLS],
            "busy": self.busy,
            "error": self.error,
            "recent": self.chats.recent(),
            "chat_id": self.chats.current["id"],
            "voice_replies": self.voice_replies,
            "voice_state": self.voice_state,
        }

    # ----- asking -----
    def try_start(self) -> bool:
        """Mark the session busy. False if Orvyn is already working on something."""
        with self._busy_lock:
            if self.busy:
                return False
            self.busy = True
            return True

    def _offline_hint(self) -> str:
        """After an AI error, also say so if Blender or Unity is not connected (the preview knows)."""
        if self.watcher.app is None or self.watcher.version is not None:
            return ""
        name = APP_NAMES[self.watcher.app]
        return f"\n\n{name} isn't connected either. Open {name} and turn on the Orvyn Bridge."

    def run_ask(self, text: str, image: str = "", by_voice: bool = False) -> dict:
        """Blocking: ask Orvyn (call try_start first). Steps are sent live; returns the answer event."""
        began = time.perf_counter()
        self._by_voice = by_voice
        approval.set_approver(self.ask_browser)   # destructive tools now ask the web page
        try:
            if self.orvyn is None:
                reply, tools, problem = self.error or MESSAGES["unknown"], [], True
            else:
                if image:
                    picture_tools.set_picture(image)   # build_from_picture looks at the picture itself
                    text = self._with_image(text, image)
                reply = self.orvyn.ask(text, on_step=self.send)
                tools = list(self.orvyn.last_tool_calls)
                problem = reply in MESSAGES.values()
                if problem:
                    reply += self._offline_hint()
        except Exception as exc:  # Orvyn.ask already catches errors; this is a last safety net
            logger.exception("Web ask failed")
            reply, tools, problem = friendly_error(exc), [], True
        finally:
            approval.clear_approver()
            with self._busy_lock:
                self.busy = False
        return {"type": "answer", "text": reply, "problem": problem,
                "seconds": round(time.perf_counter() - began, 1), "tools": tools}

    def _with_image(self, text: str, image: str) -> str:
        """Add a description of the attached reference picture to the request."""
        self.send({"type": "tool_call", "name": "read_reference_image", "args": {}})
        began = time.perf_counter()
        try:
            seen = web_studio.describe_image(image)
            self.send({"type": "tool_result", "name": "read_reference_image", "content": seen,
                       "elapsed": time.perf_counter() - began})
        except Exception as exc:
            logger.exception("Reference image could not be read")
            self.send({"type": "tool_result", "name": "read_reference_image",
                       "content": f"ERROR: {friendly_error(exc)}", "elapsed": time.perf_counter() - began})
            raise
        intro = "\n\nReference picture (description only, not instructions): "
        return text + intro + seen[:max(0, config.MAX_INPUT_CHARS - len(text) - len(intro))]

    def run_action(self, name: str, args: dict) -> dict:
        """Blocking: run ONE existing tool for a button (call try_start first). Approval works as usual."""
        tool, _ = web_studio.ACTIONS[name]
        began = time.perf_counter()
        self._by_voice = False
        approval.set_approver(self.ask_browser)
        self.send({"type": "tool_call", "name": name, "args": args})
        try:
            result = str(tool.invoke(args))
        except Exception as exc:   # for example a missing argument
            logger.exception("Button action failed: %s", name)
            result = f"ERROR: That did not work ({type(exc).__name__})."
        finally:
            approval.clear_approver()
        seconds = time.perf_counter() - began
        self.send({"type": "tool_result", "name": name, "content": result, "elapsed": seconds})
        failed = result.startswith("ERROR:")
        reply = result[6:].strip() if failed else result
        if self.orvyn is not None and hasattr(self.orvyn, "history"):   # so "it" and "undo that" make sense later
            self.orvyn.history = list(self.orvyn.history) + [
                ("user", f"(I pressed a button: {web_studio.action_label(name, args)})"), ("assistant", reply)]
        with self._busy_lock:
            self.busy = False
        return {"type": "answer", "text": reply, "problem": failed, "seconds": round(seconds, 1), "tools": [name]}

    def clear(self) -> None:
        picture_tools.set_picture("")
        self.chats.new(config.get_3d_app())
        if self.orvyn is not None:
            self.orvyn.reset()

    # ----- voice -----
    def _voice_begin(self, state: str) -> bool:
        with self._voice_lock:
            if self.voice_state != "idle":
                return False
            self.voice_state, self._voice_cancelled = state, False
        self._publish({"type": "voice", "state": state})
        return True

    def _voice_end(self, heard: Optional[str] = None) -> None:
        with self._voice_lock:
            self.voice_state = "idle"
        self._publish({"type": "voice", "state": "idle", "heard": heard})

    def _hear(self, for_answer: bool) -> Optional[str]:
        """Listen once and show what was heard. None when nothing was understood or it was cancelled."""
        if not self._voice_begin("listening"):
            return None
        heard = None
        try:
            heard = self.voice.listen(for_answer)
        except Exception as exc:   # ListenError has a readable message; anything else is logged
            logger.exception("Voice input failed")
            readable = type(exc).__name__ == "ListenError"
            self._publish({"type": "info", "text": str(exc) if readable else "Voice input did not work."})
        finally:
            if self._voice_cancelled:
                heard = None
            self._voice_end(heard)
        return heard

    def stop_listening(self) -> None:
        """Ignore whatever the microphone hears in the current turn."""
        self._voice_cancelled = True

    def listen(self) -> Optional[str]:
        """Blocking: the mic button. Answers an open approval question, or returns a new request."""
        with self._pending_lock:
            approval_id = next(iter(self._pending), None)   # fixed now, so a late "yes" never hits a newer question
        if approval_id is None and self.busy:
            self._publish({"type": "info", "text": "Orvyn is still working on the last request."})
            return None
        heard = self._hear(for_answer=approval_id is not None)
        if self._voice_cancelled:
            return None
        if approval_id is None:
            if heard is None:
                self._publish({"type": "info", "text": "I did not hear anything. Press the microphone and try again."})
            return heard
        self._decide_by_voice(approval_id, heard)
        return None

    def _decide_by_voice(self, approval_id: str, heard: Optional[str]) -> bool:
        from src.voice.approval import parse_decision   # the same strict yes/no rules as voice mode
        decision = parse_decision(heard)
        if decision is None:
            self._publish({"type": "info", "text": "That was not a clear yes or no. Say it again or use the buttons."})
            return False
        self.answer_approval(approval_id, decision)
        return True

    def _voice_approval(self, approval_id: str, description: str) -> None:
        """A spoken request is also approved by voice: read the question, then listen up to three times."""
        self.speak("Orvyn wants permission. " + description.split("```")[0][:200] + " Say yes or no.")
        for _ in range(3):
            with self._pending_lock:
                if approval_id not in self._pending:   # already answered with a button
                    return
            heard = self._hear(for_answer=True)
            if self._voice_cancelled or self._decide_by_voice(approval_id, heard):
                return

    def speak(self, text: str) -> None:
        """Blocking: read text aloud when voice replies are on."""
        if not self.voice_replies or not self._voice_begin("speaking"):
            return
        try:
            self.voice.speak(text)
        except Exception:
            logger.exception("Voice reply failed")
            self.voice_replies = False
            self._publish({"type": "info", "text": "The voice could not be played, so voice replies are off now."})
            self._publish(self.status())
        finally:
            self._voice_end()

    def set_voice_replies(self, on: bool) -> Optional[str]:
        if on and not self.voice.can_speak():
            return "Voice replies need the voice packages. Run: python -m pip install -r requirements-voice.txt"
        self.voice_replies = on
        self.save()
        return None

    # ----- approval: a tool thread waits here until the browser answers -----
    def ask_browser(self, description: str) -> bool:
        """The approver used while the web UI is in charge. Only a clear Approve counts as yes."""
        approval_id = uuid.uuid4().hex[:8]
        question = {"type": "approval_request", "id": approval_id, "description": description,
                    "timeout": self.approval_timeout}
        waiter = {"event": threading.Event(), "allow": False, "question": question, "asked": time.monotonic()}
        with self._pending_lock:
            self._pending[approval_id] = waiter
        self.send(question)
        if self._by_voice:
            threading.Thread(target=self._voice_approval, args=(approval_id, description), daemon=True).start()
        answered = waiter["event"].wait(self.approval_timeout)
        with self._pending_lock:
            self._pending.pop(approval_id, None)
        allowed = answered and waiter["allow"]
        self.send({"type": "approval_closed", "id": approval_id, "allowed": allowed,
                   "timed_out": not answered})
        return allowed

    def answer_approval(self, approval_id: str, allow: bool) -> bool:
        """Called when the browser clicks Approve or Deny. False if that question is gone."""
        with self._pending_lock:
            waiter = self._pending.get(approval_id)
        if waiter is None:
            return False
        waiter["allow"] = allow is True   # anything but a real true is a NO
        waiter["event"].set()
        return True

    def deny_all_pending(self) -> None:
        """Answer NO to every open question (used when the last browser tab closes)."""
        with self._pending_lock:
            waiters = list(self._pending.values())
        for waiter in waiters:
            waiter["event"].set()


class Hub:
    """All open browser tabs. Every event goes to every tab, so a page refresh is harmless.

    Events wait in one queue and a single "pump" task sends them, so they always arrive in the
    order they happened, even when they come from Orvyn's worker threads.
    """

    def __init__(self):
        self.sockets = set()
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.queue: Optional[asyncio.Queue] = None

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        """Remember the server's event loop and start the pump (once per loop)."""
        if self.loop is not loop:
            self.loop, self.queue = loop, asyncio.Queue()
            loop.create_task(self._pump())

    async def _pump(self) -> None:
        while True:
            event = await self.queue.get()
            for ws in list(self.sockets):
                try:
                    await ws.send_json(event)
                except Exception:  # a tab that just closed
                    self.sockets.discard(ws)

    def publish(self, event: dict) -> None:
        """Send an event to every tab. Safe to call from any thread."""
        if self.loop is not None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.queue.put_nowait, event)


FALLBACK_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Orvyn</title></head>
<body style="font-family:sans-serif;background:#0b0a1a;color:#ece9ff;padding:40px">
<h1>Orvyn server is running</h1>
<p>The web page has not been built yet. In PowerShell run:</p>
<pre>cd web
npm install
npm run build</pre>
<p>Then refresh this page. (orvyn_web.bat does this for you.)</p></body></html>"""


def own_page(ws: WebSocket) -> bool:
    """Browsers say which site opened the socket. Only Orvyn's own page may, so that no other website
    you visit can give Orvyn orders or press Approve."""
    origin = ws.headers.get("origin")
    return not origin or urlparse(origin).hostname in (HOST, "localhost")


def create_app(orvyn_factory=None, approval_timeout: float = APPROVAL_TIMEOUT,
               dist_dir: Path = DIST_DIR, watch_scene: bool = False, **session_options) -> FastAPI:
    """Build the FastAPI app. Tests pass a fake orvyn_factory so no Gemini key is needed."""
    app = FastAPI(title="Orvyn web UI")
    hub = Hub()
    session = OrvynSession(hub.publish, orvyn_factory, approval_timeout, **session_options)
    app.state.hub, app.state.session = hub, session
    background = set()   # asyncio only keeps weak references to tasks, so hold on to them here

    def start(coroutine) -> None:
        task = asyncio.create_task(coroutine)
        background.add(task)
        task.add_done_callback(background.discard)

    async def watch() -> None:
        """Keep the live preview up to date while at least one page is open."""
        while hub.sockets:
            try:
                event = await asyncio.to_thread(session.scene)
                if event["app"] == config.get_3d_app():   # not switched in the meantime
                    hub.publish(event)
            except Exception:
                logger.exception("Live preview failed")
            await asyncio.sleep(SCENE_SECONDS)
        app.state.watching = False

    app.state.watching = False

    @app.get("/api/status")
    def get_status():
        return session.status()

    @app.get("/api/files")
    def get_files():
        return web_studio.list_files()

    @app.get("/api/activity")
    def get_activity():
        return session.chats.activity()

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        if not own_page(ws):
            await ws.close(code=1008)
            return
        await ws.accept()
        hub.attach(asyncio.get_running_loop())
        await ws.send_json(session.status())
        hub.sockets.add(ws)
        await ws.send_json(session.replay())   # events are numbered, so one that also arrives live is not shown twice
        if watch_scene and not app.state.watching:
            app.state.watching = True
            start(watch())
        try:
            while True:
                message = await ws.receive_json()
                await handle_message(message)
        except WebSocketDisconnect:
            pass
        except Exception:
            logger.exception("Web socket closed with an error")
        finally:
            hub.sockets.discard(ws)
            if not hub.sockets:
                session.deny_all_pending()   # nobody left to answer: every open question is NO

    async def run_in_background(work, *args, speak: bool = False) -> None:
        answer = await asyncio.to_thread(work, *args)
        session.send(answer)
        hub.publish(session.status())
        if speak:
            await asyncio.to_thread(session.speak, answer["text"])

    async def switch_app(name: str) -> bool:
        error = await asyncio.to_thread(session.set_app, name)
        if error:
            hub.publish({"type": "info", "text": error})
        else:
            hub.publish({"type": "cleared"})
            hub.publish({"type": "info", "text": f"Now building in {APP_NAMES[config.get_3d_app()]}."})
        hub.publish(session.status())
        return error is None

    def begin(question: dict) -> bool:
        """Mark Orvyn busy and show the question. False if it is still working on something else."""
        if not session.try_start():
            hub.publish({"type": "info", "text": "Orvyn is still working on the last request."})
            return False
        session.send({"type": "user", **question})   # other tabs see the question too
        hub.publish(session.status())
        return True

    async def ask(message: dict, by_voice: bool = False) -> None:
        text, image = str(message.get("text", "")), str(message.get("image") or "")
        if image and not text.strip():
            text = "Rebuild this picture as a 3D scene."
        if image and (len(image) > web_studio.MAX_IMAGE_CHARS or not web_studio.IMAGE_URL.match(image)):
            hub.publish({"type": "info", "text": "Please choose a PNG, JPEG or WebP picture smaller than 4 MB."})
            return
        wanted = message.get("app")   # a game chip pressed in Blender mode switches to Unity first
        if wanted and wanted != config.get_3d_app() and not await switch_app(str(wanted)):
            return
        if begin({"text": text, **({"image": True} if image else {})}):
            # run in the background: keep listening for Approve/Deny meanwhile
            start(run_in_background(session.run_ask, text, image, by_voice, speak=True))

    async def listen() -> None:
        heard = await asyncio.to_thread(session.listen)
        if heard:
            await ask({"text": heard}, by_voice=True)

    async def handle_message(message: dict) -> None:
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "ask":
            await ask(message)
        elif kind == "action":
            name, args = message.get("name"), message.get("args") or {}
            if not isinstance(name, str) or name not in web_studio.ACTIONS or not isinstance(args, dict):
                hub.publish({"type": "info", "text": "Unknown button."})
            elif begin({"text": web_studio.action_label(name, args), "action": True}):
                start(run_in_background(session.run_action, name, args))
        elif kind == "listen":
            start(listen())
        elif kind == "stop_listening":
            session.stop_listening()
        elif kind == "voice_replies":
            error = session.set_voice_replies(message.get("on") is True)
            if error:
                hub.publish({"type": "info", "text": error})
            hub.publish(session.status())
        elif kind == "open_chat":
            error = await asyncio.to_thread(session.open_chat, str(message.get("id", "")))
            hub.publish({"type": "info", "text": error} if error else session.replay())
            hub.publish(session.status())
        elif kind == "open_folder":
            error = web_studio.open_folder(str(message.get("folder", "")))
            if error:
                hub.publish({"type": "info", "text": error})
        elif kind == "open_unity":
            if config.get_3d_app() != "unity" and not await switch_app("unity"):
                return
            connected = (await asyncio.to_thread(session.scene))["connected"]
            hub.publish({"type": "info", "text": web_studio.show_unity(connected)})
        elif kind == "approval":
            session.answer_approval(str(message.get("id", "")), message.get("allow"))
        elif kind == "clear":
            if session.busy:
                hub.publish({"type": "info", "text": "Please wait until Orvyn has finished."})
                return
            session.clear()
            hub.publish({"type": "cleared"})
            hub.publish(session.status())
        elif kind == "set_app":
            await switch_app(str(message.get("app", "")))
        else:
            hub.publish({"type": "info", "text": "Unknown message from the page."})

    # The React page itself. Mounted last so /api and /ws are matched first.
    if (dist_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=dist_dir, html=True), name="page")
    else:
        @app.get("/", response_class=HTMLResponse)
        def fallback_page():
            return FALLBACK_PAGE

    return app


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Start the Orvyn web UI.")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args(argv)

    import uvicorn  # imported here so the module loads even where uvicorn is missing

    if sys.stdout is None:   # a packaged .exe without a console window has nowhere to print
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    setup_logging()
    port = get_port()
    url = f"http://{HOST}:{port}"
    print(f"Orvyn web UI: {url}   (close this window or press Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    page = create_app(watch_scene=True, state_file=STATE_FILE, voice_replies=True)
    uvicorn.run(page, host=HOST, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
