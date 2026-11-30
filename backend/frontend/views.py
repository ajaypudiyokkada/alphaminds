from django.contrib import messages
from django.urls import reverse
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from django.db.models import Count, Prefetch, Q
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from functools import wraps
from django.utils import timezone

from athletes.models import AthleteEnrollment, Athlete
from assessments.models import AssessmentMetricValue, AssessmentSession
from profiles.models import AthletePersonalityProfile

from core.choices import AssessmentSessionStatusChoices, SourceTypeChoices
from kpis.models import KPIDomain, KPIFramework, KPIProtocol


from sports.models import Sport

from .forms import (
    AssessmentSessionCreateForm,
    DynamicMetricValueForm,
    StaffAthleteCreateForm
)
from urllib.parse import urlencode

from django.conf import settings
import logging

from .enquiry import (
    GENERIC_ERROR,
    I_AM_ACADEMY,
    I_AM_CHOICES,
    build_form,
    client_ip_hash,
    contact_details,
    form_token_problem,
    is_rate_limited,
    keep_or_new_token,
    new_form_token,
    normalize_pillar,
    normalize_program,
    turnstile_problem,
)
from .validation import content_bot_reason, js_rules

logger = logging.getLogger("frontend.enquiry")



from athletes.models import Athlete
from assessments.models import AssessmentMetricValue, AssessmentSession
from core.choices import AssessmentSessionStatusChoices, SourceTypeChoices
from .forms import AssessmentSessionCreateForm, DynamicMetricValueForm, StaffAthleteCreateForm

def staff_view_required(view_func):
    """Staff of an active centre, or a superuser (who sees every centre)."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user = request.user
        staff_profile = getattr(user, "staff_profile", None)
        allowed = user.is_authenticated and (
            user.is_superuser or (staff_profile is not None and staff_profile.is_active)
        )
        if not allowed:
            raise PermissionDenied("Staff access required.")
        return view_func(request, *args, **kwargs)
    return _wrapped


def athlete_view_required(view_func):
    """Athlete accounts only. Anyone else who is logged in gets the styled 403, not the login page."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not user_is_athlete_role(request.user):
            raise PermissionDenied("This page is for athlete accounts.")
        return view_func(request, *args, **kwargs)
    return _wrapped


def _get_staff_center(user):
    staff_profile = getattr(user, "staff_profile", None)
    if not user.is_authenticated or not staff_profile or not staff_profile.is_active:
        raise PermissionDenied("Staff access required.")
    return staff_profile.center


def _form_center(user, athlete=None):
    """Centre a staff form writes to. Staff: their own. Superuser: the athlete's current
    centre when editing, otherwise None (the form then asks which centre)."""
    if not user.is_superuser:
        return _get_staff_center(user)
    if athlete is not None:
        enrollment = (
            athlete.enrollments.filter(is_active=True)
            .select_related("center")
            .order_by("-start_date", "-id")
            .first()
        )
        if enrollment:
            return enrollment.center
    return None


def _staff_athlete_qs(user):
    if user.is_superuser:
        return Athlete.objects.filter(is_active=True)
    center = _get_staff_center(user)
    return Athlete.objects.filter(
        enrollments__center=center,
        enrollments__is_active=True,
        is_active=True,
    ).distinct()


def _staff_session_qs(user):
    if user.is_superuser:
        return AssessmentSession.objects.filter(is_active=True)
    center = _get_staff_center(user)
    return AssessmentSession.objects.filter(
        center=center,
        is_active=True,
    )


def _staff_enrollment_qs(user):
    qs = AthleteEnrollment.objects.filter(is_active=True, athlete__is_active=True)
    if not user.is_superuser:
        qs = qs.filter(center=_get_staff_center(user))
    return qs.select_related("athlete", "center", "sport").order_by("-start_date", "-id")


def _with_metric_count(qs):
    """Annotate sessions with the number of active captured metric values."""
    return qs.annotate(
        metric_count=Count("metric_values", filter=Q(metric_values__is_active=True), distinct=True)
    )


def user_is_staff_role(user):
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name="Staff").exists())


def user_is_athlete_role(user):
    return user.is_authenticated and user.groups.filter(name="Athlete").exists()


def home_view(request):
    return render(request, "landing/index.html")


def _safe_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _metric_sort_key(value):
    return (
        value.metric_definition.protocol.framework.domain.display_order,
        value.metric_definition.protocol.framework.display_order,
        value.metric_definition.protocol.display_order,
        value.metric_definition.display_order,
        value.metric_definition.name,
    )
    
# @login_required
# def role_router_view(request):
#     if user_is_staff_role(request.user):
#         return redirect("frontend:staff_home")
#     if user_is_athlete_role(request.user):
#         return redirect("frontend:athlete_home")
#     messages.warning(request, "Your account does not have an assigned role yet.")
#     return redirect("frontend:home")

@login_required
def role_router_view(request):
    user = request.user

    if user.is_superuser:
        return redirect("frontend:staff_home")

    if hasattr(user, "athlete_profile"):
        return redirect("frontend:athlete_home")

    if hasattr(user, "staff_profile") and user.staff_profile.is_active:
        return redirect("frontend:staff_home")

    from .portal import ROLE_MENTOR, portal_role

    if portal_role(user) == ROLE_MENTOR:
        return redirect("frontend:mentor_home")

    return redirect("admin:index")

# @login_required
# @user_passes_test(user_is_athlete_role)
# def athlete_home_view(request):
#     return render(request, "frontend/athlete_home.html")

def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _normalize_metric_value(metric_value):
    """
    v0.1 pragmatic normalization:
    - decimal/integer:
        * if 0..10 => scale to percentage
        * if 0..100 => use as-is
        * otherwise clamp using metric min/max if available
        * fallback to 50
    - boolean:
        * True => 100, False => 0
    - text/date/json:
        * not used for score aggregation
    """
    metric = metric_value.metric_definition
    dtype = metric_value.value_data_type

    if dtype in ("integer", "decimal"):
        raw = _to_decimal(metric_value.numeric_value)
        if raw is None:
            return None

        if Decimal("0") <= raw <= Decimal("10"):
            return float(raw * Decimal("10"))

        if Decimal("0") <= raw <= Decimal("100"):
            return float(raw)

        min_v = _to_decimal(metric.min_value)
        max_v = _to_decimal(metric.max_value)

        if min_v is not None and max_v is not None and max_v > min_v:
            normalized = ((raw - min_v) / (max_v - min_v)) * Decimal("100")
            normalized = max(Decimal("0"), min(Decimal("100"), normalized))
            return float(normalized)

        return 50.0

    if dtype == "boolean":
        if metric_value.boolean_value is True:
            return 100.0
        if metric_value.boolean_value is False:
            return 0.0

    return None


