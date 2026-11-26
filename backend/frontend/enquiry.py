"""Public /enquire/ page: forms, contact details and helpers.

The forms save into the existing LeadInquiry model. What the visitor chose (who they are, pillars,
program) goes into `inquiry_types` (primary type first, then "pillar:<slug>" / "program:<name>")
and, in structured form, into `metadata`. Old LeadInquiryType values stay valid.
"""
import hashlib
import re
from datetime import date, timedelta
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.utils import timezone

from core.pillars import PILLARS
from .models import LeadInquiry, LeadInquiryType, india_mobile_validator

I_AM_ATHLETE, I_AM_PARENT, I_AM_ACADEMY = "athlete", "parent", "academy"
I_AM_CHOICES = [
    (I_AM_ATHLETE, "Athlete"),
    (I_AM_PARENT, "Parent of an athlete"),
    (I_AM_ACADEMY, "Academy or Coach"),
]
PROGRAMS = ["Basic", "Intermediate", "Elite Athlete"]
PILLAR_CHOICES = [(p["slug"], p["name"]) for p in PILLARS]

CONSENT_TEXT = "I agree to be contacted by AlphaMinds about this enquiry."
GUARDIAN_TEXT = "I am the parent/guardian, or have their permission."

RATE_LIMIT = 5  # successful submissions per network per hour
RATE_WINDOW = timedelta(hours=1)


def normalize_program(value):
    """'elite', 'Elite Athlete', 'basic' -> canonical program name, else ''."""
    v = (value or "").strip().lower()
    for name in PROGRAMS:
        if v and name.lower().startswith(v):
            return name
    return ""


def normalize_pillars(values):
    valid = {slug for slug, _ in PILLAR_CHOICES}
    return [v for v in values if v in valid]


def build_inquiry_types(primary, pillars=(), program=""):
    types = [primary] + [f"pillar:{s}" for s in pillars]
    if program:
        types.append(f"program:{program}")
    return types


def age_on(dob, today=None):
    today = today or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def client_ip_hash(request):
    """Short salted hash of the client network address: enough for rate limiting, no raw IP stored.

    Behind nginx the last X-Forwarded-For entry is the address nginx saw (a client cannot forge it).
    """
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = xff.split(",")[-1].strip() if xff else request.META.get("REMOTE_ADDR", "")
    return hashlib.sha256(f"{settings.SECRET_KEY}:{ip}".encode()).hexdigest()[:24]


def is_rate_limited(ip_hash):
    since = timezone.now() - RATE_WINDOW
    recent = LeadInquiry.objects.filter(metadata__ip_hash=ip_hash, created_at__gte=since).count()
    return recent >= RATE_LIMIT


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


class _EnquiryBase(forms.ModelForm):
    """Shared plumbing: honeypot, consent, clean mobile numbers."""

    # Honeypot: hidden from people by CSS; bots fill it in.
    hp_contact = forms.CharField(required=False, widget=forms.TextInput(attrs={
        "tabindex": "-1", "autocomplete": "off", "aria-hidden": "true"}))
    consent = forms.BooleanField(required=True, label=CONSENT_TEXT,
                                 error_messages={"required": "Please tick this box so we can contact you."})

    def clean_mobile_number(self):
        return self._clean_mobile("mobile_number")

    def _clean_mobile(self, name):
        raw = re.sub(r"[\s\-()]", "", self.cleaned_data.get(name) or "")
        if raw:
            india_mobile_validator(raw)
        return raw

    @property
    def honeypot_tripped(self):
        return bool(self.data.get("hp_contact"))

    def _plain(self, name, label, **attrs):
        f = self.fields[name]
        f.label = label
        f.widget.attrs.update(attrs)


