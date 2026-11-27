"""Public /enquire/ page: forms, contact details, bot checks and helpers.

The forms save into the existing LeadInquiry model. The program choice goes into `inquiry_types`
("program:<name>" after the primary type) and, with the rest, into `metadata`. The ?pillar=<slug> link
parameter is kept only as hidden tracking (`metadata.source_pillar`); visitors do not choose pillars.
Field rules live in frontend/validation.py and are mirrored by core/static/landing/js/enquire.js.
"""
import hashlib
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from datetime import timedelta
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.core import signing
from django.utils import timezone

from core.choices import SPORT_CHOICES, SPORT_OTHER
from core.pillars import PILLARS
from . import validation as v
from .models import LeadInquiry, LeadInquiryType

logger = logging.getLogger("frontend.enquiry")

I_AM_ATHLETE, I_AM_PARENT, I_AM_ACADEMY = "athlete", "parent", "academy"
I_AM_CHOICES = [
    (I_AM_ATHLETE, "Athlete"),
    (I_AM_PARENT, "Parent of an athlete"),
    (I_AM_ACADEMY, "Academy or Coach"),
]
PROGRAMS = ["Basic", "Intermediate", "Elite Athlete"]
PILLAR_SLUGS = {p["slug"] for p in PILLARS}

CONSENT_TEXT = "I agree to be contacted by AlphaMinds about this enquiry."
GUARDIAN_TEXT = "I am the parent/guardian, or have their permission."

RATE_LIMIT = 5  # successful submissions per network per hour
RATE_WINDOW = timedelta(hours=1)
MIN_FILL_SECONDS = 3  # a form submitted faster than this was not filled by a person
MAX_FORM_AGE_SECONDS = 2 * 60 * 60
FORM_TS_SALT = "enquire-form"

GENERIC_ERROR = "We could not send this enquiry. Please reload the page and try again."


def normalize_program(value):
    """'elite', 'Elite Athlete', 'basic' -> canonical program name, else ''."""
    s = (value or "").strip().lower()
    for name in PROGRAMS:
        if s and name.lower().startswith(s):
            return name
    return ""


def normalize_pillar(value):
    return value if value in PILLAR_SLUGS else ""


def build_inquiry_types(primary, program=""):
    types = [primary]
    if program:
        types.append(f"program:{program}")
    return types


