"""Local, non-authoritative glossary used to explain the analytical domain."""
from __future__ import annotations

from typing import Any

from .domain import semantic_catalog


GLOSSARY_VERSION = "manufacturing_glossary_v1"
TERMS = {
    "production_loss": {
        "en": "Completed products whose final status is NOK.",
        "es": "Productos completados cuyo estado final es NOK.",
        "aliases": ["scrap", "losses", "mermas", "perdidas", "defects"],
        "limitation": "A production loss may not have an attributed defect code.",
    },
    "rework_rate": {
        "en": "Share of step instances with more than one recorded attempt.",
        "es": "Proporcion de instancias de paso con mas de un intento registrado.",
        "aliases": ["retry", "repeated attempt", "retrabajo", "reintento"],
        "limitation": "A retry is a signal, not proof of a formal rework order.",
    },
    "cycle_time": {
        "en": "Duration of the latest valid operational step attempt.",
        "es": "Duracion del ultimo intento operativo valido de un paso.",
        "aliases": ["duration", "slow cycle", "tiempo de ciclo", "duracion"],
        "limitation": "Extreme invalid durations are excluded from operational baselines.",
    },
    "shift_fulfillment": {
        "en": "Observed output relative to expected output for a production shift.",
        "es": "Produccion observada respecto a la esperada para un turno.",
        "aliases": ["shift performance", "output", "rendimiento de turno", "cumplimiento"],
        "limitation": "Scheduled-only shifts are excluded.",
    },
}


def local_glossary(language: str = "en") -> dict[str, Any]:
    selected = language if language in {"en", "es"} else "en"
    return {
        "contractVersion": GLOSSARY_VERSION,
        "language": selected,
        "terms": {
            key: {
                "definition": value[selected],
                "aliases": value["aliases"],
                "limitation": value["limitation"],
            }
            for key, value in TERMS.items()
        },
        "semanticCatalog": semantic_catalog(),
        "notice": (
            "Definitions support interpretation; numerical answers come only from approved read-only tools."
            if selected == "en" else
            "Las definiciones ayudan a interpretar; los valores numericos proceden solo de herramientas de lectura aprobadas."
        ),
    }
