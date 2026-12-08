"""Tests for choosing between the text console and voice mode. No microphone, speakers or API calls."""
import pytest

from src import approval, config
from src.modes import parse_args
from src.voice.session import PACKAGES_HINT, run_voice_session
from src.voice.stt import ListenError


# ---------- start-up options ----------
def test_text_console_is_the_default():
    assert parse_args([]).voice is False


def test_voice_flag_selects_voice_mode():
    assert parse_args(["--voice"]).voice is True


def test_unknown_option_is_rejected():
    with pytest.raises(SystemExit):
        parse_args(["--banana"])


# ---------- wake-word setting ----------
def test_wake_threshold_default_and_override(monkeypatch):
    monkeypatch.delenv("ORVYN_WAKE_THRESHOLD", raising=False)
    assert config.get_wake_threshold() == config.DEFAULT_WAKE_THRESHOLD
    monkeypatch.setenv("ORVYN_WAKE_THRESHOLD", "0.75")
    assert config.get_wake_threshold() == 0.75


@pytest.mark.parametrize("bad", ["abc", "0", "1.5", "-1"])
def test_wake_threshold_ignores_bad_values(monkeypatch, bad):
    monkeypatch.setenv("ORVYN_WAKE_THRESHOLD", bad)
    assert config.get_wake_threshold() == config.DEFAULT_WAKE_THRESHOLD


# ---------- voice session with test doubles ----------
class FakeUI:
    def __init__(self):
        self.infos, self.errors = [], []

    def info(self, message):
        self.infos.append(message)

    def error(self, message):
        self.errors.append(message)

    def on_step(self, event):
        pass


class FakeOrvyn:
    def __init__(self):
        self.asked = []

    def ask(self, text, on_step=None):
        self.asked.append(text)
        return "Calculator opened."


class FakeSTT:
    def __init__(self, *heard):
        self._heard = iter(heard)

    def listen(self):
        return next(self._heard)


class FakeTTS:
    def __init__(self):
        self.spoken = []

    def speak(self, text):
        self.spoken.append(text)


def components(stt, tts, wakes):
    def wait_for_wake(detector, on_wake=None):
        wakes.append(detector)
        if on_wake:
            on_wake(0.9)
        return 0.9
    return lambda: (stt, tts, "detector", wait_for_wake)


@pytest.fixture(autouse=True)
def clean_approver():
    approval.clear_approver()
    yield
    approval.clear_approver()


def test_session_wakes_listens_answers_and_stops_on_goodbye():
    ui, orvyn, tts, wakes = FakeUI(), FakeOrvyn(), FakeTTS(), []
    stt = FakeSTT("open calculator", "goodbye")
    assert run_voice_session(orvyn, ui, build=components(stt, tts, wakes)) is True
    assert orvyn.asked == ["open calculator"]
    assert "Calculator opened." in tts.spoken and "Goodbye." in tts.spoken
    assert len(wakes) == 2  # woken before each request


def test_session_puts_the_text_approver_back_afterwards():
    ui, tts = FakeUI(), FakeTTS()
    restored = []
    run_voice_session(FakeOrvyn(), ui, build=components(FakeSTT("goodbye"), tts, []),
                      restore=lambda: restored.append(True))
    assert restored == [True]


def test_session_uses_voice_approval_and_refuses_unclear_answers():
    ui, tts, seen = FakeUI(), FakeTTS(), {}

    class WritingOrvyn(FakeOrvyn):
        def ask(self, text, on_step=None):
            seen["allowed"] = approval.request_approval("Write notes.txt")
            return "done"

    stt = FakeSTT("save a note", "maybe", "hmm", "uh", "goodbye")
    run_voice_session(WritingOrvyn(), ui, build=components(stt, tts, []))
    assert seen["allowed"] is False


def test_session_reports_missing_voice_packages():
    ui = FakeUI()

    def build():
        raise ImportError("no sounddevice")

    assert run_voice_session(FakeOrvyn(), ui, build=build) is False
    assert ui.errors == [PACKAGES_HINT]


def test_session_reports_a_missing_microphone_package_message():
    ui = FakeUI()

    def build():
        raise ListenError("Voice input needs the SpeechRecognition package.")

    assert run_voice_session(FakeOrvyn(), ui, build=build) is False
    assert "SpeechRecognition" in ui.errors[0]


def test_session_reports_a_model_that_cannot_load():
    ui = FakeUI()

    def build():
        raise ValueError("could not open models/hey_orvyn.onnx")

    assert run_voice_session(FakeOrvyn(), ui, build=build) is False
    assert "wake-word model" in ui.errors[0]
