from django import template
from shelter.measurements import display_measurement

register = template.Library()


@register.simple_tag
def measurement_value(animal, kind, units):
    return display_measurement(animal, kind, units)