class AthleteEnquiryForm(_EnquiryBase):
    """Athlete or parent of an athlete."""

    parent_name = forms.CharField(required=False, max_length=255)
    pillars = forms.MultipleChoiceField(required=False, choices=PILLAR_CHOICES, widget=forms.CheckboxSelectMultiple)
    program = forms.ChoiceField(required=False, choices=[("", "Not sure yet")] + [(p, p) for p in PROGRAMS],
                                widget=forms.RadioSelect)
    guardian_consent = forms.BooleanField(required=False, label=GUARDIAN_TEXT)

    class Meta:
        model = LeadInquiry
        fields = ["full_name", "email", "mobile_number", "date_of_birth", "athlete_sport", "city",
                  "parent_mobile", "message"]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "mobile_number": TelInput(),
            "parent_mobile": TelInput(),
            "message": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, i_am=I_AM_ATHLETE, **kwargs):
        super().__init__(*args, **kwargs)
        self.i_am = i_am
        parent = i_am == I_AM_PARENT
        self._plain("full_name", "Athlete's full name" if parent else "Full name",
                    autocomplete="off" if parent else "name", maxlength=255)
        self._plain("email", "Your email" if parent else "Email", autocomplete="email", inputmode="email")
        self._plain("mobile_number", "Your mobile number" if parent else "Mobile number",
                    autocomplete="tel", inputmode="tel", placeholder="98765 43210", maxlength=17)
        self._plain("date_of_birth", "Athlete's date of birth" if parent else "Date of birth",
                    autocomplete="bday", max=date.today().isoformat())
        self._plain("athlete_sport", "Sport", autocomplete="off", placeholder="e.g. Cricket")
        self._plain("city", "City", autocomplete="address-level2")
        self._plain("parent_name", "Your name" if parent else "Parent / guardian name",
                    autocomplete="name" if parent else "off")
        self._plain("parent_mobile", "Your mobile number" if parent else "Parent / guardian mobile",
                    autocomplete="tel", inputmode="tel", placeholder="98765 43210", maxlength=17)
        self._plain("message", "Message (optional)")
        for name in ("date_of_birth", "athlete_sport", "city"):
            self.fields[name].required = True
        self.fields["message"].required = False
        self.fields["parent_mobile"].required = False
        self.fields["parent_name"].required = False
        # A parent fills in their own mobile above, so the separate parent mobile field is not shown.
        if parent:
            del self.fields["parent_mobile"]

    @property
    def is_minor(self):
        """Used to show the parent block when the form is re-rendered after an error."""
        raw = self.data.get("date_of_birth") if self.is_bound else None
        try:
            return age_on(date.fromisoformat(raw)) < 18
        except (TypeError, ValueError):
            return False

    def clean_date_of_birth(self):
        dob = self.cleaned_data["date_of_birth"]
        if dob > date.today() or age_on(dob) > 100:
            raise forms.ValidationError("Enter a valid date of birth.")
        return dob

    def clean_parent_mobile(self):
        return self._clean_mobile("parent_mobile")

    def clean(self):
        cleaned = super().clean()
        dob = cleaned.get("date_of_birth")
        if dob and age_on(dob) < 18:
            if not cleaned.get("parent_name", "").strip():
                self.add_error("parent_name", "Parent or guardian name is required for athletes under 18.")
            if self.i_am != I_AM_PARENT and not cleaned.get("parent_mobile") and "parent_mobile" not in self.errors:
                self.add_error("parent_mobile", "Parent or guardian mobile is required for athletes under 18.")
            if not cleaned.get("guardian_consent"):
                self.add_error("guardian_consent", "Please confirm this so we can proceed for an athlete under 18.")
        return cleaned

    def save(self, request=None, commit=True):
        d = self.cleaned_data
        obj = super().save(commit=False)
        pillars = normalize_pillars(d.get("pillars", []))
        program = d.get("program", "")
        obj.inquiry_type = LeadInquiryType.ATHLETE_ENQUIRY
        obj.inquiry_types = build_inquiry_types(obj.inquiry_type, pillars, program)
        if self.i_am == I_AM_PARENT:
            obj.parent_mobile = obj.mobile_number
        now = timezone.now().isoformat()
        obj.metadata = {
            "source": "website_enquire",
            "i_am": self.i_am,
            "pillars": pillars,
            "program": program,
            "parent_name": d.get("parent_name", "").strip(),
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

    class Meta:
        model = LeadInquiry
        fields = ["academy_name", "contact_person_name", "designation", "academy_city", "athlete_count",
                  "email", "mobile_number", "message"]
        widgets = {"mobile_number": TelInput(), "message": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        kwargs.pop("i_am", None)
        super().__init__(*args, **kwargs)
        self._plain("academy_name", "Academy name", autocomplete="organization")
        self._plain("contact_person_name", "Contact person", autocomplete="name")
        self._plain("designation", "Designation", autocomplete="organization-title", placeholder="e.g. Head Coach")
        self._plain("academy_city", "City", autocomplete="address-level2")
        self._plain("athlete_count", "Number of athletes", inputmode="numeric", min=1)
        self._plain("email", "Email", autocomplete="email", inputmode="email")
        self._plain("mobile_number", "Mobile number", autocomplete="tel", inputmode="tel",
                    placeholder="98765 43210", maxlength=17)
        self._plain("message", "Message (optional)")
        for name in ("academy_name", "contact_person_name", "designation", "academy_city", "athlete_count"):
            self.fields[name].required = True
        self.fields["message"].required = False

    def clean_athlete_count(self):
        n = self.cleaned_data["athlete_count"]
        if n is not None and n < 1:
            raise forms.ValidationError("Enter the number of athletes.")
        return n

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
