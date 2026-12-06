import json
import re
from decimal import Decimal
from django import forms
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.files.uploadedfile import UploadedFile
from django.core.validators import MaxLengthValidator
from .models import Animal, Organization, Submission, User, VolunteerHour
from .measurements import KG_PER_OZ, CM_PER_IN, rounded, weight_parts, number
from .images import PHOTO_ACCEPT, validate_photo_upload
from .gallery import BANK_LIMIT
from .branding_images import BRANDING_ACCEPT, validate_branding_upload
from .animal_options import BREEDS, PATTERNS, COLORS, TEMPERAMENTS, GOOD_WITH


def unsigned_number_input(precision):
    return forms.TextInput(
        attrs={
            "inputmode": "decimal" if precision else "numeric",
            "data-nonnegative-decimal": str(precision),
            "pattern": rf"[0-9]+(?:[.][0-9]{{1,{precision}}})?"
            if precision
            else r"[0-9]+",
            "autocomplete": "off",
        }
    )


def unsigned_decimal_field(model, name, precision, **kwargs):
    return model._meta.get_field(name).formfield(
        min_value=Decimal("0"),
        widget=unsigned_number_input(precision),
        **kwargs,
    )


def format_phone(value):
    digits = re.sub(r"[^0-9]", "", value)
    if len(digits) != 10 or not re.fullmatch(r"[0-9() .-]+", value):
        return value
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


class PhoneInput(forms.TextInput):
    input_type = "tel"

    def format_value(self, value):
        return format_phone(str(value)) if value else super().format_value(value)


class PhoneField(forms.CharField):
    widget = PhoneInput(
        attrs={
            "autocomplete": "tel-national",
            "data-phone-input": "",
            "maxlength": 14,
            "placeholder": "(555) 123-4567",
            "pattern": r"(?:[0-9]{10}|\([0-9]{3}\) [0-9]{3}-[0-9]{4})",
            "title": "Enter 10 digits including the area code.",
        }
    )

    def to_python(self, value):
        value = super().to_python(value)
        formatted = format_phone(value)
        if value and not re.fullmatch(r"\([0-9]{3}\) [0-9]{3}-[0-9]{4}", formatted):
            raise forms.ValidationError("Enter 10 digits including the area code.")
        return re.sub(r"[^0-9]", "", formatted)


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": PHOTO_ACCEPT}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        clean_one = super().clean
        return (
            [clean_one(item, initial) for item in data]
            if isinstance(data, (list, tuple))
            else ([clean_one(data, initial)] if data else [])
        )


