"""Apply the AlphaMinds Method data foundation. Safe to run any number of times.

Existing databases get this through migrations. Run it by hand after loading a data dump into a fresh
database (migrations ran on an empty database, so there was nothing to change yet):

    python manage.py loaddata backup/mysql_dump.json
    python manage.py seed_method

It renames the pillars, creates Social Connectedness, classifies every metric (kind, counts in score,
direction), adds the Application metrics and creates the Elite program template. `--report` only prints.
"""
from django.apps import apps
from django.core.management.base import BaseCommand

from kpis.services.method_kpis import classification_report, mtq_structure, seed_kpis
from programs.services.method_programs import seed_programs


class Command(BaseCommand):
    help = "Seed the AlphaMinds Method data foundation (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--report", action="store_true", help="Only print the classification report.")

    def handle(self, *args, **opts):
        if not opts["report"]:
            self.stdout.write(f"KPIs:     {seed_kpis(apps) or 'nothing to do (no KPI data loaded yet)'}")
            self.stdout.write(f"Programs: {seed_programs(apps) or 'nothing to do (no KPI data loaded yet)'}")
            from assessments.services.mtq_merge import merge_split_sessions

            self.stdout.write(f"MTQ sessions: {merge_split_sessions(apps)}")
        report = classification_report(apps)
        self.stdout.write("\nPillar | assessment | training | application | counting in score")
        for pillar, c in report["table"].items():
            self.stdout.write(f"{pillar} | {c.get('assessment', 0)} | {c.get('training', 0)} | "
                              f"{c.get('application', 0)} | {c.get('counting', 0)}")
        self.stdout.write(f"\nPending the expert (not counted until confirmed): {len(report['unsure'])}")
        for line in report["unsure"]:
            self.stdout.write("  " + line)
        self.stdout.write(f"\nConverted from text to a number: {len(report['converted'])}")
        for line in report["converted"]:
            self.stdout.write("  " + line)
        self.stdout.write(f"\nStill stored as text (unclear what is stored): {len(report['text_type'])}")
        for line in report["text_type"]:
            self.stdout.write("  " + line)
        self.stdout.write("\nMTQPlus structure as stored:")
        for line in mtq_structure(apps):
            self.stdout.write(line)
