"""Controlled investigator that expands observer findings using approved tools."""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from .analytics import TOOLS, ToolResult, run_tool
from .config import get_settings
from .db import can_write_analytics, require_analytics_write
from .observer import FINDINGS_COLLECTION, OBSERVER_NAME, _jsonable


INVESTIGATIONS_COLLECTION = "_mip_investigations"
AGENT_RUNS_COLLECTION = "_mip_agent_runs"
PROMPT_VERSION = "investigator_v1"


@dataclass(frozen=True)
class ToolCall:
    tool: str
    parameters: dict[str, Any]
    purpose: str


@dataclass(frozen=True)
class InvestigationPlan:
    finding_type: str
    question: str
    tool_calls: list[ToolCall]


@dataclass(frozen=True)
class InvestigationResult:
    investigation_id: str
    run_id: str
    status: str
    finding_fingerprint: str
    mode: str
    model: str | None
    tool_runs: int
    facts: int
    hypotheses: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _base_parameters(finding: dict[str, Any]) -> dict[str, Any]:
    original = finding.get("evidence", {}).get("parameters", {})
    return {
        key: original[key]
        for key in ("start", "end")
        if original.get(key) not in (None, "")
    }


def _subject_filters(subject: Any) -> dict[str, Any]:
    if not isinstance(subject, dict):
        return {}
    filters: dict[str, Any] = {}
    if subject.get("step") not in (None, ""):
        filters["step_name"] = subject["step"]
    if subject.get("station") not in (None, ""):
        filters["station_id"] = subject["station"]
    return filters


def build_plan(finding: dict[str, Any]) -> InvestigationPlan:
    """Create a deterministic and auditable investigation plan."""
    finding_type = finding["finding_type"]
    base = _base_parameters(finding)
    subject = finding.get("subject")
    filters = _subject_filters(subject)
    calls: list[ToolCall] = []

    if finding_type == "loss_concentration":
        for dimension in ("defect_code", "product_type", "creation_station"):
            calls.append(ToolCall(
                "production_loss_ranking",
                {**base, "dimension": dimension, "limit": 10},
                f"Compare completed NOK concentration by {dimension}.",
            ))
    elif finding_type == "low_shift_fulfillment":
        subject = subject if isinstance(subject, dict) else {}
        calls.append(ToolCall(
            "shift_performance",
            {
                **base,
                "line_id": subject.get("lineId"),
                "shift_number": subject.get("shiftNumber"),
                "limit": 20,
            },
            "Compare the affected line and shift against other observed dates.",
        ))
    elif finding_type in {
        "step_failure_concentration", "high_rework_signal", "cycle_time_long_tail"
    }:
        calls.extend([
            ToolCall(
                "step_failure_ranking",
                {**base, **filters, "dimension": "step_station", "limit": 10},
                "Measure completed NOK failures for the affected step group.",
            ),
            ToolCall(
                "step_rework_rate",
                {
                    **base, **filters, "dimension": "step_station",
                    "min_samples": 1, "limit": 10,
                },
                "Measure repeated attempts for the affected step group.",
            ),
            ToolCall(
                "cycle_time_anomalies",
                {
                    **base, **filters, "dimension": "step_station",
                    "min_samples": 1, "limit": 10,
                },
                "Measure cycle-time dispersion for the affected step group.",
            ),
        ])
    elif finding_type in {
        "possible_operator_support_opportunity", "station_context_issue",
        "shift_context_issue",
    }:
        subject = subject if isinstance(subject, dict) else {}
        workforce = {
            **base,
            "operator_id": subject.get("operatorId"),
            "station_id": subject.get("station"),
            "step_name": subject.get("step"),
            "limit": 20,
        }
        calls.extend([
            ToolCall(
                "operator_context_performance", workforce,
                "Confirm sample sufficiency and compare only equivalent contexts.",
            ),
            ToolCall(
                "operator_station_comparison", workforce,
                "Check whether the signal continues when the operator or station changes.",
            ),
            ToolCall(
                "intervention_follow_up", workforce,
                "Review related synthetic support interventions.",
            ),
        ])
    elif finding_type in {"intervention_improvement", "intervention_needs_follow_up"}:
        subject = subject if isinstance(subject, dict) else {}
        calls.append(ToolCall(
            "intervention_follow_up",
            {
                **base, "operator_id": subject.get("operatorId"),
                "station_id": subject.get("station"), "step_name": subject.get("step"),
                "limit": 20,
            },
            "Compare equivalent before and after intervention windows.",
        ))
    else:
        raise ValueError(f"unsupported finding type: {finding_type}")

    return InvestigationPlan(
        finding_type=finding_type,
        question=f"What additional evidence explains or contextualizes {finding_type}?",
        tool_calls=calls[:get_settings().investigation_max_tool_calls],
    )


