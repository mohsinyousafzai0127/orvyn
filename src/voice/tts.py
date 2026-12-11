"""Text to speech. Cleans the reply so it sounds natural when read aloud."""
import re
import sys


def clean_for_speech(text, max_chars=500):
    text = re.sub(r"```.*?```", " code omitted ", text, flags=re.S)
    text = re.sub(r"https?://\S+", " link ", text)
    text = text.replace("\u00b0C", " degrees Celsius").replace("\u00b0F", " degrees Fahrenheit")
    text = re.sub(r"(?<=\d)\s?km/h", " kilometres per hour", text)
    text = re.sub(r"[*_`#>|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_chars:
        cut = text[:max_chars].rsplit(" ", 1)[0]
        text = cut + ". The full answer is on screen."
    return text


def init_com_for_this_thread():
    """Start Windows COM in the current thread. The Windows voice (SAPI5) needs this in EVERY thread
    that speaks, and the approval question is spoken from LangChain's tool thread, not the main one."""
    if sys.platform != "win32":
        return
    try:
        import comtypes  # installed together with pyttsx3 on Windows
        comtypes.CoInitialize()
    except Exception:
        pass  # if this fails, pyttsx3 reports the real error and the approver logs it


class Pyttsx3Speaker:
    def __init__(self, rate=175, engine_factory=None):
        self.rate = rate
        self._factory = engine_factory

    def _engine(self):
        if self._factory:
            return self._factory()
        init_com_for_this_thread()
        import pyttsx3
        return pyttsx3.init()

    def speak(self, text):
        spoken = clean_for_speech(text)
        if not spoken:
            return
        engine = self._engine()  # new engine per call avoids the pyttsx3 repeat-call hang
        engine.setProperty("rate", self.rate)
        engine.say(spoken)
        engine.runAndWait()