def _score_band(score):
    if score >= 80:
        return "Strong"
    if score >= 60:
        return "Developing"
    return "Emerging"


def _score_color(score):
    if score >= 80:
        return "text-emerald-400 border-emerald-500/30 bg-emerald-500/10"
    if score >= 60:
        return "text-yellow-300 border-yellow-700/30 bg-yellow-500/10"
    return "text-red-300 border-red-500/30 bg-red-500/10"


def _display_metric_value(metric_value):
    if metric_value.display_value not in (None, ""):
        return metric_value.display_value
    if metric_value.numeric_value is not None:
        return metric_value.numeric_value
    if metric_value.text_value not in (None, ""):
        return metric_value.text_value
    if metric_value.boolean_value is not None:
        return "Yes" if metric_value.boolean_value else "No"
    if metric_value.date_value is not None:
        return metric_value.date_value
    if metric_value.json_value:
        return "Recorded"
    return "—"


def _display_metric_units(metric_value):
    if metric_value.units:
        return metric_value.units
    if getattr(metric_value, "metric_definition", None) and metric_value.metric_definition.units:
        return metric_value.metric_definition.units
    return ""


def _metric_value_sort_key(value):
    return (
        value.metric_definition.protocol.framework.domain.display_order,
        value.metric_definition.protocol.framework.name,
        value.metric_definition.protocol.framework.display_order,
        value.metric_definition.protocol.display_order,
        value.metric_definition.protocol.name,
        value.metric_definition.display_order,
        value.metric_definition.label or value.metric_definition.name,
        value.sequence_no,
        value.id,
    )


@login_required
@athlete_view_required
def athlete_home_view(request):
    athlete = getattr(request.user, "athlete_profile", None)
    if not athlete:
        messages.warning(request, "No athlete profile is linked to this login yet.")
        return render(
            request,
            "frontend/athlete_home.html",
            {
                "athlete": None,
                "domain_cards": [],
                "selected_domain": None,
                "domain_detail_metrics": [],
                "recent_sessions": [],
                "latest_personality": None,
                "latest_assessment_date": None,
                "primary_enrollment": None,
            },
        )

    primary_enrollment = (
        athlete.enrollments.filter(is_active=True, status="active")
        .select_related("center", "sport")
        .order_by("-start_date", "-id")
        .first()
    )

    recent_sessions = list(
        AssessmentSession.objects.filter(
            athlete=athlete,
            is_active=True,
        )
        .select_related("protocol", "protocol__framework", "protocol__framework__domain", "center", "sport")
        .order_by("-assessed_on")[:10]
    )

    latest_assessment_date = recent_sessions[0].assessed_on if recent_sessions else None

    latest_personality = (
        AthletePersonalityProfile.objects.filter(athlete=athlete, is_active=True)
        .select_related("personality_type")
        .order_by("-assessed_on", "-id")
        .first()
    )

    latest_metric_values = (
        AssessmentMetricValue.objects.filter(
            assessment_session__athlete=athlete,
            assessment_session__status=AssessmentSessionStatusChoices.PUBLISHED,
            assessment_session__is_active=True,
            is_active=True,
        )
        .select_related(
            "assessment_session",
            "metric_definition",
            "metric_definition__protocol",
            "metric_definition__protocol__framework",
            "metric_definition__protocol__framework__domain",
        )
        .order_by(
            "metric_definition_id",
            "-assessment_session__assessed_on",
            "-assessment_session_id",
            "-id",
        )
    )

    latest_by_metric = {}
    for value in latest_metric_values:
        if value.metric_definition_id not in latest_by_metric:
            latest_by_metric[value.metric_definition_id] = value

    domain_bucket = defaultdict(list)
    for value in latest_by_metric.values():
        domain = value.metric_definition.protocol.framework.domain
        domain_bucket[domain].append(value)

    domain_cards = []
    for domain, values in domain_bucket.items():
        normalized_scores = []
        metric_count = 0

        for value in values:
            metric_count += 1
            normalized = _normalize_metric_value(value)
            if normalized is not None:
                normalized_scores.append(normalized)

        score = round(sum(normalized_scores) / len(normalized_scores)) if normalized_scores else 0

        domain_cards.append(
            {
                "domain": domain,
                "score": score,
                "band": _score_band(score),
                "color_classes": _score_color(score),
                "metric_count": metric_count,
                "detail_url": f"{request.path}?domain={domain.id}",
            }
        )

    domain_cards.sort(key=lambda x: x["domain"].display_order)

    selected_domain = None
    domain_detail_metrics = []

    selected_domain_id = request.GET.get("domain")
    if selected_domain_id:
        for card in domain_cards:
            if str(card["domain"].id) == str(selected_domain_id):
                selected_domain = card["domain"]
                break

        if selected_domain:
            values = domain_bucket.get(selected_domain, [])
            values.sort(key=_metric_sort_key)

            for value in values:
                domain_detail_metrics.append(
                    {
                        "framework": value.metric_definition.protocol.framework.name,
                        "protocol": value.metric_definition.protocol.name,
                        "metric_name": value.metric_definition.label or value.metric_definition.name,
                        "display_value": _display_metric_value(value),
                        "units": _display_metric_units(value),
                        "assessed_on": value.assessment_session.assessed_on,
                    }
                )

    from programs.models import AthleteSummary

    mtq_summaries = [
        s for s in AthleteSummary.objects.visible_to_athlete().for_athlete(athlete)
        .select_related("cycle", "mtq_assessment").order_by("-approved_at", "-id") if s.content
    ]
    for s in mtq_summaries:  # the athlete may download their own Development report (and only that one)
        s.dev_report = (s.mtq_assessment.reports.filter(report_type="development", is_active=True).first()
                        if s.mtq_assessment_id else None)

    return render(
        request,
        "frontend/athlete_home.html",
        {
            "athlete": athlete,
            "mtq_summaries": mtq_summaries,
            "domain_cards": domain_cards,
            "selected_domain": selected_domain,
            "domain_detail_metrics": domain_detail_metrics,
            "recent_sessions": recent_sessions,
            "latest_personality": latest_personality,
            "latest_assessment_date": latest_assessment_date,
            "primary_enrollment": primary_enrollment,
        },
    )

