from django.db import models


class GenderChoices(models.TextChoices):
    MALE = "male", "Male"
    FEMALE = "female", "Female"
    OTHER = "other", "Other"
    PREFER_NOT_TO_SAY = "prefer_not_to_say", "Prefer not to say"


class EnrollmentStatusChoices(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"
    COMPLETED = "completed", "Completed"
    SUSPENDED = "suspended", "Suspended"
    DROPPED = "dropped", "Dropped"


class ValueDataTypeChoices(models.TextChoices):
    INTEGER = "integer", "Integer"
    DECIMAL = "decimal", "Decimal"
    TEXT = "text", "Text"
    BOOLEAN = "boolean", "Boolean"
    DATE = "date", "Date"
    JSON = "json", "JSON"


class ImportanceChoices(models.TextChoices):
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class InterpretationDirectionChoices(models.TextChoices):
    HIGHER_BETTER = "higher_better", "Higher is better"
    LOWER_BETTER = "lower_better", "Lower is better"
    NEUTRAL = "neutral", "Neutral"
    SUBJECTIVE = "subjective", "Subjective"


class MetricKindChoices(models.TextChoices):
    """What a metric records. Only `assessment` metrics feed the pillar scores."""
    ASSESSMENT = "assessment", "Assessment"      # a measured performance result
    TRAINING = "training", "Training"            # practice volume (minutes, hours, drill results)
    APPLICATION = "application", "Application"   # coach / athlete ratings of using the skill in real life


class AssessmentSessionStatusChoices(models.TextChoices):
    DRAFT = "draft", "Draft"
    BOOKED = "booked", "Booked"
    COMPLETED = "completed", "Completed"
    PUBLISHED = "published", "Published"
    CANCELLED = "cancelled", "Cancelled"
    INVALIDATED = "invalidated", "Invalidated"


class SourceTypeChoices(models.TextChoices):
    MANUAL = "manual", "Manual"
    IMPORT = "import", "Import"
    DEVICE = "device", "Device"
    API = "api", "API"
    SYSTEM = "system", "System"


class CaptureModeChoices(models.TextChoices):
    MANUAL = "manual", "Manual"
    SEMI_AUTOMATED = "semi_automated", "Semi Automated"
    AUTOMATED = "automated", "Automated"


class AthleteLevelChoices(models.TextChoices):
    BEGINNER = "beginner", "Beginner"
    INTERMEDIATE = "intermediate", "Intermediate"
    ADVANCED = "advanced", "Advanced"
    ELITE = "elite", "Elite"


# Sports offered on the public enquiry form and /api/v1/leads/ (single source of truth).
# Alphabetical, with "Other" last (it needs a free-text name).
SPORT_OTHER = "Other"
SPORTS = [
    "Archery", "Athletics", "Badminton", "Basketball", "Boxing", "Chess", "Cricket", "Cycling",
    "Esports", "Football", "Golf", "Gymnastics", "Hockey", "Judo", "Kabaddi", "Karate", "Pickleball",
    "Shooting", "Skating", "Squash", "Swimming", "Table Tennis", "Taekwondo", "Tennis",
    "Volleyball", "Wrestling",
]
SPORT_CHOICES = SPORTS + [SPORT_OTHER]
