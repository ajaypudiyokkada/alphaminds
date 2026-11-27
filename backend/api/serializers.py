from drf_spectacular.utils import extend_schema_field
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from athletes.models import Athlete, AthleteEnrollment
from assessments.models import AssessmentMetricValue, AssessmentSession
from core.choices import SPORT_OTHER
from frontend import validation as lead_rules
from frontend.enquiry import PROGRAMS
from frontend.models import LeadInquiry, LeadInquiryType


# ── Athlete ───────────────────────────────────────────────────────────────────

class AthleteSerializer(serializers.ModelSerializer):
    gender_display = serializers.CharField(source="get_gender_display", read_only=True)
    age = serializers.IntegerField(read_only=True)
    age_group = serializers.CharField(read_only=True)

    class Meta:
        model = Athlete
        fields = [
            "id",
            "full_name",
            "first_name",
            "last_name",
            "date_of_birth",
            "gender",
            "gender_display",
            "age",
            "age_group",
            "email",
            "phone",
            "dominant_hand",
        ]


class EnrollmentSerializer(serializers.ModelSerializer):
    sport_name = serializers.CharField(source="sport.name", read_only=True)
    center_name = serializers.CharField(source="center.name", read_only=True)

    class Meta:
        model = AthleteEnrollment
        fields = [
            "id",
            "sport_name",
            "center_name",
            "start_date",
            "end_date",
            "status",
            "batch_name",
        ]


# ── Assessment ────────────────────────────────────────────────────────────────

class MetricValueSerializer(serializers.ModelSerializer):
    metric_name = serializers.CharField(source="metric_definition.name", read_only=True)
    metric_label = serializers.CharField(source="metric_definition.label", read_only=True)
    interpretation_direction = serializers.CharField(
        source="metric_definition.interpretation_direction", read_only=True
    )
    is_higher_better = serializers.BooleanField(
        source="metric_definition.is_higher_better", read_only=True
    )
    units = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_units(self, obj):
        return obj.units or getattr(obj.metric_definition, "units", "")

    class Meta:
        model = AssessmentMetricValue
        fields = [
            "id",
            "metric_name",
            "metric_label",
            "value_data_type",
            "numeric_value",
            "text_value",
            "boolean_value",
            "date_value",
            "display_value",
            "units",
            "interpretation_direction",
            "is_higher_better",
            "sequence_no",
            "notes",
        ]


class AssessmentSessionListSerializer(serializers.ModelSerializer):
    protocol_name = serializers.CharField(source="protocol.name", read_only=True)
    framework_name = serializers.CharField(source="protocol.framework.name", read_only=True)
    domain_name = serializers.CharField(source="protocol.framework.domain.name", read_only=True)

    class Meta:
        model = AssessmentSession
        fields = [
            "id",
            "session_uuid",
            "assessed_on",
            "status",
            "protocol_name",
            "framework_name",
            "domain_name",
        ]


class AssessmentSessionDetailSerializer(serializers.ModelSerializer):
    protocol_name = serializers.CharField(source="protocol.name", read_only=True)
    framework_name = serializers.CharField(source="protocol.framework.name", read_only=True)
    domain_name = serializers.CharField(source="protocol.framework.domain.name", read_only=True)
    sport_name = serializers.CharField(source="sport.name", read_only=True)
    metric_values = serializers.SerializerMethodField()

    @extend_schema_field(MetricValueSerializer(many=True))
    def get_metric_values(self, obj):
        from core.choices import AssessmentSessionStatusChoices
        # Same rule as the web: an athlete sees the values only once the session is published.
        # Completed-but-unpublished sessions are listed, without values.
        if obj.status != AssessmentSessionStatusChoices.PUBLISHED:
            return []
        qs = obj.metric_values.filter(is_active=True).select_related("metric_definition").order_by("sequence_no", "id")
        return MetricValueSerializer(qs, many=True).data

    class Meta:
        model = AssessmentSession
        fields = [
            "id",
            "session_uuid",
            "assessed_on",
            "status",
            "protocol_name",
            "framework_name",
            "domain_name",
            "sport_name",
            "notes",
            "metric_values",
        ]


