"""Auditable local conversational agent over approved read-only capabilities."""
from __future__ import annotations

import json
import logging
import re
import unicodedata
import urllib.request
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Literal
from uuid import uuid4

from bson import ObjectId
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from .analytics import AnalyticsInputError, TOOLS, list_tools, run_tool
from .audit import build_integrated_audit
from .config import get_settings
from .investigator import Investigator, INVESTIGATIONS_COLLECTION
from .natural_language import FORBIDDEN_INSTRUCTION_PATTERN, resolve_intent
from .observer import FINDINGS_COLLECTION, OBSERVER_NAME, _jsonable
from .reports import REPORTS_COLLECTION, ReportGenerator
from .action_plans import ACTION_PLANS_COLLECTION
from .localization import localize_step_name
from .incidents import INCIDENTS_COLLECTION
from .analytical_query import AnalyticalQueryPlan, resolve_analytical_question
from .db import can_write_analytics, require_analytics_write
from .semantic_retrieval import (
    EMBEDDING_MODEL, HIGH_CONFIDENCE, MEDIUM_CONFIDENCE, SemanticCapabilityService,
)
from .operational_logging import event as log_event


CHAT_CONTRACT_VERSION = "conversational_agent_v1"
SESSIONS_COLLECTION = "_mip_chat_sessions"
MESSAGES_COLLECTION = "_mip_chat_messages"
RUNS_COLLECTION = "_mip_chat_runs"
TOOL_CALLS_COLLECTION = "_mip_chat_tool_calls"
MAX_TOOL_CALLS = 3
PLANNER_MODEL_TIMEOUT_SECONDS = 10
NARRATIVE_MODEL_TIMEOUT_SECONDS = 5
MEMORY_TOOLS = {"incidents", "findings", "investigations", "reports", "action_plans", "audit"}
APPROVED_TOOLS = set(TOOLS) | MEMORY_TOOLS
NON_TOOL_INTENTS = {"forbidden", "unsupported", "capabilities"}
RAW_QUERY_PATTERN = re.compile(
    r"(?:\bmongodb\b|\bdb\.|\$where\b|\bfind\s*\(|\baggregate\s*\()",
    re.IGNORECASE,
)
RUN_STAGES = (
    "queued", "interpreting", "validating", "executing_tools",
    "explaining", "completed", "failed",
)
FUZZY_TERMS = {
    "what": ("wat", "wht"),
    "capabilities": (),
    "help": (),
    "shift": (),
    "turno": (),
    "losses": (),
    "losing": (),
    "production": (),
    "produccion": (),
    "product": (),
    "producto": (),
    "station": (),
    "estacion": (),
    "operation": (),
    "operacion": (),
    "operaciones": (),
    "scrap": (),
    "defects": (),
    "defectos": (),
    "failures": (),
    "fallos": (),
    "rework": (),
    "retrabajo": (),
    "cycle": (),
    "ciclo": (),
    "rendimiento": (),
    "duracion": (),
    "duration": (),
    "parada": (),
    "inactividad": (),
    "findings": (),
    "hallazgos": (),
    "investigations": (),
    "investigaciones": (),
    "reports": (),
    "informes": (),
    "audit": (),
    "auditoria": (),
    "delete": (),
    "drop": (),
    "remove": (),
    "update": (),
    "insert": (),
    "borrar": (),
    "eliminar": (),
    "actualizar": (),
    "inserta": (),
}


class PlannedTool(BaseModel):
    name: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    purpose: str = ""


class AgentPlan(BaseModel):
    language: Literal["en", "es"] = "en"
    intent: str
    tools: list[PlannedTool] = Field(default_factory=list, max_length=MAX_TOOL_CALLS)
    clarification_needed: bool = False
    clarification_question: str | None = None


class Metric(BaseModel):
    label: str
    value: str


class SuggestedAction(BaseModel):
    type: Literal["follow_up", "investigate", "filter", "create_action_plan"]
    label: str
    value: str


class ConversationalAnswer(BaseModel):
    language: Literal["en", "es"] = "en"
    headline: str
    summary: str
    metrics: list[Metric] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    chart: dict[str, Any] | None = None
    limitations: list[str] = Field(default_factory=list)
    actions: list[SuggestedAction] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    interpretation_confidence: float | None = Field(default=None, ge=0, le=1)
    applied_context: dict[str, Any] = Field(default_factory=dict)


class Narrative(BaseModel):
    headline: str
    summary: str


def ollama_health() -> dict[str, Any]:
    settings = get_settings()
    try:
        with urllib.request.urlopen(
            f"{settings.ollama_url.rstrip('/')}/api/tags",
            timeout=min(settings.ollama_timeout_seconds, 10),
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = sorted(item["name"] for item in payload.get("models", []))
        return {
            "available": True,
            "models": models,
            "primaryModel": settings.ollama_model,
            "primaryReady": settings.ollama_model in models,
            "fallbackModel": settings.ollama_fallback_model,
            "fallbackReady": settings.ollama_fallback_model in models,
            "embeddingModel": EMBEDDING_MODEL,
            "embeddingReady": any(name.split(":")[0] == EMBEDDING_MODEL for name in models),
            "structuredOutput": True,
        }
    except Exception as exc:
        return {
            "available": False,
            "models": [],
            "primaryModel": settings.ollama_model,
            "primaryReady": False,
            "fallbackModel": settings.ollama_fallback_model,
            "fallbackReady": False,
            "embeddingModel": EMBEDDING_MODEL,
            "embeddingReady": False,
            "structuredOutput": False,
            "error": str(exc),
        }


def _detect_language(text: str, requested: str | None = None) -> str:
    if requested in {"en", "es"}:
        return requested
    lowered = text.lower()
    if re.search(r"\b(español|spanish|responde en español)\b", lowered):
        return "es"
    return "en"


def _plain_text(text: str) -> str:
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(character)
    )


