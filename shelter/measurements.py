"""Decimal conversions; stored animal measurements are always kilograms/cm."""

from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from django.conf import settings

UNITS = ("imperial", "metric")
COOKIE_NAME = "tailtrails_units"
KG_PER_OZ = Decimal("0.028349523125")
CM_PER_IN = Decimal("2.54")


def preferred_units(request):
    for value in (request.GET.get("units"), request.COOKIES.get(COOKIE_NAME)):
        if value in UNITS:
            return value
    return settings.DEFAULT_MEASUREMENT_UNITS


def rounded(value, places):
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def number(value, places=None, fixed=False):
    if places is not None:
        value = rounded(value, places)
    text = format(value, "f")
    return text if fixed else (text.rstrip("0").rstrip(".") if "." in text else text)


def weight_parts(kg, places=1):
    total = kg / KG_PER_OZ
    pounds = (total / 16).to_integral_value(rounding=ROUND_FLOOR)
    ounces = rounded(total - pounds * 16, places)
    if ounces >= 16:
        pounds += 1
        ounces = Decimal(0)
    return str(int(pounds)), number(ounces, places, fixed=True)


def display_measurement(animal, kind, units):
    value = getattr(animal, kind)
    if value is None:
        return {"text": "Not provided", "note": ""}
    if units == "metric":
        return {
            "text": f"{number(value)} {'kg' if kind == 'weight' else 'cm'}",
            "note": "",
        }
    metric_source = getattr(animal, kind + "_input_unit") == "metric"
    places = 6 if metric_source else 1
    if kind == "weight":
        pounds, ounces = weight_parts(value, places)
        text = f"{pounds} lb {ounces} oz"
    else:
        text = f"{number(value / CM_PER_IN, places, fixed=not metric_source)} in"
    return {
        "text": text,
        "note": f"Converted from {number(value)} {'kg' if kind == 'weight' else 'cm'}."
        if metric_source
        else "",
    }
