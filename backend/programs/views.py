"""Private downloads for the Method. Files are never served by URL: only through this permission check."""
import logging

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse

from athletes.models import Athlete

from .models import AthleteSummary, CycleReport, ReportDownloadLog

log = logging.getLogger(__name__)


def is_assigned_mentor(user, athlete_id):
    from athletes.models import MentorAssignment

    return MentorAssignment.objects.filter(mentor=user, athlete_id=athlete_id, is_active=True).exists()


def can_access_athlete(user, athlete_id):
    """Superusers, staff whose centre has an active enrolment of this athlete, and the athlete's assigned mentors
    (who can only view)."""
    if user.is_superuser:
        return True
    profile = getattr(user, "staff_profile", None)
    if profile is not None and profile.is_active and Athlete.objects.filter(
        pk=athlete_id, is_active=True, enrollments__center=profile.center, enrollments__is_active=True,
    ).exists():
        return True
    return is_assigned_mentor(user, athlete_id)


def can_access_report(user, report):
    """Staff of the athlete's centre, assigned mentors and superusers: every uploaded report. The athlete: only their own
    Development report. Everyone else: no."""
    own = getattr(user, "athlete_profile", None)
    if own is not None and own.pk == report.athlete_id:
        return report.report_type == "development"
    return can_access_athlete(user, report.athlete_id)


def _client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[-1].strip() or request.META.get("REMOTE_ADDR")) or None


@login_required
def download_report(request, report_id):
    report = get_object_or_404(CycleReport.objects.select_related("cycle__program", "mtq_assessment"),
                               pk=report_id, is_active=True)
    if not can_access_report(request.user, report):
        raise PermissionDenied
    try:
        handle = report.file.open("rb")
    except FileNotFoundError:
        raise Http404("The file is missing from storage.")
    ReportDownloadLog.objects.create(report=report, user=request.user, ip_address=_client_ip(request))
    log.info("report %s downloaded by %s", report.pk, request.user.pk)
    response = FileResponse(handle, as_attachment=True, content_type="application/pdf",
                            filename=report.original_name or f"mtq-report-{report.pk}.pdf")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ── MTQ summary: HTML view and PDF ────────────────────────────────────────────

def _summary_for(user, summary_id):
    """The summary if this user may see it: the athlete (approved only; anything else is a 404, so a draft's
    existence is not revealed), or staff of the athlete's centre / superusers (drafts included, as a preview)."""
    summary = get_object_or_404(
        AthleteSummary.objects.select_related("mtq_assessment__athlete", "cycle__program__athlete", "assessor"),
        pk=summary_id, is_active=True,
    )
    athlete = summary.athlete
    own = athlete.user_id == user.pk
    if own and summary.is_approved:
        return summary
    if can_access_athlete(user, athlete.pk):
        return summary
    if own:
        raise Http404
    raise PermissionDenied


@login_required
def summary_view(request, summary_id):
    from .services import mtq_summary

    summary = _summary_for(request.user, summary_id)
    if not summary.content:
        raise Http404("This summary has not been generated yet.")
    athlete = summary.athlete
    if athlete.user_id == request.user.pk and summary.is_approved:
        back = ("/athlete/home/", "My dashboard")
    elif is_assigned_mentor(request.user, athlete.pk) and not request.user.is_superuser and not hasattr(request.user, "staff_profile"):
        back = (reverse("frontend:mentor_home"), "My mentees")
    else:
        back = (reverse("frontend:summary_edit", args=[summary.pk]), "Back to the summary editor")
    toolbar = {"back_url": back[0], "back_label": back[1], "pdf_url": reverse("summary_pdf", args=[summary.pk])}
    response = HttpResponse(mtq_summary.render_html(summary, toolbar=toolbar))
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def summary_pdf(request, summary_id):
    from .services import mtq_summary

    summary = _summary_for(request.user, summary_id)
    if not summary.content:
        raise Http404("This summary has not been generated yet.")
    pdf = mtq_summary.render_pdf(mtq_summary.render_html(summary))
    name = "".join(ch if ch.isalnum() else "-" for ch in summary.athlete.full_name).strip("-")
    suffix = "" if summary.is_approved else "-DRAFT"
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="Mental-Toughness-Summary-{name}{suffix}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def summary_reference(request, summary_id):
    """The imported document / image kept for reference. Staff, mentors and superusers only: never the athlete."""
    summary = get_object_or_404(AthleteSummary.objects.select_related("mtq_assessment__athlete", "cycle__program__athlete"),
                                pk=summary_id, is_active=True)
    athlete = summary.athlete
    if athlete.user_id == request.user.pk or not can_access_athlete(request.user, athlete.pk):
        raise PermissionDenied
    if not summary.reference_file:
        raise Http404
    try:
        handle = summary.reference_file.open("rb")
    except FileNotFoundError:
        raise Http404
    import mimetypes

    ctype = mimetypes.guess_type(summary.reference_name or summary.reference_file.name)[0] or "application/octet-stream"
    inline = ctype.startswith("image/")
    response = FileResponse(handle, content_type=ctype, as_attachment=not inline, filename=summary.reference_name or "reference")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
