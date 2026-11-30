import re
from django.core.exceptions import ValidationError


def ten_digit_phone(value):
    if not re.fullmatch(r"[0-9]{10}", value):
        raise ValidationError("Enter exactly 10 digits, without spaces or punctuation.")


class PasswordCompositionValidator:
    def validate(self, password, user=None):
        if not (
            any(c.isalpha() for c in password)
            and any(c.isdigit() for c in password)
            and any(not c.isalnum() and not c.isspace() for c in password)
        ):
            raise ValidationError(
                "Use at least one letter, one number, and one symbol.",
                code="password_composition",
            )

    def get_help_text(self):
        return "Use at least one letter, one number, and one symbol."
