"""Voice mode for Orvyn (sandbox).  Run from the project folder:  python voice_main.py

Say what you want; Orvyn answers aloud. File writes ask for a spoken "yes".
Say "goodbye" to leave. The text console (python -m src.main) is unchanged.
"""
import logging
import sys

from src import approval
from src.agent import Orvyn
from src.config import ConfigError
from src.errors import friendly_error, setup_logging
from src.ui import ConsoleUI
from src.voice.approval import make_voice_approver
from src.voice.loop import run_voice_loop
from src.voice.stt import GoogleSpeechToText, ListenError
from src.voice.tts import Pyttsx3Speaker
from src.voice.wakeword import WakeWordDetector, wait_for_wake_word


def _use_utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main():
    _use_utf8()
    setup_logging()
    ui = ConsoleUI()
    try:
        orvyn = Orvyn()
    except ConfigError as exc:
        ui.error(str(exc))
        return 1
    except Exception as exc:
        logging.getLogger("orvyn").exception("Startup failed")
        ui.error(friendly_error(exc))
        return 1
    try:
        stt = GoogleSpeechToText()
    except ListenError as exc:
        ui.error(str(exc))
        return 1
    tts = Pyttsx3Speaker()

    try:
        wake_detector = WakeWordDetector(
            model_path="models/hey_orvyn.onnx",
            threshold=0.60,
        )
    except Exception as exc:
        logging.getLogger("orvyn").exception("Wake word model load failed")
        ui.error(friendly_error(exc))
        return 1

    def listen_with_wakeword():
        ui.info("Say 'Hey Orvyn' to wake...")
        wait_for_wake_word(
            wake_detector,
            on_wake=lambda score: ui.info(f"Wake word detected ({score:.2f})."),
        )
        return stt.listen()

    # Writes are approved by voice. With no approver Orvyn denies, so a failure stays safe.
    approval.set_approver(make_voice_approver(stt.listen, tts.speak, show=ui.info))

    ui.info("Voice mode. Say 'Hey Orvyn', speak after you hear 'Orvyn is listening'. Say 'goodbye' to leave.")
    ask = lambda text: orvyn.ask(text, on_step=ui.on_step)  # noqa: E731
    try:
        run_voice_loop(ask, listen_with_wakeword, tts.speak, show=ui.info)
    except KeyboardInterrupt:
        pass
    ui.info("Goodbye!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
