"""Tests for the desktop window's helpers and the .exe build (no window, Gemini or PyInstaller needed)."""
import importlib.util
import urllib.request
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
from fastapi import FastAPI

from src import config, desktop

spec = importlib.util.spec_from_file_location("orvyn_build", config.ROOT_DIR / "desktop" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def small_page():
    page = FastAPI()
    page.state.session = SimpleNamespace(busy=False)
    page.get("/")(lambda: "hello")
    return page


def test_server_starts_on_a_free_local_port_and_stops():
    first, second = desktop.LocalServer(small_page), desktop.LocalServer(small_page)
    assert first.url != second.url and first.url.startswith("http://127.0.0.1:")
    first.start()
    assert first.wait_until_ready(10)
    assert b"hello" in urllib.request.urlopen(first.url, timeout=5).read()
    first.stop()
    assert not first._thread.is_alive()


def test_server_that_cannot_start_is_reported_quickly():
    server = desktop.LocalServer(lambda: 1 / 0)
    server.start()
    assert not server.wait_until_ready(10)
    assert isinstance(server.error, ZeroDivisionError)


@pytest.mark.parametrize("busy, answer, closes", [(False, None, True), (True, 7, False), (True, 6, True)])
def test_closing_asks_only_while_orvyn_works(monkeypatch, busy, answer, closes):
    monkeypatch.setattr(desktop, "message_box", lambda *a: answer)
    assert desktop.may_close(SimpleNamespace(busy=lambda: busy)) is closes


def test_missing_key_opens_the_settings_file(monkeypatch, tmp_path):
    opened = []
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(config, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(desktop, "message_box", lambda *a: 0)
    monkeypatch.setattr(desktop.subprocess, "Popen", opened.append)
    (tmp_path / ".env.example").write_text("GOOGLE_API_KEY=your-api-key-here")
    assert desktop.key_is_ready() is False
    assert opened == [["notepad.exe", str(tmp_path / ".env")]]
    (tmp_path / ".env").write_text("GOOGLE_API_KEY=mine")   # an existing file is never overwritten
    desktop.key_is_ready()
    assert (tmp_path / ".env").read_text() == "GOOGLE_API_KEY=mine"
    monkeypatch.setenv("GOOGLE_API_KEY", "something")
    assert desktop.key_is_ready() is True


def test_building_again_keeps_the_users_files_and_never_copies_the_key(tmp_path):
    root, built, target = tmp_path / "root", tmp_path / "built", tmp_path / "app"
    for name in build.RESOURCES[:-1]:
        (root / name).mkdir(parents=True)
        (root / name / "new.txt").write_text("new")
    (root / ".env.example").write_text("example")
    (root / ".env").write_text("secret")
    (built / "_internal").mkdir(parents=True)
    (built / "Orvyn Studio.exe").write_text("new")
    build.install(built, target, root)
    assert not (target / ".env").exists()
    (target / ".env").write_text("the user's key")
    (target / "games").mkdir()
    (target / "games" / "game.exe").write_text("game")
    (target / "_internal" / "old.dll").write_text("old")
    build.install(built, target, root)
    assert (target / ".env").read_text() == "the user's key"
    assert (target / "games" / "game.exe").exists()
    assert not (target / "_internal" / "old.dll").exists()
    assert (target / "web" / "dist" / "new.txt").exists()