# ── Lead Inquiry ──────────────────────────────────────────────────────────────

class LeadInquirySerializer(serializers.ModelSerializer):
    # Required unless `i_am` is sent (then it is derived).
    inquiry_types = serializers.ListField(
        child=serializers.ChoiceField(choices=LeadInquiryType.values),
        min_length=1,
        required=False,
    )
    # Optional website-style fields. Stored in inquiry_types / metadata, not as columns.
    i_am = serializers.ChoiceField(choices=["athlete", "parent", "academy"], required=False, write_only=True)
    program = serializers.ChoiceField(choices=PROGRAMS, required=False, allow_blank=True, write_only=True)
    parent_name = serializers.CharField(required=False, allow_blank=True, max_length=255, write_only=True)
    consent = serializers.BooleanField(required=False, write_only=True)
    # athlete_sport must be from core/choices.py SPORT_CHOICES (case-insensitive); "Other" needs sport_other.
    sport_other = serializers.CharField(required=False, allow_blank=True, max_length=100, write_only=True)

    class Meta:
        model = LeadInquiry
        fields = [
            "inquiry_type",
            "inquiry_types",
            "i_am",
            "program",
            "parent_name",
            "consent",
            "sport_other",
            "full_name",
            "email",
            "mobile_number",
            "gender",
            "date_of_birth",
            "parent_mobile",
            "pincode",
            "city",
            "state",
            "athlete_sport",
            "academy_name",
            "contact_person_name",
            "designation",
            "academy_city",
            "athlete_count",
            "message",
        ]
        read_only_fields = ["inquiry_type"]
        extra_kwargs = {
            "gender": {"required": False, "allow_blank": True},
            "date_of_birth": {"required": False, "allow_null": True},
            "parent_mobile": {"required": False, "allow_blank": True},
            "pincode": {"required": False, "allow_blank": True},
            "city": {"required": False, "allow_blank": True},
            "state": {"required": False, "allow_blank": True},
        }

    def validate(self, attrs):
        from datetime import date

        types = attrs.get("inquiry_types", [])
        i_am = attrs.get("i_am")
        if not types and i_am:
            types = [LeadInquiryType.ACADEMY_PARTNERSHIP if i_am == "academy" else LeadInquiryType.ATHLETE_ENQUIRY]
        if not types:
            raise serializers.ValidationError({"inquiry_types": "Select at least one interest."})

        attrs["inquiry_type"] = types[0]
        if attrs.get("program"):
            program_type = f"program:{attrs['program']}"
            attrs["inquiry_types"] = types + ([program_type] if program_type not in types else [])

        sport = attrs.get("athlete_sport", "")
        if sport.strip():
            try:
                attrs["athlete_sport"], is_other = lead_rules.clean_sport(sport, attrs.get("sport_other", ""))
            except DjangoValidationError as e:
                field = "sport_other" if sport.strip().lower() == SPORT_OTHER.lower() else "athlete_sport"
                raise serializers.ValidationError({field: e.messages})
            if is_other:
                attrs["sport_other_used"] = True
        elif attrs.get("sport_other"):
            raise serializers.ValidationError({"athlete_sport": [lead_rules.MESSAGES["sport"]]})

        dob = attrs.get("date_of_birth")
        if dob:
            today = date.today()
            age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
            if age < 0 or age > 120:
                raise serializers.ValidationError({"date_of_birth": "Enter a valid date of birth."})
            if age < 18 and not attrs.get("parent_mobile", ""):
                raise serializers.ValidationError(
                    {"parent_mobile": "Parent/guardian mobile is required for athletes under 18."}
                )

        return attrs

    def create(self, validated_data):
        from django.utils import timezone

        meta = dict(validated_data.pop("metadata", {}))
        if validated_data.pop("sport_other_used", False):
            meta["sport_other"] = True
        validated_data.pop("sport_other", None)
        for key in ("i_am", "program", "parent_name"):
            value = validated_data.pop(key, None)
            if value:
                meta[key] = value
        if validated_data.pop("consent", False):
            meta["consent"] = {"agreed": True, "at": timezone.now().isoformat()}
        return super().create({**validated_data, "metadata": meta})
