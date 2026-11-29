"""Private downloads for the Method. Files are never served by URL: only through this permission check."""
import logging

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404

from athletes.models import Athlete

from .models import CycleReport, ReportDownloadLog

log = logging.getLogger(__name__)


def can_access_report(user, report):
    """Superusers, and staff whose centre has an active enrolment of this athlete. Athletes: never."""
    if user.is_superuser:
        return True
    profile = getattr(user, "staff_profile", None)
    if profile is None or not profile.is_active:
        return False
    return Athlete.objects.filter(
        pk=report.cycle.program.athlete_id, is_active=True,
        enrollments__center=profile.center, enrollments__is_active=True,
    ).exists()


def _client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[-1].strip() or request.META.get("REMOTE_ADDR")) or None


@login_required
def download_report(request, report_id):
    report = get_object_or_404(CycleReport.objects.select_related("cycle__program__athlete"),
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
