"""Non-technical presentation contracts built from auditable source documents."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.database import Database

from .observer import _jsonable
from .localization import localize_step_name


FINDING_LABELS = {
    "en": {
        "loss_concentration": "Concentrated production losses",
        "low_shift_fulfillment": "Low shift performance",
        "step_failure_concentration": "Concentrated step failures",
        "high_rework_signal": "High repeated-work signal",
        "cycle_time_long_tail": "Unstable cycle time",
        "possible_operator_support_opportunity": "Possible support opportunity",
        "station_context_issue": "Station-wide workforce context",
        "shift_context_issue": "Shift-wide workforce context",
        "intervention_improvement": "Improvement after support intervention",
        "intervention_needs_follow_up": "Support intervention needs follow-up",
    },
    "es": {
        "loss_concentration": "Pérdidas de producción concentradas",
        "low_shift_fulfillment": "Bajo rendimiento del turno",
        "step_failure_concentration": "Fallos concentrados en una operación",
        "high_rework_signal": "Señal elevada de trabajo repetido",
        "cycle_time_long_tail": "Tiempo de ciclo inestable",
        "possible_operator_support_opportunity": "Posible oportunidad de apoyo",
        "station_context_issue": "Contexto general de estación",
        "shift_context_issue": "Contexto general de turno",
        "intervention_improvement": "Mejora tras intervención de apoyo",
        "intervention_needs_follow_up": "Intervención de apoyo pendiente de seguimiento",
    },
}

SEVERITY_LABELS = {
    "en": {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"},
    "es": {"critical": "Crítica", "high": "Alta", "medium": "Media", "low": "Baja"},
}

LIMITATION_TRANSLATIONS = {
    "A repeated attempt is a rework signal, not proof of a formal rework order.":
        "Un intento repetido indica posible retrabajo, pero no demuestra una orden formal.",
    "Defect-code ranking includes UNATTRIBUTED NOK products.":
        "El ranking incluye productos defectuosos sin código de defecto asignado.",
    "Dynamic MongoDB queries are disabled; only registered tools were executed.":
        "Las consultas MongoDB dinámicas están desactivadas; solo se ejecutaron herramientas aprobadas.",
    "Evidence windows may overlap the report period without being exclusive to it.":
        "Los periodos de evidencia pueden solaparse con el periodo del informe.",
    "High tail ratio is a signal to investigate, not a demonstrated cause.":
        "La variabilidad elevada es una señal para investigar, no una causa demostrada.",
    "Recommendations require operational validation and are not automatic decisions.":
        "Las recomendaciones requieren validación operativa y no son decisiones automáticas.",
    "Scheduled-only shifts are excluded.":
        "Se excluyen los turnos únicamente planificados.",
    "Workforce context signals identify conditions worth investigating; they do not measure individual capability or prove causality.":
        "Las señales de contexto identifican condiciones que conviene investigar; no miden la capacidad individual ni demuestran causalidad.",
    "Global operator rankings are intentionally unavailable.":
        "Los rankings globales de operadores no están disponibles deliberadamente.",
}


def _language(language: str) -> str:
    return language if language in {"en", "es"} else "en"


def _metric(label_en: str, label_es: str, value: Any, unit: str | None = None) -> dict[str, Any]:
    return {"label": {"en": label_en, "es": label_es}, "value": value, "unit": unit}


def _format_metrics(finding: dict[str, Any], language: str) -> list[dict[str, Any]]:
    row = finding.get("evidence", {}).get("row", {})
    keys = {
        "lossCount": ("Products lost", "Productos perdidos", "products"),
        "shareOfLoss": ("Share of losses", "Proporción de pérdidas", "percent"),
        "expectedCreatingOutput": ("Expected production", "Producción esperada", "products"),
        "created": ("Actual production", "Producción real", "products"),
        "creatingFulfillment": ("Production target achieved", "Objetivo de producción alcanzado", "percent"),
        "expectedPackingOutput": ("Expected finished output", "Producción final esperada", "products"),
        "finished": ("Actual finished output", "Producción final real", "products"),
        "packingFulfillment": ("Finished-output target achieved", "Objetivo de producción final alcanzado", "percent"),
        "downtimeMinutes": ("Downtime", "Tiempo de parada", "minutes"),
        "failedSteps": ("Failed operations", "Operaciones fallidas", "operations"),
        "steps": ("Operations observed", "Operaciones observadas", "operations"),
        "retriedSteps": ("Repeated operations", "Operaciones repetidas", "operations"),
        "reworkRate": ("Repeated-work rate", "Tasa de trabajo repetido", "percent"),
        "samples": ("Operations observed", "Operaciones observadas", "operations"),
        "avgSec": ("Average cycle time", "Tiempo de ciclo medio", "seconds"),
        "p50Sec": ("Typical cycle time", "Tiempo de ciclo habitual", "seconds"),
        "p95Sec": ("Slow-cycle threshold", "Umbral de ciclos lentos", "seconds"),
        "tailRatio": ("Variability ratio", "Relación de variabilidad", "ratio"),
        "shiftNumber": ("Shift", "Turno", None),
        "contextSamples": ("Comparable operations", "Operaciones comparables", "operations"),
        "operatorCount": ("Comparable operators", "Operadores comparables", None),
        "retryDelta": ("Retry-rate difference", "Diferencia de reintentos", "percent"),
        "failureDelta": ("Failure-rate difference", "Diferencia de fallos", "percent"),
        "cycleRatio": ("Cycle-time ratio", "Relación de tiempo de ciclo", "ratio"),
    }
    metrics = []
    for key, (en, es, unit) in keys.items():
        if key not in row:
            continue
        value = row[key]
        if unit == "percent":
            value = round(float(value) * 100, 1)
        elif isinstance(value, float):
            value = round(value, 2)
        metrics.append({
            "key": key,
            "label": en if language == "en" else es,
            "value": value,
            "unit": unit,
        })
    return metrics


def _finding_explanation(finding: dict[str, Any], language: str) -> str:
    kind = finding.get("finding_type")
    row = finding.get("evidence", {}).get("row", {})
    subject = finding.get("subject")
    if kind == "low_shift_fulfillment":
        achieved = round(float(row.get("creatingFulfillment", 0)) * 100, 1)
        gap = max(0, int(row.get("expectedCreatingOutput", 0)) - int(row.get("created", 0)))
        return (
            f"Shift {row.get('shiftNumber', '?')} achieved {achieved}% of its production target, "
            f"leaving a gap of {gap} products."
            if language == "en" else
            f"El turno {row.get('shiftNumber', '?')} alcanzó el {achieved}% de su objetivo de "
            f"producción, con una diferencia de {gap} productos."
        )
    if kind == "loss_concentration":
        share = round(float(row.get("shareOfLoss", 0)) * 100, 1)
        return (
            f"{subject} represents {share}% of the observed completed defective products."
            if language == "en" else
            f"{subject} representa el {share}% de los productos defectuosos terminados observados."
        )
    if kind == "step_failure_concentration":
        failures = int(row.get("failedSteps", 0))
        return (
            f"The affected operation group contains {failures} completed failed operations."
            if language == "en" else
            f"El grupo de operaciones afectado contiene {failures} operaciones fallidas terminadas."
        )
    if kind == "high_rework_signal":
        rate = round(float(row.get("reworkRate", 0)) * 100, 1)
        return (
            f"Repeated attempts occurred in {rate}% of {row.get('steps', 0)} observed operations."
            if language == "en" else
            f"Se detectaron intentos repetidos en el {rate}% de {row.get('steps', 0)} operaciones observadas."
        )
    if kind == "cycle_time_long_tail":
        ratio = round(float(row.get("tailRatio", 0)), 1)
        return (
            f"Slow operations take up to {ratio} times longer than the typical cycle across "
            f"{row.get('samples', 0)} observations."
            if language == "en" else
            f"Las operaciones lentas tardan hasta {ratio} veces más que el ciclo habitual en "
            f"{row.get('samples', 0)} observaciones."
        )
    if kind in {"possible_operator_support_opportunity", "station_context_issue", "shift_context_issue"}:
        classification = row.get("classification", "workforce_context")
        return (
            f"A {classification.replace('_', ' ')} signal was detected across "
            f"{row.get('samples', 0)} comparable synthetic operations. It requires operational validation."
            if language == "en" else
            f"Se detectó una señal de tipo {classification.replace('_', ' ')} en "
            f"{row.get('samples', 0)} operaciones sintéticas comparables. Requiere validación operativa."
        )
    if kind in {"intervention_improvement", "intervention_needs_follow_up"}:
        return (
            f"The comparable before-after outcome is {row.get('outcome', 'unknown')}; this does not prove causality."
            if language == "en" else
            f"El resultado comparable antes-después es {row.get('outcome', 'desconocido')}; esto no demuestra causalidad."
        )
    return finding.get("summary", "")


def _entity(db: Database, collection: str, value: Any) -> dict[str, Any] | None:
    if not value:
        return None
    raw = str(value)
    query = {"_id": ObjectId(raw)} if ObjectId.is_valid(raw) else {"_id": value}
    document = db[collection].find_one(query)
    name = None
    if document:
        name = next(
            (document.get(key) for key in ("name", "title", "code", "number") if document.get(key)),
            None,
        )
    return {"id": raw, "name": str(name) if name is not None else None}


def present_finding(db: Database, finding: dict[str, Any], language: str = "en") -> dict[str, Any]:
    language = _language(language)
    kind = finding.get("finding_type", "unknown")
    subject = finding.get("subject")
    subject_dict = subject if isinstance(subject, dict) else {}
    row = finding.get("evidence", {}).get("row", {})
    line_id = subject_dict.get("lineId") or row.get("lineId")
    key = row.get("key") if isinstance(row.get("key"), dict) else {}
    station_id = subject_dict.get("station") or key.get("station")
    step = subject_dict.get("step") or key.get("step")
    priority = round(float(finding.get("priority", 0)) * 100)
    return {
        "contractVersion": "finding_presentation_v1",
        "language": language,
        "title": FINDING_LABELS[language].get(kind, finding.get("title", kind)),
        "explanation": _finding_explanation(finding, language),
        "status": {
            "code": finding.get("status", "open"),
            "label": (
                {"open": "Open", "closed": "Closed"}.get(finding.get("status", "open"), finding.get("status", "open"))
                if language == "en" else
                {"open": "Abierto", "closed": "Cerrado"}.get(finding.get("status", "open"), finding.get("status", "open"))
            ),
        },
        "severity": {
            "code": finding.get("severity", "low"),
            "label": SEVERITY_LABELS[language].get(finding.get("severity", "low"), "Low"),
        },
        "priority": {
            "score": priority,
            "maximum": 100,
            "label": "Priority score" if language == "en" else "Puntuación de prioridad",
            "explanation": (
                "Investigation priority based on estimated impact, confidence, and novelty or repetition. "
                "It is not a production percentage."
                if language == "en" else
                "Prioridad de investigación basada en impacto estimado, confianza y novedad o repetición. "
                "No es un porcentaje de producción."
            ),
        },
        "metrics": _format_metrics(finding, language),
        "location": {
            "line": _entity(db, "lines", line_id),
            "station": _entity(db, "stations", station_id),
            "step": localize_step_name(step, language),
            "shift": subject_dict.get("shiftNumber") or row.get("shiftNumber"),
        },
        "period": {
            "start": finding.get("evidence", {}).get("parameters", {}).get("start"),
            "end": finding.get("evidence", {}).get("parameters", {}).get("end"),
        },
        "history": {
            "firstDetected": finding.get("firstSeenAt"),
            "lastDetected": finding.get("lastSeenAt"),
            "timesDetected": finding.get("seenCount", 0),
        },
        "limitations": [
            LIMITATION_TRANSLATIONS.get(item, item) if language == "es" else item
            for item in finding.get("limitations", [])
        ],
    }


def present_report(report: dict[str, Any], verification: dict[str, Any], language: str = "en") -> dict[str, Any]:
    language = _language(language)
    summary = report.get("summary", {})
    finding_types = summary.get("findingTypes", {})
    type_breakdown = [
        {
            "type": kind,
            "label": FINDING_LABELS[language].get(kind, kind),
            "count": count,
        }
        for kind, count in sorted(finding_types.items(), key=lambda item: item[1], reverse=True)
    ]
    return {
        "contractVersion": "report_presentation_v1",
        "language": language,
        "title": "Operational production report" if language == "en" else "Informe operativo de producción",
        "status": report.get("status"),
        "reportType": {
            "code": report.get("reportType"),
            "label": {
                "shift": "Shift report" if language == "en" else "Informe de turno",
                "day": "Daily report" if language == "en" else "Informe diario",
                "period": "Period report" if language == "en" else "Informe de periodo",
            }.get(report.get("reportType"), report.get("reportType")),
        },
        "period": _jsonable(report.get("period", {})),
        "generatedAt": _jsonable(report.get("completedAt") or report.get("createdAt")),
        "metrics": [
            {"key": "openFindingsIncluded", "label": "Findings included" if language == "en" else "Hallazgos incluidos", "value": summary.get("openFindingsIncluded", 0)},
            {"key": "criticalFindings", "label": "Critical findings" if language == "en" else "Hallazgos críticos", "value": summary.get("criticalFindings", 0)},
            {"key": "investigationsIncluded", "label": "Investigations included" if language == "en" else "Investigaciones incluidas", "value": summary.get("investigationsIncluded", 0)},
            {"key": "recommendations", "label": "Recommendations" if language == "en" else "Recomendaciones", "value": summary.get("recommendations", 0)},
        ],
        "findingTypes": type_breakdown,
        "integrity": {
            "verified": bool(verification.get("ok")),
            "label": "Verified" if verification.get("ok") and language == "en" else
                     "Verificada" if verification.get("ok") else
                     "Verification failed" if language == "en" else "Verificación fallida",
            "checks": verification.get("checks", {}),
        },
        "limitations": [
            LIMITATION_TRANSLATIONS.get(item, item) if language == "es" else item
            for item in report.get("limitations", [])
        ],
    }
