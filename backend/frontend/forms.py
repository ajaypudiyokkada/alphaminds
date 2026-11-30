import json

from django import forms
from django.core.exceptions import ValidationError

from assessments.models import AssessmentMetricValue, AssessmentSession, MetricChangeLog
from core.choices import ValueDataTypeChoices
from kpis.models import MetricDefinition
from athletes.models import Athlete, AthleteCenter, AthleteEnrollment, AthleteSport
from orgs.models import Center
from django.db import transaction
from django.utils import timezone

from sports.models import Sport


class TailwindFormMixin:
    def apply_tailwind_classes(self):
        base_class = (
            "w-full rounded-xl border border-am-border bg-am-alt "
            "px-4 py-3 text-[#e0e1ec] placeholder-am-dim focus:outline-none focus:ring-2 focus:ring-am-cyan"
        )
        for field in self.fields.values():
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{existing} {base_class}".strip()


class AssessmentSessionCreateForm(TailwindFormMixin, forms.ModelForm):
    domain = forms.ModelChoiceField(queryset=None, required=False)
    framework = forms.ModelChoiceField(queryset=None, required=False)

    class Meta:
        model = AssessmentSession
        fields = [
            "athlete",
            "enrollment",
            "center",
            "sport",
            "domain",
            "framework",
            "protocol",
            "assessed_on",
            "notes",
        ]
        widgets = {
            "assessed_on": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(
        self,
        *args,
        center=None,
        athlete_queryset=None,
        enrollment_queryset=None,
        domain_queryset=None,
        framework_queryset=None,
        protocol_queryset=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.center = center

        if athlete_queryset is not None:
            self.fields["athlete"].queryset = athlete_queryset

        if enrollment_queryset is not None:
            self.fields["enrollment"].queryset = enrollment_queryset.select_related(
                "athlete",
                "center",
                "sport",
            )

        self.fields["domain"].queryset = (
            domain_queryset.order_by("display_order", "name")
            if domain_queryset is not None
            else self.fields["domain"].queryset.none()
        )

        self.fields["framework"].queryset = (
            framework_queryset.order_by("display_order", "name")
            if framework_queryset is not None
            else self.fields["framework"].queryset.none()
        )

        self.fields["protocol"].queryset = (
            protocol_queryset.order_by("display_order", "name")
            if protocol_queryset is not None
            else self.fields["protocol"].queryset.none()
        )

        athlete_id = (
            self.data.get("athlete")
            or self.initial.get("athlete")
            or getattr(getattr(self.instance, "athlete", None), "id", None)
        )
        if athlete_id:
            self.fields["enrollment"].queryset = self.fields["enrollment"].queryset.filter(
                athlete_id=athlete_id
            )
        else:
            self.fields["enrollment"].queryset = self.fields["enrollment"].queryset.none()

        domain_id = self.data.get("domain") or self.initial.get("domain")
        framework_id = self.data.get("framework") or self.initial.get("framework")

        if domain_id:
            self.fields["framework"].queryset = self.fields["framework"].queryset.filter(
                domain_id=domain_id
            ).order_by("display_order", "name")
        else:
            self.fields["framework"].queryset = self.fields["framework"].queryset.none()

        if framework_id:
            self.fields["protocol"].queryset = self.fields["protocol"].queryset.filter(
                framework_id=framework_id
            ).order_by("display_order", "name")
        else:
            self.fields["protocol"].queryset = self.fields["protocol"].queryset.none()

        self.fields["center"].required = False
        self.fields["sport"].required = False

        self.apply_tailwind_classes()

    def clean(self):
        cleaned_data = super().clean()
        athlete = cleaned_data.get("athlete")
        enrollment = cleaned_data.get("enrollment")
        center = cleaned_data.get("center")
        sport = cleaned_data.get("sport")
        domain = cleaned_data.get("domain")
        framework = cleaned_data.get("framework")
        protocol = cleaned_data.get("protocol")

        if enrollment:
            if athlete and enrollment.athlete_id != athlete.id:
                raise ValidationError("Selected enrollment does not belong to the selected athlete.")
            if center and enrollment.center_id != center.id:
                raise ValidationError("Selected enrollment does not match selected center.")
            if sport and enrollment.sport_id != sport.id:
                raise ValidationError("Selected enrollment does not match selected sport.")

            cleaned_data["athlete"] = enrollment.athlete
            cleaned_data["center"] = enrollment.center
            cleaned_data["sport"] = enrollment.sport

        if framework and domain and framework.domain_id != domain.id:
            raise ValidationError("Selected framework does not belong to the selected domain.")

        if protocol and framework and protocol.framework_id != framework.id:
            raise ValidationError("Selected protocol does not belong to the selected framework.")

        if protocol and domain and protocol.framework.domain_id != domain.id:
            raise ValidationError("Selected protocol does not belong to the selected domain.")

        return cleaned_data


class DynamicMetricValueForm(TailwindFormMixin, forms.Form):
    def __init__(self, *args, metric_definitions=None, existing_values=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.metric_definitions = list(metric_definitions or [])
        # existing_values: {metric_definition_id: AssessmentMetricValue} already saved for the session
        self.existing_values = existing_values or {}

        for metric in self.metric_definitions:
            field_name = self._field_name(metric)

            if metric.value_data_type in {
                ValueDataTypeChoices.INTEGER,
                ValueDataTypeChoices.DECIMAL,
            }:
                self.fields[field_name] = forms.DecimalField(
                    required=metric.is_required,
                    label=metric.label or metric.name,
                    min_value=metric.min_value,
                    max_value=metric.max_value,
                    decimal_places=4,
                    max_digits=14,
                )

            elif metric.value_data_type == ValueDataTypeChoices.BOOLEAN:
                self.fields[field_name] = forms.TypedChoiceField(
                    required=metric.is_required,
                    label=metric.label or metric.name,
                    choices=(("true", "Yes"), ("false", "No")),
                    coerce=lambda x: x == "true",
                    empty_value=None,
                )

            elif metric.value_data_type == ValueDataTypeChoices.DATE:
                self.fields[field_name] = forms.DateField(
                    required=metric.is_required,
                    label=metric.label or metric.name,
                    widget=forms.DateInput(attrs={"type": "date"}),
                )

            elif metric.value_data_type == ValueDataTypeChoices.JSON:
                self.fields[field_name] = forms.CharField(
                    required=metric.is_required,
                    label=metric.label or metric.name,
                    widget=forms.Textarea(attrs={"rows": 3}),
                    help_text="Enter JSON text.",
                )

            else:
                self.fields[field_name] = forms.CharField(
                    required=metric.is_required,
                    label=metric.label or metric.name,
                )

        for metric in self.metric_definitions:
            row = self.existing_values.get(metric.id)
            if row is not None:
                self.initial[self._field_name(metric)] = self._initial_from(row)

        self.apply_tailwind_classes()

    @staticmethod
    def _field_name(metric: MetricDefinition) -> str:
        return f"metric_{metric.id}"

    @staticmethod
    def _initial_from(row):
        """Saved value -> what the form field should show."""
        dt = row.value_data_type
        if dt in {ValueDataTypeChoices.INTEGER, ValueDataTypeChoices.DECIMAL}:
            if row.numeric_value is None:
                return None
            return format(row.numeric_value.normalize(), "f")
        if dt == ValueDataTypeChoices.BOOLEAN:
            return None if row.boolean_value is None else ("true" if row.boolean_value else "false")
        if dt == ValueDataTypeChoices.DATE:
            return row.date_value
        if dt == ValueDataTypeChoices.JSON:
            data = row.json_value
            if isinstance(data, dict) and set(data) == {"raw"}:
                data = data["raw"]
            return data if isinstance(data, str) else json.dumps(data)
        return row.text_value

    TYPED_FIELDS = ("numeric_value", "text_value", "boolean_value", "date_value", "json_value")

    def _payload(self, metric, value, sequence_no):
        """Typed column values for one submitted metric value."""
        payload = {
            "value_data_type": metric.value_data_type,
            "units": metric.units,
            "sequence_no": sequence_no,
            "display_value": str(value),
            "numeric_value": None,
            "text_value": "",
            "boolean_value": None,
            "date_value": None,
            "json_value": {},
        }

        if metric.value_data_type in {ValueDataTypeChoices.INTEGER, ValueDataTypeChoices.DECIMAL}:
            payload["numeric_value"] = value
        elif metric.value_data_type == ValueDataTypeChoices.BOOLEAN:
            payload["boolean_value"] = value
        elif metric.value_data_type == ValueDataTypeChoices.DATE:
            payload["date_value"] = value
        elif metric.value_data_type == ValueDataTypeChoices.JSON:
            if isinstance(value, str):
                try:
                    payload["json_value"] = json.loads(value)
                    payload["display_value"] = "JSON"
                except json.JSONDecodeError:
                    raise ValidationError(f"Invalid JSON for {metric.name}.")
            else:
                payload["json_value"] = {"raw": value}
                payload["display_value"] = "JSON"
        else:
            payload["text_value"] = value
        return payload

    def save_metrics(self, session, user):
        """Save the submitted values for `session`: insert or update per metric.

        A stored value is deleted only when its field was submitted blank (the form is
        pre-filled, so a blank means the user cleared it). Every create / update / clear is
        written to MetricChangeLog. Returns {"created": n, "updated": n, "cleared": n}.
        Raises ValidationError (nothing saved) if a value is invalid.
        """
        stored = {}
        for row in AssessmentMetricValue.objects.filter(assessment_session=session).order_by("sequence_no", "id"):
            cur = stored.get(row.metric_definition_id)
            if cur is None or (row.is_active and not cur.is_active):
                stored[row.metric_definition_id] = row

        counts = {"created": 0, "updated": 0, "cleared": 0}

        def log(metric, action, old, new):
            MetricChangeLog.objects.create(
                assessment_session=session,
                metric_definition=metric,
                changed_by=user if getattr(user, "is_authenticated", False) else None,
                action=action,
                old_value=(old or "")[:255],
                new_value=(new or "")[:255],
                session_status=session.status,
            )
            counts[action] += 1

        with transaction.atomic():
            for idx, metric in enumerate(self.metric_definitions, start=1):
                value = self.cleaned_data.get(self._field_name(metric))
                row = stored.get(metric.id)
                live = row is not None and row.is_active

                if value in (None, "", {}):
                    if live:
                        old = row.display_value
                        row.delete()
                        log(metric, MetricChangeLog.ACTION_CLEARED, old, "")
                    continue

                payload = self._payload(metric, value, idx if row is None else row.sequence_no)

                if row is None:
                    row = AssessmentMetricValue(assessment_session=session, metric_definition=metric, **payload)
                    row.full_clean()
                    row.save()
                    log(metric, MetricChangeLog.ACTION_CREATED, "", row.display_value)
                    continue

                changed = (not live) or any(getattr(row, f) != payload[f] for f in self.TYPED_FIELDS)
                if not changed:
                    continue
                old = row.display_value if live else ""
                for field, val in payload.items():
                    setattr(row, field, val)
                row.is_active = True
                row.full_clean()
                row.save()
                log(metric, MetricChangeLog.ACTION_UPDATED if live else MetricChangeLog.ACTION_CREATED, old, row.display_value)

        return counts


class StaffAthleteCreateForm(TailwindFormMixin, forms.ModelForm):
    sport = forms.ModelChoiceField(queryset=Sport.objects.none())
    start_date = forms.DateField(
        initial=timezone.now().date,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    class Meta:
        model = Athlete
        fields = [
            "first_name",
            "middle_name",
            "last_name",
            "email",
            "phone",
            "date_of_birth",
            "gender",
            "dominant_hand",
            "notes",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
        }

    # Programme enrolment, from the athlete workflow (see programs.services.enrolment)
    programme_tier = forms.ChoiceField(required=False, label="Programme tier")
    participation_format = forms.ChoiceField(label="Participation format", initial="conventional")
    programme_start_date = forms.DateField(
        required=False, label="Programme start date", initial=timezone.now().date,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, center=None, sport_queryset=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        from athletes.models import ParticipationFormat
        from programs.services import enrolment as programmes

        self.center = center
        self.user = user
        self.fields["participation_format"].choices = ParticipationFormat.choices
        self.active_programme = programmes.active_programme(self.instance) if self.instance.pk else None
        tiers = programmes.available_tiers(user)
        self.fields["programme_tier"].choices = [("", "None yet")] + tiers
        if self.active_programme is not None:  # the tier of an active programme cannot be changed here
            t = self.active_programme.template.tier
            self.fields["programme_tier"].choices = [(t, programmes.TIER_LABELS[t])]
            self.fields["programme_tier"].initial = t
            self.fields["programme_tier"].disabled = True
            self.fields["programme_tier"].help_text = "Contact an admin to change the tier of an active programme."
            self.fields["programme_start_date"].disabled = True
            self.initial["programme_start_date"] = self.active_programme.start_date
        else:
            self.fields["programme_tier"].help_text = ("Optional. Creates the programme and its first cycle (Assess) when you save."
                                                       if tiers else "No programme is available to you yet.")
        self.fields["sport"].queryset = sport_queryset or Sport.objects.all()
        if center is None:
            # a superuser has no fixed centre, so must choose which centre the athlete belongs to
            self.fields["center"] = forms.ModelChoiceField(queryset=Center.objects.filter(is_active=True).order_by("name"))
        if self.instance.pk:
            current = self._current_enrollment()
            if current is not None:
                self.initial.setdefault("sport", current.sport_id)
                self.initial.setdefault("start_date", current.start_date)
                self.initial.setdefault("participation_format", current.participation_format)
        self.apply_tailwind_classes()

    def clean(self):
        data = super().clean()
        tier = data.get("programme_tier")
        if tier and self.active_programme is None:
            from programs.services import enrolment as programmes

            if tier not in dict(programmes.available_tiers(self.user)):
                self.add_error("programme_tier", "That programme tier is not available to you.")
        return data

    def _current_enrollment(self):
        qs = AthleteEnrollment.objects.filter(athlete=self.instance, is_active=True)
        if self.center is not None:
            qs = qs.filter(center=self.center)
        return qs.select_related("sport").order_by("-start_date", "-id").first()

    def save(self, commit=True):
        from programs.services import enrolment as programmes

        with transaction.atomic():
            athlete = super().save(commit=True)

            sport = self.cleaned_data["sport"]
            start_date = self.cleaned_data["start_date"]
            center = self.center or self.cleaned_data["center"]
            fmt = self.cleaned_data.get("participation_format") or "conventional"

            enrollment = AthleteEnrollment.objects.filter(
                athlete=athlete, center=center, sport=sport, is_active=True
            ).order_by("-start_date", "-id").first()
            if enrollment is None:
                # New athlete, or the sport or centre really changed: add the enrolment. Saving unchanged details adds none.
                AthleteSport.objects.get_or_create(
                    athlete=athlete, sport=sport, start_date=start_date, defaults={"is_primary": True},
                )
                AthleteCenter.objects.get_or_create(
                    athlete=athlete, center=center, start_date=start_date, defaults={"is_primary": True},
                )
                enrollment, _ = AthleteEnrollment.objects.get_or_create(
                    athlete=athlete, center=center, sport=sport, start_date=start_date,
                    defaults={"status": "active", "participation_format": fmt},
                )
            if enrollment.participation_format != fmt:
                enrollment.participation_format = fmt
                enrollment.save(update_fields=["participation_format", "updated_at"])

            # Athlete + enrolment + Program + cycle 1 (assessing) in this one transaction.
            tier = self.cleaned_data.get("programme_tier")
            if tier and programmes.active_programme(athlete) is None:
                programmes.start_programme(
                    athlete, enrollment, tier, self.cleaned_data.get("programme_start_date") or start_date, self.user)
            return athlete
