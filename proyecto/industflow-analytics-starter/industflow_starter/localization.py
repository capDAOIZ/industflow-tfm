"""Presentation-only localization helpers that preserve source evidence."""
from __future__ import annotations

import hashlib
import re
from typing import Any


STEP_PHRASES = {
    "Vložení nádrže": {
        "en": "Tank insertion",
        "es": "Inserción del depósito",
    },
    "Kontrola pohledových ploch": {
        "en": "Visual surface inspection",
        "es": "Inspección visual de superficies",
    },
    "Nádrž postavit hrdlem vzhůru pod kameru": {
        "en": "Position tank neck-up under camera",
        "es": "Colocar el depósito con la boca hacia arriba bajo la cámara",
    },
    "Utažení šroubů krytu": {
        "en": "Cover screw tightening",
        "es": "Apriete de tornillos de la cubierta",
    },
    "Na sensor DEF nádrže nasadit PE pytel se stahovacími šňůrkami.": {
        "en": "Fit drawstring PE bag onto DEF tank sensor",
        "es": "Colocar bolsa de PE con cordón en el sensor del depósito DEF",
    },
}

SOURCE_LANGUAGE_MARKERS = re.compile(
    r"[ěščřžýáíéůúťďňó]|"
    r"\b(vložení|nádrže|kontrola|utažení|šroubů|krytu|nasadit|pytel|hrdlem|vzhůru)\b",
    re.IGNORECASE,
)


def localize_step_name(value: Any, language: str = "en") -> str | None:
    """Return a readable label while leaving the supplied source value untouched."""
    if value in (None, ""):
        return None
    original = str(value).strip()
    target = language if language in {"en", "es"} else "en"
    for phrase, labels in STEP_PHRASES.items():
        if original.startswith(phrase):
            suffix = original[len(phrase):].strip()
            return f"{labels[target]} {suffix}".strip()
    if SOURCE_LANGUAGE_MARKERS.search(original):
        codes = " ".join(re.findall(r"\b\d[\dA-Za-z._/-]*\b", original))
        base = "Production operation" if target == "en" else "Operación de producción"
        stable_reference = f"ref {hashlib.sha1(original.encode('utf-8')).hexdigest()[:6].upper()}"
        reference = f"{codes} · {stable_reference}" if codes else stable_reference
        return f"{base} {reference}".strip()
    return original


def present_tool_rows(rows: list[dict[str, Any]], language: str = "en") -> list[dict[str, Any]]:
    """Create localized presentation rows without modifying analytical evidence."""
    presented = []
    for row in rows:
        item = dict(row)
        if "stepName" in item:
            item["stepName"] = localize_step_name(item["stepName"], language)
        key = item.get("key")
        if isinstance(key, dict) and "step" in key:
            item["key"] = {**key, "step": localize_step_name(key["step"], language)}
        presented.append(item)
    return presented
