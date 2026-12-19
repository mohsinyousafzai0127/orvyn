"""Orvyn Studio as a desktop app: the same page as the web UI, in its own window instead of a browser tab.

Start it with:   python -m src.desktop        (or double-click orvyn_app.bat)
Build the .exe:  double-click build_exe.bat   (the app appears in release\\Orvyn Studio)

The window is Microsoft Edge WebView2, which is part of Windows 11. The server from web_server.py runs
in a background thread on a free port of this computer and stops when the window is closed.
"""
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

from src import config
from src.config import ConfigError

logger = logging.getLogger("orvyn")

TITLE = "Orvyn Studio"
START_SECONDS = 90          # the first start of a fresh .exe can be slow while Windows scans it
WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
WEBVIEW2_KEY = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

LOADING_PAGE = """<!DOCTYPE html><html><body style="margin:0;height:100vh;display:grid;place-items:center;
background:#0a0817;color:#cfc8ee;font:16px 'Segoe UI',sans-serif"><div style="text-align:center">
<div style="font-size:34px;font-weight:700;background:linear-gradient(90deg,#8b5cf6,#ec4899,#f59e0b);
-webkit-background-clip:text;color:transparent">Orvyn Studio</div><p>Starting Orvyn...</p></div></body></html>"""

# MessageBox styles and answers
OK, YES_NO, WARNING, ANSWER_YES = 0x0, 0x4, 0x30, 6


def message_box(text: str, style: int = OK) -> int:
    """A normal Windows message box (an app without a console has no other way to say something)."""
    if sys.platform != "win32":
        print(text)
        return 0
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, style | 0x10000)   # 0x10000: come to the front


def has_webview2() -> bool:
    """Is the Edge WebView2 runtime installed? (Always on Windows 11, nearly always on Windows 10.)"""
    import winreg
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + WEBVIEW2_KEY),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + WEBVIEW2_KEY),
                       (winreg.HKEY_CURRENT_USER, "Software\\" + WEBVIEW2_KEY)):
        try:
            with winreg.OpenKey(root, path) as key:
                if winreg.QueryValueEx(key, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def already_open() -> bool:
    """True if Orvyn Studio is already running; its window is then brought to the front."""
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    already_open.mutex = kernel.CreateMutexW(None, False, "OrvynStudioDesktop")   # held until the app ends
    if ctypes.get_last_error() != 183:   # ERROR_ALREADY_EXISTS
        return False
    user = ctypes.windll.user32
    window = user.FindWindowW(None, TITLE)
    if window:
        if user.IsIconic(window):
            user.ShowWindow(window, 9)   # SW_RESTORE
        user.SetForegroundWindow(window)
    return True


def key_is_ready() -> bool:
    """Check for the Gemini key. Without one, open the .env settings file so the user can paste it."""
    try:
        config.get_api_key()
        return True
    except ConfigError:
        pass
    env_file, example = config.ROOT_DIR / ".env", config.ROOT_DIR / ".env.example"
    try:
        if not env_file.exists():
            shutil.copyfile(example, env_file)
    except OSError:
        message_box(f"Orvyn needs a Google API key, but could not create its settings file:\n{env_file}\n\n"
                    "Move the Orvyn Studio folder somewhere you can write to, such as Documents.", WARNING)
        return False
    message_box("Orvyn needs your Google API key once.\n\nNotepad will open the settings file. Put your key after "
                "GOOGLE_API_KEY= and save, then start Orvyn Studio again.\n\n"
                "Free key: https://aistudio.google.com/apikey")
    subprocess.Popen(["notepad.exe", str(env_file)])
    return False


class LocalServer:
    """The web UI server in a background thread, on a free port that only this computer can reach."""

    def __init__(self, page_factory=None):
        self.page_factory = page_factory or self._real_page
        self.session = None
        self.error = None
        self._server = None
        self._socket = socket.socket()
        self._socket.bind(("127.0.0.1", 0))   # 0 = Windows picks a free port
        self.url = f"http://127.0.0.1:{self._socket.getsockname()[1]}/"
        self._thread = threading.Thread(target=self._run, daemon=True, name="orvyn-server")

    @staticmethod
    def _real_page():
        from src.web_server import STATE_FILE, create_app   # slow import, so the window shows first
        return create_app(watch_scene=True, state_file=STATE_FILE, voice_replies=True)

    def _run(self) -> None:
        try:
            import uvicorn
            page = self.page_factory()
            self.session = getattr(page.state, "session", None)
            self._server = uvicorn.Server(uvicorn.Config(page, log_level="warning"))
            self._server.run(sockets=[self._socket])
        except BaseException as exc:   # uvicorn raises SystemExit when it cannot start
            logger.exception("The Orvyn server stopped")
            self.error = exc

    def start(self) -> None:
        self._thread.start()

    def wait_until_ready(self, seconds: float = START_SECONDS) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end and self._thread.is_alive():
            if self._server is not None and self._server.started:
                return True
            time.sleep(0.05)
        return False

    def busy(self) -> bool:
        return bool(self.session is not None and self.session.busy)

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
            self._thread.join(timeout=5)


def may_close(server: LocalServer) -> bool:
    """Closing in the middle of a request (for example a game build) asks first."""
    return not server.busy() or message_box(
        "Orvyn is still working. Close it anyway?", YES_NO | WARNING) == ANSWER_YES


def main() -> int:
    if sys.stdout is None:   # the .exe has no console, so there is nowhere to print
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if already_open():
        return 0
    if not key_is_ready():
        return 1
    if not has_webview2():
        message_box(f"Orvyn Studio needs the free Microsoft Edge WebView2 runtime:\n{WEBVIEW2_URL}", WARNING)
        return 1

    import webview
    from src.errors import setup_logging
    setup_logging()
    from src import unity_setup
    server = LocalServer()
    window = webview.create_window(TITLE, html=LOADING_PAGE, width=1440, height=900, min_size=(900, 620),
                                   background_color="#0a0817", text_select=True)
    window.events.closing += lambda: may_close(server)

    def pick_folder():
        """The normal Windows folder window, for "where should the Unity project be saved?"."""
        chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else None

    unity_setup.set_folder_picker(pick_folder)

    def load_page() -> None:
        server.start()
        if server.wait_until_ready():
            window.load_url(server.url)
        else:
            message_box(f"Orvyn could not start. The details are in:\n{config.LOG_DIR / 'orvyn.log'}", WARNING)
            window.destroy()

    # One fixed folder for the window's temporary files, so closed windows leave nothing behind in Temp.
    webview.start(load_page, gui="edgechromium", private_mode=True, storage_path=str(config.LOG_DIR / "window"))
    server.stop()
    logging.shutdown()
    os._exit(0)   # a request that is still waiting for Gemini must not keep a hidden Orvyn running


if __name__ == "__main__":
    raise SystemExit(main())
