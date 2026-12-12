"""Send one command to the Orvyn Bridge add-on in Blender (a manual test tool, no AI involved).

Run from the project folder while Blender is open with the add-on enabled (PowerShell):
    python scripts\\blender_send.py ping
    python scripts\\blender_send.py add_object kind=cube name=crate x=-2 size=0.8
    python scripts\\blender_send.py set_color name=crate r=1 g=0.5 b=0
    python scripts\\blender_send.py list_objects

Arguments are written as key=value. Numbers become numbers, everything else stays text.
Add --unity (or --port 9877) before the command to talk to the Unity bridge instead:
    python scripts\\blender_send.py --unity add_object kind=cube name=box
"""
import json
import socket
import sys

HOST = "127.0.0.1"
PORT = 9876


def parse_pairs(pairs) -> dict:
    """Turn ["kind=cube", "x=-2"] into {"kind": "cube", "x": -2.0}."""
    args = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        try:
            args[key] = float(value)
        except ValueError:
            args[key] = value
    return args


def send(command: str, args: dict, host: str = HOST, port: int = PORT, timeout: float = 20.0) -> dict:
    """Send one request and return the reply as a dict."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall((json.dumps({"command": command, "args": args}) + "\n").encode("utf-8"))
        data = b""
        while not data.endswith(b"\n"):
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
    return json.loads(data.decode("utf-8"))


def main(argv) -> int:
    port, app = PORT, "Blender"
    argv = list(argv)
    if argv[:1] == ["--unity"]:
        port, app, argv = 9877, "Unity", argv[1:]
    elif argv[:1] == ["--port"] and len(argv) >= 2 and argv[1].isdigit():
        port, app, argv = int(argv[1]), "the 3D app", argv[2:]
    if not argv:
        print(__doc__)
        return 1
    try:
        reply = send(argv[0], parse_pairs(argv[1:]), port=port)
    except OSError as exc:
        print(f"Could not reach {app} on {HOST}:{port} ({exc}). Is the Orvyn Bridge running?")
        return 1
    print(json.dumps(reply, indent=2))
    return 0 if reply.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