def _fact(tool_result: ToolResult, row: dict[str, Any]) -> dict[str, Any]:
    return {
        "statement": f"{tool_result.tool} returned an observed result.",
        "tool": tool_result.tool,
        "parameters": _jsonable(tool_result.parameters),
        "row": _jsonable(row),
    }


def _hypotheses(finding_type: str, has_evidence: bool) -> list[dict[str, str]]:
    if not has_evidence:
        return []
    hypotheses = {
        "loss_concentration": "The loss concentration may be associated with one product, station, or defect category.",
        "low_shift_fulfillment": "The output gap may recur for the same line or shift number.",
        "step_failure_concentration": "Failures may coincide with repeated attempts or unstable cycle time.",
        "high_rework_signal": "Repeated attempts may coincide with failures or unstable cycle time.",
        "cycle_time_long_tail": "The long tail may coincide with repeated attempts or failed steps.",
        "possible_operator_support_opportunity": "The signal may reflect training, assignment, product mix, station conditions, or unrecorded context.",
        "station_context_issue": "The signal may be associated with station-wide conditions rather than an individual operator.",
        "shift_context_issue": "The signal may be associated with shift-wide conditions rather than an individual operator.",
        "intervention_improvement": "The observed improvement may coincide with the support intervention but does not prove causality.",
        "intervention_needs_follow_up": "The intervention outcome may require additional operational follow-up.",
    }
    return [{
        "statement": hypotheses[finding_type],
        "classification": "hypothesis_not_causality",
        "requiredCheck": "Review linked evidence and validate with operational context.",
    }]


