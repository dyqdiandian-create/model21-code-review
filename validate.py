#!/usr/bin/env python3
"""wdd: strict review-JSON validator. Zero dependencies, no network.

Implements the JSON Schema (draft 2020-12) subset used by
review_schema.json: type, required, properties, additionalProperties,
items, enum, pattern, minLength, minimum, maximum. Unknown schema
keywords are ignored, so review_schema.json also works unchanged with a
full validator (e.g. python-jsonschema / Ajv) where available.

On top of shape validation it applies the review gates:
- confidence < 0.8 findings are listed as low_confidence (not pass-blocking
  shape errors, but they must not be reported as confirmed bugs);
- duplicate (file, line, type) findings are errors (same root cause once).
"""
import json
import os
import re
import sys

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "review_schema.json")
CONFIDENCE_GATE = 0.8


def repair_json(text):
    """Strip code fences / surrounding prose / trailing commas, then parse."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start >= 0 and end > start:
        t = t[start:end + 1]
    t = re.sub(r",\s*([}\]])", r"\1", t)
    return json.loads(t)


def _type_ok(value, type_name):
    if type_name == "object":
        return isinstance(value, dict)
    if type_name == "array":
        return isinstance(value, list)
    if type_name == "string":
        return isinstance(value, str)
    if type_name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if type_name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "null":
        return value is None
    return True


def validate(instance, schema, path="$", errors=None):
    """Validate instance against the supported schema subset. Returns errors."""
    if errors is None:
        errors = []
    expected = schema.get("type")
    if expected and not _type_ok(instance, expected):
        errors.append(f"{path}: expected type {expected}, got {type(instance).__name__}")
        return errors
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in enum {schema['enum']}")
    if isinstance(instance, str):
        if len(instance) < schema.get("minLength", 0):
            errors.append(f"{path}: string shorter than minLength {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: {instance!r} does not match pattern {schema['pattern']}")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} above maximum {schema['maximum']}")
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: missing required property '{key}'")
        props = schema.get("properties", {})
        for key, value in instance.items():
            if key in props:
                validate(value, props[key], f"{path}.{key}", errors)
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: additional property '{key}' is not allowed")
    if isinstance(instance, list) and "items" in schema:
        for i, item in enumerate(instance):
            validate(item, schema["items"], f"{path}[{i}]", errors)
    return errors


def load_schema(path=SCHEMA_PATH):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def check(text, schema=None):
    """Full gate: repair+parse, schema-validate, confidence + dedupe checks."""
    try:
        obj = repair_json(text) if isinstance(text, str) else text
    except (ValueError, TypeError) as exc:
        return {"pass": False, "errors": [f"unparseable JSON: {exc}"],
                "bugs": 0, "low_confidence": [], "duplicates": []}
    errors = validate(obj, schema or load_schema())
    bugs = obj.get("bugs", []) if isinstance(obj, dict) else []
    if not isinstance(bugs, list):
        bugs = []
    low = [b for b in bugs if isinstance(b, dict)
           and isinstance(b.get("confidence"), (int, float))
           and b["confidence"] < CONFIDENCE_GATE]
    seen, duplicates = set(), []
    for bug in bugs:
        if isinstance(bug, dict):
            key = (bug.get("file"), bug.get("line"), bug.get("type"))
            if key in seen:
                duplicates.append({"file": key[0], "line": key[1], "type": key[2]})
            seen.add(key)
    if duplicates:
        errors.append(f"duplicate findings (same file/line/type): {duplicates}")
    return {"pass": not errors, "errors": errors, "bugs": len(bugs),
            "low_confidence": low, "duplicates": duplicates}


if __name__ == "__main__":
    result = check(sys.stdin.read())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["pass"] else 1)
