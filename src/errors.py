"""Turn technical exceptions into friendly messages and log the details."""
import logging

from src.config import LOG_DIR

logger = logging.getLogger("orvyn")

MESSAGES = {
    "rate_limit": "Orvyn is being rate-limited by the AI service. Please wait a minute and try again.",
    "auth": "The AI service rejected the API key. Please check GOOGLE_API_KEY in your .env file.",
    "network": "I couldn't connect to the AI service. Please check your internet connection and try again.",
    "unavailable": "The AI service (Google Gemini) is overloaded or temporarily unavailable. Please try again shortly.",
    "slow": ("The AI service (Google Gemini) took too long to answer, so the request was stopped. The chosen model is "
             "probably overloaded. Try again later, or set another ORVYN_MODEL in your .env file and restart Orvyn."),
    "model": ("The AI service does not offer the chosen model. Please check ORVYN_MODEL in your .env file and "
              "restart Orvyn."),
    "unknown": ("Something went wrong while handling that request. Please try again. "
                "The technical details are in logs/orvyn.log."),
}

# Errors that usually go away on their own, so retrying makes sense.
TRANSIENT = {"rate_limit", "network", "unavailable"}


def setup_logging() -> None:
    """Send technical details to logs/orvyn.log (never shown to the user)."""
    LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=LOG_DIR / "orvyn.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )


def classify_error(exc: Exception) -> str:
    """Return the error category: rate_limit, auth, slow, model, network, unavailable or unknown."""
    text = f"{type(exc).__name__} {exc}".lower()
    if any(k in text for k in ("429", "quota", "rate limit", "resource_exhausted", "resourceexhausted")):
        return "rate_limit"
    if any(k in text for k in ("api key", "api_key", "401", "403", "permission_denied", "unauthenticated")):
        return "auth"
    # Connected, but no answer in time. Not retried: it already took a minute.
    if any(k in text for k in ("504", "deadline", "readtimeout", "read operation timed out", "read timed out")):
        return "slow"
    if "404" in text and "model" in text:
        return "model"
    if any(k in text for k in ("connect", "timeout", "timed out", "network", "getaddrinfo", "name resolution")):
        return "network"
    if any(k in text for k in ("503", "unavailable", "overloaded")):
        return "unavailable"
    return "unknown"


def is_transient(exc: Exception) -> bool:
    """True if the error is temporary and worth retrying."""
    return classify_error(exc) in TRANSIENT


def friendly_error(exc: Exception) -> str:
    """Return a safe, understandable message for an exception."""
    return MESSAGES[classify_error(exc)]