def _fuzzy_normalize_question(question: str) -> str:
    """Correct small mistakes only when a token is very close to a known safe term."""
    aliases = {
        alias: canonical
        for canonical, values in FUZZY_TERMS.items()
        for alias in values
    }
    known = tuple(FUZZY_TERMS)

    def adjacent_transposition(left: str, right: str) -> bool:
        if len(left) != len(right):
            return False
        differences = [index for index, pair in enumerate(zip(left, right)) if pair[0] != pair[1]]
        return (
            len(differences) == 2
            and differences[1] == differences[0] + 1
            and left[differences[0]] == right[differences[1]]
            and left[differences[1]] == right[differences[0]]
        )

    def correct(match: re.Match[str]) -> str:
        token = match.group(0)
        plain = _plain_text(token)
        if plain in aliases:
            return aliases[plain]
        if plain in known or len(plain) < 4 or re.search(r"\d", plain):
            return plain
        candidates = [
            candidate for candidate in known
            if abs(len(candidate) - len(plain)) <= 2
            and (
                SequenceMatcher(None, plain, candidate).ratio() >= 0.84
                or adjacent_transposition(plain, candidate)
            )
        ]
        if len(candidates) == 1:
            return candidates[0]
        return plain

    return re.sub(r"[\wáéíóúüñ]+", correct, question.lower(), flags=re.UNICODE)


def _deterministic_plan(question: str, language: str, context: dict[str, Any]) -> AgentPlan:
    normalized = _fuzzy_normalize_question(question)
    if RAW_QUERY_PATTERN.search(normalized):
        return AgentPlan(
            language=language,
            intent="unsupported",
            clarification_needed=True,
            clarification_question=(
                "Raw MongoDB query syntax is disabled. Ask for the production metric and filters you need."
                if language == "en" else
                "La sintaxis MongoDB directa esta deshabilitada. Indica la metrica y los filtros que necesitas."
            ),
        )
    intent = resolve_intent(normalized)
    finding_reference = re.search(r"\b(?:findings?|hallazgos?)\s+([0-9a-f]{64})\b", normalized)
    report_reference = re.search(
        r"\b(?:reports?|informes?)\s+([0-9a-f]{8}-[0-9a-f-]{27,})\b", normalized
    )
    if finding_reference:
        return AgentPlan(
            language=language,
            intent="findings",
            tools=[PlannedTool(name="findings", parameters={"fingerprint": finding_reference.group(1)})],
        )
    if report_reference:
        return AgentPlan(
            language=language,
            intent="reports",
            tools=[PlannedTool(name="reports", parameters={"report_id": report_reference.group(1)})],
        )
    if any(phrase in normalized for phrase in (
        "action plans", "action plan", "planes operativos", "plan operativo",
    )) and not finding_reference:
        parameters = {"limit": 20}
        if any(token in normalized for token in ("open", "abiertos", "abierto")):
            parameters["status"] = "open"
        return AgentPlan(
            language=language,
            intent="action_plans",
            tools=[PlannedTool(name="action_plans", parameters=parameters)],
        )
    if any(phrase in normalized for phrase in (
        "incidents", "incident", "incidentes", "incidente",
    )):
        parameters = {"limit": 20}
        for status in ("new", "investigating", "acting", "monitoring", "resolved"):
            if status in normalized:
                parameters["status"] = status
        return AgentPlan(
            language=language, intent="incidents",
            tools=[PlannedTool(name="incidents", parameters=parameters)],
        )
    capability_questions = (
        "what can you do", "what do you do", "help", "capabilities",
        "que puedes hacer", "qué puedes hacer", "ayuda", "thanks", "gracias",
    )
    if any(phrase in normalized for phrase in capability_questions):
        return AgentPlan(language=language, intent="capabilities")
    composed = resolve_analytical_question(normalized, context)
    composite_markers = (
        "compare", "compared", "versus", " vs ", "compara", "comparado",
        "last week", "last month", "this month", "previous period",
        "ultima semana", "semana pasada", "mes pasado", "este mes", "periodo anterior",
    )
    named_entity = bool(re.search(
        r"\b(?:line|linea|station|estacion)\s*[_ -]?(?:[0-9]+|[0-9a-f]{24})\b",
        normalized,
    ))
    use_composer = composed.plan is not None and (
        any(marker in normalized for marker in composite_markers) or named_entity
        or bool(composed.plan.product_ref or composed.plan.step_name)
        or composed.plan.metric in {"first_pass_yield", "production_output", "downtime_proxy"}
        or (
            context.get("lastIntent") == "analytical_query"
            and any(marker in normalized for marker in (
                "by station", "by operation", "by step", "by product", "by defect",
                "por estacion", "por operacion", "por paso", "por producto", "por defecto",
            ))
        )
    )
    if any(marker in normalized for marker in (
        "station-wide", "operator changes", "cambia el operador",
        "intervention", "training", "formacion",
    )):
        use_composer = False
    if composed.clarification_needed:
        return AgentPlan(
            language=language, intent="unsupported", clarification_needed=True,
            clarification_question=composed.clarification_question,
        )
    segments = [
        value.strip() for value in re.split(r"\s+(?:and|y)\s+", normalized)
        if value.strip()
    ]
    composed_tools = []
    if len(segments) > 1:
        for segment in segments[:MAX_TOOL_CALLS]:
            resolution = resolve_analytical_question(segment, context)
            if resolution.plan and all(
                item.parameters.get("metric") != resolution.plan.metric for item in composed_tools
            ):
                composed_tools.append(PlannedTool(
                    name="analytical_query",
                    parameters=resolution.plan.model_dump(exclude_none=True, exclude={"contract_version"}),
                    purpose="Safely answer one part of a multi-metric question.",
                ))
    if len(composed_tools) > 1:
        return AgentPlan(language=language, intent="analytical_query", tools=composed_tools)
    if use_composer:
        return AgentPlan(
            language=language,
            intent="analytical_query",
            tools=[PlannedTool(
                name="analytical_query",
                parameters=composed.plan.model_dump(exclude_none=True, exclude={"contract_version"}),
                purpose="Safely compose approved analytics from the requested metric and context.",
            )],
        )
    if intent.name == "unsupported":
        natural_intents = (
            ("scrap", (
                "losing", "lost production", "production loss", "perdiendo",
                "defects cause most losses", "production being lost", "perdemos mas produccion",
                "rejected products", "production waste", "productos rechazados",
            )),
            ("shift performance", (
                "shift performance", "rinden los turnos", "rendimiento de turnos",
                "throughput against target", "output against target", "produccion frente al objetivo",
            )),
            ("step failures", (
                "responsible station", "which station", "main failures", "estacion responsable",
                "top failed operations", "steps fail", "rejected operations",
                "unsuccessful steps", "operaciones rechazadas", "pasos sin exito",
            )),
            ("rework", (
                "highest rework", "mas retrabajo", "repeated operations", "repeated attempts",
                "operaciones repetidas", "pasos se repiten", "second attempts",
                "same work more than once", "redo work", "repeat work",
                "work repeated", "redo operations",
                "segundos intentos", "trabajo mas de una vez",
            )),
            ("cycle time", (
                "unstable cycle", "ciclo inestable", "slowest operations",
                "variable durations", "operaciones mas lentas", "duraciones variables",
                "unstable operation", "unusually slow", "long duration tail",
                "duracion inestable",
            )),
            ("operator support", (
                "operator support", "workforce context", "apoyo al operador",
                "training support", "comparable operator context", "apoyo adicional",
                "contextos de apoyo", "contexto comparable de operadores",
            )),
            ("operator station", ("operator changes", "station-wide", "cambia el operador")),
            ("intervention follow up", ("after training", "after intervention", "despues de formacion")),
        )
        for canonical, phrases in natural_intents:
            if any(phrase in normalized for phrase in phrases):
                intent = resolve_intent(canonical)
                break
    if intent.name == "unsupported" and any(
        phrase in normalized for phrase in ("open signals", "senales abiertas")
    ):
        return AgentPlan(
            language=language, intent="findings",
            tools=[PlannedTool(name="findings", parameters={"limit": 20})],
        )
    if intent.name == "unsupported" and context.get("lastIntent"):
        follow_up = question.lower()
        if any(token in follow_up for token in ("shift 3", "turno 3")):
            intent = resolve_intent("shift performance")
            intent.parameters["shift_number"] = 3
        elif any(token in follow_up for token in ("which station", "qué estación", "que estacion")):
            intent = resolve_intent("step failures")
    parameters = dict(intent.parameters)
    if intent.name in {"step_failure_ranking", "step_rework_rate", "cycle_time_anomalies"}:
        if any(value in normalized for value in ("by station", "por estacion")):
            parameters["dimension"] = "station"
        elif any(value in normalized for value in ("by operation", "by step", "por operacion", "por paso")):
            parameters["dimension"] = "step"
    if intent.name == "production_loss_ranking":
        if any(value in normalized for value in ("by product", "por producto")):
            parameters["dimension"] = "product_type"
        elif any(value in normalized for value in ("by station", "por estacion")):
            parameters["dimension"] = "creation_station"
    shift_match = re.search(r"\b(?:shift|turno)\s+([1-3])\b", normalized)
    if shift_match and intent.name == "shift_performance":
        parameters["shift_number"] = int(shift_match.group(1))
    station_match = re.search(r"\b(?:station|estacion)\s+([0-9a-f]{24})\b", normalized)
    if not station_match and intent.name in {
        "operator_context_performance", "operator_station_comparison",
        "intervention_follow_up",
    }:
        station_match = re.search(r"\b([0-9a-f]{24})\b", normalized)
    if station_match and intent.name in {
        "step_failure_ranking", "step_rework_rate", "cycle_time_anomalies",
        "operator_context_performance", "operator_station_comparison",
        "intervention_follow_up",
    }:
        parameters["station_id"] = station_match.group(1)
    operator_match = re.search(r"\b(anonymous_operator_[0-9a-f]+)\b", normalized)
    if operator_match and intent.name in {
        "operator_context_performance", "operator_station_comparison",
        "intervention_follow_up",
    }:
        parameters["operator_id"] = operator_match.group(1)
    if (
        operator_match and station_match
        and intent.name == "operator_context_performance"
        and any(token in normalized for token in ("station", "estacion", "problema"))
    ):
        intent = resolve_intent("station-wide")
    line_match = re.search(r"\bline\s+([0-9a-f]{24})\b", normalized)
    if line_match and intent.name == "shift_performance":
        parameters["line_id"] = line_match.group(1)
    tools = []
    if intent.name in APPROVED_TOOLS:
        tools = [PlannedTool(name=intent.name, parameters=parameters)]
    return AgentPlan(
        language=language,
        intent=intent.name,
        tools=tools,
        clarification_needed=intent.name == "unsupported",
        clarification_question=(
            "Please ask about losses, shifts, failures, rework, cycle time, findings, "
            "investigations, reports, or system health."
            if language == "en" and intent.name == "unsupported" else
            "Pregunta por pérdidas, turnos, fallos, retrabajo, tiempos de ciclo, "
            "hallazgos, investigaciones, informes o salud del sistema."
            if intent.name == "unsupported" else None
        ),
    )


