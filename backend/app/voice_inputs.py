"""Read the loose values a voice agent sends: numbers as text, units, and words for "not known"."""
from __future__ import annotations

import math
import re
from typing import Any

UNKNOWN = {"", "-", "?", "unknown", "not known", "not sure", "unsure", "no idea", "don't know", "dont know", "do not know", "not given",
           "not specified", "unspecified", "pata nahi", "pata nahin", "nahi pata", "पता नहीं", "नहीं पता", "null", "none", "nil", "undefined", "n/a", "na"}
YES = {"true", "yes", "y", "1", "on", "haan", "han", "हाँ", "हां"}
NO = {"false", "no", "n", "0", "off", "nahi", "nahin", "नहीं"}

NUMBER = r"\d+(?:\.\d+)?"
DURATION = re.compile(rf"(?:({NUMBER})\s*(?:h|hr|hrs|hour|hours|ghanta|ghante))?\s*(?:and\s+)?(?:({NUMBER})\s*(?:m|min|mins|minute|minutes)?)?")
RATE = re.compile(rf"(?:₹|rs\.?|inr)?\s*({NUMBER})\s*(?:₹|rs\.?|inr|rupees?)?\s*(?:/|per|an)?\s*(?:h|hr|hour|ghanta)?")


def _text(value: Any) -> str | None:
    """Tidy lower-case text, or None when the caller did not give a value. Agents also send 0 for "not given"."""
    if value is None or value is False:
        return None
    text = " ".join(str(value).casefold().replace("’", "'").split()).strip(" .\"'")
    text = re.sub(r"^(?:about|around|approximately|approx|roughly|~)\s*", "", text)
    if text in UNKNOWN or re.fullmatch(r"0+(?:\.0+)?", text):
        return None
    return text


def minutes_or_unknown(value: Any, name: str, low: int, high: int) -> int | None:
    """Whole minutes from 90, "90", "90 minutes", "1.5 hours" or "1 hour 30 minutes"; None when not known."""
    text = _text(value)
    if text is None:
        return None
    match = DURATION.fullmatch(text)
    if not match or not (match[1] or match[2]):
        raise ValueError(f"The {name} must be a number of minutes. Ask the caller roughly how many minutes or hours.")
    minutes = math.ceil(float(match[1] or 0) * 60 + float(match[2] or 0))
    if not low <= minutes <= high:
        raise ValueError(f"The {name} must be between {low} minutes and {high // 60} hours. Ask the caller to check it.")
    return minutes


def rate_or_unknown(value: Any) -> float | None:
    """Rupees per hour from 200, "200", "Rs 200" or "200 rupees per hour"; None when not known."""
    text = _text(value)
    if text is None:
        return None
    match = RATE.fullmatch(text.replace(",", ""))
    if not match:
        raise ValueError("The generator cost must be a number of rupees per hour. Ask the caller what one hour costs.")
    rate = float(match[1])
    if rate > 100_000:
        raise ValueError("The generator cost must be at most 100,000 rupees per hour. Ask the caller to check it.")
    return rate


def yes_or_no(value: Any) -> bool:
    """True only for a clear yes. Anything unclear must not start a generator run."""
    text = "true" if value is True else _text(value)
    if text is None or text in NO:
        return False
    if text in YES:
        return True
    raise ValueError("It is not clear whether to save the generator run. Ask the caller to say yes or no.")