@login_required
@staff_view_required
def staff_home_view(request):
    user = request.user
    if user.is_superuser:
        scope_label = "All centres"
    else:
        scope_label = str(_get_staff_center(user))

    athletes = _staff_athlete_qs(user).order_by("full_name")

    sessions = _with_metric_count(
        _staff_session_qs(user)
        .select_related("athlete", "protocol", "center")
        .order_by("-assessed_on", "-id")
    )

    now = timezone.now()

    context = {
        # ✅ REQUIRED by template
        "athlete_count": athletes.count(),
        "booked_sessions": sessions.filter(
            status=AssessmentSessionStatusChoices.BOOKED
        ).count(),

        # completed, but no metric values captured yet
        "awaiting_capture_sessions": sessions.filter(
            status=AssessmentSessionStatusChoices.COMPLETED, metric_count=0, mtq_assessment__isnull=True
        ).count(),
        # completed with metrics captured, waiting to be reviewed and published
        "ready_to_publish_sessions": sessions.filter(
            status=AssessmentSessionStatusChoices.COMPLETED, metric_count__gt=0, mtq_assessment__isnull=True
        ).count(),

        "published_sessions": sessions.filter(
            status=AssessmentSessionStatusChoices.PUBLISHED
        ).count(),

        "recent_sessions": sessions[:8],
        "athletes": athletes[:10],
        "now": now,
        "scope_label": scope_label,
        "is_superuser_view": user.is_superuser,

        # ✅ keep your new workflow buckets (future use)
        "pending_assessments": sessions.filter(
            status=AssessmentSessionStatusChoices.BOOKED
        ).order_by("assessed_on"),

        "ready_to_complete": sessions.filter(
            status=AssessmentSessionStatusChoices.BOOKED,
            assessed_on__lte=now,
        ).order_by("assessed_on"),

        "ready_to_capture": sessions.filter(
            status=AssessmentSessionStatusChoices.COMPLETED, mtq_assessment__isnull=True,
        ).order_by("-assessed_on"),

        "ready_to_publish": sessions.filter(
            status=AssessmentSessionStatusChoices.COMPLETED,
            metric_values__is_active=True, mtq_assessment__isnull=True,
        ).exclude(
            status=AssessmentSessionStatusChoices.PUBLISHED,
        ).distinct().order_by("-assessed_on"),
    }

    return render(request, "frontend/staff_home.html", context)


@login_required
@user_passes_test(user_is_staff_role)
def protocol_metric_definition_partial(request):
    protocol_id = request.GET.get("protocol") or request.POST.get("protocol")
    metric_form = DynamicMetricValueForm(metric_definitions=[])

    if protocol_id:
        protocol = get_object_or_404(KPIProtocol, id=protocol_id, is_active=True)
        metric_definitions = protocol.metrics.filter(is_active=True).order_by("display_order", "id")
        metric_form = DynamicMetricValueForm(metric_definitions=metric_definitions)

        return render(
            request,
            "frontend/partials/protocol_metric_fields.html",
            {
                "selected_protocol": protocol,
                "metric_form": metric_form,
                "metric_definitions": metric_definitions,
            },
        )

    return render(
        request,
        "frontend/partials/protocol_metric_fields.html",
        {
            "selected_protocol": None,
            "metric_form": metric_form,
            "metric_definitions": [],
        },
    )


@login_required
@staff_view_required
def assessment_session_create_view(request):
    center = None if request.user.is_superuser else _get_staff_center(request.user)

    athlete_qs = _staff_athlete_qs(request.user).order_by("full_name")
    enrollment_qs = _staff_enrollment_qs(request.user)

    domain_qs = KPIDomain.objects.filter(is_active=True).order_by("display_order", "name")
    framework_qs = KPIFramework.objects.filter(is_active=True).select_related("domain").order_by("display_order", "name")
    protocol_qs = KPIProtocol.objects.filter(is_active=True).select_related("framework", "framework__domain").order_by("display_order", "name")

    initial = {}
    selected_enrollment = None
    selected_domain = None
    selected_framework = None
    selected_protocol_id = None

    athlete_id = request.GET.get("athlete")
    if athlete_id:
        athlete = get_object_or_404(athlete_qs, pk=athlete_id)
        initial["athlete"] = athlete.pk
        selected_enrollment = enrollment_qs.filter(athlete=athlete).first()
        if selected_enrollment:
            initial["enrollment"] = selected_enrollment.pk
            initial["center"] = selected_enrollment.center_id
            initial["sport"] = selected_enrollment.sport_id

    form = AssessmentSessionCreateForm(
        request.POST or None,
        initial=initial,
        center=center,
        athlete_queryset=athlete_qs,
        enrollment_queryset=enrollment_qs,
        domain_queryset=domain_qs,
        framework_queryset=framework_qs,
        protocol_queryset=protocol_qs,
    )

    if request.method == "POST" and form.is_valid():
        session = form.save(commit=False)
        session.athlete = form.cleaned_data["athlete"]
        session.enrollment = form.cleaned_data["enrollment"]
        session.center = form.cleaned_data["center"]
        session.sport = form.cleaned_data["sport"]
        session.status = AssessmentSessionStatusChoices.BOOKED
        session.source = SourceTypeChoices.MANUAL
        session.full_clean()
        session.save()
        messages.success(request, "Assessment booked.")
        return redirect("frontend:staff_home")

    return render(request, "frontend/assessment_book.html", {
        "form": form,
        "center": center,
        "selected_enrollment": selected_enrollment,
        "selected_domain": selected_domain,
        "selected_framework": selected_framework,
        "selected_protocol_id": selected_protocol_id,
    })


def robots_txt(request):
    """robots.txt: keep crawlers out of the private areas and point them at the sitemap on this domain."""
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /staff/",
        "Disallow: /athlete/",
        "Disallow: /api/",
        "",
        f"Sitemap: {request.build_absolute_uri('/sitemap.xml')}",
        "",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def pillar_detail_view(request, slug):
    """Public detail page for one of the Five Pillars. Content lives in core/pillars.py."""
    from core.pillars import get_pillar

    pillar, position, previous, following = get_pillar(slug)  # Http404 for an unknown slug
    return render(request, "landing/pillar.html", {
        "pillar": pillar,
        "position": position,
        "total": 5,
        "previous": previous,
        "following": following,
    })


def _legal_page(request, title, intro):
    return render(request, "landing/legal.html", {"title": title, "intro": intro})


def privacy_page_view(request):
    """Placeholder Privacy Policy page (final copy to be supplied)."""
    return _legal_page(
        request,
        "Privacy Policy",
        "How AlphaMinds collects, uses and protects your information.",
    )


def terms_page_view(request):
    """Placeholder Terms page (final copy to be supplied)."""
    return _legal_page(
        request,
        "Terms of Use",
        "The terms that apply when you use the AlphaMinds website and services.",
    )


