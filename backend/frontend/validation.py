"""Validation rules for the public enquiry form and /api/v1/leads/.

The browser script (core/static/landing/js/enquire.js) gets the same numbers, patterns and messages
from `js_rules()`, so what the page says matches what the server enforces. The server never trusts
the browser: every rule here is checked again on submit.
"""
import logging
import re
import unicodedata
from datetime import date

from django.core.exceptions import ValidationError

from core.choices import SPORT_CHOICES, SPORT_OTHER

logger = logging.getLogger("frontend.enquiry")

NAME_MIN, NAME_MAX = 2, 60
CITY_MIN, CITY_MAX = 2, 60
TEXT_MIN, TEXT_MAX = 2, 80  # academy name, designation
SPORT_OTHER_MAX = 50
MESSAGE_MAX = 1000
AGE_MIN, AGE_MAX = 5, 60
ATHLETES_MIN, ATHLETES_MAX = 1, 5000

# WHATWG email pattern, plus a TLD of at least two letters. Used by Python and JS alike.
EMAIL_PATTERN = (
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.[A-Za-z]{2,}$"
)
EMAIL_RE = re.compile(EMAIL_PATTERN)

MOBILE_RE = re.compile(r"^[6-9]\d{9}$")

# Common typos offered as a suggestion in the browser. Never rejected on the server.
EMAIL_TYPOS = {
    "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gmal.com": "gmail.com", "gamil.com": "gmail.com",
    "gmail.co": "gmail.com", "gmail.con": "gmail.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com",
    "yahoo.con": "yahoo.com", "hotmial.com": "hotmail.com", "hotmal.com": "hotmail.com",
    "hotmail.con": "hotmail.com", "outlok.com": "outlook.com", "outlook.con": "outlook.com",
}

# Throwaway-inbox providers. A match (or a subdomain of one) is treated as a bot, with a generic error.
DISPOSABLE_DOMAINS = {
    "mailinator.com", "tempmail.com", "temp-mail.org", "10minutemail.com", "guerrillamail.com",
    "yopmail.com", "trashmail.com", "getnada.com", "sharklasers.com", "throwawaymail.com",
    "maildrop.cc", "dispostable.com", "fakeinbox.com", "mailnesia.com", "tempmailo.com", "mohmal.com",
}

HTML_RE = re.compile(r"<\s*/?\s*[a-zA-Z!?]")
LINK_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)

MESSAGES = {
    "required": "This field is required.",
    "name": f"Use letters, spaces, dots and apostrophes only ({NAME_MIN}–{NAME_MAX} characters).",
    "city": f"Enter a valid city (letters, spaces, dots, apostrophes and hyphens, {CITY_MIN}–{CITY_MAX} characters).",
    "text": f"Enter {TEXT_MIN}–{TEXT_MAX} characters, without < or >.",
    "mobile": "Enter a 10-digit Indian mobile number starting with 6, 7, 8 or 9.",
    "mobile_same": "Parent mobile must be different from the athlete's mobile.",
    "email": "Enter a valid email address.",
    "dob_required": "Enter the date of birth.",
    "dob_future": "Date of birth can't be in the future.",
    "dob_young": f"Athletes must be at least {AGE_MIN} years old.",
    "dob_old": f"Age must be {AGE_MAX} or under.",
    "sport": "Choose a sport.",
    "sport_other": f"Enter the sport (letters and spaces, up to {SPORT_OTHER_MAX} characters).",
    "count": f"Enter a number between {ATHLETES_MIN} and {ATHLETES_MAX}.",
    "message": f"Please keep the message to {MESSAGE_MAX} characters.",
}


def js_rules():
    """Everything the browser script needs, so both sides use the same limits and wording."""
    return {
        "nameMin": NAME_MIN, "nameMax": NAME_MAX, "cityMin": CITY_MIN, "cityMax": CITY_MAX,
        "textMin": TEXT_MIN, "textMax": TEXT_MAX, "otherMax": SPORT_OTHER_MAX, "messageMax": MESSAGE_MAX,
        "ageMin": AGE_MIN, "ageMax": AGE_MAX, "athletesMin": ATHLETES_MIN, "athletesMax": ATHLETES_MAX,
        "emailPattern": EMAIL_PATTERN, "typos": EMAIL_TYPOS, "other": SPORT_OTHER, "messages": MESSAGES,
    }


