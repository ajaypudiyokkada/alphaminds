"""List every athlete's MTQ sessions (run before and after the MTQPlus consolidation).

    python manage.py list_mtq_sessions                 # all athletes
    python manage.py list_mtq_sessions --athlete sehaj # name contains "sehaj"
    python manage.py list_mtq_sessions --all           # include inactive (absorbed) sessions

Docker:  docker compose --env-file backend/.env exec backend python manage.py list_mtq_sessions
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from assessments.models import AssessmentSession


class Command(BaseCommand):
    help = "List each athlete's MTQ sessions (framework 'MTQ Assessment') with their protocol, status and number of values."

    def add_arguments(self, parser):
        parser.add_argument("--athlete", default="", help="Only athletes whose name contains this text.")
        parser.add_argument("--all", action="store_true", help="Include inactive (absorbed) sessions.")

    def handle(self, *args, **opts):
        qs = AssessmentSession.objects.filter(protocol__framework__name="MTQ Assessment").select_related("athlete", "protocol")
        if not opts["all"]:
            qs = qs.filter(is_active=True)
        if opts["athlete"]:
            qs = qs.filter(athlete__full_name__icontains=opts["athlete"])
        current, total = None, 0
        for s in qs.order_by("athlete__full_name", "assessed_on", "id"):
            if s.athlete_id != current:
                current = s.athlete_id
                self.stdout.write(f"\n{s.athlete.full_name} (athlete #{s.athlete_id})")
            n = s.metric_values.filter(is_active=True).count()
            flag = "" if s.is_active else "  [inactive: merged]"
            self.stdout.write(f"  session #{s.pk:<5} {timezone.localtime(s.assessed_on):%d %b %Y}  protocol={s.protocol.name:<10} "
                              f"status={s.status:<9} values={n:<3} mtq_assessment={s.mtq_assessment_id or '-'}{flag}")
            total += 1
        self.stdout.write(f"\n{total} MTQ session(s) listed.")