class AnimalForm(forms.ModelForm):
    foster_phone = PhoneField(label="Foster phone", required=False)
    age = unsigned_decimal_field(Animal, "age", 1)
    weight = unsigned_decimal_field(Animal, "weight", 3)
    height = unsigned_decimal_field(Animal, "height", 1)
    weight_source = forms.ChoiceField(
        choices=[("metric", "Metric"), ("imperial", "Imperial")],
        widget=forms.HiddenInput,
    )
    height_source = forms.ChoiceField(
        choices=[("metric", "Metric"), ("imperial", "Imperial")],
        widget=forms.HiddenInput,
    )
    weight_lb = forms.IntegerField(
        label="Pounds",
        required=False,
        min_value=0,
        max_value=220463,
        widget=unsigned_number_input(0),
    )
    weight_oz = forms.DecimalField(
        label="Ounces",
        required=False,
        min_value=0,
        max_value=Decimal("15.9"),
        decimal_places=1,
        widget=unsigned_number_input(1),
    )
    height_in = forms.DecimalField(
        label="Inches",
        required=False,
        min_value=0,
        max_value=Decimal("39370.0"),
        decimal_places=1,
        widget=unsigned_number_input(1),
    )
    litter_size = forms.IntegerField(
        required=False, min_value=1, widget=unsigned_number_input(0)
    )
    color = forms.MultipleChoiceField(
        required=False,
        label="Coat colors",
        choices=[(s, s) for s in COLORS],
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checkbox-grid"}),
    )
    temperament = forms.MultipleChoiceField(
        required=False,
        choices=[(v, v) for v in TEMPERAMENTS],
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checkbox-grid"}),
    )
    good_with = forms.MultipleChoiceField(
        required=False,
        choices=[(v, v) for v in GOOD_WITH],
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checkbox-grid"}),
    )
    fleas_status = forms.ChoiceField(
        label="Fleas",
        choices=[("", "---------")]
        + [(s, s) for s in ("Positive", "Negative", "Unknown")],
    )
    heartworm_status = forms.ChoiceField(
        label="Heartworm status",
        choices=[
            ("", "---------"),
            ("Positive", "Positive"),
            ("Negative", "Negative"),
            ("Unknown", "Unknown"),
        ],
    )
    deceased_reason = forms.CharField(
        required=False,
        label="Reason for deceased status",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    deceased_confirm = forms.BooleanField(
        required=False,
        label="I confirm this animal is deceased and understand this status is permanent.",
    )
    deceased_password = forms.CharField(
        required=False,
        label="Your current password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    photos = MultipleFileField(
        required=False,
        help_text=f"JPG, PNG, HEIC, or HEIF, up to {settings.MAX_PHOTO_SIZE_MB} MiB each; 20 per upload.",
    )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        units = kwargs.pop("measurement_units", settings.DEFAULT_MEASUREMENT_UNITS)
        super().__init__(*args, **kwargs)
        self.private_field_names = {
            "microchip",
            "previous_owner",
            "intake_location",
            "general_notes",
        }
        for name in ("temperament", "good_with"):
            self.initial[name] = [
                v.strip()
                for v in (getattr(self.instance, name, "") or "").split(",")
                if v.strip()
            ]
        self.behavior_field_names = {
            "temperament",
            "good_with",
            "energy_level",
            "house_trained",
            "leash_skills",
            "behavior_notes",
        }
        self.quantity_field_names = {
            "age",
            "age_unit",
            "sex",
            "weight_source",
            "height_source",
            "weight_lb",
            "weight_oz",
            "height_in",
        }
        display = (
            self.data.get("measurement_display_unit", units) if self.is_bound else units
        )
        self.measurement_units = display if display in {"metric", "imperial"} else units
        for kind in ("weight", "height"):
            saved = getattr(self.instance, kind)
            source = (
                self.data.get(kind + "_source")
                if self.is_bound
                else ("metric" if saved is not None else units)
            )
            self.initial[kind + "_source"] = source
            self.fields[kind].disabled = source == "imperial"
            for name in (
                ("weight_lb", "weight_oz") if kind == "weight" else ("height_in",)
            ):
                self.fields[name].disabled = source != "imperial"
        if self.instance.weight is not None:
            self.initial["weight_lb"], self.initial["weight_oz"] = weight_parts(
                self.instance.weight
            )
        if self.instance.height is not None:
            self.initial["height_in"] = number(
                self.instance.height / CM_PER_IN, 1, fixed=True
            )
        age_units = (
            self.data.get("age_unit") if self.is_bound else self.initial.get("age_unit")
        )
        if age_units == "Weeks":
            self.fields["age"].widget = unsigned_number_input(0)
            if not self.is_bound and self.initial.get("age") is not None:
                self.initial["age"] = number(Decimal(self.initial["age"]), 0)
        self.fields["breed"].widget = forms.TextInput(
            attrs={
                "data-chip-input": "breed",
                "data-chip-suggestions": json.dumps(BREEDS),
            }
        )
        self.fields[
            "breed"
        ].help_text = "Choose multiple breed suggestions or enter custom values separated by commas."
        self.fields["coat_pattern"].widget = forms.TextInput(
            attrs={
                "data-chip-input": "pattern",
                "data-chip-suggestions": json.dumps(PATTERNS),
            }
        )
        self.fields[
            "coat_pattern"
        ].help_text = "Choose multiple patterns or add your own, separated by commas."
        self.fields["kennel_location"].label = "Kennel location"
        self.fields["kennel_id"].label = "Kennel / Room / Unit ID"
        self.fields["foster_caregiver"].label = "Foster name"
        self.fields["foster_email"].label = "Foster email address"
        self.fields["litter_dob"].label = "Estimated date of birth"
        self.fields["litter_weaning_date"].label = "Estimated weaning date"
        self.fields["intake_location"].label = "Intake location (strays only)"
        self.fields["has_microchip"].label = "Has Microchip"
        self.fields["microchip"].label = "Microchip ID"
        if not self.is_bound:
            self.initial["color"] = [
                s.strip() for s in (self.instance.color or "").split(",") if s.strip()
            ]
        self.fields[
            "weight"
        ].help_text = "Enter kilograms with up to three decimal places (0.001 kg = 1 g)."
        self.fields[
            "height"
        ].help_text = "Enter centimeters with one decimal place (0.1 cm = 1 mm)."
        value = lambda name: (
            self.data.get(name, "")
            if self.is_bound
            else self.initial.get(name, getattr(self.instance, name, ""))
        )
        conditions = {
            "intake_location": value("intake_type") == "Stray",
            "previous_owner": value("intake_type") == "Owner Surrender",
            "kennel_location": value("held_at") == "Kennel",
            "kennel_id": value("held_at") == "Kennel",
            "foster_caregiver": value("held_at") == "Foster Home",
            "foster_phone": value("held_at") == "Foster Home",
            "foster_email": value("held_at") == "Foster Home",
            "microchip": forms.BooleanField(required=False).clean(
                value("has_microchip")
            ),
            "litter_size": value("spay_status") == "Nursing",
            "litter_dob": value("spay_status") == "Nursing",
            "litter_weaning_date": value("spay_status") == "Nursing",
            "leash_skills": value("species") in ("Dog", "Cat"),
        }
        for name, active in conditions.items():
            self.fields[name].required = False
            self.fields[name].disabled = not active
        self.fields["intake_location"].required = conditions["intake_location"]
        self.fields["microchip"].required = conditions["microchip"]
        for name in (
            "kennel_location",
            "kennel_id",
            "foster_phone",
            "foster_email",
            "litter_size",
        ):
            self.fields[name].required = conditions[name]
        self.order_fields(
            [
                "name",
                "species",
                "breed",
                "age",
                "age_unit",
                "sex",
                "intake_date",
                "intake_type",
                "previous_owner",
                "intake_location",
                "has_microchip",
                "microchip",
                "held_at",
                "kennel_location",
                "kennel_id",
                "foster_caregiver",
                "foster_phone",
                "foster_email",
                "placed_date",
                "expected_stay",
                "transfer_date",
                "color",
                "coat_pattern",
                "coat_type",
                "coat_length",
                "weight",
                "height",
                "medical_conditions",
                "medications",
                "vaccination_status",
                "heartworm_status",
                "fleas_status",
                "spay_status",
                "litter_size",
                "litter_dob",
                "litter_weaning_date",
                "temperament",
                "good_with",
                "energy_level",
                "house_trained",
                "leash_skills",
                "behavior_notes",
                "public_description",
                "general_notes",
                "status",
                "is_archived",
            ]
        )
        self.was_deceased = self.instance.status == "Deceased"
        self.placement_groups = [
            {
                "key": "kennel",
                "title": "Kennel information",
                "active": value("held_at") == "Kennel",
                "fields": [self[name] for name in ("kennel_location", "kennel_id")],
            },
            {
                "key": "foster",
                "title": "Foster contact information",
                "active": value("held_at") == "Foster Home",
                "fields": [
                    self[name]
                    for name in ("foster_caregiver", "foster_phone", "foster_email")
                ],
            },
        ]
        self.litter_group = {
            "key": "litter",
            "title": "Litter information",
            "active": value("spay_status") == "Nursing",
            "fields": [
                self[name]
                for name in ("litter_size", "litter_dob", "litter_weaning_date")
            ],
        }
        self.context_field_names = {
            "placed_date",
            "kennel_location",
            "kennel_id",
            "foster_caregiver",
            "foster_phone",
            "foster_email",
            "litter_size",
            "litter_dob",
            "litter_weaning_date",
        }
        if self.instance.status == "Deceased":
            self.fields["status"].disabled = True
            self.fields["status"].help_text = "This confirmed status is permanent."
        if self.instance.pk and self.instance.photos.count() >= BANK_LIMIT:
            self.fields["photos"].widget.attrs.update(
                {
                    "disabled": True,
                    "aria-disabled": "true",
                    "data-photo-limit-reached": "true",
                }
            )

    def clean(self):
        cleaned = super().clean()
        age = cleaned.get("age")
        if (
            cleaned.get("age_unit") == "Weeks"
            and age is not None
            and age != age.to_integral_value()
        ):
            self.add_error("age", "Enter a whole number of weeks.")
        for kind in ("weight", "height"):
            source = cleaned.get(kind + "_source")
            inputs = ("weight_lb", "weight_oz") if kind == "weight" else ("height_in",)
            if source == "imperial" and not any(name in self.errors for name in inputs):
                if kind == "weight":
                    pounds, ounces = cleaned.get("weight_lb"), cleaned.get("weight_oz")
                    value = (
                        None
                        if pounds is None and ounces is None
                        else rounded(
                            (Decimal(pounds or 0) * 16 + (ounces or 0)) * KG_PER_OZ, 3
                        )
                    )
                else:
                    inches = cleaned.get("height_in")
                    value = None if inches is None else rounded(inches * CM_PER_IN, 1)
                try:
                    cleaned[kind] = self.fields[kind].clean(value)
                except forms.ValidationError as exc:
                    self.add_error(kind, exc)
        if not cleaned.get("has_microchip"):
            cleaned["microchip"] = ""
        if cleaned.get("status") == "Deceased" and not self.was_deceased:
            if not cleaned.get("deceased_reason", "").strip():
                self.add_error(
                    "deceased_reason",
                    "Enter a reason for recording this animal as deceased.",
                )
            if not cleaned.get("deceased_confirm"):
                self.add_error(
                    "deceased_confirm",
                    "Confirm that you understand this status is permanent.",
                )
            if not self.user or not self.user.check_password(
                cleaned.get("deceased_password", "")
            ):
                self.add_error(
                    "deceased_password", "Enter your correct current password."
                )
        return cleaned

    class Meta:
        model = Animal
        exclude = ("animal_id", "created_at", "updated_at")
        widgets = {
            field: forms.Textarea(attrs={"rows": 3})
            for field in (
                "medical_conditions",
                "medications",
                "behavior_notes",
                "previous_owner",
                "public_description",
                "general_notes",
            )
        }
        widgets.update(
            {
                field: forms.DateInput(attrs={"type": "date"})
                for field in (
                    "intake_date",
                    "placed_date",
                    "transfer_date",
                    "litter_dob",
                    "litter_weaning_date",
                )
            }
        )

    def clean_temperament(self):
        return ", ".join(self.cleaned_data["temperament"])

    def clean_good_with(self):
        return ", ".join(self.cleaned_data["good_with"])

    def clean_color(self):
        return ", ".join(self.cleaned_data["color"])

    def clean_foster_phone(self):
        return format_phone(self.cleaned_data["foster_phone"])

    def clean_photos(self):
        photos = self.cleaned_data.get("photos", [])
        for photo in photos:
            if photo.size > settings.MAX_PHOTO_SIZE_MB * 1024 * 1024:
                raise forms.ValidationError(
                    f"{photo.name} is larger than {settings.MAX_PHOTO_SIZE_MB} MiB."
                )
            validate_photo_upload(photo)
        return photos


class SubmissionForm(forms.ModelForm):
    temperament = forms.MultipleChoiceField(
        required=False,
        choices=[(v, v) for v in TEMPERAMENTS],
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checkbox-grid"}),
    )
    good_with = forms.MultipleChoiceField(
        required=False,
        choices=[(v, v) for v in GOOD_WITH],
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checkbox-grid"}),
    )
    photos = MultipleFileField(
        required=False,
        help_text=f"Up to 20 JPG, PNG, HEIC, or HEIF files, {settings.MAX_PHOTO_SIZE_MB} MiB each.",
    )

    def __init__(self, *args, duplicates_omitted=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.duplicates_omitted = duplicates_omitted

    class Meta:
        model = Submission
        fields = ("observations", "temperament", "good_with", "energy_level", "notes")
        widgets = {
            "observations": forms.Textarea(attrs={"rows": 6}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_photos(self):
        photos = self.cleaned_data.get("photos", [])
        if len(photos) > 20:
            raise forms.ValidationError(
                "A submission can contain no more than 20 photos."
            )
        for photo in photos:
            if photo.size > settings.MAX_PHOTO_SIZE_MB * 1024 * 1024:
                raise forms.ValidationError(
                    f"{photo.name} is larger than {settings.MAX_PHOTO_SIZE_MB} MiB."
                )
            validate_photo_upload(photo)
        return photos

    def clean(self):
        cleaned = super().clean()
        for name in ("temperament", "good_with"):
            if name in cleaned:
                cleaned[name] = ", ".join(cleaned[name])
        if not any(
            cleaned.get(x)
            for x in (
                "observations",
                "temperament",
                "good_with",
                "energy_level",
                "notes",
            )
        ) and not cleaned.get("photos") and not self.duplicates_omitted:
            raise forms.ValidationError("Add an observation, behavior, note, or photo.")
        return cleaned


class VolunteerHourForm(forms.ModelForm):
    hours = unsigned_decimal_field(
        VolunteerHour,
        "hours",
        2,
        max_value=VolunteerHour.MAX_HOURS,
        help_text=f"Enter 0 to {VolunteerHour.MAX_HOURS} hours.",
    )

    class Meta:
        model = VolunteerHour
        fields = ("activity_date", "hours", "activity_type", "notes")
        widgets = {"activity_date": forms.DateInput(attrs={"type": "date"})}


class OrganizationForm(forms.ModelForm):
    logo_upload = forms.FileField(
        required=False,
        label="Logo",
        help_text=f"JPG, PNG, or static SVG (SVG up to 512 KiB), up to {settings.BRANDING_MAX_SIZE_MB} MiB. Select a square crop. Transparent areas will stay transparent.",
        widget=forms.FileInput(attrs={"accept": BRANDING_ACCEPT["logo"]}),
    )
    banner_upload = forms.FileField(
        required=False,
        label="Banner",
        help_text=f"JPG, PNG, HEIC, or HEIF, up to {settings.BRANDING_MAX_SIZE_MB} MiB. Select the visible banner crop.",
        widget=forms.FileInput(attrs={"accept": BRANDING_ACCEPT["banner"]}),
    )
    favicon_upload = forms.FileField(
        required=False,
        label="Favicon",
        help_text=f"JPG or PNG, up to {settings.BRANDING_MAX_SIZE_MB} MiB. Select a square crop. The logo or default heart is used when omitted.",
        widget=forms.FileInput(attrs={"accept": BRANDING_ACCEPT["favicon"]}),
    )
    logo_remove = forms.BooleanField(required=False)
    banner_remove = forms.BooleanField(required=False)
    favicon_remove = forms.BooleanField(required=False)
    logo_crop = forms.CharField(required=False, widget=forms.HiddenInput)
    banner_crop = forms.CharField(required=False, widget=forms.HiddenInput)
    favicon_crop = forms.CharField(required=False, widget=forms.HiddenInput)
    logo_pending_token = forms.UUIDField(required=False, widget=forms.HiddenInput)
    banner_pending_token = forms.UUIDField(required=False, widget=forms.HiddenInput)
    favicon_pending_token = forms.UUIDField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and self.instance:
            for kind in ("logo", "banner", "favicon"):
                self.fields[f"{kind}_crop"].initial = json.dumps(
                    getattr(self.instance, f"{kind}_crop") or {}
                )

    class Meta:
        model = Organization
        fields = ("name", "primary_color", "secondary_color")

    def _clean_upload(self, kind):
        upload = self.cleaned_data.get(f"{kind}_upload")
        if upload and isinstance(upload, UploadedFile):
            validate_branding_upload(upload, kind)
        return upload

    def clean_logo_upload(self):
        return self._clean_upload("logo")

    def clean_banner_upload(self):
        return self._clean_upload("banner")

    def clean_favicon_upload(self):
        return self._clean_upload("favicon")

    def _clean_crop(self, kind):
        raw = self.cleaned_data.get(f"{kind}_crop") or "{}"
        try:
            crop = json.loads(raw)
            if not isinstance(crop, dict):
                raise ValueError
            for key in ("x", "y", "width", "height"):
                if key in crop and not 0 <= float(crop[key]) <= 1:
                    raise ValueError
            if crop and (
                set(crop) != {"x", "y", "width", "height"}
                or float(crop["width"]) <= 0
                or float(crop["height"]) <= 0
                or float(crop["x"]) + float(crop["width"]) > 1.000001
                or float(crop["y"]) + float(crop["height"]) > 1.000001
            ):
                raise ValueError
            return crop
        except (TypeError, ValueError, json.JSONDecodeError):
            raise forms.ValidationError("Choose a valid crop area.")

    def clean_logo_crop(self):
        return self._clean_crop("logo")

    def clean_banner_crop(self):
        return self._clean_crop("banner")

    def clean_favicon_crop(self):
        return self._clean_crop("favicon")

    def clean(self):
        data = super().clean()
        for kind in ("logo", "banner", "favicon"):
            if (
                data.get(f"{kind}_upload") or data.get(f"{kind}_pending_token")
            ) and data.get(f"{kind}_remove"):
                self.add_error(
                    f"{kind}_upload",
                    "Choose a replacement or remove the existing image, not both.",
                )
            if data.get(f"{kind}_upload") and data.get(f"{kind}_pending_token"):
                self.add_error(
                    f"{kind}_upload",
                    "Send the uploaded image reference without uploading the file again.",
                )
        for key in ("primary_color", "secondary_color"):
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", data.get(key, "")):
                self.add_error(key, "Enter a six-digit hex color.")
        return data


class UserManageForm(forms.ModelForm):
    phone = PhoneField()
    password = forms.CharField(widget=forms.PasswordInput, required=False, strip=False)
    confirm_password = forms.CharField(
        widget=forms.PasswordInput, required=False, strip=False
    )
    total_volunteer_hours = forms.DecimalField(
        label="Total Hours",
        min_value=0,
        max_digits=8,
        decimal_places=2,
        required=False,
        widget=unsigned_number_input(2),
        help_text="Replaces the displayed total. Recorded activities stay unchanged. The difference is saved as a manual adjustment.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].required = not self.instance.pk
        self.fields["confirm_password"].required = not self.instance.pk or bool(
            self.data.get("password")
        )
        self.fields[
            "password"
        ].help_text = "Use at least 8 characters including a letter, a number, and a symbol. Leave blank to keep an existing password."
        if self.instance.pk:
            self.initial["total_volunteer_hours"] = self.instance.total_hours
        role = self.data.get("role") if self.is_bound else self.instance.role
        self.fields["total_volunteer_hours"].disabled = role != "Volunteer"

    class Meta:
        model = User
        fields = ("full_name", "email", "phone", "role", "is_active")

    def clean_password(self):
        password = self.cleaned_data.get("password")
        if not self.instance.pk and not password:
            raise forms.ValidationError("A password is required for a new user.")
        if password:
            validate_password(password, self.instance)
        return password

    def clean(self):
        data = super().clean()
        if (
            "password" in data
            and "confirm_password" in data
            and data["password"] != data["confirm_password"]
        ):
            self.add_error("confirm_password", "Passwords do not match.")
        return data


class AccountForm(forms.ModelForm):
    phone = PhoneField()
    current_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}), required=False, strip=False
    )
    new_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), required=False, strip=False
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), required=False, strip=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields[
            "new_password"
        ].help_text = (
            "Use at least 8 characters including a letter, a number, and a symbol."
        )

    class Meta:
        model = User
        fields = ("full_name", "email", "phone")

    def clean(self):
        data = super().clean()
        if any(
            data.get(x)
            for x in ("current_password", "new_password", "confirm_password")
        ):
            if not self.instance.check_password(data.get("current_password", "")):
                self.add_error("current_password", "Current password is incorrect.")
            if (
                "new_password" in data
                and "confirm_password" in data
                and data["new_password"] != data["confirm_password"]
            ):
                self.add_error("confirm_password", "Passwords do not match.")
            if data.get("new_password"):
                validate_password(data["new_password"], self.instance)
            else:
                self.add_error("new_password", "Enter a new password to change it.")
        return data


