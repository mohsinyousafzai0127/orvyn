"""Socket client: sends one JSON command to the 3D app and returns its reply.

The 3D app (Blender with the Orvyn Bridge add-on, or later a Unity listener) speaks a tiny protocol:
    Orvyn sends one line:   {"command": "add_object", "args": {"kind": "cube", "name": "box"}}
    the app answers a line: {"ok": true, "result": ...}   or   {"ok": false, "error": "..."}

Rules, the same as Orvyn's tools:
  - send() never raises. Every problem becomes {"ok": False, "error": "<plain message>"}.
  - Only one command is in flight at a time (a lock), even if the model calls several tools at once.
  - Only 127.0.0.1 is used, so commands never leave this computer.
"""
import json
import logging
import os
import socket
import threading

logger = logging.getLogger("orvyn")

HOST = "127.0.0.1"
DEFAULT_PORT = 9876
CONNECT_TIMEOUT = 3.0    # local, so instant if Blender is listening; Windows takes ~2 s to refuse
REPLY_TIMEOUT = 20.0     # a big preset can take a moment; the add-on itself gives up after 15 s
MAX_REPLY_BYTES = 1_000_000


def get_port() -> int:
    """Port of the 3D app (override with ORVYN_BLENDER_PORT, 1024 to 65535)."""
    try:
        port = int(os.getenv("ORVYN_BLENDER_PORT", DEFAULT_PORT))
    except ValueError:
        return DEFAULT_PORT
    return port if 1024 <= port <= 65535 else DEFAULT_PORT


def _fail(message: str) -> dict:
    return {"ok": False, "error": message}


class SceneClient:
    """Talks to one 3D app. `app_name` is only used to write clear messages."""

    def __init__(self, port: int = None, app_name: str = "Blender",
                 connect_timeout: float = CONNECT_TIMEOUT, reply_timeout: float = REPLY_TIMEOUT):
        self.port = port if port is not None else get_port()
        self.app_name = app_name
        self.connect_timeout = connect_timeout
        self.reply_timeout = reply_timeout
        self._lock = threading.Lock()

    def send(self, command: str, **args) -> dict:
        """Send one command and return the app's reply as a dict. Never raises."""
        with self._lock:  # one command at a time, in the order they arrive
            reply = self._send_once(command, args)
        logger.info("Scene command: %s args=%s ok=%s", command, args, reply.get("ok"))
        if not reply.get("ok"):
            logger.info("Scene command failed: %s", reply.get("error"))
        return reply

    def ping(self) -> dict:
        return self.send("ping")

    def _send_once(self, command: str, args: dict) -> dict:
        app = self.app_name
        try:
            line = json.dumps({"command": command, "args": args}) + "\n"
        except (TypeError, ValueError):
            return _fail("The command arguments could not be sent (not plain text or numbers).")
        try:
            sock = socket.create_connection((HOST, self.port), timeout=self.connect_timeout)
        except OSError:  # refused, or (on Windows) a slow refusal that ends as a timeout
            return _fail(f"{app} is not connected. Open {app} and check that the Orvyn tab says "
                         f"'Listening on {HOST}:{self.port}'.")
        try:
            with sock:
                sock.settimeout(self.reply_timeout)
                sock.sendall(line.encode("utf-8"))
                data = self._read_line(sock)
        except socket.timeout:
            return _fail(f"{app} did not answer in time. It may be busy; please try again.")
        except OSError as exc:
            return _fail(f"Could not talk to {app} ({type(exc).__name__}).")

        try:
            reply = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return _fail(f"{app} sent an answer Orvyn could not read.")
        if not isinstance(reply, dict) or not isinstance(reply.get("ok"), bool):
            return _fail(f"{app} sent an answer Orvyn could not read.")
        if not reply["ok"]:
            return _fail(str(reply.get("error") or f"{app} could not do that."))
        return reply

    @staticmethod
    def _read_line(sock) -> bytes:
        data = b""
        while not data.endswith(b"\n"):
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
            if len(data) > MAX_REPLY_BYTES:
                break
        return data


_client = None


def get_client() -> SceneClient:
    """The one shared client that the scene tools use (created on first use)."""
    global _client
    if _client is None:
        _client = SceneClient()
    return _client


def set_client(client) -> None:
    """Replace the shared client (used by tests, and later to switch to Unity)."""
    global _client
    _client = client
