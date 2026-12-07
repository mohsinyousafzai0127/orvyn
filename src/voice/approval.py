"""Voice approval. Default is DENY: only a clear yes approves."""
import re

YES = {"yes", "yeah", "yep", "y", "approve", "approved", "confirm", "go ahead", "do it"}
NO = {"no", "nope", "n", "deny", "cancel", "stop", "dont", "do not", "never mind"}


def parse_decision(text):
    """True = approved, False = refused, None = unclear."""
    if not text:
        return None
    cleaned = re.sub(r"[^a-z ]", "", text.lower().replace("'", "")).strip()
    if cleaned in YES:
        return True
    if cleaned in NO:
        return False
    return None  # "yes but..." and anything else never approves


def confirm_by_voice(prompt, listen, speak, retries=2):
    speak(prompt + " Say yes or no.")
    for attempt in range(retries + 1):
        decision = parse_decision(listen())
        if decision is not None:
            return decision
        if attempt < retries:
            speak("I did not catch that. Please say yes or no.")
    speak("No clear answer, so I will not do it.")
    return False


def make_voice_approver(listen, speak, show=print, max_spoken_chars=200, retries=2):
    """Build the function that approval.set_approver() expects: description -> bool.

    The full description (file name, preview) is shown on screen; a short version is
    spoken. Any failure while listening counts as NO.
    """
    from .tts import clean_for_speech

    def approver(description):
        show("\n[Approval needed]\n" + str(description))
        try:
            short = clean_for_speech(str(description), max_chars=max_spoken_chars)
            return confirm_by_voice("Orvyn wants permission. " + short, listen, speak, retries)
        except Exception:
            return False

    return approver
