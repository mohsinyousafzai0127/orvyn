"""Tests for listening to the spoken yes or no. No microphone needed.

The answer is listened for WITHOUT measuring room noise first: measuring right after Orvyn's
question would count Orvyn's own voice, or the user's quick "yes", as background noise.
"""
import pytest

from src import approval
from src.voice import session
from src.voice.stt import GoogleSpeechToText


class FakeSR:
    class WaitTimeoutError(Exception): pass
    class UnknownValueError(Exception): pass
    class RequestError(Exception): pass
    class Recognizer: pass
    class Microphone: pass


class Mic:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class RecordingRecognizer:
    def __init__(self, text="yes"):
        self.calls = []
        self.text = text

    def adjust_for_ambient_noise(self, source, duration=0):
        self.calls.append("calibrate")

    def listen(self, source, timeout=None, phrase_time_limit=None):
        self.calls.append("listen")
        return "audio"

    def recognize_google(self, audio, language=None):
        return self.text


def make_stt(text="yes"):
    rec = RecordingRecognizer(text)
    return GoogleSpeechToText(sr_module=FakeSR, recognizer=rec, microphone_factory=Mic), rec


def test_normal_listening_still_measures_room_noise_first():
    stt, rec = make_stt("add a table")
    assert stt.listen() == "add a table"
    assert rec.calls == ["calibrate", "listen"]


def test_answer_listening_skips_the_noise_measurement():
    stt, rec = make_stt("yes")
    assert stt.listen_for_answer() == "yes"
    assert rec.calls == ["listen"]


def test_silence_and_unclear_speech_are_logged(caplog):
    class Silent(RecordingRecognizer):
        def listen(self, source, timeout=None, phrase_time_limit=None):
            raise FakeSR.WaitTimeoutError()

    stt = GoogleSpeechToText(sr_module=FakeSR, recognizer=Silent(), microphone_factory=Mic)
    with caplog.at_level("INFO", logger="orvyn"):
        assert stt.listen_for_answer() is None
    assert "nothing loud enough" in caplog.text


# ---------- the voice session wires the answer listener into approval ----------
class FakeUI:
    def __init__(self):
        self.infos = []

    def info(self, message):
        self.infos.append(message)

    def error(self, message):
        pass

    def on_step(self, event):
        pass


class TwoWaySTT:
    """Requests come from listen(); approval answers must come from listen_for_answer()."""

    def __init__(self, requests, answers):
        self.requests, self.answers = iter(requests), iter(answers)
        self.answer_calls = 0

    def listen(self):
        return next(self.requests)

    def listen_for_answer(self):
        self.answer_calls += 1
        return next(self.answers)


class FakeTTS:
    def __init__(self):
        self.spoken = []

    def speak(self, text):
        self.spoken.append(text)


@pytest.fixture(autouse=True)
def fast_and_clean(monkeypatch):
    monkeypatch.setattr(session, "ANSWER_PAUSE", 0)
    approval.clear_approver()
    yield
    approval.clear_approver()


def test_session_uses_the_answer_listener_for_approval():
    seen = {}

    class DeletingOrvyn:
        def ask(self, text, on_step=None):
            seen["allowed"] = approval.request_approval("Delete 'lamp'?")
            return "done"

    stt = TwoWaySTT(requests=["delete the lamp", "goodbye"], answers=["yes please"])
    build = lambda: (stt, FakeTTS(), "detector", lambda detector, on_wake=None: 0.9)  # noqa: E731
    session.run_voice_session(DeletingOrvyn(), FakeUI(), build=build)
    assert seen["allowed"] is True and stt.answer_calls == 1