def _err(key):
    return ValidationError(MESSAGES[key], code=key)


def _squash(raw):
    return re.sub(r"\s+", " ", (raw or "").strip())


def _is_letter_or_mark(ch):
    return unicodedata.category(ch)[0] in ("L", "M")


def clean_person_name(raw):
    """Letters, spaces, dots and apostrophes; 2-60 characters."""
    v = _squash(raw)
    if not (NAME_MIN <= len(v) <= NAME_MAX) or not all(_is_letter_or_mark(c) or c in " .'’" for c in v):
        raise _err("name")
    if sum(_is_letter_or_mark(c) for c in v) < 2:
        raise _err("name")
    return v


def clean_city(raw):
    v = _squash(raw)
    if not (CITY_MIN <= len(v) <= CITY_MAX) or not all(_is_letter_or_mark(c) or c in " .'’-" for c in v):
        raise _err("city")
    return v


def clean_plain_text(raw):
    v = _squash(raw)
    if not (TEXT_MIN <= len(v) <= TEXT_MAX) or "<" in v or ">" in v:
        raise _err("text")
    return v


def normalize_mobile(raw):
    """Strip spaces, dashes, dots, brackets and a +91 / 91 prefix. Returns 10 digits or None."""
    s = re.sub(r"[\s\-().]", "", raw or "")
    if s.startswith("+91"):
        s = s[3:]
    elif s.startswith("91") and len(s) == 12:
        s = s[2:]
    return s if MOBILE_RE.match(s) else None


def clean_mobile(raw):
    m = normalize_mobile(raw)
    if m is None:
        raise _err("mobile")
    return m


def clean_email(raw):
    v = (raw or "").strip().lower()
    if not EMAIL_RE.match(v):
        raise _err("email")
    return v


def age_on(dob, today=None):
    today = today or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def check_dob(dob):
    if dob is None:
        raise _err("dob_required")
    if dob > date.today():
        raise _err("dob_future")
    age = age_on(dob)
    if age < AGE_MIN:
        raise _err("dob_young")
    if age > AGE_MAX:
        raise _err("dob_old")
    return dob


def clean_message(raw):
    """Browsers send line breaks as \\r\\n; count them as one character, like the browser does."""
    v = (raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(v) > MESSAGE_MAX:
        raise _err("message")
    return v


def clean_athlete_count(n):
    if n is None or not (ATHLETES_MIN <= n <= ATHLETES_MAX):
        raise _err("count")
    return n


def clean_sport(choice, other=""):
    """Returns (sport_to_store, is_other). The list lives in core/choices.py."""
    by_lower = {s.lower(): s for s in SPORT_CHOICES}
    canon = by_lower.get((choice or "").strip().lower())
    if canon is None:
        raise _err("sport")
    if canon != SPORT_OTHER:
        return canon, False
    v = _squash(other)
    if not (2 <= len(v) <= SPORT_OTHER_MAX) or not all(_is_letter_or_mark(c) or c == " " for c in v):
        raise _err("sport_other")
    return v, True


def coerce_sport(choice, other=""):
    """Lenient version for the API: a sport that is not in the list is saved as Other + the sent text.

    The text is cut down to letters and spaces, max 50 characters. Never raises.
    Returns (sport_to_store, is_other).
    """
    by_lower = {s.lower(): s for s in SPORT_CHOICES}
    canon = by_lower.get((choice or "").strip().lower())
    if canon and canon != SPORT_OTHER:
        return canon, False
    text = other if canon == SPORT_OTHER else (choice or "")
    text = "".join(c for c in text if _is_letter_or_mark(c) or c == " ")
    text = _squash(text)[:SPORT_OTHER_MAX].strip()
    return text or SPORT_OTHER, True


# ── Bot signals (answered with a generic error; the reason is only logged) ──────

def email_is_disposable(email):
    domain = (email or "").rsplit("@", 1)[-1].lower()
    return any(domain == d or domain.endswith("." + d) for d in DISPOSABLE_DOMAINS)


def message_bot_reason(message):
    """'html', 'links' or None."""
    if HTML_RE.search(message or ""):
        return "message contains html"
    if len(LINK_RE.findall(message or "")) > 1:
        return "message has more than one link"
    return None


def content_bot_reason(email, message):
    if email_is_disposable(email):
        return "disposable email domain"
    return message_bot_reason(message)
