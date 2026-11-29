"""Merge split MTQ sessions: one MTQPlus session per athlete and day, holding all 13 values.

Before the consolidation an MTQPlus assessment was stored as one session per per-C protocol (Overall, Control, Commitment,
Challenge, Confidence). This moves the values of those sessions into one session on the single MTQPlus protocol.
Nothing is deleted: the absorbed sessions stay (inactive, with a note and a pointer), the change-log rows move with the
values, and no value is lost. Idempotent; works on the real models and on migration (historical) models.
"""
from collections import defaultdict

from django.utils import timezone

STATUS_RANK = {"draft": 0, "booked": 0, "completed": 1, "published": 2}


def merge_split_sessions(apps):
    from kpis.services.method_kpis import MTQ_OLD_PROTOCOLS, MTQPLUS_CODE

    Session = apps.get_model("assessments", "AssessmentSession")
    Value = apps.get_model("assessments", "AssessmentMetricValue")
    Log = apps.get_model("assessments", "MetricChangeLog")
    Protocol = apps.get_model("kpis", "KPIProtocol")
    proto = Protocol.objects.filter(code=MTQPLUS_CODE).first()
    out = {"sessions_merged_into": 0, "sessions_absorbed": 0, "values_moved": 0, "converted": 0}
    if proto is None:
        return out
    ids = [proto.id] + list(Protocol.objects.filter(code__in=MTQ_OLD_PROTOCOLS).values_list("id", flat=True))
    groups = defaultdict(list)
    for s in Session.objects.filter(protocol_id__in=ids, is_active=True).order_by("athlete_id", "assessed_on", "id"):
        groups[(s.athlete_id, timezone.localtime(s.assessed_on).date())].append(s)
    for (_, day), sessions in groups.items():
        survivor = next((s for s in sessions if s.protocol_id == proto.id), sessions[0])
        others = [s for s in sessions if s.pk != survivor.pk]
        for o in others:
            for v in Value.objects.filter(assessment_session=o):
                taken = set(Value.objects.filter(assessment_session=survivor, metric_definition=v.metric_definition)
                            .values_list("sequence_no", flat=True))
                if v.sequence_no in taken:
                    v.sequence_no = max(taken) + 1
                v.assessment_session = survivor
                v.save()
                out["values_moved"] += 1
            Log.objects.filter(assessment_session=o).update(assessment_session=survivor)
            survivor.status = max((survivor.status, o.status), key=lambda x: STATUS_RANK.get(x, 0))
            if survivor.mtq_assessment_id is None and o.mtq_assessment_id:
                survivor.mtq_assessment_id = o.mtq_assessment_id
            if survivor.program_session_id is None and o.program_session_id:
                survivor.program_session_id = o.program_session_id
            raw = dict(o.raw_payload or {})
            raw["merged_into"] = survivor.pk
            o.raw_payload = raw
            o.notes = (o.notes + "\n" if o.notes else "") + f"Merged into session #{survivor.pk} (MTQPlus consolidation, {day}). Values moved, nothing deleted."
            o.is_active = False
            o.mtq_assessment_id = None
            o.save()
            out["sessions_absorbed"] += 1
        if survivor.protocol_id != proto.id:
            survivor.protocol = proto
            out["converted"] += 1
        if others:
            merged = dict(survivor.raw_payload or {})
            merged["merged_from"] = [o.pk for o in others]
            survivor.raw_payload = merged
            survivor.notes = (survivor.notes + "\n" if survivor.notes else "") + (
                f"MTQPlus consolidation: merged sessions {', '.join('#' + str(o.pk) for o in others)} into this one.")
            out["sessions_merged_into"] += 1
        survivor.save()
    return out