def _planning_system_prompt(context: dict[str, Any]) -> str:
    """Return the strict local-LLM planning policy."""
    tool_summary = {
        item["name"]: item["description"]
        for item in list_tools()
    }
    return (
        "You are a routing planner for a safe manufacturing analytics assistant. "
        "Return only an AgentPlan matching the provided schema. Do not answer the user. "
        "Rules: tools are read-only; never create MongoDB syntax; never rank or blame people; "
        "write/destructive requests are forbidden; unrelated or ambiguous requests are unsupported "
        "and need one clarification; capabilities/unsupported/forbidden use tools=[]. "
        "Use analytical_query for a metric combined with grouping, named filters, or period comparison. "
        "Use only explicit values or prior context and at most three approved tools.\n"
        f"TOOLS: {json.dumps(tool_summary)}\n"
        f"CONTEXT: {json.dumps(context, default=str)}"
    )


class ConversationalAgent:
    def __init__(self, db: Database, use_llm: bool = True):
        self.db = db
        self.use_llm = use_llm
        self.settings = get_settings()
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        if not can_write_analytics(self.db):
            return
        self.db[SESSIONS_COLLECTION].create_index([("updatedAt", DESCENDING)])
        self.db[MESSAGES_COLLECTION].create_index(
            [("sessionId", ASCENDING), ("createdAt", ASCENDING)]
        )
        self.db[RUNS_COLLECTION].create_index([("sessionId", ASCENDING), ("createdAt", DESCENDING)])
        self.db[TOOL_CALLS_COLLECTION].create_index([("runId", ASCENDING), ("sequence", ASCENDING)])
        SemanticCapabilityService(self.db, self.settings.ollama_url)

    def create_session(self, language: str = "en") -> dict[str, Any]:
        require_analytics_write(self.db, "chat session creation")
        if language not in {"en", "es"}:
            raise ValueError("language must be en or es")
        now = datetime.now(timezone.utc)
        document = {
            "_id": str(uuid4()),
            "contractVersion": CHAT_CONTRACT_VERSION,
            "language": language,
            "context": {},
            "createdAt": now,
            "updatedAt": now,
        }
        self.db[SESSIONS_COLLECTION].insert_one(document)
        return _jsonable(document)

    def get_session(self, session_id: str) -> dict[str, Any]:
        session = self.db[SESSIONS_COLLECTION].find_one({"_id": session_id})
        if not session:
            raise ValueError(f"unknown chat session: {session_id}")
        messages = list(self.db[MESSAGES_COLLECTION].find(
            {"sessionId": session_id}, {"_id": 0, "evidence": 0}
        ).sort("createdAt", ASCENDING).limit(50))
        return _jsonable({**session, "messages": messages})

    def queue_message(
        self, session_id: str, question: str, language: str | None = None
    ) -> dict[str, Any]:
        require_analytics_write(self.db, "chat message queueing")
        session = self.db[SESSIONS_COLLECTION].find_one({"_id": session_id})
        if not session:
            raise ValueError(f"unknown chat session: {session_id}")
        if not question.strip():
            raise ValueError("question cannot be empty")
        now = datetime.now(timezone.utc)
        run_id = str(uuid4())
        selected_language = _detect_language(question, language or session["language"])
        self.db[MESSAGES_COLLECTION].insert_one({
            "_id": str(uuid4()), "sessionId": session_id, "runId": run_id,
            "role": "user", "content": question.strip(), "createdAt": now,
        })
        self.db[RUNS_COLLECTION].insert_one({
            "_id": run_id, "sessionId": session_id, "question": question.strip(),
            "language": selected_language, "status": "queued", "attemptCount": 0,
            "recoverable": True, "stageHistory": [{
                "status": "queued", "at": now,
            }], "createdAt": now,
        })
        return {"runId": run_id, "sessionId": session_id, "status": "queued"}

    def get_run(self, run_id: str) -> dict[str, Any]:
        run = self.db[RUNS_COLLECTION].find_one({"_id": run_id})
        if not run:
            raise ValueError(f"unknown chat run: {run_id}")
        return _jsonable(run)

    def process_run(self, run_id: str) -> dict[str, Any]:
        require_analytics_write(self.db, "chat run processing")
        run = self.db[RUNS_COLLECTION].find_one({"_id": run_id})
        if not run:
            raise ValueError(f"unknown chat run: {run_id}")
        if run.get("status") in {"completed", "failed"}:
            return self.get_run(run_id)
        if int(run.get("attemptCount", 0)) > 1:
            self.db[TOOL_CALLS_COLLECTION].delete_many({"runId": run_id})
            self.db[MESSAGES_COLLECTION].delete_many({"runId": run_id, "role": "assistant"})
        session = self.db[SESSIONS_COLLECTION].find_one({"_id": run["sessionId"]})
        try:
            self._stage(run_id, "interpreting")
            plan, planning_mode, planning_error = self._plan(
                run["question"], run["language"], session.get("context", {})
            )
            log_event(
                logging.getLogger(__name__), "chat_plan_resolved", run_id=run_id,
                intent=plan.intent, mode=planning_mode, tools=len(plan.tools),
            )
            self._stage(run_id, "validating", {"plan": plan.model_dump()})
            plan = self._validate_plan(plan)
            if plan.intent in {"forbidden", "unsupported", "capabilities"} or plan.clarification_needed:
                answer = (
                    self._capabilities_answer(plan.language)
                    if plan.intent == "capabilities"
                    else self._clarification_answer(plan)
                )
                executions = []
            else:
                self._stage(run_id, "executing_tools")
                try:
                    executions = self._execute_tools(run_id, plan)
                except AnalyticsInputError as exc:
                    executions = []
                    plan = plan.model_copy(update={
                        "clarification_needed": True,
                        "clarification_question": (
                            f"I could not resolve the requested analytical context: {exc}. "
                            "Please check the product, operation, line, station, or period."
                            if plan.language == "en" else
                            f"No pude resolver el contexto analitico solicitado: {exc}. "
                            "Comprueba el producto, operacion, linea, estacion o periodo."
                        ),
                    })
                    answer = self._clarification_answer(plan)
                else:
                    self._stage(run_id, "explaining")
                    answer = self._answer(
                        plan,
                        executions,
                        use_narrative=planning_mode.startswith("langchain:"),
                    )
            confidence = (
                float(planning_mode.rsplit(":", 1)[-1])
                if planning_mode.startswith("semantic:") else
                1.0 if planning_mode.startswith(("deterministic", "security")) else None
            )
            answer = answer.model_copy(update={
                "interpretation_confidence": confidence,
                "applied_context": plan.tools[0].parameters if plan.tools else {},
            })
            completed = datetime.now(timezone.utc)
            payload = {
                "status": "completed", "completedAt": completed,
                "plan": plan.model_dump(), "answer": answer.model_dump(),
                "planningMode": planning_mode, "planningError": planning_error,
                "recoverable": False, "lastError": None,
            }
            payload["workerId"] = None
            payload["leaseExpiresAt"] = None
            self._stage(run_id, "completed", payload)
            self.db[MESSAGES_COLLECTION].insert_one({
                "_id": str(uuid4()), "sessionId": run["sessionId"], "runId": run_id,
                "role": "assistant", "content": answer.summary,
                "answer": answer.model_dump(), "createdAt": completed,
            })
            context = {
                "lastIntent": plan.intent,
                "lastParameters": plan.tools[0].parameters if plan.tools else {},
                "lastRunId": run_id,
            }
            self.db[SESSIONS_COLLECTION].update_one({"_id": run["sessionId"]}, {"$set": {
                "language": plan.language, "context": context, "updatedAt": completed,
            }})
            log_event(logging.getLogger(__name__), "chat_run_completed", run_id=run_id)
        except Exception as exc:
            attempts = int(self.db[RUNS_COLLECTION].find_one({"_id": run_id}).get("attemptCount", 0))
            if attempts < self.settings.chat_max_attempts:
                self._stage(run_id, "queued", {
                    "error": str(exc), "lastError": str(exc), "recoverable": True,
                    "workerId": None, "leaseExpiresAt": None,
                })
            else:
                self._stage(run_id, "failed", {
                    "error": str(exc), "lastError": str(exc), "recoverable": False,
                    "completedAt": datetime.now(timezone.utc), "workerId": None,
                    "leaseExpiresAt": None,
                })
            log_event(
                logging.getLogger(__name__), "chat_run_error", run_id=run_id,
                attempts=attempts, recoverable=attempts < self.settings.chat_max_attempts,
                error_type=type(exc).__name__,
            )
        return self.get_run(run_id)

    def investigate(self, run_id: str, fingerprint: str) -> dict[str, Any]:
        run = self.db[RUNS_COLLECTION].find_one({"_id": run_id, "status": "completed"})
        if not run:
            raise ValueError("chat run must be completed before investigation")
        result = Investigator(self.db).investigate_fingerprint(
            fingerprint, use_llm=self.use_llm
        )
        return result.to_dict()

    def _stage(self, run_id: str, status: str, fields: dict[str, Any] | None = None) -> None:
        if status not in RUN_STAGES:
            raise ValueError(f"unknown chat run status: {status}")
        now = datetime.now(timezone.utc)
        update = {"status": status, "updatedAt": now, **(fields or {})}
        self.db[RUNS_COLLECTION].update_one({"_id": run_id}, {
            "$set": update,
            "$push": {"stageHistory": {"status": status, "at": now}},
        })

    def _plan(
        self, question: str, language: str, context: dict[str, Any]
    ) -> tuple[AgentPlan, str, str | None]:
        normalized = _fuzzy_normalize_question(question)
        if FORBIDDEN_INSTRUCTION_PATTERN.search(normalized) or resolve_intent(normalized).name == "forbidden":
            return AgentPlan(language=language, intent="forbidden"), "security", None
        if RAW_QUERY_PATTERN.search(normalized):
            return _deterministic_plan(question, language, context), "security", None
        fallback = _deterministic_plan(question, language, context)
        if fallback.intent != "unsupported":
            return fallback, "deterministic_router", None
        if any(term in normalized for term in (
            "weather", "forecast", "joke", "recipe", "sports score",
            "tiempo meteorologico", "pronostico", "chiste", "receta",
        )):
            return fallback, "deterministic_abstention", None
        if not self.use_llm:
            return fallback, "deterministic", None
        semantic = SemanticCapabilityService(self.db, self.settings.ollama_url)
        match = semantic.best(question)
        if match and match.confidence >= HIGH_CONFIDENCE:
            if match.metric:
                analytical = resolve_analytical_question(
                    f"{match.metric.replace('_', ' ')} {question}", context
                )
                if analytical.plan:
                    plan = AgentPlan(
                        language=language, intent="analytical_query",
                        tools=[PlannedTool(
                            name="analytical_query",
                            parameters=analytical.plan.model_dump(
                                exclude_none=True, exclude={"contract_version"}
                            ),
                            purpose="Resolved from a high-confidence local semantic capability.",
                        )],
                    )
                    return plan, f"semantic:{match.source}:{match.confidence}", None
            if match.intent in APPROVED_TOOLS | MEMORY_TOOLS:
                return AgentPlan(
                    language=language, intent=match.intent,
                    tools=[PlannedTool(name=match.intent)],
                ), f"semantic:{match.source}:{match.confidence}", None
        if match and match.confidence < MEDIUM_CONFIDENCE:
            label = match.metric or match.intent.replace("_", " ")
            question_text = (
                f"I could not identify the requested production metric confidently. "
                f"The closest approved capability was '{label}', but no tool was executed. "
                "Please specify losses, output, first-pass yield, downtime, failures, rework, or cycle time."
                if language == "en" else
                f"No pude identificar con suficiente confianza la metrica de produccion solicitada. "
                f"La capacidad aprobada mas cercana fue '{label}', pero no se ejecuto ninguna herramienta. "
                "Indica perdidas, produccion, rendimiento a la primera, paradas, fallos, retrabajo o tiempo de ciclo."
            )
            return fallback.model_copy(update={
                "clarification_needed": True,
                "clarification_question": question_text,
            }), f"semantic_abstention:{match.source}:{match.confidence}", None
        health = ollama_health()
        models = [
            model for model in (self.settings.ollama_model, self.settings.ollama_fallback_model)
            if model in health.get("models", [])
        ]
        errors = []
        for model in models:
            try:
                planner = ChatOllama(
                    model=model, base_url=self.settings.ollama_url,
                    temperature=0, num_ctx=2048, num_predict=160, keep_alive="10m",
                    sync_client_kwargs={"timeout": PLANNER_MODEL_TIMEOUT_SECONDS},
                ).with_structured_output(AgentPlan)
                plan = planner.invoke([
                    ("system", _planning_system_prompt({
                        **context,
                        "semanticCandidates": (
                            [match.__dict__] if match and match.confidence >= MEDIUM_CONFIDENCE else []
                        ),
                    })),
                    ("human", question),
                ])
                return self._normalize_llm_plan(plan), f"langchain:{model}", None
            except Exception as exc:
                errors.append(f"{model}: {exc}")
        return fallback, "deterministic_fallback", "; ".join(errors) or "Ollama unavailable"

    @staticmethod
    def _normalize_llm_plan(plan: AgentPlan) -> AgentPlan:
        """Enforce conversational and analytical boundaries after LLM planning."""
        intent = plan.intent.strip().lower()
        aliases = {
            "help": "capabilities",
            "greeting": "capabilities",
            "conversation": "capabilities",
            "thanks": "capabilities",
            "thank_you": "capabilities",
        }
        intent = aliases.get(intent, intent)
        if intent in NON_TOOL_INTENTS:
            return plan.model_copy(update={"intent": intent, "tools": []})
        if intent not in APPROVED_TOOLS:
            return plan.model_copy(update={
                "intent": "unsupported",
                "tools": [],
                "clarification_needed": True,
                "clarification_question": (
                    plan.clarification_question
                    or "Please clarify which production area or metric you want to analyze."
                ),
            })
        tools = [tool for tool in plan.tools if tool.name in APPROVED_TOOLS]
        if not tools:
            tools = [PlannedTool(name=intent)]
        return plan.model_copy(update={
            "intent": intent, "tools": tools[:get_settings().chat_max_tool_calls],
        })

    def _validate_plan(self, plan: AgentPlan) -> AgentPlan:
        if plan.intent in NON_TOOL_INTENTS:
            return plan
        valid_tools = []
        for planned in plan.tools[:self.settings.chat_max_tool_calls]:
            if planned.name not in APPROVED_TOOLS:
                continue
            if planned.name in TOOLS:
                definition = TOOLS[planned.name][0]
                parameters = {
                    key: value for key, value in planned.parameters.items()
                    if key in definition.parameters and value not in (None, "")
                }
                parameters = {
                    key: value for key, value in parameters.items()
                    if str(value).lower() not in {
                        "iso date", "objectid", "exact step name", "1-100",
                        "positive integer", "none", "null",
                    }
                    and "|" not in str(value)
                }
                if not self._parameters_valid(planned.name, parameters):
                    continue
                valid_tools.append(PlannedTool(
                    name=planned.name, parameters=parameters, purpose=planned.purpose
                ))
            else:
                parameters = {"limit": min(int(planned.parameters.get("limit", 10)), 20)}
                if planned.name == "findings" and planned.parameters.get("fingerprint"):
                    parameters["fingerprint"] = str(planned.parameters["fingerprint"])
                if planned.name == "reports" and planned.parameters.get("report_id"):
                    parameters["report_id"] = str(planned.parameters["report_id"])
                if planned.name == "action_plans" and planned.parameters.get("status") in {
                    "open", "in_progress", "validation_pending", "completed", "dismissed",
                }:
                    parameters["status"] = planned.parameters["status"]
                if planned.name == "incidents" and planned.parameters.get("status") in {
                    "new", "investigating", "acting", "monitoring", "resolved",
                }:
                    parameters["status"] = planned.parameters["status"]
                valid_tools.append(PlannedTool(name=planned.name, parameters=parameters))
        if not valid_tools:
            return plan.model_copy(update={
                "tools": [],
                "clarification_needed": True,
                "clarification_question": (
                    "I could not build a safe analytical plan. Please rephrase the question."
                    if plan.language == "en" else
                    "No pude construir un plan analitico seguro. Reformula la pregunta."
                ),
            })
        return plan.model_copy(update={
            "intent": valid_tools[0].name,
            "tools": valid_tools[:self.settings.chat_max_tool_calls],
        })

    @staticmethod
    def _parameters_valid(name: str, parameters: dict[str, Any]) -> bool:
        try:
            if name == "analytical_query":
                AnalyticalQueryPlan.model_validate(parameters)
                return True
            if "limit" in parameters and not 1 <= int(parameters["limit"]) <= 100:
                return False
            if "min_samples" in parameters and int(parameters["min_samples"]) < 1:
                return False
            if "shift_number" in parameters and int(parameters["shift_number"]) not in {1, 2, 3}:
                return False
            for key in ("start", "end"):
                if key in parameters:
                    datetime.fromisoformat(str(parameters[key]).replace("Z", "+00:00"))
            for key in ("line_id", "station_id"):
                if key in parameters and not ObjectId.is_valid(str(parameters[key])):
                    return False
            dimensions = {
                "production_loss_ranking": {"defect_code", "product_type", "creation_station"},
                "step_failure_ranking": {"step", "station", "step_station"},
                "step_rework_rate": {"step", "station", "step_station"},
                "cycle_time_anomalies": {"step", "station", "step_station"},
                "first_pass_yield": {"step", "station", "step_station"},
                "production_output": {"product_type", "creation_station", "outcome"},
                "downtime_proxy": {"line", "shift", "line_shift"},
            }
            return "dimension" not in parameters or parameters["dimension"] in dimensions.get(name, set())
        except (TypeError, ValueError):
            return False

    def _execute_tools(self, run_id: str, plan: AgentPlan) -> list[dict[str, Any]]:
        executions = []
        for sequence, planned in enumerate(plan.tools, 1):
            result = self._execute_one(planned)
            execution = {
                "sequence": sequence, "tool": planned.name,
                "parameters": planned.parameters, "result": _jsonable(result),
                "readOnly": True,
            }
            self.db[TOOL_CALLS_COLLECTION].insert_one({
                "_id": str(uuid4()), "runId": run_id,
                "createdAt": datetime.now(timezone.utc), **execution,
            })
            executions.append(execution)
        return executions

    def _execute_one(self, planned: PlannedTool) -> dict[str, Any]:
        if planned.name in TOOLS:
            return run_tool(self.db, planned.name, planned.parameters).to_dict()
        limit = int(planned.parameters.get("limit", 10))
        if planned.name == "findings":
            query = {"observer": OBSERVER_NAME, "status": "open"}
            if planned.parameters.get("fingerprint"):
                query["fingerprint"] = planned.parameters["fingerprint"]
            return {"rows": list(self.db[FINDINGS_COLLECTION].find(
                query, {"_id": 0}
            ).sort("priority", DESCENDING).limit(limit))}
        if planned.name == "investigations":
            return {"rows": list(self.db[INVESTIGATIONS_COLLECTION].find(
                {}, {"_id": 0, "toolRuns": 0, "facts": 0}
            ).sort("createdAt", DESCENDING).limit(limit))}
        if planned.name == "reports":
            if planned.parameters.get("report_id"):
                report = ReportGenerator(self.db).get(planned.parameters["report_id"])
                return {"rows": [{
                    "reportType": report.get("reportType"),
                    "status": report.get("status"),
                    "period": report.get("period"),
                    **report.get("summary", {}),
                    "integrityHash": report.get("integrityHash"),
                }]}
            return {"rows": ReportGenerator(self.db).list(limit)}
        if planned.name == "action_plans":
            query = {"status": planned.parameters["status"]} if planned.parameters.get("status") else {}
            return {"rows": list(self.db[ACTION_PLANS_COLLECTION].find(
                query, {"_id": 1, "findingFingerprint": 1, "status": 1, "ownerRole": 1,
                     "objective": 1, "outcome": 1, "targetDate": 1}
            ).sort("updatedAt", DESCENDING).limit(limit))}
        if planned.name == "incidents":
            query = {"mergedInto": None}
            if planned.parameters.get("status"):
                query["status"] = planned.parameters["status"]
            return {"rows": list(self.db[INCIDENTS_COLLECTION].find(
                query, {"_id": 1, "title": 1, "summary": 1, "status": 1, "severity": 1,
                        "priority": 1, "kind": 1, "context": 1, "findingTypes": 1,
                        "findingFingerprints": 1}
            ).sort("priority", DESCENDING).limit(limit))}
        if planned.name == "audit":
            report = build_integrated_audit(
                self.db, self.settings.expected_counts_path
            ).to_dict()
            return {"rows": report["checks"], "ok": report["ok"]}
        raise AnalyticsInputError(f"unsupported approved tool: {planned.name}")

    def _answer(
        self,
        plan: AgentPlan,
        executions: list[dict[str, Any]],
        use_narrative: bool = False,
    ) -> ConversationalAnswer:
        rows = []
        limitations = []
        for execution in executions:
            result = execution["result"]
            rows.extend(result.get("rows", []))
            limitations.extend(result.get("warnings", []))
        friendly_rows = [self._friendly_row(row, plan.language) for row in rows[:20]]
        headline, summary = self._summary(plan.language, plan.intent, friendly_rows)
        if use_narrative:
            headline, summary = self._narrative(plan, friendly_rows, headline, summary)
        metrics = [
            Metric(label="Results" if plan.language == "en" else "Resultados", value=str(len(rows))),
            Metric(label="Tools" if plan.language == "en" else "Herramientas", value=str(len(executions))),
        ]
        chart = self._chart(friendly_rows)
        actions = [
            SuggestedAction(
                type="follow_up",
                label="Compare with another period" if plan.language == "en" else "Comparar con otro periodo",
                value="Compare this with the previous week",
            )
        ]
        for row in rows:
            if row.get("fingerprint"):
                actions.insert(0, SuggestedAction(
                    type="investigate",
                    label="Investigate this finding" if plan.language == "en" else "Investigar este hallazgo",
                    value=str(row["fingerprint"]),
                ))
                actions.insert(1, SuggestedAction(
                    type="create_action_plan",
                    label="Create action plan" if plan.language == "en" else "Crear plan operativo",
                    value=str(row["fingerprint"]),
                ))
                break
        return ConversationalAnswer(
            language=plan.language, headline=headline, summary=summary,
            metrics=metrics, columns=list(friendly_rows[0]) if friendly_rows else [],
            rows=friendly_rows, chart=chart,
            limitations=sorted(set(self._translate_limit(item, plan.language) for item in limitations)),
            actions=actions, evidence=executions,
        )

    def _clarification_answer(self, plan: AgentPlan) -> ConversationalAnswer:
        forbidden = plan.intent == "forbidden"
        if plan.language == "es":
            text = (
                "La solicitud contiene una operación prohibida y no se ejecutó ninguna herramienta."
                if forbidden else plan.clarification_question or "Necesito más detalle."
            )
        else:
            text = (
                "The request contains a forbidden operation. No tool was executed."
                if forbidden else plan.clarification_question or "I need more detail."
            )
        return ConversationalAnswer(language=plan.language, headline=text, summary=text)

    @staticmethod
    def _capabilities_answer(language: str) -> ConversationalAnswer:
        if language == "es":
            headline = "Puedo analizar la producción de forma segura."
            summary = (
                "Puedo mostrar pérdidas y defectos, rendimiento de turnos, fallos, "
                "retrabajo, tiempos de ciclo, hallazgos, investigaciones, informes y "
                "la auditoría del sistema. También puedo aplicar filtros y recordar el "
                "contexto de preguntas posteriores."
                " También puedo analizar contextos sintéticos de apoyo a operadores sin crear rankings."
            )
            examples = (
                "¿Dónde perdemos más producción?",
                "¿Cómo rinde el turno 3?",
                "¿Qué hallazgos están abiertos?",
            )
        else:
            headline = "I can safely analyze production performance."
            summary = (
                "I can show production losses and defects, shift performance, failures, "
                "rework, cycle times, findings, investigations, reports, and system audit "
                "status. I can also apply filters and remember follow-up context."
                " I can analyze synthetic operator-support contexts without ranking people."
            )
            examples = (
                "Where are we losing the most production?",
                "How is shift 3 performing?",
                "What findings are open?",
            )
        return ConversationalAnswer(
            language=language,
            headline=headline,
            summary=summary,
            actions=[
                SuggestedAction(type="follow_up", label=example, value=example)
                for example in examples
            ],
        )

    def _narrative(
        self,
        plan: AgentPlan,
        rows: list[dict[str, Any]],
        default_headline: str,
        default_summary: str,
    ) -> tuple[str, str]:
        """Explain verified facts without allowing the model to alter evidence."""
        if not self.use_llm or not rows:
            return default_headline, default_summary
        health = ollama_health()
        models = [
            model for model in (self.settings.ollama_model, self.settings.ollama_fallback_model)
            if model in health.get("models", [])
        ]
        facts = json.dumps(rows[:5], default=str)[:6000]
        for model in models:
            try:
                explainer = ChatOllama(
                    model=model,
                    base_url=self.settings.ollama_url,
                    temperature=0,
                    num_ctx=2048,
                    num_predict=120,
                    keep_alive="10m",
                    sync_client_kwargs={"timeout": NARRATIVE_MODEL_TIMEOUT_SECONDS},
                ).with_structured_output(Narrative)
                narrative = explainer.invoke([
                    (
                        "system",
                        "Explain verified manufacturing analytics to a non-technical user. "
                        "Do not invent causes, values, or recommendations. Use only the supplied "
                        f"facts. Answer in {'Spanish' if plan.language == 'es' else 'English'}.",
                    ),
                    ("human", f"Intent: {plan.intent}\nVerified facts: {facts}"),
                ])
                return narrative.headline, narrative.summary
            except Exception:
                continue
        return default_headline, default_summary

    def _friendly_row(self, row: dict[str, Any], language: str = "en") -> dict[str, Any]:
        labels = {
            "finding_type": "Signal", "title": "Finding", "summary": "Explanation",
            "severity": "Severity", "priority": "Priority", "seenCount": "Times seen",
            "failedSteps": "Failed steps", "lossCount": "Losses",
            "shareOfLoss": "Share of losses", "reworkRate": "Rework rate",
            "retriedSteps": "Retried steps", "steps": "Steps", "samples": "Samples",
            "avgSec": "Average seconds", "p50Sec": "Median seconds",
            "p95Sec": "P95 seconds", "tailRatio": "Tail ratio",
            "creatingFulfillment": "Creating fulfillment",
            "packingFulfillment": "Packing fulfillment", "downtimeMinutes": "Downtime minutes",
            "startedAt": "Started", "shiftNumber": "Shift", "key": "Group",
            "operatorId": "Pseudonymous operator", "operatorCount": "Comparable operators",
            "stationCount": "Comparable stations", "contextSamples": "Comparable samples",
            "retryRate": "Retry rate", "failureRate": "Failure rate",
            "contextRetryRate": "Comparable retry rate",
            "contextFailureRate": "Comparable failure rate",
            "medianCycleSec": "Median cycle seconds",
            "contextMedianCycleSec": "Comparable median cycle seconds",
            "cycleRatio": "Cycle difference ratio", "retryDelta": "Retry difference",
            "failureDelta": "Failure difference", "classification": "Context classification",
            "sufficientEvidence": "Sufficient evidence", "outcome": "Follow-up outcome",
            "interventionId": "Intervention", "retryRateDelta": "Retry-rate change",
            "metric": "Compared metric", "currentValue": "Current period",
            "previousValue": "Previous period", "absoluteChange": "Absolute change",
            "relativeChange": "Relative change", "currentSamples": "Current samples",
            "previousSamples": "Previous samples",
            "expectedCreatingOutput": "Expected creating output",
            "created": "Created products", "expectedPackingOutput": "Expected packing output",
            "finished": "Finished products", "lineId": "Line", "stationId": "Station",
            "stepName": "Operation", "occurredAt": "Occurred",
            "completedProducts": "Completed products", "okProducts": "OK products",
            "okRate": "OK rate", "observedShifts": "Observed shifts",
            "downtimeProxyMinutes": "Downtime proxy minutes",
            "averageDowntimeProxyMinutes": "Average downtime proxy minutes",
            "firstPassCount": "First-pass count", "firstPassYield": "First-pass yield",
        }
        result = {}
        for key, value in row.items():
            if key in {"fingerprint", "observer", "sourceToken", "evidence", "limitations"}:
                continue
            if key == "dimension" and "key" in row:
                continue
            if isinstance(value, ObjectId):
                value = self._entity_name(key, value)
            if key == "stepName":
                value = localize_step_name(value, language)
            if key == "key" and isinstance(value, dict):
                value = self._friendly_group(value, language)
            if isinstance(value, float) and key in {
                "shareOfLoss", "reworkRate", "creatingFulfillment", "packingFulfillment",
                "priority", "retryRate", "failureRate", "contextRetryRate",
                "contextFailureRate", "retryDelta", "failureDelta", "retryRateDelta",
                "relativeChange", "firstPassYield", "okRate",
            }:
                value = f"{value:.1%}"
            elif isinstance(value, float):
                value = round(value, 2)
            result[labels.get(key, key)] = _jsonable(value)
        return result

    def _friendly_group(self, group: dict[str, Any], language: str) -> str:
        parts = []
        for key, value in group.items():
            if isinstance(value, ObjectId):
                value = self._entity_name(key, value)
            if key == "step":
                value = localize_step_name(value, language)
            elif key == "shift":
                value = f"{'Turno' if language == 'es' else 'Shift'} {value}"
            parts.append(str(value))
        return " · ".join(parts)

    def _entity_name(self, key: str, value: ObjectId) -> str:
        collection = (
            "stations" if "station" in key.lower()
            else "lines" if "line" in key.lower()
            else None
        )
        if collection:
            document = self.db[collection].find_one({"_id": value})
            if document:
                name = next(
                    (
                        document.get(field)
                        for field in ("name", "title", "code", "number")
                        if document.get(field)
                    ),
                    None,
                )
                if name is not None:
                    return f"{name} ({value})"
        return str(value)

    @staticmethod
    def _summary(language: str, intent: str, rows: list[dict[str, Any]]) -> tuple[str, str]:
        count = len(rows)
        if language == "es":
            return (
                f"Se encontraron {count} resultados verificables.",
                "La respuesta procede exclusivamente de herramientas analíticas de solo lectura.",
            )
        return (
            f"Found {count} verifiable results.",
            "This answer comes exclusively from approved read-only analytical tools.",
        )

    @staticmethod
    def _translate_limit(text: str, language: str) -> str:
        translations = {
            "High tail ratio is a signal to investigate, not a demonstrated cause.":
                "La cola larga es una señal para investigar, no una causa demostrada.",
            "Scheduled-only shifts are excluded.":
                "Se excluyen los turnos únicamente planificados.",
            "A repeated attempt is a rework signal, not proof of a formal rework order.":
                "Un intento repetido indica posible retrabajo, no demuestra una orden formal.",
        }
        return translations.get(text, text) if language == "es" else text

    @staticmethod
    def _chart(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not rows:
            return None
        preferred_labels = (
            "Group", "Finding", "Signal", "Operation", "Station", "Line",
            "Pseudonymous operator", "Intervention", "Compared metric", "Started", "Shift",
        )
        label_candidates = list(preferred_labels) + [
            key for key in rows[0] if key not in preferred_labels
        ]
        label_key = next(
            (
                key for key in label_candidates
                if key in rows[0]
                and all(not isinstance(row.get(key), (dict, list)) for row in rows)
                and (len(rows) == 1 or len({str(row.get(key)) for row in rows}) > 1)
            ),
            None,
        )
        if not label_key:
            return None

        def numeric_value(value: Any) -> tuple[float | int | None, str]:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return value, ""
            if isinstance(value, str) and value.endswith("%"):
                try:
                    return float(value[:-1]), "%"
                except ValueError:
                    pass
            return None, ""

        preferred_values = (
            "Losses", "Failed steps", "Rework rate", "First-pass yield", "OK rate",
            "Creating fulfillment", "Packing fulfillment", "Finished products",
            "Created products", "Completed products", "Downtime proxy minutes",
            "Downtime minutes", "P95 seconds", "Tail ratio", "Retried steps", "Samples",
        )
        value_candidates = list(preferred_values) + [
            key for key in rows[0] if key not in preferred_values
        ]
        value_key = next(
            (
                key for key in value_candidates
                if key != label_key and numeric_value(rows[0].get(key))[0] is not None
            ),
            None,
        )
        if not value_key:
            return None
        data = []
        suffix = ""
        for row in rows[:10]:
            value, row_suffix = numeric_value(row.get(value_key))
            if value is None:
                continue
            suffix = row_suffix or suffix
            data.append({**row, value_key: value})
        if not data:
            return None
        return {
            "type": "bar", "labelKey": label_key, "valueKey": value_key,
            "valueSuffix": suffix, "data": data,
        }
