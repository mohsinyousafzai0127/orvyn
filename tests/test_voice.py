import pytest
from src.voice.approval import parse_decision, confirm_by_voice
from src.voice.loop import run_voice_loop
from src.voice.stt import GoogleSpeechToText, ListenError
from src.voice.tts import clean_for_speech, Pyttsx3Speaker


def script(*items):
    it = iter(items)
    return lambda: next(it)


@pytest.mark.parametrize("t,exp", [("Yes", True), ("yes.", True), ("Y", True), ("no", False),
    ("Don't", False), ("yes but not really", None), ("maybe", None), ("", None), (None, None)])
def test_parse_decision(t, exp):
    assert parse_decision(t) is exp


def test_unclear_answers_deny_after_retries():
    spoken = []
    assert confirm_by_voice("Write file?", script("maybe", "hmm", "uh"), spoken.append) is False
    assert "will not" in spoken[-1]


def test_clear_yes_approves():
    assert confirm_by_voice("Write file?", script("yes"), lambda s: None) is True


def test_clean_for_speech_strips_markdown_links_code_and_truncates():
    out = clean_for_speech("**Hi** see https://x.com ```print(1)``` " + "word " * 300)
    assert "*" not in out and "http" not in out and "print" not in out
    assert out.endswith("on screen.") and len(out) < 560


def test_speaker_uses_engine_and_skips_empty():
    calls = []
    class E:
        def setProperty(self, *a): calls.append(("prop", a))
        def say(self, t): calls.append(("say", t))
        def runAndWait(self): calls.append(("run",))
    s = Pyttsx3Speaker(engine_factory=E)
    s.speak("   ")
    assert calls == []
    s.speak("Hello")
    assert ("say", "Hello") in calls and ("run",) in calls


def test_loop_asks_agent_speaks_reply_and_exits():
    heard, spoken = [], []
    turns = run_voice_loop(lambda t: heard.append(t) or "Notepad opened.",
                           script("open notepad", None, "goodbye"), spoken.append, show=lambda s: None)
    assert turns == 1 and heard == ["open notepad"] and "Notepad opened." in spoken


def test_loop_survives_agent_crash():
    spoken = []
    def boom(t): raise RuntimeError("x")
    run_voice_loop(boom, script("hi", "bye"), spoken.append, show=lambda s: None)
    assert any("went wrong" in s for s in spoken)


def test_loop_stops_after_repeated_mic_errors():
    def bad(): raise ListenError("no mic")
    spoken = []
    run_voice_loop(lambda t: "", bad, spoken.append, show=lambda s: None, max_listen_errors=3)
    assert spoken[-1].startswith("Too many")


class FakeSR:
    class WaitTimeoutError(Exception): pass
    class UnknownValueError(Exception): pass
    class RequestError(Exception): pass
    class Recognizer: pass
    class Microphone: pass


class Mic:
    def __enter__(self): return self
    def __exit__(self, *a): return False


def make_stt(listen_exc=None, text="hello", rec_exc=None):
    class Rec:
        def adjust_for_ambient_noise(self, s, duration=0): pass
        def listen(self, s, timeout=None, phrase_time_limit=None):
            if listen_exc: raise listen_exc
            return "audio"
        def recognize_google(self, a, language=None):
            if rec_exc: raise rec_exc
            return text
    return GoogleSpeechToText(sr_module=FakeSR, recognizer=Rec(), microphone_factory=Mic)


def test_stt_returns_text():
    assert make_stt(text="  open calculator ").listen() == "open calculator"


def test_stt_silence_and_unintelligible_are_none():
    assert make_stt(listen_exc=FakeSR.WaitTimeoutError()).listen() is None
    assert make_stt(rec_exc=FakeSR.UnknownValueError()).listen() is None


def test_stt_service_down_raises_friendly_error():
    with pytest.raises(ListenError, match="not reachable"):
        make_stt(rec_exc=FakeSR.RequestError()).listen()


def test_stt_missing_microphone_raises_friendly_error():
    def no_mic(): raise OSError("no device")
    stt = make_stt(); stt._mic_factory = no_mic
    with pytest.raises(ListenError, match="microphone"):
        stt.listen()


def test_clean_for_speech_reads_units():
    out = clean_for_speech("It is 24.5\u00b0C with wind 12 km/h")
    assert "degrees Celsius" in out and "kilometres per hour" in out


def test_voice_approver_yes_shows_full_text_and_speaks_short():
    from src.voice.approval import make_voice_approver
    shown, spoken = [], []
    long_desc = "Write notes.txt: " + "x " * 400
    ok = make_voice_approver(script("yes"), spoken.append, show=shown.append)(long_desc)
    assert ok is True
    assert long_desc in shown[0]
    assert len(spoken[0]) < 300 and "notes.txt" in spoken[0]


def test_voice_approver_denies_when_unclear_or_listening_fails():
    from src.voice.approval import make_voice_approver
    assert make_voice_approver(script("maybe", "hm", "uh"), lambda s: None, show=lambda s: None)("w") is False
    def broken(): raise ListenError("no mic")
    assert make_voice_approver(broken, lambda s: None, show=lambda s: None)("w") is False
