from django import template
from shelter.measurements import display_measurement

register = template.Library()


@register.inclusion_tag("_measurement_value.html")
def measurement_value(animal, kind, units):
    return display_measurement(animal, kind, units)
