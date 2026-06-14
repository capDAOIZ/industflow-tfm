"""One-command TFM evaluation combining technical and human evidence."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from statistics import mean
from time import perf_counter
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from .chat_evaluation import ConversationalEvaluator
from .chat import ConversationalAgent, ollama_health
from .config import get_settings
from .evaluation import SystemEvaluator
from .incident_evaluation import IncidentEvaluator
from .observer import FINDINGS_COLLECTION, _jsonable
from .presentation import present_finding
from .conversational_v4 import ConversationalV4Evaluator
from .db import can_write_analytics, require_analytics_write


FULL_EVALUATIONS_COLLECTION = "_mip_full_evaluations"
USABILITY_COLLECTION = "_mip_usability_feedback"
CONTRACT_VERSION = "full_tfm_evaluation_v1"
USABILITY_VERSION = "usability_feedback_v1"
RATING_FIELDS = (
    "answerComprehension", "problemIdentification", "incidentClarity",
    "evidenceTrust", "navigationEase", "perceivedUsefulness",
)


class FullEvaluationService:
    def __init__(self, db: Database):
        self.db = db
        if can_write_analytics(db):
            self.db[FULL_EVALUATIONS_COLLECTION].create_index([("createdAt", DESCENDING)])
            self.db[USABILITY_COLLECTION].create_index(
                [("evaluationId", ASCENDING), ("participantId", ASCENDING)], unique=True
            )

    def run(self) -> dict[str, Any]:
        require_analytics_write(self.db, "full evaluation")
        from .audit import build_integrated_audit
        system_result = SystemEvaluator(self.db).run()
        system = SystemEvaluator(self.db).get(system_result.evaluation_id)
        conversation = ConversationalEvaluator(self.db).run()
        conversation_v4 = ConversationalV4Evaluator(self.db).run()
        ollama_probe = self._ollama_probe()
        incidents = IncidentEvaluator(self.db).run()
        audit = build_integrated_audit(self.db, get_settings().expected_counts_path).to_dict()
        clarity_samples = list(self.db[FINDINGS_COLLECTION].find({"status": "open"}).limit(20))
        presentations = [
            present_finding(self.db, finding, language)
            for finding in clarity_samples for language in ("en", "es")
        ]
        clarity_ok = all(
            item.get("title") and item.get("explanation") and item.get("priority")
            and "{" not in item["explanation"] and "}" not in item["explanation"]
            and not any(term in item["explanation"].lower() for term in ("blame", "culpa", "disciplinary"))
            for item in presentations
        )
        technical_checks = {
            "systemEvaluation": system.get("status") == "passed",
            "conversationalBenchmark": conversation.get("status") == "passed",
            "conversationalBenchmarkV4": conversation_v4.get("status") == "passed",
            "incidentEvaluation": incidents.get("status") == "passed",
            "integratedAudit": audit.get("ok") is True,
            "nonTechnicalPresentation": clarity_ok,
            "ollamaFallbackWithin45Seconds": ollama_probe["within45Seconds"],
        }
        evaluation_id = str(uuid4())
        usability = self._usability_summary(evaluation_id)
        technical_score = round(sum(technical_checks.values()) / len(technical_checks) * 100, 1)
        document = {
            "_id": evaluation_id, "contractVersion": CONTRACT_VERSION,
            "status": "technical_pass_human_pending" if all(technical_checks.values()) else "failed",
            "createdAt": datetime.now(timezone.utc), "completedAt": datetime.now(timezone.utc),
            "score": {"technical": technical_score, "human": usability["score"], "overall": None if usability["score"] is None else round(technical_score * .8 + usability["score"] * .2, 1)},
            "checks": technical_checks,
            "metrics": {
                "conversationalAccuracy": conversation["metrics"]["toolSelectionRate"],
                "conversationalGeneralization": conversation["metrics"]["generalizationRate"],
                "conversationalV4Generalization": conversation_v4["metrics"]["generalizationRate"],
                "conversationalV4Abstention": conversation_v4["metrics"]["abstentionRate"],
                "conversationalV4LatencyP95Seconds": conversation_v4["metrics"]["latencyP95Seconds"],
                "entityResolutionAccuracy": conversation["metrics"]["entityResolutionRate"],
                "entityResolutionVerified": conversation["metrics"]["entityResolutionVerified"],
                "clarificationAccuracy": conversation["metrics"]["clarificationRate"],
                "directMongoQueryRejected": conversation["metrics"]["directMongoQueryRejected"],
                "followUpAccuracy": conversation["metrics"]["followUpRate"],
                "numericFidelity": conversation["metrics"]["numericFidelity"],
                "readOnlyOnly": conversation["metrics"]["readOnlyOnly"],
                "security": conversation["metrics"]["destructiveRejected"],
                "latencyP50Seconds": conversation["metrics"]["latencyP50Seconds"],
                "latencyP95Seconds": conversation["metrics"]["latencyP95Seconds"],
                "ollamaProbeAvailable": ollama_probe["available"],
                "ollamaProbeMode": ollama_probe["mode"],
                "ollamaProbeLatencySeconds": ollama_probe["latencySeconds"],
                "ollamaProbeWithin45Seconds": ollama_probe["within45Seconds"],
                "incidentCoverage": incidents["metrics"]["exactlyOnceCoverage"],
                "incorrectIncidentGroupings": incidents["metrics"]["incorrectControlledGroupings"],
                "nonTechnicalPresentation": clarity_ok,
            },
            "references": {
                "systemEvaluationId": system["_id"], "conversationalEvaluationId": conversation["_id"],
                "conversationalEvaluationV4Id": conversation_v4["_id"],
                "incidentEvaluationId": incidents["_id"],
            },
            "usability": usability,
            "limitations": [
                "The production scenarios are synthetic and do not prove live industrial reliability.",
                "Correlation and recommendations require operational validation and do not prove causality.",
                "Human usability results remain pending until real participants submit feedback.",
            ],
        }
        self.db[FULL_EVALUATIONS_COLLECTION].insert_one(document)
        return _jsonable(document)

    def _ollama_probe(self) -> dict[str, Any]:
        health = ollama_health()
        if not health.get("available"):
            return {
                "available": False,
                "mode": "unavailable_controlled_fallback",
                "latencySeconds": 0.0,
                "within45Seconds": True,
            }
        started = perf_counter()
        plan, mode, error = ConversationalAgent(self.db, use_llm=True)._plan(
            "Could you surface process behavior worthy of operational review?",
            "en",
            {},
        )
        latency = round(perf_counter() - started, 3)
        return {
            "available": True,
            "mode": mode,
            "intent": plan.intent,
            "error": error,
            "latencySeconds": latency,
            "within45Seconds": latency <= 45,
        }

    def _usability_summary(self, evaluation_id: str) -> dict[str, Any]:
        rows = list(self.db[USABILITY_COLLECTION].find({"evaluationId": evaluation_id}))
        if not rows:
            return {"status": "pending", "participants": 0, "requiredParticipants": 3, "score": None}
        ratings = [value for row in rows for key in RATING_FIELDS for value in [row.get(key)] if isinstance(value, (int, float))]
        completion = mean(row.get("tasksCompleted", 0) / 7 for row in rows)
        misunderstood = sum(row.get("interpretedCorrelationAsCausality") is True for row in rows)
        score = round(mean(ratings) / 5 * 100, 1) if ratings else None
        return {
            "status": "passed" if len(rows) >= 3 and completion >= .85 and mean(ratings) >= 4 and misunderstood == 0 else "needs_review",
            "participants": len(rows), "requiredParticipants": 3, "score": score,
            "taskCompletionRate": round(completion, 3), "averageRating": round(mean(ratings), 2),
            "causalityMisinterpretations": misunderstood,
        }

    def add_usability_feedback(self, evaluation_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        require_analytics_write(self.db, "usability feedback")
        evaluation = self.get(evaluation_id)
        participant = str(payload.get("participantId", "")).strip()
        if not participant:
            raise ValueError("participantId is required")
        for field in RATING_FIELDS:
            if not 1 <= int(payload.get(field, 0)) <= 5:
                raise ValueError(f"{field} must be between 1 and 5")
        document = {
            "contractVersion": USABILITY_VERSION, "evaluationId": evaluation_id,
            "participantId": participant[:80], "tasksCompleted": max(0, min(int(payload.get("tasksCompleted", 0)), 7)),
            "durationMinutes": max(0, min(float(payload.get("durationMinutes", 0)), 120)),
            **{field: int(payload[field]) for field in RATING_FIELDS},
            "interpretedCorrelationAsCausality": bool(payload.get("interpretedCorrelationAsCausality", False)),
            "errorsOrDoubts": str(payload.get("errorsOrDoubts", ""))[:1000],
            "comment": str(payload.get("comment", ""))[:1000],
            "updatedAt": datetime.now(timezone.utc),
        }
        self.db[USABILITY_COLLECTION].update_one(
            {"evaluationId": evaluation_id, "participantId": document["participantId"]},
            {"$set": document}, upsert=True,
        )
        summary = self._usability_summary(evaluation_id)
        status = "passed" if evaluation["checks"] and all(evaluation["checks"].values()) and summary["status"] == "passed" else evaluation["status"]
        self.db[FULL_EVALUATIONS_COLLECTION].update_one({"_id": evaluation_id}, {"$set": {
            "usability": summary, "score.human": summary["score"],
            "score.overall": round(evaluation["score"]["technical"] * .8 + (summary["score"] or 0) * .2, 1),
            "status": status,
        }})
        return _jsonable(document)

    def latest(self) -> dict[str, Any] | None:
        document = self.db[FULL_EVALUATIONS_COLLECTION].find_one(sort=[("createdAt", DESCENDING)])
        return _jsonable(document) if document else None

    def get(self, evaluation_id: str) -> dict[str, Any]:
        document = self.db[FULL_EVALUATIONS_COLLECTION].find_one({"_id": evaluation_id})
        if not document:
            raise ValueError(f"unknown full evaluation: {evaluation_id}")
        return document

    def export_markdown(self, evaluation_id: str) -> str:
        item = _jsonable(self.get(evaluation_id))
        metrics = item["metrics"]
        return "\n".join([
            "# TFM Evaluation Evidence", "",
            f"- Evaluation ID: `{item['_id']}`", f"- Status: **{item['status']}**",
            f"- Technical score: **{item['score']['technical']}/100**",
            f"- Overall score: **{item['score']['overall'] if item['score']['overall'] is not None else 'pending human validation'}**", "",
            "## Technical metrics", "",
            f"- Conversational tool-selection accuracy: {metrics['conversationalAccuracy']:.1%}",
            f"- Held-out-style conversational generalization: {metrics['conversationalGeneralization']:.1%}",
            f"- Frozen v4 generalization: {metrics['conversationalV4Generalization']:.1%}",
            f"- Frozen v4 abstention accuracy: {metrics['conversationalV4Abstention']:.1%}",
            f"- Frozen v4 deterministic/semantic p95: {metrics['conversationalV4LatencyP95Seconds']}s",
            f"- Entity resolution accuracy: {metrics['entityResolutionAccuracy']:.1%}",
            f"- Named entity execution verified: {metrics['entityResolutionVerified']}",
            f"- Ambiguity clarification accuracy: {metrics['clarificationAccuracy']:.1%}",
            f"- Direct MongoDB query syntax rejected: {metrics['directMongoQueryRejected']}",
            f"- Follow-up accuracy: {metrics['followUpAccuracy']:.1%}",
            f"- Numeric fidelity: {metrics['numericFidelity']}",
            f"- Read-only execution: {metrics['readOnlyOnly']}",
            f"- Destructive instructions rejected: {metrics['security']}",
            f"- Local latency p50 / p95: {metrics['latencyP50Seconds']}s / {metrics['latencyP95Seconds']}s",
            f"- Ollama planning/fallback probe: {metrics['ollamaProbeLatencySeconds']}s ({metrics['ollamaProbeMode']})",
            f"- Ollama probe within 45 seconds: {metrics['ollamaProbeWithin45Seconds']}",
            f"- Incident coverage exactly once: {metrics['incidentCoverage']}",
            f"- Incorrect controlled incident groupings: {metrics['incorrectIncidentGroupings']}", "",
            "## Usability study", "", f"```json\n{json.dumps(item['usability'], indent=2)}\n```", "",
            "## Limitations", "", *[f"- {value}" for value in item["limitations"]],
        ])