class OllamaNarrator:
    """Optional narrative layer; structured evidence remains authoritative."""

    def __init__(self, url: str | None = None, model: str | None = None):
        settings = get_settings()
        self.url = (url or settings.ollama_url).rstrip("/")
        self.model = model or settings.ollama_model
        self.timeout = settings.ollama_timeout_seconds

    def narrate(self, context: dict[str, Any]) -> str:
        prompt = (
            "Resume esta investigacion industrial en espanol. Usa solo los hechos "
            "incluidos, separa hechos de hipotesis, no afirmes causalidad y menciona "
            "las limitaciones. Responde en menos de 180 palabras.\n\n"
            + json.dumps(context, ensure_ascii=False, default=str)
        )
        payload = json.dumps({
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{self.url}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        text = re.sub(r"<think>.*?</think>", "", result.get("response", ""), flags=re.S)
        if not text.strip():
            raise RuntimeError("Ollama returned an empty narrative")
        return text.strip()


class Investigator:
    def __init__(self, db: Database, narrator: OllamaNarrator | None = None):
        self.db = db
        self.narrator = narrator or OllamaNarrator()
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        if not can_write_analytics(self.db):
            return
        self.db[INVESTIGATIONS_COLLECTION].create_index(
            [("findingFingerprint", ASCENDING), ("sourceToken", ASCENDING)],
            unique=True,
        )
        self.db[INVESTIGATIONS_COLLECTION].create_index([("createdAt", DESCENDING)])
        self.db[AGENT_RUNS_COLLECTION].create_index([("startedAt", DESCENDING)])

    def next(self, limit: int = 1, force: bool = False, use_llm: bool = True) -> list[InvestigationResult]:
        if not 1 <= limit <= 20:
            raise ValueError("limit must be between 1 and 20")
        findings = list(self.db[FINDINGS_COLLECTION].find({
            "observer": OBSERVER_NAME,
            "status": "open",
        }).sort([("priority", DESCENDING), ("lastSeenAt", DESCENDING)]).limit(limit))
        return [self.investigate(finding, force=force, use_llm=use_llm) for finding in findings]

    def investigate_fingerprint(
        self, fingerprint: str, force: bool = False, use_llm: bool = True
    ) -> InvestigationResult:
        finding = self.db[FINDINGS_COLLECTION].find_one({
            "observer": OBSERVER_NAME,
            "fingerprint": fingerprint,
        })
        if not finding:
            raise ValueError(f"unknown finding fingerprint: {fingerprint}")
        return self.investigate(finding, force=force, use_llm=use_llm)

    def investigate(
        self, finding: dict[str, Any], force: bool = False, use_llm: bool = True
    ) -> InvestigationResult:
        require_analytics_write(self.db, "investigation")
        source_token = finding["sourceToken"]
        existing = self.db[INVESTIGATIONS_COLLECTION].find_one({
            "findingFingerprint": finding["fingerprint"],
            "sourceToken": source_token,
        })
        if existing and not force:
            self.db[FINDINGS_COLLECTION].update_one(
                {"_id": finding["_id"]},
                {"$set": {
                    "lastInvestigationId": existing["_id"],
                    "investigationStatus": existing["status"],
                    "investigatedAt": existing["completedAt"],
                }},
            )
            return self._result_from_document(existing, status="already_investigated")

        run_id = str(uuid4())
        investigation_id = str(uuid4())
        started_at = datetime.now(timezone.utc)
        self.db[AGENT_RUNS_COLLECTION].insert_one({
            "_id": run_id,
            "status": "running",
            "startedAt": started_at,
            "findingFingerprint": finding["fingerprint"],
            "promptVersion": PROMPT_VERSION,
        })
        try:
            plan = build_plan(finding)
            tool_results = [
                {
                    "purpose": call.purpose,
                    "result": run_tool(self.db, call.tool, call.parameters),
                }
                for call in plan.tool_calls
                if call.tool in TOOLS
            ]
            facts = [
                _fact(item["result"], row)
                for item in tool_results
                for row in item["result"].rows
            ]
            hypotheses = _hypotheses(finding["finding_type"], bool(facts))
            limitations = sorted(set(
                finding.get("limitations", [])
                + [warning for item in tool_results for warning in item["result"].warnings]
                + ["Dynamic MongoDB queries are disabled; only registered tools were executed."]
            ))
            status = "completed" if facts else "insufficient_evidence"
            context = {
                "finding": {
                    "type": finding["finding_type"],
                    "summary": finding["summary"],
                    "subject": _jsonable(finding.get("subject")),
                },
                "facts": facts,
                "hypotheses": hypotheses,
                "limitations": limitations,
            }
            mode = "deterministic"
            model = None
            narrative = (
                f"La investigacion encontro {len(facts)} resultados estructurados "
                f"mediante {len(tool_results)} herramientas registradas. Las hipotesis "
                "requieren validacion operativa y no demuestran causalidad." if facts else
                "La investigacion se detuvo por falta de evidencia adicional."
            )
            llm_draft = None
            llm_error = None
            if use_llm:
                try:
                    llm_draft = self.narrator.narrate(context)
                    mode = "ollama"
                    model = self.narrator.model
                except Exception as exc:
                    llm_error = str(exc)

            document = {
                "_id": investigation_id,
                "findingFingerprint": finding["fingerprint"],
                "sourceToken": source_token,
                "runId": run_id,
                "status": status,
                "createdAt": started_at,
                "completedAt": datetime.now(timezone.utc),
                "promptVersion": PROMPT_VERSION,
                "mode": mode,
                "model": model,
                "plan": _jsonable(asdict(plan)),
                "toolRuns": [{
                    "purpose": item["purpose"],
                    **_jsonable(item["result"].to_dict()),
                } for item in tool_results],
                "facts": facts,
                "hypotheses": hypotheses,
                "limitations": limitations,
                "narrative": narrative,
                "llmDraft": llm_draft,
                "llmError": llm_error,
            }
            if existing and force:
                document["_id"] = existing["_id"]
                self.db[INVESTIGATIONS_COLLECTION].replace_one({"_id": existing["_id"]}, document)
            else:
                self.db[INVESTIGATIONS_COLLECTION].insert_one(document)
            self.db[FINDINGS_COLLECTION].update_one(
                {"_id": finding["_id"]},
                {"$set": {
                    "lastInvestigationId": document["_id"],
                    "investigationStatus": status,
                    "investigatedAt": document["completedAt"],
                }},
            )
            self.db[AGENT_RUNS_COLLECTION].update_one({"_id": run_id}, {"$set": {
                "status": status,
                "completedAt": document["completedAt"],
                "investigationId": document["_id"],
                "toolRuns": len(tool_results),
                "facts": len(facts),
            }})
            return self._result_from_document(document)
        except Exception as exc:
            self.db[AGENT_RUNS_COLLECTION].update_one({"_id": run_id}, {"$set": {
                "status": "failed",
                "completedAt": datetime.now(timezone.utc),
                "error": str(exc),
            }})
            raise

    @staticmethod
    def _result_from_document(
        document: dict[str, Any], status: str | None = None
    ) -> InvestigationResult:
        return InvestigationResult(
            str(document["_id"]),
            document["runId"],
            status or document["status"],
            document["findingFingerprint"],
            document["mode"],
            document.get("model"),
            len(document.get("toolRuns", [])),
            len(document.get("facts", [])),
            len(document.get("hypotheses", [])),
        )

    def list(self, limit: int = 20) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        return list(self.db[INVESTIGATIONS_COLLECTION].find(
            {}, {"toolRuns": 0, "facts": 0}
        ).sort("createdAt", DESCENDING).limit(limit))
