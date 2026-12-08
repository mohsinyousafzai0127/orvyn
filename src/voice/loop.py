"""Voice conversation loop. Always shows the transcript so mistakes are visible."""
from .stt import ListenError

EXIT_PHRASES = {"exit", "quit", "goodbye", "bye", "stop listening", "stop"}


def run_voice_loop(ask, listen, speak, show=print, max_listen_errors=3, max_turns=None):
    speak("Orvyn is listening.")
    errors = turns = 0
    while max_turns is None or turns < max_turns:
        try:
            text = listen()
        except ListenError as exc:
            errors += 1
            show(f"[voice error] {exc}")
            speak(str(exc))
            if errors >= max_listen_errors:
                speak("Too many voice problems. Switching off voice mode.")
                break
            continue
        errors = 0
        if text is None:
            continue
        show(f"You (voice): {text}")
        if text.lower().strip(" .!?") in EXIT_PHRASES:
            speak("Goodbye.")
            break
        turns += 1
        try:
            reply = ask(text)
        except Exception:
            reply = "Something went wrong. Please try again."
        show(f"Orvyn: {reply}")
        speak(reply)
    return turns
