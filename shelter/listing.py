"""Shared result scope for search, pagination and profile-to-profile browsing."""

from decimal import Decimal
from django import forms
from django.db.models import Case, When, F, FloatField, CharField, Prefetch, Value
from django.db.models.functions import Lower
from .animal_options import COLORS
from .models import Animal, AnimalPhoto
from .forms import unsigned_number_input


ANIMAL_SORT_ORDERS = {
    "name_asc": (Lower("name").asc(), "id"),
    "name_desc": (Lower("name").desc(), "id"),
    "age_asc": ("age_days", "id"),
    "age_desc": ("-age_days", "id"),
    "id_asc": ("animal_id",),
    "id_desc": ("-animal_id",),
}


def animal_sort(params):
    sort = params.get("sort")
    return sort if sort in ANIMAL_SORT_ORDERS else "name_asc"


def staff_user(user):
    return user.is_authenticated and (
        user.is_superuser or user.role in {"Employee", "Administrator"}
    )


def optional_choices(values):
    return [("", "All")] + [(v, v) for v in values]


class ArchiveFilterCheckbox(forms.CheckboxInput):
    def value_from_datadict(self, data, files, name):
        return data.get(name) == "1"


class AnimalSearchForm(forms.Form):
    q = forms.CharField(
        label="Animal name or ID",
        required=False,
        widget=forms.TextInput(attrs={"data-search-picker-query": "", "autocomplete": "off"}),
    )
    species = forms.ChoiceField(
        required=False, choices=optional_choices([v for v, _ in Animal.SPECIES])
    )
    breed = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"data-search-picker-query": "", "autocomplete": "off"}),
    )
    sex = forms.ChoiceField(
        required=False, choices=optional_choices([v for v, _ in Animal.SEXES])
    )
    age_min = forms.DecimalField(
        label="Minimum age (years)",
        required=False,
        min_value=0,
        max_value=999,
        decimal_places=2,
        widget=unsigned_number_input(2),
    )
    age_max = forms.DecimalField(
        label="Maximum age (years)",
        required=False,
        min_value=0,
        max_value=999,
        decimal_places=2,
        widget=unsigned_number_input(2),
    )
    size = forms.ChoiceField(
        required=False,
        choices=optional_choices(
            ["Small", "Medium", "Large", "Extra Large", "Unknown"]
        ),
    )
    color = forms.ChoiceField(required=False, choices=optional_choices(COLORS))
    spay_status = forms.ChoiceField(
        label="Spay/neuter",
        required=False,
        choices=optional_choices([v for v, _ in Animal.SPAY]),
    )
    held_at = forms.ChoiceField(
        label="Holding location",
        required=False,
        choices=optional_choices([v for v, _ in Animal.LOCATIONS]),
    )
    status = forms.ChoiceField(
        required=False, choices=optional_choices([v for v, _ in Animal.STATUSES])
    )
    include_archived = forms.BooleanField(
        label="Include archived records",
        required=False,
        widget=ArchiveFilterCheckbox(attrs={"value": "1"}),
    )

    def __init__(self, data, user):
        super().__init__(data)
        if not user.is_authenticated:
            self.fields.pop("held_at")
            self.fields.pop("status")
            self.fields.pop("include_archived")

    def clean(self):
        data = super().clean()
        if (
            data.get("age_min") is not None
            and data.get("age_max") is not None
            and data["age_min"] > data["age_max"]
        ):
            raise forms.ValidationError("Minimum age must not exceed maximum age.")
        return data


def with_card_covers(animals):
    return animals.prefetch_related(
        Prefetch(
            "photos",
            queryset=AnimalPhoto.objects.filter(is_published=True).order_by("position", "pk")[:1],
            to_attr="card_covers",
        )
    )


def animal_results(params, user):
    form = AnimalSearchForm(params, user)
    qs = Animal.objects.all()
    if not user.is_authenticated:
        qs = qs.filter(status="Available")
    qs = qs.annotate(
        age_days=Case(
            When(age_unit="Weeks", then=F("age") * 7),
            When(age_unit="Months", then=F("age") * 30.4375),
            default=F("age") * 365.25,
            output_field=FloatField(),
        ),
        size_label=Case(
            When(weight__isnull=True, then=Value("Unknown")),
            When(species="Dog", weight__lt=Decimal("11.33980925"), then=Value("Small")),
            When(
                species="Dog", weight__lt=Decimal("27.21554220"), then=Value("Medium")
            ),
            When(species="Dog", weight__lt=Decimal("45.35923700"), then=Value("Large")),
            When(species="Dog", then=Value("Extra Large")),
            When(species="Cat", weight__lt=Decimal("3.62873896"), then=Value("Small")),
            When(species="Cat", weight__lt=Decimal("5.89670081"), then=Value("Medium")),
            When(species="Cat", then=Value("Large")),
            default=Value("Unknown"),
            output_field=CharField(),
        ),
    )
    if not form.is_valid():
        return qs.none(), form
    data = form.cleaned_data
    if not data.get("include_archived"):
        qs = qs.filter(is_archived=False)
    from django.db.models import Q

    if data.get("q"):
        qs = qs.filter(Q(name__icontains=data["q"]) | Q(animal_id__icontains=data["q"]))
    for name in ("species", "sex", "held_at", "spay_status", "status"):
        if data.get(name):
            qs = qs.filter(**{name: data[name]})
    if data.get("breed"):
        qs = qs.filter(breed__icontains=data["breed"])
    if data.get("color"):
        import re

        qs = qs.filter(
            color__iregex=r"(^|,\s*)" + re.escape(data["color"]) + r"(\s*,|$)"
        )
    if data.get("size"):
        qs = qs.filter(size_label=data["size"])
    if data.get("age_min") is not None:
        qs = qs.filter(age_days__gte=float(data["age_min"]) * 365.25)
    if data.get("age_max") is not None:
        qs = qs.filter(age_days__lte=float(data["age_max"]) * 365.25)
    return qs.order_by(*ANIMAL_SORT_ORDERS[animal_sort(params)]), form
