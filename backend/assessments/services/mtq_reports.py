"""MTQPlus capture from AQR report PDFs (decisions D-020 and D-025).

One upload holds up to 3 AQR PDFs of the same assessment: the Development report is REQUIRED, the Assessor and Coaching
reports are optional (an external assessor may not share them). The 13 STEN scores are read from the page-2 "Summary"
(vector markers over the 1 to 10 scale), each report's type from its header text. Optional reports must carry exactly the
same scores. Optional reports can be added later to the same assessment (`add_reports`).
AQR narrative text is never stored, only the 13 scores, the completion date and the PDF itself (private storage).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

MAX_FILES = 3
MAX_BYTES = 10 * 1024 * 1024
LABELS = [
    ("overall", "Overall Mental Toughness"), ("control", "Control"), ("emotional_control", "Emotional Control"),
    ("life_control", "Life Control"), ("commitment", "Commitment"), ("goal_orientation", "Goal Orientation"),
    ("achievement_orientation", "Achievement Orientation"), ("challenge", "Challenge"),
    ("risk_orientation", "Risk Orientation"), ("learning_orientation", "Learning Orientation"),
    ("confidence", "Confidence"), ("confidence_in_abilities", "Confidence in Abilities"),
    ("interpersonal_confidence", "Interpersonal Confidence"),
]
TYPES = {"assessor": "Assessor", "coaching": "Coaching", "development": "Development"}


class ReportError(ValueError):
    """A problem with an upload. `.messages` lists everything wrong, in plain language."""

    def __init__(self, messages):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__(" ".join(self.messages))


@dataclass
class ReportInfo:
    filename: str
    report_type: str
    candidate_name: str
    completed_on: date
    scores: dict
    sha256: str
    size: int
    data: bytes = field(repr=False, default=b"")


def _norm(text):
    return re.sub(r"[^a-z ]", " ", (text or "").lower()).split()


def inspect(upload) -> ReportInfo:
    """Read one uploaded file. Raises ReportError if it is not an AQR MTQPlus report we can read."""
    import io

    import pdfplumber

    name = getattr(upload, "name", "file")
    data = upload.read()
    if hasattr(upload, "seek"):
        upload.seek(0)
    if len(data) > MAX_BYTES:
        raise ReportError(f"{name}: the file is larger than 10 MB.")
    if not data.startswith(b"%PDF-"):
        raise ReportError(f"{name}: this is not a PDF file.")
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception:
        raise ReportError(f"{name}: the PDF could not be read (it may be damaged or password protected).")
    with pdf:
        if len(pdf.pages) < 2:
            raise ReportError(f"{name}: this is not an AQR MTQPlus report (too short).")
        first = pdf.pages[0].extract_text() or ""
        head = re.match(r"\s*(Assessor|Coaching|Development)\s+Report\s*\n([^\n]+)\n\s*Completion Date:\s*(\d{4}-\d{2}-\d{2})", first)
        if not head or "MTQ PLUS" not in first.upper().replace("MTQPLUS", "MTQ PLUS"):
            raise ReportError(f"{name}: this is not an AQR MTQPlus report (the header was not recognised).")
        rtype = head.group(1).lower()
        try:
            completed = datetime.strptime(head.group(3), "%Y-%m-%d").date()
        except ValueError:
            raise ReportError(f"{name}: the completion date on the report is not valid.")
        scores = _extract_scores(pdf, name)
    return ReportInfo(filename=name, report_type=rtype, candidate_name=head.group(2).strip(), completed_on=completed,
                      scores=scores, sha256=hashlib.sha256(data).hexdigest(), size=len(data), data=data)


def _extract_scores(pdf, name):
    """The 13 markers on the Summary page: white boxes sitting on a coloured bar, one per scale, in a fixed order."""
    page = next((p for p in pdf.pages[:3] if (p.extract_text() or "").lstrip().upper().startswith("SUMMARY")), None)
    if page is None:
        raise ReportError(f"{name}: the Summary page was not found.")
    tracks = [r for r in page.rects if r["x1"] - r["x0"] > 150 and r["bottom"] - r["top"] < 40
              and r.get("non_stroking_color") not in ((1.0, 1.0, 1.0), (1, 1, 1))]
    markers = []
    for r in page.rects:
        w, h = r["x1"] - r["x0"], r["bottom"] - r["top"]
        if 12 < w < 24 and 12 < h < 24 and any(t["x0"] - 1 <= r["x0"] and r["x1"] <= t["x1"] + 1
                                                  and t["top"] - 1 <= r["top"] and r["bottom"] <= t["bottom"] + 1
                                                  for t in tracks):
            markers.append(r)
    markers.sort(key=lambda r: r["top"])
    if len(markers) != len(LABELS):
        raise ReportError(f"{name}: expected 13 scores on the Summary page but found {len(markers)}.")
    words = page.extract_words()
    digits = [w for w in words if w["text"].isdigit() and 1 <= int(w["text"]) <= 10]
    scores = {}
    for (key, label), m in zip(LABELS, markers):
        # the row's label must be the expected one, so a changed layout can never shift the scores
        row = [w for w in words if abs(w["top"] - m["top"]) < 9 and not w["text"].isdigit()]
        row_text = " ".join(w["text"] for w in sorted(row, key=lambda w: w["x0"]))
        if row_text.lower() != label.lower():
            raise ReportError(f"{name}: unexpected layout on the Summary page (row '{row_text}', expected '{label}').")
        cx = (m["x0"] + m["x1"]) / 2
        near = [w for w in digits if abs(w["top"] - m["top"]) < 9]
        if not near:
            raise ReportError(f"{name}: no scale numbers found for {label}.")
        best = min(near, key=lambda w: abs((w["x0"] + w["x1"]) / 2 - cx))
        scores[key] = int(best["text"])
    return scores


def check_set(infos, require_development=True):
    """Whole-upload checks. Raises ReportError listing every problem."""
    problems = []
    seen_types, seen_hash = {}, {}
    for i in infos:
        if i.report_type in seen_types:
            problems.append(f"Two {TYPES[i.report_type]} reports were uploaded ({seen_types[i.report_type]} and {i.filename}). "
                            "Upload each report type once.")
        seen_types.setdefault(i.report_type, i.filename)
        if i.sha256 in seen_hash:
            problems.append(f"{i.filename} is the same file as {seen_hash[i.sha256]}.")
        seen_hash.setdefault(i.sha256, i.filename)
    if require_development and "development" not in seen_types:
        problems.append("The Development report is required. Please include it (the Assessor and Coaching reports are "
                        "optional). Nothing was imported.")
    if len({tuple(_norm(i.candidate_name)) for i in infos}) > 1:
        problems.append("The reports are for different people: " + ", ".join(sorted({i.candidate_name for i in infos})) + ".")
    if len({i.completed_on for i in infos}) > 1:
        problems.append("The reports have different completion dates, so they are not from the same assessment.")
    ref = next((i for i in infos if i.report_type == "development"), infos[0] if infos else None)
    for i in infos:
        if ref and i.scores != ref.scores:
            diff = [f"{lbl} ({ref.scores[k]} vs {i.scores[k]})" for k, lbl in LABELS if i.scores[k] != ref.scores[k]]
            problems.append(f"The scores in the {TYPES[i.report_type]} report do not match the {TYPES[ref.report_type]} "
                            "report: " + ", ".join(diff) + ". The upload was rejected for manual review.")
    if problems:
        raise ReportError(problems)


def name_matches(athlete, candidate_name):
    a, c = set(_norm(athlete.full_name)), set(_norm(candidate_name))
    return bool(a and c and (c <= a or a <= c))


def _assessor(assessor):
    """Validate the assessor choice: {"user": User} (in-house, needs a licence number) or {"name", "organisation", "licence"}."""
    user = assessor.get("user")
    if user is not None:
        sp = getattr(user, "staff_profile", None)
        if sp is None or not sp.mtq_licence_number:
            raise ReportError(f"{user.get_full_name() or user.get_username()} has no MTQ licence number on their staff profile. "
                              "Add it first, or enter an external assessor.")
        return dict(assessor_user=user)
    name, lic = (assessor.get("name") or "").strip(), (assessor.get("licence") or "").strip()
    if not name or not lic:
        raise ReportError("Choose an in-house assessor, or enter the external assessor's name and licence number.")
    return dict(assessor_name=name, assessor_organisation=(assessor.get("organisation") or "").strip(), assessor_licence=lic)


def read_all(uploads):
    uploads = [u for u in uploads if u]
    if not uploads:
        raise ReportError("Choose the AQR PDF report(s) to upload.")
    if len(uploads) > MAX_FILES:
        raise ReportError(f"Upload at most {MAX_FILES} reports at once.")
    infos, problems = [], []
    for u in uploads:
        try:
            infos.append(inspect(u))
        except ReportError as e:
            problems += e.messages
    if problems:
        raise ReportError(problems)
    return infos


def _store_report(assessment, info, user):
    from programs.models import CycleReport

    r = CycleReport(mtq_assessment=assessment, report_type=info.report_type, original_name=info.filename,
                    sha256=info.sha256, uploaded_by=user)
    r.file.save(info.filename, ContentFile(info.data), save=False)
    r.save()
    return r


def _store_values(assessment):
    """The 13 scores as ordinary assessment values: ONE completed session on the single MTQPlus protocol."""
    from assessments.models import AssessmentMetricValue, AssessmentSession
    from kpis.models import KPIProtocol, MetricDefinition
    from kpis.services.method_kpis import MTQPLUS_CODE
    from programs.services.mtq_summary import METRIC_CODES

    protocol = KPIProtocol.objects.filter(code=MTQPLUS_CODE, is_active=True).first()
    if protocol is None:
        raise ReportError("The MTQPlus protocol is not set up on this server yet. Run `python manage.py seed_method` and retry.")
    enr = (assessment.athlete.enrollments.filter(is_active=True).select_related("center", "sport")
           .order_by("-start_date", "-id").first())
    if enr is None:
        raise ReportError("This athlete has no active enrolment (centre and sport), so the scores cannot be recorded.")
    when = timezone.make_aware(datetime.combine(assessment.completed_on, datetime.min.time().replace(hour=12)))
    first = assessment.reports.first()
    s = AssessmentSession.objects.create(
        athlete=assessment.athlete, enrollment=enr, center=enr.center, sport=enr.sport, protocol=protocol,
        mtq_assessment=assessment, assessed_on=when, status="completed", source="import",
        source_reference=first.sha256[:16] if first else "",
    )
    defs = {m.code: m for m in MetricDefinition.objects.filter(code__in=list(METRIC_CODES.values()))}
    for scale, code in METRIC_CODES.items():
        AssessmentMetricValue.objects.create(
            assessment_session=s, metric_definition=defs[code], numeric_value=assessment.scores[scale],
            value_data_type="integer", units="STEN")
    # With a programme running, this assessment counts in its cycle (baseline checklist while assessing).
    from programs.services import cycles, enrolment

    program = enrolment.active_programme(assessment.athlete)
    if program is not None and program.current_cycle is not None:
        cycles.attach_session_to_cycle(s, program.current_cycle)
    return s


@transaction.atomic
def create_assessment(athlete, uploads, assessor, user=None, confirm_name=False):
    """Import 1 to 3 AQR reports for `athlete`. The Development report is required. Returns the MTQAssessment."""
    from assessments.models import MTQAssessment
    from programs.models import CycleReport

    infos = read_all(uploads)
    check_set(infos, require_development=True)
    who = _assessor(assessor)
    dev = next(i for i in infos if i.report_type == "development")
    if not confirm_name and not name_matches(athlete, dev.candidate_name):
        raise ReportError(f"The reports are for '{dev.candidate_name}' but this athlete is '{athlete.full_name}'. "
                          "Tick the confirmation box if this really is the same person.")
    # The same MTQ again (same completion date and exactly the same scores): reuse it, add only the reports it lacks.
    for existing in athlete.mtq_assessments.filter(is_active=True, completed_on=dev.completed_on):
        if existing.scores == dev.scores:
            have = {r.report_type for r in existing.reports.filter(is_active=True)}
            for i in infos:
                if i.report_type not in have:
                    _store_report(existing, i, user)
                    have.add(i.report_type)
                    existing.added_reports = getattr(existing, "added_reports", 0) + 1
            existing.reused = True
            return existing
    a = MTQAssessment.objects.create(athlete=athlete, completed_on=dev.completed_on, scores=dev.scores,
                                     created_by=user, **who)
    for i in infos:
        _store_report(a, i, user)
    _store_values(a)
    return a


@transaction.atomic
def add_reports(assessment, uploads, user=None):
    """Add optional (Assessor / Coaching) reports to an existing assessment. They must match its scores exactly."""
    infos = read_all(uploads)
    have = {r.report_type: r for r in assessment.reports.filter(is_active=True)}
    problems = []
    for i in infos:
        if i.report_type in have:
            problems.append(f"This assessment already has a {TYPES[i.report_type]} report.")
        if i.scores != assessment.scores:
            diff = [f"{lbl} ({assessment.scores[k]} vs {i.scores[k]})" for k, lbl in LABELS if i.scores[k] != assessment.scores[k]]
            problems.append(f"{i.filename}: its scores do not match this assessment: " + ", ".join(diff) + ".")
        if i.completed_on != assessment.completed_on:
            problems.append(f"{i.filename}: completion date {i.completed_on} differs from the assessment ({assessment.completed_on}).")
        if not name_matches(assessment.athlete, i.candidate_name):
            problems.append(f"{i.filename} is for '{i.candidate_name}', not '{assessment.athlete.full_name}'.")
    check = [x for x in infos]
    try:
        check_set(check, require_development=False)
    except ReportError as e:
        problems += [m for m in e.messages if not m.startswith("The scores in")]
    if problems:
        raise ReportError(problems)
    return [_store_report(assessment, i, user) for i in infos]
