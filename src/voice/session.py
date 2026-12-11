"""Voice mode as one function, so the text console and voice_main.py share the same code.

The voice packages (microphone, speech recognition, wake word) are imported only when voice mode
starts, so the text console keeps working on a computer that has not installed them.
"""
import logging
import time

from src import approval, config
from src.errors import friendly_error

from .approval import make_voice_approver
from .loop import run_voice_loop
from .stt import ListenError

logger = logging.getLogger("orvyn")

ANSWER_PAUSE = 0.4  # seconds of quiet after Orvyn speaks, so its voice has fully stopped before listening

PACKAGES_HINT = (
    "Voice mode needs the voice packages. Run: python -m pip install -r requirements-voice.txt "
    "(then python -c \"import openwakeword.utils; openwakeword.utils.download_models()\")."
)
WAKE_MODEL_HINT = (
    "Voice mode could not load the wake-word model. Check that models/hey_orvyn.onnx exists and that the "
    "openWakeWord feature models were downloaded (see Voice Mode in the README)."
)


def build_voice_components():
    """Create speech-to-text, text-to-speech and the wake-word detector. Raises ListenError or ImportError."""
    from .stt import GoogleSpeechToText
    from .tts import Pyttsx3Speaker
    from .wakeword import WakeWordDetector, wait_for_wake_word

    stt = GoogleSpeechToText()
    tts = Pyttsx3Speaker()
    detector = WakeWordDetector(
        model_path=str(config.WAKE_WORD_MODEL),
        threshold=config.get_wake_threshold(),
    )
    return stt, tts, detector, wait_for_wake_word


def run_voice_session(orvyn, ui, build=build_voice_components, restore=None) -> bool:
    """Run voice mode until the user says goodbye. Returns False if voice mode could not start.

    `orvyn` only needs an ask(text, on_step=...) method. `restore` is called afterwards, so the text
    console can put its own approval question back (file writes must never stay on voice approval).
    """
    try:
        stt, tts, detector, wait_for_wake = build()
    except ListenError as exc:
        ui.error(str(exc))
        return False
    except ImportError:
        logger.exception("Voice packages missing")
        ui.error(PACKAGES_HINT)
        return False
    except Exception as exc:
        logger.exception("Voice mode failed to start")
        ui.error(WAKE_MODEL_HINT if "onnx" in str(exc).lower() else friendly_error(exc))
        return False

    def listen_with_wakeword():
        ui.info("Say 'Hey Orvyn' to wake...")
        wait_for_wake(detector, on_wake=lambda score: ui.info(f"Wake word detected ({score:.2f})."))
        return stt.listen()

    # Writes are approved by voice. With no approver Orvyn denies, so a failure stays safe.
    def speak_then_pause(text):
        tts.speak(text)
        time.sleep(ANSWER_PAUSE)

    listen_for_answer = getattr(stt, "listen_for_answer", stt.listen)
    approval.set_approver(make_voice_approver(listen_for_answer, speak_then_pause, show=ui.info))
    ui.info("Voice mode. Say 'Hey Orvyn', then speak your request. Say 'Hey Orvyn', then 'goodbye' to leave voice mode.")
    ask = lambda text: orvyn.ask(text, on_step=ui.on_step)  # noqa: E731
    try:
        run_voice_loop(ask, listen_with_wakeword, tts.speak, show=ui.info)
    except KeyboardInterrupt:
        pass
    finally:
        if restore is not None:
            restore()
    return True
