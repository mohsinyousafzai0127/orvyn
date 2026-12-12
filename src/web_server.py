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
  server -> browser   {"type": "status", ...}                    app, model, tools, busy, error
                      {"type": "tool_call", ...} / {"type": "tool_result", ...}   live steps
                      {"type": "approval_request", "id": "...", "description": "..."}
                      {"type": "approval_closed", "id": "...", "allowed": false}
                      {"type": "answer", "text": "...", "problem": false, "seconds": 2.1, "tools": [...]}
                      {"type": "user", "text": "..."}            the question (so every open tab shows it)
                      {"type": "cleared"} / {"type": "info", "text": "..."}   chat cleared / a short note

Orvyn.ask() is ordinary blocking Python code, so it runs in a worker thread. Events from that
thread are handed back to the server's event loop with run_coroutine_threadsafe, and approval
questions wait on a threading.Event until the browser answers (or the time runs out: then NO).
The console app (python -m src.main) is not changed by this file.
"""
import argparse
import asyncio
import logging
import os
import threading
import time
import uuid
import webbrowser
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from src import approval, config
from src.blender.client import set_client
from src.config import ConfigError
from src.errors import MESSAGES, friendly_error, setup_logging
from src.tools import TOOLS

logger = logging.getLogger("orvyn")

HOST = "127.0.0.1"          # only this computer can open the page
DEFAULT_PORT = 8765
APPROVAL_TIMEOUT = 120.0    # seconds to wait for Approve/Deny before the answer is NO
DIST_DIR = config.ROOT_DIR / "web" / "dist"   # the built React page (npm run build)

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
                 approval_timeout: float = APPROVAL_TIMEOUT):
        self.send = send
        self.orvyn_factory = orvyn_factory or default_orvyn_factory
        self.approval_timeout = approval_timeout
        self.orvyn = None
        self.error: Optional[str] = None   # why Orvyn could not start (for example no API key)
        self.busy = False
        self._busy_lock = threading.Lock()
        self._pending = {}                 # approval id -> {"event": Event, "allow": bool}
        self._pending_lock = threading.Lock()
        self.start_orvyn()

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
        self.start_orvyn()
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
        }

    # ----- asking -----
    def try_start(self) -> bool:
        """Mark the session busy. False if Orvyn is already working on something."""
        with self._busy_lock:
            if self.busy:
                return False
            self.busy = True
            return True

    def run_ask(self, text: str) -> dict:
        """Blocking: ask Orvyn (call try_start first). Steps are sent live; returns the answer event."""
        began = time.perf_counter()
        approval.set_approver(self.ask_browser)   # destructive tools now ask the web page
        try:
            if self.orvyn is None:
                reply, tools, problem = self.error or MESSAGES["unknown"], [], True
            else:
                reply = self.orvyn.ask(text, on_step=self.send)
                tools = list(self.orvyn.last_tool_calls)
                problem = reply in MESSAGES.values()
        except Exception as exc:  # Orvyn.ask already catches errors; this is a last safety net
            logger.exception("Web ask failed")
            reply, tools, problem = friendly_error(exc), [], True
        finally:
            approval.clear_approver()
            with self._busy_lock:
                self.busy = False
        return {"type": "answer", "text": reply, "problem": problem,
                "seconds": round(time.perf_counter() - began, 1), "tools": tools}

    def clear(self) -> None:
        if self.orvyn is not None:
            self.orvyn.reset()

    # ----- approval: a tool thread waits here until the browser answers -----
    def ask_browser(self, description: str) -> bool:
        """The approver used while the web UI is in charge. Only a clear Approve counts as yes."""
        approval_id = uuid.uuid4().hex[:8]
        waiter = {"event": threading.Event(), "allow": False}
        with self._pending_lock:
            self._pending[approval_id] = waiter
        self.send({"type": "approval_request", "id": approval_id, "description": description,
                   "timeout": self.approval_timeout})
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
<body style="font-family:sans-serif;background:#f5efe3;color:#3b2a5c;padding:40px">
<h1>Orvyn server is running</h1>
<p>The web page has not been built yet. In PowerShell run:</p>
<pre>cd web
npm install
npm run build</pre>
<p>Then refresh this page. (orvyn_web.bat does this for you.)</p></body></html>"""


def create_app(orvyn_factory=None, approval_timeout: float = APPROVAL_TIMEOUT,
               dist_dir: Path = DIST_DIR) -> FastAPI:
    """Build the FastAPI app. Tests pass a fake orvyn_factory so no Gemini key is needed."""
    app = FastAPI(title="Orvyn web UI")
    hub = Hub()
    session = OrvynSession(hub.publish, orvyn_factory, approval_timeout)
    app.state.hub, app.state.session = hub, session

    @app.get("/api/status")
    def get_status():
        return session.status()

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await ws.accept()
        hub.attach(asyncio.get_running_loop())
        hub.sockets.add(ws)
        await ws.send_json(session.status())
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

    async def run_in_background(text: str) -> None:
        answer = await asyncio.to_thread(session.run_ask, text)
        hub.publish(answer)
        hub.publish(session.status())

    async def handle_message(message: dict) -> None:
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "ask":
            text = str(message.get("text", ""))
            if not session.try_start():
                hub.publish({"type": "info", "text": "Orvyn is still working on the last request."})
                return
            hub.publish({"type": "user", "text": text})   # other tabs see the question too
            hub.publish(session.status())
            asyncio.create_task(run_in_background(text))   # keep listening for Approve/Deny meanwhile
        elif kind == "approval":
            session.answer_approval(str(message.get("id", "")), message.get("allow"))
        elif kind == "clear":
            if session.busy:
                hub.publish({"type": "info", "text": "Please wait until Orvyn has finished."})
                return
            session.clear()
            hub.publish({"type": "cleared"})
        elif kind == "set_app":
            error = await asyncio.to_thread(session.set_app, str(message.get("app", "")))
            if error:
                hub.publish({"type": "info", "text": error})
            else:
                hub.publish({"type": "cleared"})
                hub.publish({"type": "info", "text": f"Now building in {APP_NAMES[config.get_3d_app()]}."})
            hub.publish(session.status())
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

    setup_logging()
    port = get_port()
    url = f"http://{HOST}:{port}"
    print(f"Orvyn web UI: {url}   (close this window or press Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run(create_app(), host=HOST, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
