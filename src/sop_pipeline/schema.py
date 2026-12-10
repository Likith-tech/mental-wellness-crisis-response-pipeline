"""Schema: load the SOP chapter JSON Schema and validate chapter JSON
against it with a small stdlib-only validator (no jsonschema dependency).

Covers the subset the schema uses: type, required, properties, items,
minLength, minItems, minimum, pattern, enum. Validation errors carry a
JSON path so the audit can point at the exact field.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .errors import BadInputError


def load_schema(schema_path: str | Path) -> dict:
    path = Path(schema_path)
    if not path.is_file():
        raise BadInputError(f"schema file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BadInputError(f"schema file is not valid JSON: {exc}") from exc


def _type_ok(value, want: str) -> bool:
    if want == "object":
        return isinstance(value, dict)
    if want == "array":
        return isinstance(value, list)
    if want == "string":
        return isinstance(value, str)
    if want == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if want == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if want == "boolean":
        return isinstance(value, bool)
    return True


def validate(data, schema: dict, path: str = "$") -> list[str]:
    """Return a list of validation error strings (empty = valid)."""
    errors: list[str] = []
    want = schema.get("type")
    if want and not _type_ok(data, want):
        errors.append(f"{path}: expected {want}, got {type(data).__name__}")
        return errors

    if want == "object":
        for field in schema.get("required", []):
            if field not in data:
                errors.append(f"{path}.{field}: missing required field")
        props = schema.get("properties", {})
        for key, value in data.items():
            if key in props:
                errors.extend(validate(value, props[key], f"{path}.{key}"))

    if want == "array":
        if len(data) < schema.get("minItems", 0):
            errors.append(
                f"{path}: needs at least {schema['minItems']} items, got {len(data)}")
        item_schema = schema.get("items")
        if item_schema:
            for i, item in enumerate(data):
                errors.extend(validate(item, item_schema, f"{path}[{i}]"))

    if want == "string":
        if "minLength" in schema and len(data) < schema["minLength"]:
            errors.append(
                f"{path}: needs at least {schema['minLength']} characters, "
                f"got {len(data)}")
        if "pattern" in schema and not re.search(schema["pattern"], data):
            errors.append(f"{path}: does not match pattern {schema['pattern']!r}")
        if "enum" in schema and data not in schema["enum"]:
            errors.append(f"{path}: {data!r} not in {schema['enum']}")

    if want == "integer" and "minimum" in schema and data < schema["minimum"]:
        errors.append(f"{path}: {data} is below minimum {schema['minimum']}")

    return errors


def is_valid(data, schema: dict) -> tuple[bool, list[str]]:
    """Convenience wrapper: (valid, errors)."""
    errors = validate(data, schema)
    return (not errors, errors)