def contact_page_view(request):
    """Public 'Get in touch' page (landing design). Details come from CONTACT_* settings."""
    return render(request, "landing/contact.html", {"contact": contact_details()})


def enquire_view(request):
    """Public enquiry page. Step 1 picks who the visitor is; step 2 is the form for that choice.

    GET ?i_am=athlete|parent|academy shows the form; ?program=... pre-selects the program and
    ?pillar=<slug> is kept as hidden tracking only. HTMX requests (step switch and submit) get just
    the panel, plain requests get the whole page.

    Bot rejections (honeypot, timestamp, Turnstile, links/HTML, disposable email) all answer with the same
    generic message; the reason is only logged.
    """
    is_htmx = request.headers.get("HX-Request") == "true"
    src = request.POST if request.method == "POST" else request.GET
    i_am = src.get("i_am", "")
    if i_am not in {k for k, _ in I_AM_CHOICES}:
        i_am = ""
    program = normalize_program(request.GET.get("program") or src.get("program"))
    pillar = normalize_pillar(request.GET.get("pillar") or src.get("source_pillar", ""))
    contact = contact_details()
    ctx = {
        "contact": contact,
        "i_am": i_am,
        "i_am_choices": I_AM_CHOICES,
        "program_name": program,
        "carry": urlencode({k: val for k, val in (("program", program), ("pillar", pillar)) if val}),
        "rules": js_rules(),
        "turnstile_site_key": settings.TURNSTILE_SITE_KEY,
        "form_ts": new_form_token(),
    }
    status = 200

    def bot(reason):
        logger.warning("Enquiry rejected (%s) ip_hash=%s", reason, client_ip_hash(request))
        form.add_error(None, GENERIC_ERROR)
        ctx["form_ts"] = keep_or_new_token(request.POST.get("form_ts"))
        return 400

    if request.method == "POST" and i_am:
        form = build_form(i_am, request.POST)
        ctx["form"] = form
        ctx["form_ts"] = keep_or_new_token(request.POST.get("form_ts"))
        reason = (
            ("honeypot filled" if form.honeypot_tripped else None)
            or form_token_problem(request.POST.get("form_ts"))
            or turnstile_problem(request)
        )
        if reason:
            status = bot(reason)
        elif is_rate_limited(client_ip_hash(request)):
            form.add_error(None, "Too many enquiries from your network just now. Please try again in a while, "
                                 "or reach us on WhatsApp.")
            status = 429
        elif form.is_valid():
            reason = content_bot_reason(form.cleaned_data.get("email"), form.cleaned_data.get("message"))
            if reason:
                status = bot(reason)
            else:
                form.save(request=request)
                ctx["done"] = True
                ctx["wa_url"] = contact["whatsapp"]["href"] if contact["whatsapp"] else ""
                ctx.pop("form")
        else:
            status = 400
    elif i_am:
        initial = {"program": program, "source_pillar": pillar} if i_am != I_AM_ACADEMY else None
        ctx["form"] = build_form(i_am, initial=initial)

    template = "landing/_enquire_panel.html" if is_htmx else "landing/enquire.html"
    return render(request, template, ctx, status=status)


def _session_results_payload(athlete, session):
    """Captured metric values of a session grouped domain > framework > protocol, with trends.

    Keys match athlete_session_detail.html (framework_items / protocol_items / metric_items).
    """
    grouped_payload = []
    session_values = list(
        AssessmentMetricValue.objects.filter(
            assessment_session=session,
            is_active=True,
        )
        .select_related(
            "metric_definition",
            "metric_definition__protocol",
            "metric_definition__protocol__framework",
            "metric_definition__protocol__framework__domain",
        )
        .order_by(
            "metric_definition__protocol__framework__domain__display_order",
            "metric_definition__protocol__framework__name",
            "metric_definition__protocol__framework__display_order",
            "metric_definition__protocol__display_order",
            "metric_definition__display_order",
            "sequence_no",
            "id",
        )
    )

    grouped_values = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    metric_ids = []

    for value in session_values:
        domain = value.metric_definition.protocol.framework.domain
        framework = value.metric_definition.protocol.framework
        protocol = value.metric_definition.protocol
        grouped_values[domain][framework][protocol].append(value)
        metric_ids.append(value.metric_definition_id)

    trend_rows = {}

    if metric_ids:
        trend_values = (
            AssessmentMetricValue.objects.filter(
                assessment_session__athlete=athlete,
                assessment_session__status=AssessmentSessionStatusChoices.PUBLISHED,
                metric_definition_id__in=metric_ids,
                assessment_session__is_active=True,
                is_active=True,
            )
            .select_related(
                "assessment_session",
                "metric_definition",
            )
            .order_by("metric_definition_id", "-assessment_session__assessed_on", "-id")
        )

        grouped_trends = defaultdict(list)
        for value in trend_values:
            if len(grouped_trends[value.metric_definition_id]) < 10:
                grouped_trends[value.metric_definition_id].append(value)

        for metric_id, values in grouped_trends.items():
            trend_rows[metric_id] = [
                {
                    "assessed_on": value.assessment_session.assessed_on,
                    "display_value": _display_metric_value(value),
                    "units": _display_metric_units(value),
                }
                for value in reversed(values)
            ]

    for domain, framework_map in grouped_values.items():
        framework_items = []
        for framework, protocol_map in framework_map.items():
            protocol_items = []
            for protocol, values in protocol_map.items():
                metric_items = []
                values.sort(key=_metric_value_sort_key)

                for value in values:
                    metric_items.append(
                        {
                            "value": value,
                            "metric_name": value.metric_definition.label or value.metric_definition.name,
                            "display_value": _display_metric_value(value),
                            "units": _display_metric_units(value),
                            "trend_values": trend_rows.get(value.metric_definition_id, []),
                        }
                    )
                protocol_items.append(
                    {
                        "protocol": protocol,
                        "metric_items": metric_items,
                    }
                )

            protocol_items.sort(key=lambda x: (x["protocol"].display_order, x["protocol"].name))
            framework_items.append(
                {
                    "framework": framework,
                    "protocol_items": protocol_items,
                }
            )

        framework_items.sort(key=lambda x: (x["framework"].display_order, x["framework"].name))
        grouped_payload.append(
            {
                "domain": domain,
                "framework_items": framework_items,
            }
        )

    grouped_payload.sort(key=lambda x: (x["domain"].display_order, x["domain"].name))
    return grouped_payload


