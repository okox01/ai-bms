"""Validation helpers shared by several schemas."""

import re

# Bangladeshi mobile numbers: 01 + operator digit 3-9 + 8 digits,
# optionally written with the country code 88 or +88 in front.
BD_PHONE_PATTERN = re.compile(r"^(?:\+?88)?(01[3-9]\d{8})$")


def strip_text(value):
    """Remove spaces at both ends of text; leave other values alone."""
    return value.strip() if isinstance(value, str) else value


def normalize_bd_phone(value: str | None) -> str | None:
    """Turn any common way of writing a Bangladeshi mobile number into +8801XXXXXXXXX."""
    if not value:
        return None
    compact = value.replace(" ", "").replace("-", "")
    match = BD_PHONE_PATTERN.match(compact)
    if match is None:
        raise ValueError("must be a valid Bangladeshi mobile number, e.g. 01712345678")
    return "+88" + match.group(1)
