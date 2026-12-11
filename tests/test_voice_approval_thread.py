"""Tests for the voice-approval fix: natural yes/no answers, the answer shown on screen, problems
logged instead of hidden, and the Windows voice started correctly in LangChain's tool thread.
No microphone, speakers or voice packages are needed.
"""
import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.voice import tts
from src.voice.approval import make_voice_approver, parse_decision


def script(*items):
    it = iter(items)
    return lambda: next(it)


@pytest.mark.parametrize("text, expected", [
    ("yes please", True), ("Okay.", True), ("yes yes", True), ("sure, do it", True), ("Yeah go ahead", True),
    ("no thanks", False), ("don't do it", False), ("cancel", False), ("Never mind", False),
    ("yes but not really", None), ("okay no", None), ("the table", None), ("maybe", None), ("", None),
])
def test_natural_answers(text, expected):
    assert parse_decision(text) is expected


def test_what_was_heard_is_shown_on_screen():
    shown = []
    approved = make_voice_approver(script(None, "yes please"), lambda s: None, show=shown.append)("Delete 'table'?")
    assert approved is True
    assert "(nothing heard)" in shown and "You (voice): yes please" in shown
    assert shown.count("Listening for yes or no...") == 2


def test_speaking_problem_is_logged_and_shown_not_hidden(caplog):
    def broken_speak(text):
        raise OSError("CoInitialize has not been called")

    shown = []
    with caplog.at_level("ERROR", logger="orvyn"):
        approved = make_voice_approver(script("yes"), broken_speak, show=shown.append)("Delete 'table'?")
    assert approved is False                                 # a failure still means NO
    assert any("voice approval problem: OSError" in line for line in shown)
    assert "Voice approval failed" in caplog.text


def test_approval_works_from_a_worker_thread_like_langchain_tools():
    """LangChain runs tools in a ThreadPoolExecutor, so the approver is called from there."""
    approver = make_voice_approver(script("yes"), lambda s: None, show=lambda s: None)
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(approver, "Delete 'table'?").result(timeout=5) is True


def test_com_is_started_on_windows_in_the_calling_thread(monkeypatch):
    calls = []
    monkeypatch.setattr(tts.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "comtypes",
                        types.SimpleNamespace(CoInitialize=lambda: calls.append(threading.current_thread().name)))
    worker = threading.Thread(target=tts.init_com_for_this_thread, name="tool-thread")
    worker.start()
    worker.join()
    assert calls == ["tool-thread"]


def test_com_start_is_skipped_off_windows(monkeypatch):
    monkeypatch.setattr(tts.sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "comtypes", None)  # importing it would fail; it must not be imported
    tts.init_com_for_this_thread()


def test_real_speaker_starts_com_before_creating_the_engine(monkeypatch):
    order = []
    monkeypatch.setattr(tts, "init_com_for_this_thread", lambda: order.append("com"))

    class Engine:
        def setProperty(self, *a):
            pass

        def say(self, text):
            order.append("say")

        def runAndWait(self):
            pass

    monkeypatch.setitem(sys.modules, "pyttsx3", types.SimpleNamespace(init=lambda: order.append("init") or Engine()))
    tts.Pyttsx3Speaker().speak("Say yes or no.")
    assert order == ["com", "init", "say"]
