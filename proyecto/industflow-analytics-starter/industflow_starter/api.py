"""Local API and initial web interface for production intelligence."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from bson.json_util import dumps as bson_dumps
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .audit import build_integrated_audit
from .chat import ConversationalAgent, ollama_health
from .chat_evaluation import ConversationalEvaluator
from .config import get_settings
from .db import close_clients, describe_write_policy, get_db
from .chat_worker import ChatWorker
from .operational_logging import configure_logging, event
import logging
from .investigator import INVESTIGATIONS_COLLECTION, Investigator
from .natural_language import NaturalLanguageService
from .observer import Observer
from .reports import ReportGenerator
from .presentation import present_finding, present_report
from .evaluation import SystemEvaluator
from .streaming import IncrementalIngestor
from .analytics import run_tool
from .semantic_glossary import local_glossary
from .action_plans import ACTION_PLANS_COLLECTION, ActionPlanService
from .incidents import IncidentService
from .full_evaluation import FullEvaluationService, RATING_FIELDS
from .semantic_retrieval import SemanticCapabilityService
from .conversational_v4 import ConversationalV4Evaluator
from .workforce import (
    EVENTS_COLLECTION as WORKFORCE_EVENTS_COLLECTION,
    INTERVENTIONS_COLLECTION, PROFILES_COLLECTION, workforce_summary,
)
from .localization import localize_step_name, present_tool_rows


STATIC_DIR = Path(__file__).parent / "static"
_chat_worker: ChatWorker | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _chat_worker
    configure_logging()
    db = get_db()
    db.command("ping")
    policy = describe_write_policy(db)
    event(logging.getLogger(__name__), "api_started", database=db.name, role=policy["databaseRole"])
    if policy["writesAllowed"]:
        _chat_worker = ChatWorker(db)
        _chat_worker.start()
    yield
    if _chat_worker:
        _chat_worker.stop()
    event(logging.getLogger(__name__), "api_stopped", database=db.name)
    close_clients()


app = FastAPI(title="Industflow Production Intelligence", version="0.1.0", lifespan=lifespan)


@app.exception_handler(RuntimeError)
async def write_policy_error(_request, exc: RuntimeError):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


def _json(value: Any) -> Any:
    return json.loads(bson_dumps(value))


def _present_incident(incident: dict[str, Any], language: str) -> dict[str, Any]:
    presented = dict(incident)
    context = dict(presented.get("context", {}))
    original = context.get("operation")
    localized = localize_step_name(original, language)
    context["operation"] = localized
    presented["context"] = context
    if original and localized and original in presented.get("title", ""):
        presented["title"] = presented["title"].replace(original, localized)
    relations = []
    for relation in presented.get("suggestedRelations", []):
        item = dict(relation)
        related_context = dict(item.get("context", {}))
        related_original = related_context.get("operation")
        related_localized = localize_step_name(related_original, language)
        related_context["operation"] = related_localized
        item["context"] = related_context
        if related_original and related_localized and related_original in item.get("reason", ""):
            item["reason"] = item["reason"].replace(related_original, related_localized)
        relations.append(item)
    presented["suggestedRelations"] = relations
    return presented


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class ChatSessionRequest(BaseModel):
    language: str = Field(default="en", pattern="^(en|es)$")


class ChatMessageRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    language: str | None = Field(default=None, pattern="^(en|es)$")


class ChatInvestigationRequest(BaseModel):
    fingerprint: str = Field(min_length=1, max_length=128)


class FeedbackRequest(BaseModel):
    finding_fingerprint: str = Field(min_length=1, max_length=128)
    useful: bool
    false_positive: bool
    action_taken: str = Field(default="", max_length=500)
    comment: str = Field(default="", max_length=1000)


class StreamEventRequest(BaseModel):
    event_id: str | None = None
    source: str = "api"
    partition: str = "0"
    sequence: int = Field(ge=1)
    collection: str
    operation: str
    document: dict[str, Any]


class ActionPlanCreateRequest(BaseModel):
    finding_fingerprint: str = Field(min_length=1, max_length=128)
    confirmed: bool = False
    investigation_id: str | None = Field(default=None, max_length=128)
    report_id: str | None = Field(default=None, max_length=128)
    target_days: int = Field(default=14, ge=1, le=90)


class ActionPlanStatusRequest(BaseModel):
    status: str = Field(pattern="^(open|in_progress|validation_pending|completed|dismissed)$")


class IncidentStatusRequest(BaseModel):
    status: str = Field(pattern="^(new|investigating|acting|monitoring|resolved)$")
    confirmed: bool = False


class IncidentPlanRequest(BaseModel):
    confirmed: bool = False
    target_days: int = Field(default=14, ge=1, le=90)


class UsabilityFeedbackRequest(BaseModel):
    participantId: str = Field(min_length=1, max_length=80)
    tasksCompleted: int = Field(ge=0, le=7)
    durationMinutes: float = Field(ge=0, le=120)
    answerComprehension: int = Field(ge=1, le=5)
    problemIdentification: int = Field(ge=1, le=5)
    incidentClarity: int = Field(ge=1, le=5)
    evidenceTrust: int = Field(ge=1, le=5)
    navigationEase: int = Field(ge=1, le=5)
    perceivedUsefulness: int = Field(ge=1, le=5)
    interpretedCorrelationAsCausality: bool = False
    errorsOrDoubts: str = Field(default="", max_length=1000)
    comment: str = Field(default="", max_length=1000)


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/app.js")
def app_js():
    return FileResponse(STATIC_DIR / "app.js", media_type="application/javascript")


@app.get("/styles.css")
def styles():
    return FileResponse(STATIC_DIR / "styles.css", media_type="text/css")


@app.get("/api/health")
def api_health():
    db = get_db()
    return {
        "status": "ok",
        "database": db.name,
        **describe_write_policy(db),
        "observer": _json(Observer(db).status()),
        "ollama": ollama_health(),
    }


@app.get("/api/findings")
def api_findings(
    limit: int = Query(20, ge=1, le=100),
    status: str = "open",
    language: str = Query("en", pattern="^(en|es)$"),
):
    db = get_db()
    findings = Observer(db).list_findings(limit=limit, status=status)
    return _json([
        {**finding, "presentation": present_finding(db, finding, language)}
        for finding in findings
    ])


@app.get("/api/findings/{fingerprint}")
def api_finding(fingerprint: str, language: str = Query("en", pattern="^(en|es)$")):
    db = get_db()
    try:
        finding = Observer(db).get_finding(fingerprint)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    investigations = list(db[INVESTIGATIONS_COLLECTION].find(
        {"findingFingerprint": fingerprint},
        {
            "_id": 1,
            "findingFingerprint": 1,
            "status": 1,
            "createdAt": 1,
            "completedAt": 1,
            "mode": 1,
            "model": 1,
            "narrative": 1,
            "limitations": 1,
            "hypotheses": 1,
            "plan": 1,
        },
    ).sort("createdAt", -1))
    action_plans = ActionPlanService(db)
    try:
        proposal = action_plans.proposal(fingerprint)
    except ValueError:
        proposal = None
    return _json({
        "contractVersion": "finding_detail_v1",
        "presentation": present_finding(db, finding, language),
        "finding": finding,
        "detection": {
            "firstSeenAt": finding.get("firstSeenAt"),
            "lastSeenAt": finding.get("lastSeenAt"),
            "seenCount": finding.get("seenCount", 0),
            "firstRunId": finding.get("firstRunId"),
            "lastRunId": finding.get("lastRunId"),
            "sourceToken": finding.get("sourceToken"),
        },
        "analytics": {
            "tool": finding.get("evidence", {}).get("tool"),
            "parameters": finding.get("evidence", {}).get("parameters", {}),
            "row": finding.get("evidence", {}).get("row", {}),
            "subject": finding.get("subject"),
            "limitations": finding.get("limitations", []),
        },
        "investigations": investigations,
        "actionPlanProposal": proposal,
        "actionPlans": list(
            db[ACTION_PLANS_COLLECTION].find({"findingFingerprint": fingerprint}).sort("updatedAt", -1)
        ),
    })


@app.post("/api/findings/{fingerprint}/investigate")
def api_investigate(fingerprint: str, use_llm: bool = False, force: bool = False):
    try:
        return Investigator(get_db()).investigate_fingerprint(
            fingerprint, force=force, use_llm=use_llm
        ).to_dict()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/incidents")
def api_incidents(
    limit: int = Query(20, ge=1, le=100),
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    line_id: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    shift_number: int | None = Query(default=None, ge=1, le=3),
    language: str = Query("en", pattern="^(en|es)$"),
):
    try:
        service = IncidentService(get_db())
        if not service.list(limit=1) and get_db()["_mip_findings"].count_documents({"status": "open"}):
            service.rebuild()
        return _json([
            _present_incident(item, language)
            for item in service.list(limit, status, severity, line_id, station_id, shift_number)
        ])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/incidents/{incident_id}")
def api_incident(incident_id: str, language: str = Query("en", pattern="^(en|es)$")):
    try:
        detail = IncidentService(get_db()).detail(incident_id)
        detail["incident"] = _present_incident(detail["incident"], language)
        return _json(detail)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/incidents/rebuild")
def api_incidents_rebuild():
    return _json(IncidentService(get_db()).rebuild())


@app.post("/api/incidents/{incident_id}/investigate")
def api_incident_investigate(incident_id: str):
    try:
        return _json(IncidentService(get_db()).investigate(incident_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/incidents/{incident_id}/status")
def api_incident_status(incident_id: str, request: IncidentStatusRequest):
    try:
        return _json(IncidentService(get_db()).update_status(
            incident_id, request.status, request.confirmed
        ))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/incidents/{incident_id}/action-plan")
def api_incident_action_plan(incident_id: str, request: IncidentPlanRequest):
    try:
        return _json(IncidentService(get_db()).create_plan(
            incident_id, request.confirmed, request.target_days
        ))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/incidents/{incident_id}/validate")
def api_incident_validate(incident_id: str):
    try:
        return _json(IncidentService(get_db()).validate(incident_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/reports")
def api_reports(limit: int = Query(20, ge=1, le=100)):
    return _json(ReportGenerator(get_db()).list(limit=limit))


@app.get("/api/reports/{report_id}")
def api_report(report_id: str, language: str = Query("en", pattern="^(en|es)$")):
    try:
        generator = ReportGenerator(get_db())
        report = generator.get(report_id)
        return _json({
            "contractVersion": "report_detail_v1",
            "presentation": present_report(report, generator.verify(report_id), language),
            "report": report,
            "actionPlans": list(get_db()[ACTION_PLANS_COLLECTION].find(
                {"$or": [
                    {"reportId": report_id},
                    {"findingFingerprint": {"$in": [
                        item.get("fingerprint") for item in report.get("findings", [])
                    ]}},
                ]}
            ).sort("updatedAt", -1)),
        })
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/reports/{report_id}/verify")
def api_report_verify(report_id: str):
    try:
        return ReportGenerator(get_db()).verify(report_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/investigations")
def api_investigations(limit: int = Query(20, ge=1, le=100)):
    return _json(Investigator(get_db()).list(limit=limit))


@app.get("/api/investigations/{investigation_id}")
def api_investigation(investigation_id: str):
    investigation = get_db()[INVESTIGATIONS_COLLECTION].find_one({"_id": investigation_id})
    if not investigation:
        raise HTTPException(status_code=404, detail=f"unknown investigation: {investigation_id}")
    service = ActionPlanService(get_db())
    try:
        proposal = service.proposal(investigation["findingFingerprint"])
    except ValueError:
        proposal = None
    return _json({
        "contractVersion": "investigation_detail_v1",
        "investigation": investigation,
        "actionPlanProposal": proposal,
        "actionPlans": list(get_db()[ACTION_PLANS_COLLECTION].find(
            {"findingFingerprint": investigation["findingFingerprint"]}
        ).sort("updatedAt", -1)),
    })


@app.post("/api/action-plans")
def api_action_plan_create(request: ActionPlanCreateRequest):
    try:
        return _json(ActionPlanService(get_db()).create(
            request.finding_fingerprint,
            request.confirmed,
            request.investigation_id,
            request.report_id,
            request.target_days,
        ))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/action-plans")
def api_action_plans(
    limit: int = Query(20, ge=1, le=100),
    status: str | None = Query(default=None),
):
    try:
        return _json(ActionPlanService(get_db()).list(limit, status))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/action-plans/{plan_id}")
def api_action_plan(plan_id: str):
    try:
        service = ActionPlanService(get_db())
        return _json({
            "contractVersion": "action_plan_detail_v1",
            "plan": service.get(plan_id),
            "verification": service.verify(plan_id),
        })
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/api/action-plans/{plan_id}/status")
def api_action_plan_status(plan_id: str, request: ActionPlanStatusRequest):
    try:
        return _json(ActionPlanService(get_db()).update_status(plan_id, request.status))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/action-plans/{plan_id}/validate")
def api_action_plan_validate(plan_id: str):
    try:
        return _json(ActionPlanService(get_db()).validate(plan_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/audit")
def api_audit():
    settings = get_settings()
    return build_integrated_audit(get_db(), settings.expected_counts_path).to_dict()


@app.get("/api/workforce/summary")
def api_workforce_summary():
    return _json(workforce_summary(get_db()))


@app.get("/api/workforce/signals")
def api_workforce_signals(
    limit: int = Query(20, ge=1, le=100),
    language: str = Query("en", pattern="^(en|es)$"),
):
    result = run_tool(get_db(), "operator_station_comparison", {"limit": limit}).to_dict()
    return _json({**result, "presentationRows": present_tool_rows(result["rows"], language)})


@app.get("/api/workforce/operators/{operator_id}")
def api_workforce_operator(operator_id: str):
    db = get_db()
    profile = db[PROFILES_COLLECTION].find_one({"_id": operator_id, "synthetic": True})
    if not profile:
        raise HTTPException(status_code=404, detail=f"unknown synthetic operator: {operator_id}")
    return _json({
        "contractVersion": "workforce_operator_detail_v1",
        "profile": profile,
        "signals": run_tool(db, "operator_station_comparison", {
            "operator_id": operator_id, "limit": 20,
        }).to_dict(),
        "interventions": list(db[INTERVENTIONS_COLLECTION].find(
            {"operatorId": operator_id, "synthetic": True}
        ).sort("occurredAt", -1)),
    })


@app.get("/api/workforce/interventions")
def api_workforce_interventions(
    limit: int = Query(20, ge=1, le=100),
    language: str = Query("en", pattern="^(en|es)$"),
):
    result = run_tool(get_db(), "intervention_follow_up", {"limit": limit}).to_dict()
    return _json({**result, "presentationRows": present_tool_rows(result["rows"], language)})


@app.get("/api/workforce/interventions/{intervention_id}")
def api_workforce_intervention(
    intervention_id: str,
    language: str = Query("en", pattern="^(en|es)$"),
):
    db = get_db()
    intervention = db[INTERVENTIONS_COLLECTION].find_one(
        {"_id": intervention_id, "synthetic": True}
    )
    if not intervention:
        raise HTTPException(status_code=404, detail=f"unknown intervention: {intervention_id}")
    follow_up = run_tool(db, "intervention_follow_up", {
        "operator_id": intervention["operatorId"], "limit": 20,
    }).to_dict()
    return _json({
        "contractVersion": "workforce_intervention_detail_v1",
        "intervention": intervention,
        "followUp": follow_up,
        "presentationRows": present_tool_rows(follow_up["rows"], language),
    })


@app.post("/api/questions")
def api_question(request: QuestionRequest):
    return _json(NaturalLanguageService(get_db()).ask(request.question))


@app.get("/api/questions")
def api_question_history(limit: int = Query(20, ge=1, le=100)):
    return _json(NaturalLanguageService(get_db()).history(limit))


@app.get("/api/glossary")
def api_glossary(language: str = Query("en", pattern="^(en|es)$")):
    return local_glossary(language)


def _process_chat_run(run_id: str) -> None:
    ConversationalAgent(get_db()).process_run(run_id)


@app.post("/api/chat/sessions")
def api_chat_session(request: ChatSessionRequest):
    return ConversationalAgent(get_db()).create_session(request.language)


@app.get("/api/chat/sessions/{session_id}")
def api_chat_session_get(session_id: str):
    try:
        return ConversationalAgent(get_db()).get_session(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/chat/sessions/{session_id}/messages")
def api_chat_message(
    session_id: str,
    request: ChatMessageRequest,
):
    try:
        queued = ConversationalAgent(get_db()).queue_message(
            session_id, request.question, request.language
        )
        return queued
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/chat/runs/{run_id}")
def api_chat_run(run_id: str):
    try:
        return ConversationalAgent(get_db()).get_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/chat/capabilities")
def chat_capabilities() -> list[dict[str, Any]]:
    settings = get_settings()
    return SemanticCapabilityService(get_db(), settings.ollama_url).capabilities()


@app.get("/api/chat/capabilities/search")
def search_chat_capabilities(question: str, limit: int = 5) -> dict[str, Any]:
    settings = get_settings()
    service = SemanticCapabilityService(get_db(), settings.ollama_url)
    return {"question": question, "matches": service.search(question, limit=limit, persist=True)}


@app.post("/api/evaluations/conversational-v4")
def run_conversational_v4():
    return ConversationalV4Evaluator(get_db()).run()


@app.get("/api/evaluations/conversational-v4/latest")
def latest_conversational_v4():
    return ConversationalV4Evaluator(get_db()).latest() or {
        "contractVersion": "conversational_benchmark_v4", "status": "not_run",
    }


@app.post("/api/chat/runs/{run_id}/investigate")
def api_chat_investigate(run_id: str, request: ChatInvestigationRequest):
    try:
        return _json(ConversationalAgent(get_db()).investigate(run_id, request.fingerprint))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/chat/evaluations")
def api_chat_evaluation():
    return ConversationalEvaluator(get_db()).run()


@app.get("/api/chat/evaluations")
def api_chat_evaluations(limit: int = Query(20, ge=1, le=100)):
    return ConversationalEvaluator(get_db()).list(limit)


@app.post("/api/evaluations")
def api_evaluation_run():
    return SystemEvaluator(get_db()).run().to_dict()


@app.get("/api/evaluations")
def api_evaluations(limit: int = Query(20, ge=1, le=100)):
    return _json(SystemEvaluator(get_db()).list(limit))


@app.post("/api/evaluations/full")
def api_full_evaluation():
    return FullEvaluationService(get_db()).run()


@app.get("/api/evaluations/latest")
def api_latest_full_evaluation():
    return FullEvaluationService(get_db()).latest() or {
        "status": "not_run", "score": None, "metrics": {}, "usability": {"status": "pending"}
    }


@app.get("/api/evaluations/{evaluation_id}/export", response_class=PlainTextResponse)
def api_full_evaluation_export(evaluation_id: str):
    try:
        return FullEvaluationService(get_db()).export_markdown(evaluation_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/evaluations/{evaluation_id}/usability-feedback")
def api_usability_feedback(evaluation_id: str, request: UsabilityFeedbackRequest):
    try:
        return FullEvaluationService(get_db()).add_usability_feedback(
            evaluation_id, request.model_dump()
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/evaluations/{evaluation_id}")
def api_evaluation(evaluation_id: str):
    try:
        full = get_db()["_mip_full_evaluations"].find_one({"_id": evaluation_id})
        if full:
            return _json(full)
        return _json(SystemEvaluator(get_db()).get(evaluation_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/evaluations/{evaluation_id}/feedback")
def api_evaluation_feedback(evaluation_id: str, request: FeedbackRequest):
    try:
        return _json(SystemEvaluator(get_db()).add_feedback(
            evaluation_id,
            request.finding_fingerprint,
            request.useful,
            request.false_positive,
            request.action_taken,
            request.comment,
        ))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/stream/status")
def api_stream_status():
    return _json(IncrementalIngestor(get_db()).status())


@app.post("/api/stream/events")
def api_stream_events(events: list[StreamEventRequest], trigger_observer: bool = True):
    return IncrementalIngestor(get_db()).process(
        [event.model_dump() for event in events],
        trigger_observer=trigger_observer,
    ).to_dict()


@app.post("/api/stream/retry")
def api_stream_retry(trigger_observer: bool = True):
    return IncrementalIngestor(get_db()).retry(trigger_observer=trigger_observer).to_dict()
