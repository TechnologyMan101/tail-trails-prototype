import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from .animal_options import ENERGY_LEVELS, INTAKES, YES_NO_UNKNOWN
from .validators import ten_digit_phone
from django.utils import timezone


def default_photo_batch_expiry():
    return timezone.now() + timedelta(minutes=max(1, settings.PHOTO_BATCH_TTL_MINUTES))


def pending_photo_path(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"private-originals/pending/{instance.batch_id}/{uuid.uuid4().hex}.{suffix}"


def pending_branding_path(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"private-originals/branding/pending/{instance.session_id}/{uuid.uuid4().hex}.{suffix}"


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "Administrator"
        EMPLOYEE = "Employee"
        VOLUNTEER = "Volunteer"

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=160)
    phone = models.CharField(max_length=10, validators=[ten_digit_phone])
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.VOLUNTEER)
    manual_adjustment = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    join_date = models.DateField(auto_now_add=True)
    REQUIRED_FIELDS = ["email", "full_name", "phone"]

    @property
    def volunteer_id(self):
        return f"V-{self.pk:06d}"

    @property
    def total_hours(self):
        recorded = self.hour_entries.aggregate(total=models.Sum("hours"))["total"] or 0
        return recorded + self.manual_adjustment

    def __str__(self):
        return self.full_name or self.username


class Organization(models.Model):
    name = models.CharField(max_length=160, default="Second Chance Animal Center")
    primary_color = models.CharField(max_length=7, default="#245C4A")
    secondary_color = models.CharField(max_length=7, default="#D47A45")
    logo = models.ImageField(upload_to="branding/web/", blank=True)
    logo_original = models.FileField(
        upload_to="private-originals/branding/logo/", blank=True
    )
    logo_original_filename = models.CharField(max_length=255, blank=True)
    logo_crop = models.JSONField(default=dict, blank=True)
    banner = models.ImageField(upload_to="branding/web/", blank=True)
    banner_original = models.FileField(
        upload_to="private-originals/branding/banner/", blank=True
    )
    banner_original_filename = models.CharField(max_length=255, blank=True)
    banner_crop = models.JSONField(default=dict, blank=True)
    favicon = models.ImageField(
        upload_to="branding/web/",
        blank=True,
        help_text="Optional square browser icon. When omitted, the logo or default heart mark is used.",
    )
    favicon_original = models.FileField(
        upload_to="private-originals/branding/favicon/", blank=True
    )
    favicon_original_filename = models.CharField(max_length=255, blank=True)
    favicon_crop = models.JSONField(default=dict, blank=True)

    @classmethod
    def current(cls):
        return cls.objects.first() or cls.objects.create()


