# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Validation of custom field values by field type."""

import datetime
import uuid
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

MAX_TEXT = 255
MAX_PARAGRAPH = 32_000


def _option_ids(field):
    return {str(o.get("id")) for o in field.options or [] if isinstance(o, dict)}


def validate_value(field, value):
    """Return the cleaned value, or raise ValueError. None / "" / [] clears the field."""
    if value in (None, "", []):
        return None
    t = field.field_type
    if t == "text":
        value = str(value).strip()
        if len(value) > MAX_TEXT:
            raise ValueError(f"{field.name}: at most {MAX_TEXT} characters.")
        return value
    if t == "paragraph":
        value = str(value)
        if len(value) > MAX_PARAGRAPH:
            raise ValueError(f"{field.name}: text is too long.")
        return value
    if t == "number":
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ValueError(f"{field.name}: enter a number.")
        if not number.is_finite():
            raise ValueError(f"{field.name}: enter a number.")
        return float(number)
    if t == "checkbox":
        if isinstance(value, bool):
            return value
        if str(value).lower() in ("true", "1", "yes"):
            return True
        if str(value).lower() in ("false", "0", "no"):
            return False
        raise ValueError(f"{field.name}: must be true or false.")
    if t == "date":
        try:
            return datetime.date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            raise ValueError(f"{field.name}: enter a date as YYYY-MM-DD.")
    if t == "url":
        value = str(value).strip()
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or len(value) > 2048:
            raise ValueError(f"{field.name}: enter an http(s) link.")
        return value
    if t == "user":
        try:
            return str(uuid.UUID(str(value)))
        except ValueError:
            raise ValueError(f"{field.name}: unknown person.")
    if t == "select":
        if str(value) not in _option_ids(field):
            raise ValueError(f"{field.name}: pick one of the options.")
        return str(value)
    if t == "multi_select":
        values = value if isinstance(value, list) else [value]
        allowed = _option_ids(field)
        cleaned = []
        for v in values:
            if str(v) not in allowed:
                raise ValueError(f"{field.name}: pick from the options.")
            if str(v) not in cleaned:
                cleaned.append(str(v))
        return cleaned
    raise ValueError(f"{field.name}: unsupported field type.")
