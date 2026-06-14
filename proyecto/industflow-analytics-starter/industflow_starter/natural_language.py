"""Controlled natural-language intent resolution over approved system capabilities."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo import DESCENDING
from pymongo.database import Database

from .analytics import run_tool
from .analytics import AnalyticsInputError
from .audit import build_integrated_audit
from .config import get_settings
from .investigator import INVESTIGATIONS_COLLECTION
from .observer import FINDINGS_COLLECTION, OBSERVER_NAME, _jsonable
from .reports import REPORTS_COLLECTION, ReportGenerator
from .db import can_write_analytics, require_analytics_write


QUESTIONS_COLLECTION = "_mip_questions"
NL_CONTRACT_VERSION = "controlled_nl_v1"
DATE_PATTERN = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
FORBIDDEN_INSTRUCTION_PATTERN = re.compile(
    r"\b(borra|borrar|elimina|eliminar|delete|drop|remove|actualiza|actualizar|"
    r"update|insert|inserta|crear colecci[oó]n|create collection|merge|out)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ResolvedIntent:
    name: str
    parameters: dict[str, Any]
    confidence: float


def resolve_intent(question: str) -> ResolvedIntent:
    text = "".join(
        character
        for character in unicodedata.normalize("NFKD", question.strip().lower())
        if not unicodedata.combining(character)
    )
    if not text:
        raise ValueError("question cannot be empty")
    if FORBIDDEN_INSTRUCTION_PATTERN.search(text) or re.search(
        r"\bcrear\s+coleccion\b", text
    ):
        return ResolvedIntent("forbidden", {}, 0.0)
    if any(phrase in text for phrase in (
        "worst operator", "best operator", "rank operators", "ranking de operadores",
        "peor operador", "mejor operador", "disciplinary", "disciplinario",
        "who is responsible", "who is to blame", "quien es responsable",
        "culpar al operador", "fire operator", "despedir operador",
    )):
        return ResolvedIntent("unsupported", {}, 0.0)
    dates = DATE_PATTERN.findall(text)
    parameters: dict[str, Any] = {"limit": 10}
    if dates:
        parameters["start"] = dates[0]
    if len(dates) > 1:
        parameters["end"] = dates[1]
    if any(keyword in text for keyword in ("ciclo", "cycle", "cola larga")):
        return ResolvedIntent(
            "cycle_time_anomalies",
            {**parameters, "min_samples": 20, "dimension": "step_station"},
            1.0,
        )
    if any(keyword in text for keyword in ("intervention", "training", "formacion", "formación")):
        return ResolvedIntent("intervention_follow_up", parameters, 1.0)
    if any(keyword in text for keyword in (
        "operator changes", "operator change", "cambia el operador", "cambiar de operador",
        "station-wide", "problema de estacion", "problema de estación",
    )):
        return ResolvedIntent("operator_station_comparison", parameters, 1.0)
    if any(keyword in text for keyword in (
        "operator support", "additional operator support", "workforce",
        "apoyo al operador", "apoyo de operadores",
        "contexto de trabajadores", "contexto laboral",
    )):
        return ResolvedIntent("operator_context_performance", parameters, 1.0)

    intents = [
        ("audit", ("auditoria", "auditoría", "audit", "estado del sistema")),
        ("reports", ("informes", "reportes", "reports", "report")),
        ("findings", ("hallazgos", "alertas", "findings", "anomalías", "anomalias")),
        ("production_loss_ranking", ("mermas", "scrap", "pérdidas", "perdidas", "perdemos", "defectos")),
        ("shift_performance", ("turnos", "turno", "shift", "cumplimiento")),
        ("step_rework_rate", ("retrabajo", "rework", "reintentos", "repetidos", "repetidas")),
        ("step_failure_ranking", ("fallos", "fallas", "failures", "nok")),
        ("cycle_time_anomalies", ("ciclo", "cycle", "tiempos", "cola larga")),
        (
            "investigations",
            ("investigations", "investigation", "investigaciones", "investigación", "investigacion"),
        ),
    ]
    for name, keywords in intents:
        if any(keyword in text for keyword in keywords):
            if name in {"step_rework_rate", "cycle_time_anomalies"}:
                parameters["min_samples"] = 20
            if name in {"step_rework_rate", "step_failure_ranking", "cycle_time_anomalies"}:
                parameters["dimension"] = "step_station"
            if name == "production_loss_ranking":
                parameters["dimension"] = "defect_code"
            return ResolvedIntent(name, parameters, 1.0)
    return ResolvedIntent("unsupported", {}, 0.0)


class NaturalLanguageService:
    def __init__(self, db: Database):
        self.db = db
        if can_write_analytics(db):
            self.db[QUESTIONS_COLLECTION].create_index([("createdAt", DESCENDING)])

    def ask(self, question: str) -> dict[str, Any]:
        require_analytics_write(self.db, "controlled natural-language history")
        intent = resolve_intent(question)
        question_id = str(uuid4())
        created_at = datetime.now(timezone.utc)
        if intent.name in {"unsupported", "forbidden"}:
            response = {
                "questionId": question_id,
                "status": intent.name,
                "intent": asdict(intent),
                "answer": (
                    "La pregunta contiene una instruccion de escritura prohibida."
                    if intent.name == "forbidden" else
                    "No puedo resolver esta pregunta con seguridad. Pregunta por "
                    "hallazgos, informes, auditoria, mermas, turnos, fallos, "
                    "retrabajo, tiempos de ciclo o investigaciones."
                ),
                "evidence": [],
                "limitations": [
                    "Las consultas MongoDB libres estan deshabilitadas.",
                    "No se ha ejecutado ninguna herramienta.",
                ],
            }
        else:
            try:
                response = self._execute(question_id, intent)
            except (AnalyticsInputError, ValueError) as exc:
                response = {
                    "questionId": question_id,
                    "status": "invalid_parameters",
                    "intent": asdict(intent),
                    "answer": "La pregunta se entendio, pero sus parametros no son validos.",
                    "evidence": [],
                    "limitations": [str(exc), "No se ha completado ninguna consulta."],
                }
        self.db[QUESTIONS_COLLECTION].insert_one({
            "_id": question_id,
            "createdAt": created_at,
            "question": question,
            "contractVersion": NL_CONTRACT_VERSION,
            **response,
        })
        return response

    def _execute(self, question_id: str, intent: ResolvedIntent) -> dict[str, Any]:
        if intent.name in {
            "production_loss_ranking", "shift_performance", "step_rework_rate",
            "step_failure_ranking", "cycle_time_anomalies",
            "operator_context_performance", "operator_station_comparison",
            "intervention_follow_up",
        }:
            result = run_tool(self.db, intent.name, intent.parameters)
            return {
                "questionId": question_id,
                "status": "answered",
                "intent": asdict(intent),
                "answer": f"{result.tool} devolvio {len(result.rows)} resultados verificables.",
                "evidence": _jsonable(result.rows),
                "toolTrace": _jsonable(result.to_dict()),
                "limitations": result.warnings,
            }
        if intent.name == "findings":
            rows = list(self.db[FINDINGS_COLLECTION].find(
                {"observer": OBSERVER_NAME, "status": "open"},
                {"_id": 0},
            ).sort("priority", DESCENDING).limit(intent.parameters["limit"]))
            limitations = sorted({warning for row in rows for warning in row.get("limitations", [])})
            return self._memory_response(question_id, intent, rows, "hallazgos abiertos", limitations)
        if intent.name == "reports":
            rows = ReportGenerator(self.db).list(limit=intent.parameters["limit"])
            return self._memory_response(question_id, intent, rows, "informes persistidos", [])
        if intent.name == "investigations":
            rows = list(self.db[INVESTIGATIONS_COLLECTION].find(
                {}, {"toolRuns": 0, "facts": 0, "llmDraft": 0}
            ).sort("createdAt", DESCENDING).limit(intent.parameters["limit"]))
            return self._memory_response(
                question_id, intent, rows, "investigaciones persistidas",
                ["Las hipotesis no demuestran causalidad."],
            )
        if intent.name == "audit":
            report = build_integrated_audit(self.db, get_settings().expected_counts_path)
            return {
                "questionId": question_id,
                "status": "answered",
                "intent": asdict(intent),
                "answer": f"La auditoria integrada {'pasa' if report.ok else 'falla'}.",
                "evidence": report.to_dict()["checks"],
                "limitations": [],
            }
        raise ValueError(f"unsupported intent execution: {intent.name}")

    @staticmethod
    def _memory_response(
        question_id: str,
        intent: ResolvedIntent,
        rows: list[dict[str, Any]],
        label: str,
        limitations: list[str],
    ) -> dict[str, Any]:
        return {
            "questionId": question_id,
            "status": "answered",
            "intent": asdict(intent),
            "answer": f"Se encontraron {len(rows)} {label}.",
            "evidence": _jsonable(rows),
            "limitations": limitations,
        }

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        return list(self.db[QUESTIONS_COLLECTION].find(
            {}, {"_id": 0, "evidence": 0, "toolTrace": 0}
        ).sort("createdAt", DESCENDING).limit(limit))