class Installation(models.Model):
    """One fresh-install setup state, shared by every application worker."""

    class Mode(models.TextChoices):
        DEMO = "demo", "Demo instance"
        PRODUCTION = "production", "New production instance"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    mode = models.CharField(max_length=20, choices=Mode.choices, blank=True)
    nonce = models.UUIDField(default=uuid.uuid4, editable=False)
    first_admin = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="initialized_instances",
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1), name="single_installation_row"
            )
        ]

    @property
    def is_complete(self):
        return self.completed_at is not None

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class BrandingUploadSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="branding_upload_sessions"
    )
    expires_at = models.DateTimeField(default=default_photo_batch_expiry, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PendingBrandingUpload(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        BrandingUploadSession, on_delete=models.CASCADE, related_name="uploads"
    )
    kind = models.CharField(
        max_length=10, choices=[(s, s) for s in ("logo", "banner", "favicon")]
    )
    original = models.FileField(upload_to=pending_branding_path)
    preview = models.FileField(upload_to=pending_branding_path)
    original_filename = models.CharField(max_length=255)


class Animal(models.Model):
    SPECIES = [(x, x) for x in ("Dog", "Cat", "Other")]
    STATUSES = [
        (x, x) for x in ("Available", "Pending Adoption", "Not Available", "Deceased")
    ]
    SEXES = [(x, x) for x in ("Male", "Female", "Unknown")]
    LOCATIONS = [(x, x) for x in ("Kennel", "Foster Home")]
    SPAY = [
        (x, x) for x in ("Spayed/Neutered", "Not Spayed/Neutered", "Nursing", "Unknown")
    ]
    animal_id = models.CharField(max_length=20, unique=True, editable=False)
    name = models.CharField(max_length=100)
    species = models.CharField(max_length=20, choices=SPECIES)
    breed = models.TextField()
    age = models.DecimalField(
        max_digits=5, decimal_places=1, validators=[MinValueValidator(0)]
    )
    age_unit = models.CharField(
        max_length=10,
        choices=[("Weeks", "Weeks"), ("Months", "Months"), ("Years", "Years")],
    )
    sex = models.CharField(max_length=10, choices=SEXES)
    intake_date = models.DateField()
    intake_type = models.CharField(max_length=50, choices=INTAKES)
    intake_location = models.CharField(max_length=120, blank=True)
    microchip = models.CharField(max_length=80, blank=True)
    has_microchip = models.BooleanField(default=False)
    held_at = models.CharField(max_length=20, choices=LOCATIONS)
    kennel_location = models.CharField("kennel location", max_length=100, blank=True)
    kennel_id = models.CharField(max_length=50, blank=True)
    foster_caregiver = models.CharField(max_length=160, blank=True)
    foster_phone = models.CharField(max_length=40, blank=True)
    foster_email = models.EmailField("foster email address", blank=True)
    placed_date = models.DateField()
    expected_stay = models.CharField(max_length=50, blank=True)
    transfer_date = models.DateField(null=True, blank=True)
    color = models.TextField(blank=True)
    coat_pattern = models.TextField(blank=True)
    coat_type = models.CharField(max_length=50, blank=True)
    coat_length = models.CharField(
        max_length=30,
        blank=True,
        choices=[(s, s) for s in ("Hairless", "Short", "Medium", "Long")],
    )
    weight = models.DecimalField(
        "weight (kg)",
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    height = models.DecimalField(
        "height (cm)",
        max_digits=6,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    medical_conditions = models.TextField(blank=True)
    medications = models.TextField(blank=True)
    vaccination_status = models.CharField(
        max_length=50,
        choices=[
            (s, s) for s in ("Up to Date", "In Progress", "Unvaccinated", "Unknown")
        ],
    )
    fleas_status = models.CharField(
        max_length=10, choices=[(s, s) for s in ("Positive", "Negative", "Unknown")]
    )
    heartworm_status = models.CharField(
        max_length=50, choices=[(s, s) for s in ("Positive", "Negative", "Unknown")]
    )
    spay_status = models.CharField(max_length=20, choices=SPAY)
    litter_size = models.PositiveIntegerField(null=True, blank=True)
    litter_dob = models.DateField("estimated date of birth", null=True, blank=True)
    litter_weaning_date = models.DateField(
        "estimated weaning date", null=True, blank=True
    )
    temperament = models.CharField(max_length=200, blank=True)
    good_with = models.CharField(max_length=200, blank=True)
    energy_level = models.CharField(max_length=10, blank=True, choices=ENERGY_LEVELS)
    house_trained = models.CharField(
        max_length=20, blank=True, default="", choices=YES_NO_UNKNOWN
    )
    leash_skills = models.CharField(
        max_length=30, blank=True, default="", choices=YES_NO_UNKNOWN
    )
    behavior_notes = models.TextField(blank=True)
    previous_owner = models.TextField(blank=True)
    status = models.CharField(max_length=30, choices=STATUSES)
    is_archived = models.BooleanField(
        default=False,
        help_text="Hide this record from normal search and public pages. Uncheck to restore it.",
    )
    deceased_at = models.DateTimeField(null=True, blank=True, editable=False)
    deceased_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name="confirmed_deceased_records",
    )
    deceased_reason = models.TextField(blank=True, editable=False)
    public_description = models.TextField(blank=True)
    general_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if self.pk:
            previous = (
                Animal.objects.filter(pk=self.pk)
                .values("status", "deceased_at", "deceased_by_id", "deceased_reason")
                .first()
            )
            if previous and previous["status"] == "Deceased":
                if (
                    self.status != "Deceased"
                    or self.deceased_at != previous["deceased_at"]
                    or self.deceased_by_id != previous["deceased_by_id"]
                    or self.deceased_reason != previous["deceased_reason"]
                ):
                    raise ValidationError(
                        "The confirmed deceased status and confirmation details are permanent."
                    )
        super().save(*args, **kwargs)

    def clean(self):
        errors = {}
        if (
            self.age_unit == "Weeks"
            and self.age is not None
            and Decimal(str(self.age)) != Decimal(str(self.age)).to_integral_value()
        ):
            errors["age"] = "Enter a whole number of weeks."
        if self.status == "Available" and not self.public_description.strip():
            errors["public_description"] = "Required when the animal is available."
        if self.held_at == "Kennel" and (
            not self.kennel_location or not self.kennel_id
        ):
            errors["kennel_location"] = "Kennel location and ID are required."
        if self.held_at == "Foster Home":
            if not self.foster_phone.strip():
                errors["foster_phone"] = "Foster phone number is required."
            if not self.foster_email.strip():
                errors["foster_email"] = "Foster email address is required."
        if self.intake_type == "Stray" and not self.intake_location.strip():
            errors["intake_location"] = "Intake location is required for a stray."
        if self.has_microchip and not self.microchip.strip():
            errors["microchip"] = (
                "Microchip ID is required when Has Microchip is checked."
            )
        if self.spay_status == "Nursing" and not self.litter_size:
            errors["litter_size"] = "Litter size is required for a nursing animal."
        if (
            self.spay_status == "Nursing"
            and isinstance(self.litter_dob, date)
            and isinstance(self.litter_weaning_date, date)
            and self.litter_weaning_date < self.litter_dob
        ):
            errors["litter_weaning_date"] = (
                "Estimated weaning date must be on or after estimated date of birth."
            )
        if errors:
            raise ValidationError(errors)

    @property
    def primary_photo(self):
        if hasattr(self, "card_covers"):
            return next(iter(self.card_covers), None)
        return self.published_photos.first()

    @property
    def card_tags(self):
        labels = (
            "Archived" if self.is_archived else "",
            self.species,
            self.color,
            self.held_at,
        )
        trimmed = ((label or "").strip() for label in labels)
        return [label for label in trimmed if label]

    @property
    def published_photos(self):
        return self.photos.filter(is_published=True).order_by("position", "id")

    @property
    def size_class(self):
        if self.weight is None:
            return "Unknown"
        w = float(self.weight) / 0.45359237
        if self.species == "Dog":
            return (
                "Small"
                if w < 25
                else "Medium"
                if w < 60
                else "Large"
                if w < 100
                else "Extra Large"
            )
        if self.species == "Cat":
            return "Small" if w < 8 else "Medium" if w < 13 else "Large"
        return "Unknown"

    def __str__(self):
        return f"{self.name} ({self.animal_id})"


class AnimalChange(models.Model):
    animal = models.ForeignKey(Animal, related_name="changes", on_delete=models.CASCADE)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    action = models.CharField(max_length=100)
    details = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class AnimalPhoto(models.Model):
    animal = models.ForeignKey(Animal, related_name="photos", on_delete=models.CASCADE)
    image = models.ImageField(
        upload_to="animals/web/%Y/%m/",
        blank=True,
        validators=[FileExtensionValidator(["jpg"])],
    )
    original_image = models.FileField(
        upload_to="private-originals/animals/%Y/%m/", blank=True
    )
    original_filename = models.CharField(max_length=255, blank=True)
    external_url = models.URLField(blank=True)
    is_published = models.BooleanField(default=False, db_index=True)
    source_photo = models.OneToOneField(
        "SubmissionPhoto",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bank_photo",
    )
    caption = models.CharField(max_length=180, blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    @property
    def url(self):
        return self.image.url if self.image else self.external_url

    @property
    def has_original(self):
        return bool(self.original_image)

    def clean(self):
        if not self.image and not self.external_url:
            raise ValidationError("A photo file or URL is required.")


class PhotoUploadBatch(models.Model):
    class Workflow(models.TextChoices):
        STAFF = "staff", "Staff gallery"
        VOLUNTEER = "volunteer", "Volunteer submission"

    class Status(models.TextChoices):
        PENDING = "pending_crop", "Pending crop"
        FINALIZING = "finalizing", "Finalizing"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="photo_upload_batches",
        on_delete=models.CASCADE,
    )
    animal = models.ForeignKey(
        Animal, related_name="photo_upload_batches", on_delete=models.CASCADE
    )
    workflow = models.CharField(max_length=20, choices=Workflow.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    submission_data = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField(default=default_photo_batch_expiry, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class PendingPhoto(models.Model):
    batch = models.ForeignKey(
        PhotoUploadBatch, related_name="photos", on_delete=models.CASCADE
    )
    original = models.FileField(upload_to=pending_photo_path)
    original_filename = models.CharField(max_length=255)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]


class Submission(models.Model):
    STATUS = [(x, x) for x in ("Pending", "Accepted", "Rejected")]
    animal = models.ForeignKey(
        Animal, related_name="submissions", on_delete=models.CASCADE
    )
    user = models.ForeignKey(User, related_name="submissions", on_delete=models.PROTECT)
    observations = models.TextField(blank=True, max_length=1000)
    temperament = models.CharField(max_length=200, blank=True)
    good_with = models.CharField(max_length=200, blank=True)
    energy_level = models.CharField(max_length=10, blank=True, choices=ENERGY_LEVELS)
    notes = models.TextField(blank=True, max_length=500)
    status = models.CharField(max_length=20, choices=STATUS, default="Pending")
    rejection_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        related_name="reviewed_submissions",
        on_delete=models.PROTECT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    @property
    def written_suggestions(self):
        fields = (
            ("", self.observations),
            ("Temperament", self.temperament),
            ("Good with", self.good_with),
            ("Energy level", self.energy_level),
            ("Notes", self.notes),
        )
        return [(label, value.strip()) for label, value in fields if value and value.strip()]

    class Meta:
        ordering = ["-created_at"]


class SubmissionPhoto(models.Model):
    submission = models.ForeignKey(
        Submission, related_name="photos", on_delete=models.CASCADE
    )
    image = models.ImageField(
        upload_to="submissions/web/%Y/%m/",
        blank=True,
        validators=[FileExtensionValidator(["jpg"])],
    )
    original_image = models.FileField(
        upload_to="private-originals/submissions/%Y/%m/", blank=True
    )
    original_filename = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=20,
        choices=[(s, s) for s in ("Pending", "Approved", "Rejected")],
        default="Pending",
        db_index=True,
    )
    reviewed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_photos",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    @property
    def url(self):
        return self.image.url if self.image else ""

    class Meta:
        ordering = ["-submission__created_at", "id"]


class VolunteerHour(models.Model):
    MAX_HOURS = Decimal("24")

    user = models.ForeignKey(
        User, related_name="hour_entries", on_delete=models.PROTECT
    )
    activity_date = models.DateField()
    hours = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(MAX_HOURS)],
    )
    activity_type = models.CharField(
        max_length=60,
        choices=[
            (s, s)
            for s in (
                "General Support",
                "Dog Walking",
                "Kennel Cleaning",
                "Event Support",
            )
        ],
    )
    notes = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["-activity_date", "-id"]

    def __str__(self):
        return f"{self.user.full_name}: {self.activity_type} ({self.activity_date})"


class UploadTransfer(models.Model):
    """One owner's temporary bytes and idempotent finalization receipt."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="upload_transfers"
    )
    purpose = models.CharField(
        max_length=12, choices=[(s, s) for s in ("photos", "logo", "banner", "favicon")]
    )
    state = models.CharField(
        max_length=12,
        default="open",
        choices=[(s, s) for s in ("open", "ready", "consumed")],
    )
    manifest = models.JSONField(default=list)
    result = models.JSONField(default=dict)
    expires_at = models.DateTimeField(default=default_photo_batch_expiry, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)


class UploadTransferFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transfer = models.ForeignKey(
        UploadTransfer, on_delete=models.CASCADE, related_name="files"
    )
    filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveBigIntegerField()
    received = models.PositiveBigIntegerField(default=0)
    position = models.PositiveSmallIntegerField()
    content = models.FileField(upload_to="private-originals/transfers/")

    class Meta:
        ordering = ["position"]


class EditLease(models.Model):
    """A short-lived, per-document editing claim shared by all web workers."""

    resource = models.CharField(max_length=40, primary_key=True)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    session_key = models.CharField(max_length=40)
    token = models.UUIDField()
    expires_at = models.DateTimeField()