def client_ip(request):
    """Behind nginx the last X-Forwarded-For entry is the address nginx saw (a client cannot forge it)."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return xff.split(",")[-1].strip() if xff else request.META.get("REMOTE_ADDR", "")


def client_ip_hash(request):
    """Short salted hash of the client address: enough for rate limiting, no raw IP stored."""
    return hashlib.sha256(f"{settings.SECRET_KEY}:{client_ip(request)}".encode()).hexdigest()[:24]


def is_rate_limited(ip_hash):
    since = timezone.now() - RATE_WINDOW
    return LeadInquiry.objects.filter(metadata__ip_hash=ip_hash, created_at__gte=since).count() >= RATE_LIMIT


# ── Bot hardening ─────────────────────────────────────────────────────────────

def new_form_token():
    return signing.dumps({"t": time.time()}, salt=FORM_TS_SALT)


def _token_age(token):
    """Seconds since the form was rendered, or None if the token is missing, forged or garbled."""
    try:
        data = signing.loads(token or "", salt=FORM_TS_SALT)
        return time.time() - float(data["t"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return None


def form_token_problem(token):
    """None if the token is a real, signed, not-too-fast and not-too-old timestamp; else a log reason."""
    age = _token_age(token)
    if age is None:
        return "missing or invalid form timestamp"
    if age > MAX_FORM_AGE_SECONDS:
        return "form older than 2 hours"
    if age < MIN_FILL_SECONDS:
        return f"submitted in under {MIN_FILL_SECONDS} seconds"
    return None


def keep_or_new_token(token):
    """After a validation error keep the original timestamp (so the 3 second rule does not restart)."""
    age = _token_age(token)
    return token if age is not None and age <= MAX_FORM_AGE_SECONDS else new_form_token()


TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def turnstile_problem(request):
    """None if Turnstile passes (or is not configured); else a log reason."""
    secret = settings.TURNSTILE_SECRET_KEY
    if not secret or not settings.TURNSTILE_SITE_KEY:
        logger.warning("Turnstile keys are not set: skipping the bot check (fine for local dev only).")
        return None
    token = request.POST.get("cf-turnstile-response", "")
    if not token:
        return "no turnstile token"
    body = urllib.parse.urlencode({"secret": secret, "response": token, "remoteip": client_ip(request)}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TURNSTILE_VERIFY_URL, data=body), timeout=5) as resp:
            result = json.loads(resp.read().decode())
    except Exception as exc:  # Cloudflare unreachable: do not lock real people out, the other checks still apply
        logger.error("Turnstile verification could not be reached (%s); letting the request through.", exc)
        return None
    if result.get("success"):
        return None
    return f"turnstile rejected: {','.join(result.get('error-codes', [])) or 'unknown'}"


# ── Contact details (from settings / env) ─────────────────────────────────────

def contact_details():
    """Contact lines with links. A line with an empty setting is None, so templates can hide it."""
    email = settings.CONTACT_EMAIL.strip()
    phone = settings.CONTACT_PHONE.strip()
    wa = re.sub(r"\D", "", settings.CONTACT_WHATSAPP)
    address = settings.CONTACT_ADDRESS.strip()
    maps = settings.CONTACT_MAPS_URL.strip()
    hours = settings.CONTACT_HOURS.strip()
    tel = re.sub(r"[^\d+]", "", phone)
    details = {
        "email": {"value": email, "href": f"mailto:{email}"} if email else None,
        "phone": {"value": phone, "href": f"tel:{tel}"} if phone else None,
        "whatsapp": {
            "value": settings.CONTACT_WHATSAPP.strip(),
            "href": f"https://wa.me/{wa}?text={quote('Hi AlphaMinds')}",
        } if wa else None,
        "address": {"value": address, "maps_url": maps} if address else None,
        "maps_url": maps,
        "hours": hours or None,
    }
    details["any"] = any(details[k] for k in ("email", "phone", "whatsapp", "address", "hours"))
    return details


# ── Forms ─────────────────────────────────────────────────────────────────────

class TelInput(forms.TextInput):
    input_type = "tel"


def _mobile_field(required=True):
    # Raw input may hold spaces/dashes/+91 (up to 20 chars); clean_* reduces it to 10 digits.
    return forms.CharField(max_length=20, required=required, widget=TelInput())


class _EnquiryBase(forms.ModelForm):
    """Shared plumbing: honeypot, consent, and the field rules from validation.py."""

    # Honeypot: hidden from people by CSS; bots fill it in.
    hp_contact = forms.CharField(required=False, widget=forms.TextInput(attrs={
        "tabindex": "-1", "autocomplete": "off", "aria-hidden": "true"}))
    consent = forms.BooleanField(required=True, label=CONSENT_TEXT,
                                 error_messages={"required": "Please tick this box so we can contact you."})

    @property
    def honeypot_tripped(self):
        return bool(self.data.get("hp_contact"))

    def _plain(self, name, label, rule="", **attrs):
        f = self.fields[name]
        f.label = label
        if rule:
            attrs["data-rule"] = rule
        f.widget.attrs.update(attrs)

    def clean_email(self):
        return v.clean_email(self.cleaned_data.get("email"))

    def clean_message(self):
        return v.clean_message(self.cleaned_data.get("message"))


class AthleteEnquiryForm(_EnquiryBase):
    """Athlete or parent of an athlete."""

    mobile_number = _mobile_field()
    parent_mobile = _mobile_field(required=False)
    parent_name = forms.CharField(required=False, max_length=255)
    athlete_sport = forms.ChoiceField(
        choices=[("", "Select a sport")] + [(s, s) for s in SPORT_CHOICES],
        error_messages={"required": v.MESSAGES["sport"], "invalid_choice": v.MESSAGES["sport"]},
    )
    sport_other = forms.CharField(required=False, max_length=100)
    program = forms.ChoiceField(required=False, choices=[("", "Not sure yet")] + [(p, p) for p in PROGRAMS],
                                widget=forms.RadioSelect)
    source_pillar = forms.CharField(required=False, widget=forms.HiddenInput)
    guardian_consent = forms.BooleanField(required=False, label=GUARDIAN_TEXT)

    class Meta:
        model = LeadInquiry
        fields = ["full_name", "email", "mobile_number", "date_of_birth", "athlete_sport", "city",
                  "parent_mobile", "message"]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "message": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, i_am=I_AM_ATHLETE, **kwargs):
        super().__init__(*args, **kwargs)
        self.i_am = i_am
        parent = i_am == I_AM_PARENT
        self._plain("full_name", "Athlete's full name" if parent else "Full name", "name",
                    autocomplete="off" if parent else "name", maxlength=v.NAME_MAX)
        self._plain("email", "Your email" if parent else "Email", "email", autocomplete="email", inputmode="email")
        self._plain("mobile_number", "Your mobile number" if parent else "Mobile number", "mobile",
                    autocomplete="tel", inputmode="tel", placeholder="98765 43210", maxlength=20)
        self._plain("date_of_birth", "Athlete's date of birth" if parent else "Date of birth", "dob",
                    autocomplete="bday", max=timezone.localdate().isoformat())
        self._plain("athlete_sport", "Sport", "sport")
        self._plain("sport_other", "Which sport?", "sport_other", maxlength=v.SPORT_OTHER_MAX, autocomplete="off")
        self._plain("city", "City", "city", autocomplete="address-level2", maxlength=v.CITY_MAX)
        self._plain("parent_name", "Your name" if parent else "Parent / guardian name", "name",
                    autocomplete="name" if parent else "off", maxlength=v.NAME_MAX)
        self._plain("parent_mobile", "Your mobile number" if parent else "Parent / guardian mobile", "parent_mobile",
                    autocomplete="tel", inputmode="tel", placeholder="98765 43210", maxlength=20)
        self._plain("message", "Message (optional)", "message")
        self.fields["date_of_birth"].required = True
        self.fields["city"].required = True
        self.fields["message"].required = False
        # A parent fills in their own mobile above, so the separate parent mobile field is not shown.
        if parent:
            del self.fields["parent_mobile"]

    @property
    def is_minor(self):
        """Used to show the parent block when the form is re-rendered after an error."""
        raw = self.data.get("date_of_birth") if self.is_bound else None
        try:
            return v.age_on(forms.DateField().to_python(raw)) < 18
        except (TypeError, ValueError, forms.ValidationError, AttributeError):
            return False

    @property
    def sport_is_other(self):
        return self.is_bound and (self.data.get("athlete_sport") or "").lower() == SPORT_OTHER.lower()

    def clean_full_name(self):
        return v.clean_person_name(self.cleaned_data.get("full_name"))

    def clean_mobile_number(self):
        return v.clean_mobile(self.cleaned_data.get("mobile_number"))

    def clean_city(self):
        return v.clean_city(self.cleaned_data.get("city"))

    def clean_date_of_birth(self):
        return v.check_dob(self.cleaned_data.get("date_of_birth"))

    def clean_parent_name(self):
        name = self.cleaned_data.get("parent_name", "")
        return v.clean_person_name(name) if name.strip() else ""

    def clean_parent_mobile(self):
        raw = self.cleaned_data.get("parent_mobile", "")
        return v.clean_mobile(raw) if raw.strip() else ""

    def clean(self):
        cleaned = super().clean()
        # sport (needs the optional "Which sport?" text when Other is chosen)
        choice = cleaned.get("athlete_sport")
        if choice and "athlete_sport" not in self.errors:
            try:
                cleaned["athlete_sport"], self._sport_other = v.clean_sport(choice, cleaned.get("sport_other", ""))
            except forms.ValidationError as e:
                self.add_error("sport_other", e)
        dob = cleaned.get("date_of_birth")
        if dob and v.age_on(dob) < 18:
            if not cleaned.get("parent_name"):
                self.add_error("parent_name", "Parent or guardian name is required for athletes under 18.")
            if self.i_am != I_AM_PARENT:
                pm = cleaned.get("parent_mobile")
                if not pm and "parent_mobile" not in self.errors:
                    self.add_error("parent_mobile", "Parent or guardian mobile is required for athletes under 18.")
                elif pm and pm == cleaned.get("mobile_number"):
                    self.add_error("parent_mobile", v.MESSAGES["mobile_same"])
            if not cleaned.get("guardian_consent"):
                self.add_error("guardian_consent", "Please confirm this so we can proceed for an athlete under 18.")
        return cleaned

    def save(self, request=None, commit=True):
        d = self.cleaned_data
        obj = super().save(commit=False)
        program = d.get("program", "")
        obj.athlete_sport = d["athlete_sport"]
        obj.inquiry_type = LeadInquiryType.ATHLETE_ENQUIRY
        obj.inquiry_types = build_inquiry_types(obj.inquiry_type, program)
        if self.i_am == I_AM_PARENT:
            obj.parent_mobile = obj.mobile_number
        now = timezone.now().isoformat()
        obj.metadata = {
            "source": "website_enquire",
            "i_am": self.i_am,
            "program": program,
            "source_pillar": normalize_pillar(d.get("source_pillar", "")),
            "sport_other": bool(getattr(self, "_sport_other", False)),
            "parent_name": d.get("parent_name", ""),
            "consent": {"agreed": True, "text": CONSENT_TEXT, "at": now},
            **({"guardian_consent": {"agreed": True, "text": GUARDIAN_TEXT, "at": now}}
               if d.get("guardian_consent") else {}),
            "ip_hash": client_ip_hash(request) if request is not None else "",
        }
        if commit:
            obj.save()
        return obj


class AcademyEnquiryForm(_EnquiryBase):
    i_am = I_AM_ACADEMY

    mobile_number = _mobile_field()

    class Meta:
        model = LeadInquiry
        fields = ["academy_name", "contact_person_name", "designation", "academy_city", "athlete_count",
                  "email", "mobile_number", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        kwargs.pop("i_am", None)
        super().__init__(*args, **kwargs)
        self._plain("academy_name", "Academy name", "text", autocomplete="organization", maxlength=v.TEXT_MAX)
        self._plain("contact_person_name", "Contact person", "name", autocomplete="name", maxlength=v.NAME_MAX)
        self._plain("designation", "Designation", "text", autocomplete="organization-title",
                    placeholder="e.g. Head Coach", maxlength=v.TEXT_MAX)
        self._plain("academy_city", "City", "city", autocomplete="address-level2", maxlength=v.CITY_MAX)
        self._plain("athlete_count", "Number of athletes", "count", inputmode="numeric",
                    min=v.ATHLETES_MIN, max=v.ATHLETES_MAX)
        self._plain("email", "Email", "email", autocomplete="email", inputmode="email")
        self._plain("mobile_number", "Mobile number", "mobile", autocomplete="tel", inputmode="tel",
                    placeholder="98765 43210", maxlength=20)
        self._plain("message", "Message (optional)", "message")
        for name in ("academy_name", "contact_person_name", "designation", "academy_city", "athlete_count"):
            self.fields[name].required = True
        self.fields["message"].required = False

    def clean_academy_name(self):
        return v.clean_plain_text(self.cleaned_data.get("academy_name"))

    def clean_contact_person_name(self):
        return v.clean_person_name(self.cleaned_data.get("contact_person_name"))

    def clean_designation(self):
        return v.clean_plain_text(self.cleaned_data.get("designation"))

    def clean_academy_city(self):
        return v.clean_city(self.cleaned_data.get("academy_city"))

    def clean_mobile_number(self):
        return v.clean_mobile(self.cleaned_data.get("mobile_number"))

    def clean_athlete_count(self):
        return v.clean_athlete_count(self.cleaned_data.get("athlete_count"))

    def save(self, request=None, commit=True):
        obj = super().save(commit=False)
        obj.inquiry_type = LeadInquiryType.ACADEMY_PARTNERSHIP
        obj.inquiry_types = build_inquiry_types(obj.inquiry_type)
        obj.full_name = obj.contact_person_name
        obj.city = obj.academy_city
        obj.metadata = {
            "source": "website_enquire",
            "i_am": I_AM_ACADEMY,
            "consent": {"agreed": True, "text": CONSENT_TEXT, "at": timezone.now().isoformat()},
            "ip_hash": client_ip_hash(request) if request is not None else "",
        }
        if commit:
            obj.save()
        return obj


def build_form(i_am, data=None, initial=None):
    if i_am == I_AM_ACADEMY:
        return AcademyEnquiryForm(data, initial=initial)
    return AthleteEnquiryForm(data, initial=initial, i_am=i_am)