@login_required
@athlete_view_required
def athlete_session_detail_view(request, session_id):
    athlete = getattr(request.user, "athlete_profile", None)
    if not athlete:
        messages.warning(request, "No athlete profile is linked to this login yet.")
        return redirect("frontend:athlete_home")

    session = get_object_or_404(
        AssessmentSession.objects.select_related(
            "athlete",
            "center",
            "sport",
            "protocol",
            "protocol__framework",
            "protocol__framework__domain",
        ),
        id=session_id,
        athlete=athlete,
        is_active=True,
    )

    metrics_visible = session.status == AssessmentSessionStatusChoices.PUBLISHED

    grouped_payload = _session_results_payload(athlete, session) if metrics_visible else []

    recent_sessions = list(
        AssessmentSession.objects.filter(athlete=athlete, is_active=True)
        .select_related("protocol", "protocol__framework", "protocol__framework__domain")
        .order_by("-assessed_on")[:5]
    )

    return render(
        request,
        "frontend/athlete_session_detail.html",
        {
            "athlete": athlete,
            "session": session,
            "grouped_values": grouped_payload,
            "recent_sessions": recent_sessions,
            "metrics_visible": metrics_visible,
        },
    )
    
@login_required
@staff_view_required
def staff_athlete_create_view(request):
    center = _form_center(request.user)

    form = StaffAthleteCreateForm(
        request.POST or None,
        center=center,
        sport_queryset=Sport.objects.all(),
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():
        athlete = form.save()
        generated_password = getattr(athlete, "generated_password", None)
        messages.success(request, f"Athlete {athlete.full_name} created.")
        if generated_password:
            # Shown once, in a modal with Copy buttons, on the next page (see frontend.portal.portal()).
            request.session["portal_new_credentials"] = {
                "name": athlete.full_name,
                "username": athlete.user.username,
                "password": generated_password,
            }
        return redirect("frontend:staff_home")

    return render(request, "frontend/staff_athlete_form.html", {"form": form})

@login_required
@staff_view_required
def staff_athlete_detail_view(request, athlete_id):
    athlete = get_object_or_404(_staff_athlete_qs(request.user), pk=athlete_id)

    sessions = _with_metric_count(
        _staff_session_qs(request.user).filter(athlete=athlete)
        .select_related("protocol", "protocol__framework", "protocol__framework__domain")
        .order_by("-assessed_on")
    )

    return render(request, "frontend/staff_athlete_detail.html", {
        "athlete": athlete,
        "sessions": sessions,
        "now": timezone.now(),
        "mtq_card": _mtq_card(athlete),
        "programme_card": _programme_card(athlete, request.user),
        "start_tiers": _start_tiers(athlete, request.user),
        "today": timezone.localdate().isoformat(),
    })


def _mtq_card(athlete):
    """The athlete page's MTQPlus card: the latest MTQ and the one next action for its state."""
    from programs.models import AthleteSummary

    a = athlete.mtq_assessments.filter(is_active=True).order_by("-completed_on", "-id").first()
    upload = reverse("frontend:mtq_upload") + f"?athlete={athlete.pk}"
    if a is None:
        return {"assessment": None, "state": "none", "primary": {"label": "Upload MTQPlus reports", "url": upload}}
    summary = AthleteSummary.objects.filter(mtq_assessment=a, is_active=True).order_by("-id").first()
    have = {r.report_type for r in a.reports.filter(is_active=True)}
    card = {"assessment": a, "overall": a.scores.get("overall"), "reports": sorted(have), "summary": summary,
            "missing_reports": [t for t in ("assessor", "coaching") if t not in have], "extra": []}
    page = reverse("frontend:mtq_assessment", args=[a.pk])
    if summary is None:
        card["state"] = "no_summary"
        card["primary"] = {"label": "Create summary", "post": reverse("frontend:mtq_assessment_summary", args=[a.pk])}
    elif summary.is_approved:
        card["state"] = "approved"
        card["primary"] = {"label": "View summary", "url": reverse("summary_view", args=[summary.pk])}
        card["extra"].append({"label": "Download PDF", "url": reverse("summary_pdf", args=[summary.pk])})
    else:
        card["state"] = "draft"
        card["primary"] = {"label": "Continue editing", "url": reverse("frontend:summary_edit", args=[summary.pk])}
    if card["missing_reports"]:
        card["extra"].append({"label": "Add " + " / ".join(card["missing_reports"]) + " report", "url": page + "#add-reports"})
    return card


def _programme_card(athlete, user):
    from programs.services import enrolment

    return enrolment.programme_card(athlete, user, {
        "mtq_upload": reverse("frontend:mtq_upload") + f"?athlete={athlete.pk}",
        "book": reverse("frontend:assessment_create") + f"?athlete={athlete.pk}",
    })


def _start_tiers(athlete, user):
    from programs.services import enrolment

    return enrolment.available_tiers(user) if enrolment.active_programme(athlete) is None else []


@login_required
@staff_view_required
def staff_start_programme_view(request, athlete_id):
    """Start a programme (Program + cycle 1) for an existing athlete. Staff of the athlete's centre and superusers only:
    mentors are not staff, so the decorator turns them away."""
    from datetime import date

    from programs.services import enrolment

    athlete = get_object_or_404(_staff_athlete_qs(request.user), pk=athlete_id)
    back = request.POST.get("next") or ""
    target = back if back.startswith("/") and not back.startswith("//") else reverse("frontend:staff_athlete_detail", args=[athlete.pk])
    if request.method != "POST":
        return redirect(target)
    try:
        start = date.fromisoformat(request.POST.get("start_date") or "") if request.POST.get("start_date") else timezone.localdate()
    except ValueError:
        messages.error(request, "That start date is not valid.")
        return redirect(target)
    enr = athlete.enrollments.filter(is_active=True)
    if not request.user.is_superuser:
        enr = enr.filter(center=_get_staff_center(request.user))
    enr = enr.order_by("-start_date", "-id").first()
    if enr is None:
        messages.error(request, "This athlete has no active enrolment (centre and sport) yet. Edit the athlete first.")
        return redirect(target)
    fmt = request.POST.get("participation_format")
    if fmt in ("conventional", "walk_in", "travelling") and fmt != enr.participation_format:
        enr.participation_format = fmt
        enr.save(update_fields=["participation_format", "updated_at"])
    try:
        program = enrolment.start_programme(athlete, enr, request.POST.get("tier") or "", start, request.user)
        messages.success(request, f"{enrolment.TIER_LABELS[program.template.tier]} programme started. Cycle 1 is at Assess.")
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect(target)

@login_required
@staff_view_required
def staff_athlete_update_view(request, athlete_id):
    athlete = get_object_or_404(_staff_athlete_qs(request.user), pk=athlete_id)

    form = StaffAthleteCreateForm(
        request.POST or None,
        instance=athlete,
        center=_form_center(request.user, athlete),
        sport_queryset=None,
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Athlete details saved.")
        return redirect("frontend:staff_athlete_detail", athlete_id=athlete.id)

    return render(request, "frontend/staff_athlete_form.html", {
        "form": form,
        "athlete": athlete,
    })
    
@login_required
@staff_view_required
def staff_athlete_delete_view(request, athlete_id):
    athlete = get_object_or_404(_staff_athlete_qs(request.user), pk=athlete_id)

    if request.method == "POST":
        athlete.is_active = False
        athlete.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"{athlete.full_name} was deactivated. Their history is kept.")
        return redirect("frontend:staff_home")

    return render(request, "frontend/staff_athlete_confirm_delete.html", {
        "athlete": athlete,
    })
    
        
@login_required
@staff_view_required
def assessment_capture_view(request, session_id):
    session = get_object_or_404(_staff_session_qs(request.user), pk=session_id)

    if session.status not in {
        AssessmentSessionStatusChoices.COMPLETED,
        AssessmentSessionStatusChoices.PUBLISHED,
    }:
        messages.error(request, "Capture is available only after the assessment is completed.")
        return redirect("frontend:staff_athlete_detail", athlete_id=session.athlete_id)

    is_published = session.status == AssessmentSessionStatusChoices.PUBLISHED
    if is_published and not request.user.is_superuser:
        messages.error(request, "This assessment is published. Only a superuser can edit published results.")
        return redirect("frontend:assessment_results", session_id=session.id)

    metrics = list(session.protocol.metrics.filter(is_active=True).order_by("display_order", "id"))
    existing = {}
    for row in session.metric_values.filter(is_active=True).order_by("sequence_no", "id"):
        existing.setdefault(row.metric_definition_id, row)

    form = DynamicMetricValueForm(request.POST or None, metric_definitions=metrics, existing_values=existing)

    if request.method == "POST" and form.is_valid():
        try:
            counts = form.save_metrics(session, request.user)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            parts = [f"{n} {label}" for label, n in counts.items() if n]
            if parts:
                messages.success(request, "Metrics saved: " + ", ".join(parts) + ".")
            else:
                messages.info(request, "No changes to save.")
            return redirect("frontend:staff_athlete_detail", athlete_id=session.athlete_id)

    return render(request, "frontend/assessment_capture.html", {
        "session": session,
        "form": form,
        "is_published": is_published,
        "has_saved_values": bool(existing),
        "change_log": session.metric_change_logs.select_related("metric_definition", "changed_by")[:10],
    })


@login_required
@staff_view_required
def assessment_results_view(request, session_id):
    """Staff view of a session's captured results (any status)."""
    session = get_object_or_404(
        _staff_session_qs(request.user).select_related(
            "athlete", "center", "sport", "protocol", "protocol__framework", "protocol__framework__domain"
        ),
        pk=session_id,
    )
    athlete = session.athlete
    grouped = _session_results_payload(athlete, session)
    recent = list(
        _staff_session_qs(request.user)
        .filter(athlete=athlete)
        .select_related("protocol", "protocol__framework", "protocol__framework__domain")
        .order_by("-assessed_on")[:5]
    )
    return render(request, "frontend/athlete_session_detail.html", {
        "athlete": athlete,
        "session": session,
        "grouped_values": grouped,
        "recent_sessions": recent,
        "metrics_visible": bool(grouped),
        "staff_view": True,
        "base_template": "portal/base.html",
        "can_edit_metrics": session.status != AssessmentSessionStatusChoices.PUBLISHED or request.user.is_superuser,
    })


@login_required
@staff_view_required
def assessment_publish_view(request, session_id):
    session = get_object_or_404(_staff_session_qs(request.user), pk=session_id)

    if session.mtq_assessment_id:  # an MTQPlus assessment is not published like a test: its flow is the summary
        messages.info(request, "MTQPlus assessments are completed through the summary: open it here.")
        return redirect("frontend:mtq_assessment", assessment_id=session.mtq_assessment_id)

    if session.status != AssessmentSessionStatusChoices.COMPLETED:
        messages.error(request, "Only completed assessments can be reviewed and published.")
        return redirect("frontend:staff_athlete_detail", athlete_id=session.athlete_id)

    metric_values = list(
        session.metric_values.filter(is_active=True)
        .select_related("metric_definition")
        .order_by("sequence_no", "id")
    )
    has_metrics = bool(metric_values)

    if request.method == "POST":
        if not has_metrics:
            messages.error(request, "Capture at least one metric before publishing.")
            return redirect("frontend:assessment_capture", session_id=session.id)
        session.status = AssessmentSessionStatusChoices.PUBLISHED
        session.save(update_fields=["status", "updated_at"])
        messages.success(request, "Assessment metrics published successfully.")
        return redirect("frontend:staff_athlete_detail", athlete_id=session.athlete_id)

    return render(request, "frontend/assessment_publish.html", {
        "session": session,
        "has_metrics": has_metrics,
        "metric_values": metric_values,
    })


@login_required
@staff_view_required
def athlete_enrollment_partial(request):
    athlete_id = request.GET.get("athlete")

    enrollments = _staff_enrollment_qs(request.user)

    if athlete_id:
        enrollments = enrollments.filter(athlete_id=athlete_id)
    else:
        enrollments = enrollments.none()

    selected = enrollments.first()

    return render(
        request,
        "frontend/partials/assessment_enrollment_fields.html",
        {
            "enrollments": enrollments,
            "selected_enrollment": selected,
        },
    )


@login_required
@staff_view_required
def domain_framework_protocol_partial(request):
    domain_id = request.GET.get("domain")
    framework_id = request.GET.get("framework")

    domains = KPIDomain.objects.filter(is_active=True).order_by("display_order", "name")
    frameworks = KPIFramework.objects.filter(is_active=True).select_related("domain").order_by("display_order", "name")
    protocols = KPIProtocol.objects.filter(is_active=True).select_related("framework", "framework__domain").order_by("display_order", "name")

    if domain_id:
        frameworks = frameworks.filter(domain_id=domain_id)
    else:
        frameworks = frameworks.none()

    if framework_id:
        protocols = protocols.filter(framework_id=framework_id)
    else:
        protocols = protocols.none()

    selected_domain = domains.filter(pk=domain_id).first() if domain_id else None
    selected_framework = frameworks.filter(pk=framework_id).first() if framework_id else None

    return render(
        request,
        "frontend/partials/assessment_protocol_fields.html",
        {
            "domains": domains,
            "frameworks": frameworks,
            "protocols": protocols,
            "selected_domain": selected_domain,
            "selected_framework": selected_framework,
        },
    )
    
@login_required
@staff_view_required
def assessment_mark_complete_view(request, session_id):
    session = get_object_or_404(_staff_session_qs(request.user), pk=session_id)

    if timezone.now() < session.assessed_on:
        messages.error(request, "Assessment can only be completed on or after the scheduled time.")
        return redirect("frontend:staff_home")

    if request.method == "POST":
        notes = request.POST.get("notes", "").strip()
        session.status = AssessmentSessionStatusChoices.COMPLETED
        if notes:
            session.notes = notes
        session.save(update_fields=["status", "notes", "updated_at"])
        messages.success(request, "Assessment marked complete. You can capture its metrics now.")
        return redirect("frontend:staff_athlete_detail", athlete_id=session.athlete_id)

    return render(request, "frontend/assessment_mark_complete.html", {"session": session})


@login_required
@staff_view_required
def portal_coming_soon_view(request, slug):
    """Placeholder for a menu item whose page is not built yet. Access follows the MENU role map."""
    from .portal import can_see, menu_item

    item = menu_item(slug)
    if item is None or item["url_name"] is not None:
        raise Http404("Unknown menu item.")
    if not can_see(request.user, slug):
        raise PermissionDenied("Your role cannot open this section.")
    shortcuts = [(label, reverse(url_name)) for label, url_name in item.get("shortcuts", [])]
    return render(request, "portal/coming_soon.html", {
        "item_label": item["label"],
        "blurb": item.get("blurb", ""),
        "shortcuts": shortcuts,
    })



# ── MTQPlus: report upload, assessment page, mentor home ─────────────────────

def _staff_users_with_licence(user):
    from orgs.models import StaffProfile

    qs = StaffProfile.objects.filter(is_active=True).exclude(mtq_licence_number="").select_related("user", "center")
    if not user.is_superuser:
        qs = qs.filter(center=_get_staff_center(user))
    return qs.order_by("user__first_name", "user__username")


def _assessor_from_post(request):
    """{"user": User} for an in-house assessor, or the external assessor's details, from the upload form."""
    from django.contrib.auth import get_user_model

    if request.POST.get("assessor_kind") == "external":
        return {"name": request.POST.get("ext_name", ""), "organisation": request.POST.get("ext_org", ""),
                "licence": request.POST.get("ext_licence", "")}
    uid = request.POST.get("assessor_user")
    allowed = _staff_users_with_licence(request.user).filter(user_id=uid).first() if uid else None
    return {"user": allowed.user if allowed else None}


@login_required
@staff_view_required
def mtq_upload_view(request):
    from assessments.services import mtq_reports

    athletes = _staff_athlete_qs(request.user).order_by("full_name")
    assessors = list(_staff_users_with_licence(request.user))
    errors, selected = [], request.GET.get("athlete") or request.POST.get("athlete")
    if request.method == "POST":
        athlete = athletes.filter(pk=request.POST.get("athlete") or 0).first()
        if athlete is None:
            errors.append("Choose an athlete.")
        else:
            try:
                a = mtq_reports.create_assessment(
                    athlete, request.FILES.getlist("reports"), _assessor_from_post(request), user=request.user,
                    confirm_name=bool(request.POST.get("confirm_name")))
                if getattr(a, "reused", False):
                    n = getattr(a, "added_reports", 0)
                    messages.info(request, "This MTQPlus assessment was already uploaded (same date, same scores), so it was reused, "
                                  "not duplicated." + (f" Added {n} new report(s)." if n else " You can add the missing reports below."))
                    return redirect("frontend:mtq_assessment", assessment_id=a.pk)
                messages.success(request, "MTQPlus reports imported and the 13 scores recorded.")
                from programs.services import summary_workflow

                try:
                    summary, _ = summary_workflow.ensure_summary(a)
                except Exception:  # never a dead end: the assessment is saved, the summary can be created from its page
                    logger.exception("MTQ summary draft could not be generated after the upload")
                    messages.warning(request, "The scores are saved, but the summary draft could not be generated. Use 'Create the summary'.")
                    return redirect("frontend:mtq_assessment", assessment_id=a.pk)
                messages.success(request, "Summary draft created from the scores. Review it, then approve.")
                return redirect("frontend:summary_edit", summary_id=summary.pk)
            except mtq_reports.ReportError as exc:
                errors = exc.messages
    return render(request, "frontend/mtq_upload.html", {
        "athletes": athletes, "assessors": assessors, "errors": errors, "selected": str(selected or ""),
        "post": request.POST if request.method == "POST" else {},
    })


def _assessment_or_404(request, assessment_id):
    from assessments.models import MTQAssessment

    return get_object_or_404(MTQAssessment.objects.select_related("athlete", "assessor_user"), pk=assessment_id,
                             is_active=True, athlete__in=_staff_athlete_qs(request.user))


@login_required
@staff_view_required
def mtq_assessment_view(request, assessment_id):
    from assessments.services.mtq_reports import LABELS

    a = _assessment_or_404(request, assessment_id)
    reports = list(a.reports.filter(is_active=True).order_by("report_type"))
    have = {r.report_type for r in reports}
    name, org, licence = a.assessor_details()
    return render(request, "frontend/mtq_assessment.html", {
        "a": a, "reports": reports, "missing": [t for t in ("assessor", "coaching") if t not in have],
        "scores": [(label, a.scores.get(k)) for k, label in LABELS],
        "assessor": {"name": name, "org": org if a.assessor_user_id is None else "", "licence": licence},
        "summaries": a.summaries.select_related("cycle").all(),
    })


@login_required
@staff_view_required
def mtq_add_reports_view(request, assessment_id):
    from assessments.services import mtq_reports

    a = _assessment_or_404(request, assessment_id)
    if request.method == "POST":
        try:
            added = mtq_reports.add_reports(a, request.FILES.getlist("reports"), user=request.user)
            messages.success(request, f"Added {len(added)} report(s). The scores match this assessment.")
        except mtq_reports.ReportError as exc:
            for m in exc.messages:
                messages.error(request, m)
    return redirect("frontend:mtq_assessment", assessment_id=a.pk)


@login_required
@staff_view_required
def mtq_create_summary_view(request, assessment_id):
    """Create (or reuse) the summary draft of this MTQ assessment, then open the editor. Needs no programme."""
    from programs.services import summary_workflow

    a = _assessment_or_404(request, assessment_id)
    if request.method != "POST":
        return redirect("frontend:mtq_assessment", assessment_id=a.pk)
    summary, created = summary_workflow.ensure_summary(a)
    messages.success(request, "Draft generated from the scores. Edit it, then approve." if created else "Opening the existing summary.")
    return redirect("frontend:summary_edit", summary_id=summary.pk)


@login_required
def mentor_home_view(request):
    from athletes.models import MentorAssignment
    from .portal import ROLE_MENTOR, portal_role

    if portal_role(request.user) != ROLE_MENTOR and not request.user.is_superuser:
        raise PermissionDenied("This page is for mentors.")
    rows = []
    for m in (MentorAssignment.objects.filter(mentor=request.user, is_active=True, athlete__is_active=True)
              .select_related("athlete")):
        assessments = list(m.athlete.mtq_assessments.filter(is_active=True).prefetch_related("reports", "summaries"))
        rows.append({"athlete": m.athlete, "assessments": assessments})
    return render(request, "frontend/mentor_home.html", {"rows": rows})


# ── The summary editor (staff portal; the Django admin page is only a fallback) ───────────────────────────────

def _summary_sections(form):
    g = lambda *names: [form[n] for n in names]
    from programs.services.summary_workflow import N_FOCUS, N_ITEMS, N_STRENGTHS

    focus_rows = []
    for i in range(1, N_FOCUS + 1):
        focus_rows += [g(f"d{i}_factor", f"d{i}_title"), g(f"d{i}_bullets")]

    return [
        ("Overall", [g("overall_line"), g("meaning_2", "meaning_3")]),
        ("Wheel words (between the four groups)", [g("word_top", "word_right"), g("word_bottom", "word_left")]),
        ("Strengths (up to 5)", [g(f"s{i}_factor", f"s{i}_title", f"s{i}_line") for i in range(1, N_STRENGTHS + 1)]),
        ("Areas to focus (up to 3)", focus_rows),
        ("Top 3 inhibitors", [g(f"h{i}_title", f"h{i}_line") for i in range(1, N_ITEMS + 1)]),
        ("Key triggers", [g(f"t{i}_title", f"t{i}_line") for i in range(1, N_ITEMS + 1)]),
        ("Neurological cycle (items per box)", [g("c_thoughts", "c_emotions"), g("c_body", "c_behaviour")]),
        ("Coach notes", [g("coach_notes")]),
    ]


@login_required
def summary_edit_view(request, summary_id):
    """Generate, import, edit, wheel words, warnings and approve, in the staff portal. Staff of the athlete's centre and
    superusers edit; an assigned mentor sees the same page read-only."""
    from programs.forms import SummaryEditForm
    from programs.models import AthleteSummary
    from programs.services import mtq_summary, summary_import, summary_workflow
    from programs.views import can_access_athlete

    summary = get_object_or_404(AthleteSummary.objects.select_related("cycle__program__athlete", "mtq_assessment__athlete"),
                                pk=summary_id, is_active=True)
    athlete = summary.athlete
    profile = getattr(request.user, "staff_profile", None)
    is_staff_user = request.user.is_superuser or (profile is not None and profile.is_active)
    if athlete.user_id == request.user.pk or not can_access_athlete(request.user, athlete.pk):
        raise PermissionDenied
    can_edit = is_staff_user
    here = redirect("frontend:summary_edit", summary_id=summary.pk)

    form = SummaryEditForm(summary=summary, read_only=not can_edit or summary.is_approved)
    if request.method == "POST":
        if not can_edit:
            raise PermissionDenied("Mentors can view this summary but not change it.")
        action = request.POST.get("action", "save")
        try:
            if action == "generate":
                if summary.is_approved:
                    messages.error(request, "Set the summary back to draft before generating it again.")
                else:
                    mtq_summary.generate(summary)
                    messages.success(request, "Draft generated from the MTQPlus scores. Edit any line, then approve.")
                return here
            if action == "import":
                f = request.FILES.get("import_file")
                if not f:
                    messages.error(request, "Choose a file to import.")
                    return here
                rep = summary_import.import_summary(summary, f)
                if rep["kind"] == "image":
                    messages.success(request, "Image saved as a reference beside the editor (no text is read from images).")
                else:
                    messages.success(request, f"Imported: {', '.join(rep['found'])}. Source: {rep['source']}."
                                     + (" Text that matched no section, and details that do not fit on the summary, "
                                        "are in the coach notes." if rep["coach_notes_added"] else ""))
                return here
            if action == "unapprove":
                summary_workflow.unapprove(summary)
                messages.success(request, "The summary is a draft again and hidden from the athlete.")
                return here
            if action in ("save", "approve"):
                if summary.is_approved:
                    messages.error(request, "Set the summary back to draft before editing it.")
                    return here
                form = SummaryEditForm(request.POST, summary=summary)
                if not form.is_valid():
                    messages.error(request, "Please fix the highlighted fields.")
                else:
                    summary_workflow.apply_fields(summary, form.cleaned_data)
                    w = summary_import.consistency_warnings(summary)
                    h = summary_import.warnings_hash(w)
                    if w and request.POST.get("acknowledge") and request.POST.get("warnings_hash") == h:
                        summary.warnings_ack_hash = h
                    elif summary.warnings_ack_hash != h:
                        summary.warnings_ack_hash = ""
                        if request.POST.get("acknowledge") and w:
                            messages.warning(request, "The warnings changed with this save. Review them and tick the box again.")
                    summary.save()
                    if action == "approve":
                        summary_workflow.approve(summary, request.user)
                        messages.success(request, "Approved. The athlete can now see this summary and its PDF.")
                    else:
                        messages.success(request, "Saved.")
                    return here
        except (summary_import.ImportError_, ValueError) as exc:
            messages.error(request, " ".join(getattr(exc, "messages", [str(exc)])))
            if action == "approve":
                return here
    warnings = summary_import.consistency_warnings(summary)
    a_name, a_licence = mtq_summary.assessor_details(summary)
    return render(request, "frontend/summary_edit.html", {
        "s": summary, "athlete": athlete, "form": form, "sections": _summary_sections(form), "can_edit": can_edit,
        "warnings": warnings, "warnings_hash": summary_import.warnings_hash(warnings),
        "acknowledged": bool(warnings) and summary.warnings_ack_hash == summary_import.warnings_hash(warnings),
        "unlinked": summary_import.unlinked_items(summary), "problems": summary_workflow.approval_problems(summary),
        "assessor_name": a_name, "assessor_licence": a_licence,
        "needs_programme": summary_workflow.programme_state(summary)[0], "today": timezone.localdate().isoformat(),
        "reference_is_image": (summary.reference_name or "").lower().endswith((".png", ".jpg", ".jpeg")),
    })
