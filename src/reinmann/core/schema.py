"""
schema.py — minimal JSON Schema dogrulayici (stdlib only).

NEDEN VARSAYILDI
    pydantic/jsonschema bagimliligi cekirdek katmana sokulmaz; cekirdek
    yalnizca stdlib ile ayakta kalmalidir (bkz. pyproject: `core` grubu).
    Bu modul spec/llm_contract.json'daki sema bicimini dogrular.

KAPSAM (bilerek dar)
    Desteklenen: type, required, properties, items, enum,
                 minLength, minItems, pattern, minimum, maximum,
                 additionalProperties
    Desteklenmeyen: $ref, allOf/anyOf/oneOf/not, format, definitions
    Desteklenmeyen bir anahtar gorulurse HATA degil, UYARI doner ve dogrulama
    devam eder. Boylece yeni sema alanlari sessizce reddedilmez.

    `additionalProperties` YOKSA bilinmeyen alanlar KABUL edilir ama
    `warn` listesine yazilir (spec/llm_contract.json: "bilinmeyen alanlar
    kayit altina alinir"). `additionalProperties: false` ise REDDEDILIR.

ONEMLI
    Eksik alan veya yanlis tip bulunursa HATA doner. Varsayilan deger
    DOLDURULMAZ. Kurall: spec/llm_contract.json -> schema_validation.on_missing_field
"""
from __future__ import annotations

import re
from typing import Any

__all__ = ["validate", "SchemaWarning"]

UNSUPPORTED = {"$ref", "allOf", "anyOf", "oneOf", "not", "patternProperties",
               "patternProperties", "definitions", "$schema"}

_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "number": (int, float),
    "integer": (int,),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
    "null": (type(None),),
}


class SchemaWarning(list):
    """Desteklenmeyen anahtarlar. Ayri tur; dogrulamayi durdurmaz."""


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "boolean":
        return isinstance(value, bool)
    if expected in ("number", "integer") and isinstance(value, bool):
        return False          # bool, sayi degildir (Python tuzagi)
    py = _TYPES.get(expected)
    return isinstance(value, py) if py else True


def validate(data: Any, schema: dict,
             path: str = "$", warn: SchemaWarning | None = None) -> list[str]:
    """Semayi dogrular. Hata mesajlari listesi doner; bos ise gecerli.

    Ornek sema:
        {"type": "object",
         "required": ["a", "b"],
         "properties": {"a": {"type": "string"},
                        "b": {"type": "array", "items": {"type": "string"}}}}
    """
    warn = warn if warn is not None else SchemaWarning()
    errors: list[str] = []

    if not isinstance(schema, dict):
        return errors

    for key in schema:
        if key in UNSUPPORTED and key not in warn:
            warn.append(key)

    expected = schema.get("type")
    if expected:
        types = expected if isinstance(expected, list) else [expected]
        if not any(_type_ok(data, t) for t in types):
            errors.append(
                f"{path}: tip {type(data).__name__}, beklenen {expected}")
            return errors            # alt semaya inmenin anlami yok

    if "enum" in schema and isinstance(schema["enum"], list):
        if data not in schema["enum"]:
            errors.append(f"{path}: {data!r} enum'da degil {schema['enum']}")

    if isinstance(data, str):
        min_len = schema.get("minLength")
        if isinstance(min_len, int) and len(data) < min_len:
            errors.append(f"{path}: uzunluk {len(data)} < minLength {min_len}")
        pattern = schema.get("pattern")
        if isinstance(pattern, str):
            try:
                if re.search(pattern, data) is None:
                    errors.append(f"{path}: pattern uymadi {pattern!r}")
            except re.error:
                if f"gecersiz pattern: {pattern!r}" not in warn:
                    warn.append(f"gecersiz pattern: {pattern!r}")

    if isinstance(data, (int, float)) and not isinstance(data, bool):
        minimum = schema.get("minimum")
        if isinstance(minimum, (int, float)) and data < minimum:
            errors.append(f"{path}: {data} < minimum {minimum}")
        maximum = schema.get("maximum")
        if isinstance(maximum, (int, float)) and data > maximum:
            errors.append(f"{path}: {data} > maximum {maximum}")

    if isinstance(data, dict):
        for key in schema.get("required", []):
            if key not in data:
                errors.append(f"{path}.{key}: zorunlu alan eksik")
        props = schema.get("properties", {})
        extra = [k for k in data if k not in props] if props else []
        additional = schema.get("additionalProperties")
        if additional is False and extra:
            errors.append(f"{path}: bilinmeyen alanlar {sorted(extra)}")
        elif isinstance(additional, dict):
            for key in extra:
                errors.extend(validate(data[key], additional,
                                       f"{path}.{key}", warn))
        elif extra:
            # spec/llm_contract.json: ek alanlar serbest, ama KAYIT ALTINA alinir.
            for key in extra:
                note = f"{path}.{key}: bilinmeyen alan (kabul edildi)"
                if note not in warn:
                    warn.append(note)
        for key, sub in props.items():
            if key in data and isinstance(sub, dict):
                errors.extend(validate(data[key], sub, f"{path}.{key}", warn))

    elif isinstance(data, list):
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and len(data) < min_items:
            errors.append(f"{path}: eleman {len(data)} < minItems {min_items}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(data):
                errors.extend(validate(item, item_schema, f"{path}[{i}]", warn))

    return errors
