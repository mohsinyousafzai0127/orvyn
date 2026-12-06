"""Speech to text. Returns the heard sentence, or None when nothing usable was heard."""


class ListenError(Exception):
    """Microphone or speech service problem, with a message safe to read aloud."""


class GoogleSpeechToText:
    def __init__(self, language="en-US", timeout=6, phrase_time_limit=15,
                 sr_module=None, recognizer=None, microphone_factory=None):
        if sr_module is None:
            try:
                import speech_recognition as sr_module
            except ImportError as exc:
                raise ListenError(
                    "Voice input needs the SpeechRecognition package. "
                    "Run: pip install -r requirements-voice.txt") from exc
        self._sr = sr_module
        self._recognizer = recognizer or sr_module.Recognizer()
        self._mic_factory = microphone_factory or sr_module.Microphone
        self.language = language
        self.timeout = timeout
        self.phrase_time_limit = phrase_time_limit

    def listen(self):
        sr = self._sr
        try:
            with self._mic_factory() as source:
                self._recognizer.adjust_for_ambient_noise(source, duration=0.5)
                audio = self._recognizer.listen(
                    source, timeout=self.timeout,
                    phrase_time_limit=self.phrase_time_limit)
        except sr.WaitTimeoutError:
            return None  # silence is not an error
        except (OSError, AttributeError) as exc:
            raise ListenError("I could not open a microphone.") from exc
        try:
            text = self._recognizer.recognize_google(audio, language=self.language)
        except sr.UnknownValueError:
            return None  # speech was not understood
        except sr.RequestError as exc:
            raise ListenError("The speech service is not reachable. Check the internet.") from exc
        return text.strip() or None
