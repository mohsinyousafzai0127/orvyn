"""Voice approval. Default is DENY: only a clear yes approves.

Fix (Blender sprint): the approval question runs inside a tool, and LangChain runs tools in a
worker thread. The answer heard is now shown on screen, a natural "yes please" or "okay" counts as
yes, and if speaking or listening fails the reason is logged instead of silently meaning NO.
"""
import logging
import re

logger = logging.getLogger("orvyn")

YES_WORDS = {"yes", "yeah", "yep", "yup", "y", "approve", "approved", "confirm", "confirmed",
             "ok", "okay", "sure", "correct", "affirmative"}
YES_PHRASES = {"go ahead", "do it"}
NO_WORDS = {"no", "nope", "n", "deny", "denied", "cancel", "stop", "dont", "not", "never", "wait", "but"}
NO_PHRASES = {"do not", "never mind"}


def parse_decision(text):
    """True = approved, False = refused, None = unclear.

    A yes word with no "no" word approves ("yes", "yes please", "okay do it").
    A no word refuses ("no", "don't"). Both together ("yes but not really") are unclear, so never approve.
    """
    if not text:
        return None
    cleaned = re.sub(r"[^a-z ]", "", text.lower().replace("'", "")).strip()
    words = cleaned.split()
    if not words:
        return None
    says_yes = any(w in YES_WORDS for w in words) or any(p in cleaned for p in YES_PHRASES)
    says_no = any(w in NO_WORDS for w in words) or any(p in cleaned for p in NO_PHRASES)
    if says_no and not any(w in YES_WORDS for w in words):
        return False  # "no", "don't do it"
    if says_yes and says_no:
        return None  # "yes but not really": unclear, never approve
    if says_yes:
        return True
    return None


def confirm_by_voice(prompt, listen, speak, retries=2, show=None):
    speak(prompt + " Say yes or no.")
    for attempt in range(retries + 1):
        if show is not None:
            show("Listening for yes or no...")
        heard = listen()
        if show is not None:
            show(f"You (voice): {heard}" if heard else "(nothing heard)")
        decision = parse_decision(heard)
        if decision is not None:
            return decision
        if attempt < retries:
            speak("I did not catch that. Please say yes or no.")
    speak("No clear answer, so I will not do it.")
    return False


def make_voice_approver(listen, speak, show=print, max_spoken_chars=200, retries=2):
    """Build the function that approval.set_approver() expects: description -> bool.

    The full description is shown on screen; a short version is spoken. Any failure while
    speaking or listening counts as NO, and the reason is written to logs/orvyn.log.
    """
    from .tts import clean_for_speech

    def approver(description):
        show("\n[Approval needed]\n" + str(description))
        try:
            short = clean_for_speech(str(description), max_chars=max_spoken_chars)
            return confirm_by_voice("Orvyn wants permission. " + short, listen, speak, retries, show=show)
        except Exception as exc:
            logger.exception("Voice approval failed; treating it as NO")
            show(f"[voice approval problem: {type(exc).__name__}] Treated as NO. See logs/orvyn.log.")
            return False

    return approver