class SetupAccessForm(forms.Form):
    code = forms.RegexField(
        r"^[a-fA-F0-9]{64}$",
        label="Setup access code",
        min_length=64,
        max_length=64,
        widget=forms.PasswordInput(attrs={"autocomplete": "one-time-code"}),
        help_text="Copy the code from the app startup logs: docker compose logs app.",
    )

    def clean_code(self):
        return self.cleaned_data["code"].lower()


class SetupModeForm(forms.Form):
    mode = forms.ChoiceField(
        choices=[("demo", "Demo instance"), ("production", "New production instance")],
        widget=forms.RadioSelect,
    )


class FirstAdminForm(UserManageForm):
    class Meta(UserManageForm.Meta):
        fields = ("full_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("instance", User(role=User.Role.ADMIN, is_active=True))
        super().__init__(*args, **kwargs)
        self.fields.pop("total_volunteer_hours", None)
        # Email is also the sign-in username; respect that column's capacity.
        limit = User._meta.get_field("username").max_length
        self.fields["email"].validators.append(MaxLengthValidator(limit))
        self.fields["email"].widget.attrs["maxlength"] = limit
        for name in ("password", "confirm_password"):
            self.fields[name].widget.attrs["autocomplete"] = "new-password"
        self.fields[
            "password"
        ].help_text = (
            "Use at least 8 characters including a letter, a number, and a symbol."
        )


class SetupOrganizationForm(forms.Form):
    name = forms.CharField(
        label="Organization name",
        max_length=160,
        strip=True,
        widget=forms.TextInput(attrs={"autofocus": True}),
    )
