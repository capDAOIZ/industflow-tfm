"""Integrated audit for the completed foundation, domain, and analytics steps."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pymongo.database import Database

from .analytics import AnalyticsInputError, TOOLS, run_tool
from .health import HealthReport, run_health_checks, load_expected_counts
from .quality import QualityReport, build_quality_report
from .investigator import INVESTIGATIONS_COLLECTION
from .observer import CHECKPOINTS_COLLECTION, FINDINGS_COLLECTION, RUNS_COLLECTION
from .reports import REPORTS_COLLECTION, ReportGenerator
from .streaming import (
    CHECKPOINTS_COLLECTION as STREAM_CHECKPOINTS_COLLECTION,
    DEAD_LETTERS_COLLECTION,
    EVENTS_COLLECTION,
    RUNS_COLLECTION as STREAM_RUNS_COLLECTION,
    STREAM_CONTRACT_VERSION,
)
from .workforce import (
    EVENTS_COLLECTION as WORKFORCE_EVENTS_COLLECTION,
    INTERVENTIONS_COLLECTION as WORKFORCE_INTERVENTIONS_COLLECTION,
    PROFILES_COLLECTION as WORKFORCE_PROFILES_COLLECTION,
)
from .action_plans import ACTION_PLANS_COLLECTION, CONTRACT_VERSION as ACTION_PLAN_VERSION, ActionPlanService
from .incidents import (
    CONTRACT_VERSION as INCIDENT_VERSION, INCIDENTS_COLLECTION,
    INVESTIGATIONS_COLLECTION as INCIDENT_INVESTIGATIONS_COLLECTION,
    PLANS_COLLECTION as INCIDENT_PLANS_COLLECTION,
)


QUESTIONS_COLLECTION = "_mip_questions"
NL_CONTRACT_VERSION = "controlled_nl_v1"
EVALUATIONS_COLLECTION = "_mip_evaluations"
EVALUATION_VERSION = "system_evaluation_v1"
FEEDBACK_COLLECTION = "_mip_evaluation_feedback"
FULL_EVALUATIONS_COLLECTION = "_mip_full_evaluations"
FULL_EVALUATION_VERSION = "full_tfm_evaluation_v1"


@dataclass(frozen=True)
class AuditCheck:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class AuditReport:
    ok: bool
    checks: list[AuditCheck]

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "checks": [asdict(check) for check in self.checks]}


def build_integrated_audit(
    db: Database,
    expected_counts_path: Path,
) -> AuditReport:
    """Verify the implemented production-intelligence flow."""
    checks: list[AuditCheck] = []

    expected_counts = load_expected_counts(expected_counts_path)
    health: HealthReport = run_health_checks(db, expected_counts)
    health_ok = health.ok
    if db.name.startswith("mip_demo"):
        health_ok = all(
            check.ok for check in health.checks if not check.name.startswith("count:")
        ) and all(
            db[name].count_documents({}) >= expected
            for name, expected in expected_counts.items()
        )
    checks.append(AuditCheck(
        "step_1_health",
        health_ok,
        (
            "demo counts preserve or extend the historical baseline"
            if db.name.startswith("mip_demo") and health_ok
            else f"{sum(check.ok for check in health.checks)}/{len(health.checks)} checks passed"
        ),
    ))

    quality: QualityReport = build_quality_report(db)
    errors = [finding.name for finding in quality.findings if finding.severity == "error"]
    checks.append(AuditCheck(
        "step_2_quality",
        quality.ok,
        "no structural errors" if not errors else f"errors={errors}",
    ))

    for name in TOOLS:
        try:
            parameters = {"limit": 3}
            if name == "analytical_query":
                parameters.update({
                    "metric": "production_loss",
                    "group_by": "defect_code",
                })
            result = run_tool(db, name, parameters)
            optional_workforce = name in {
                "operator_context_performance",
                "operator_station_comparison",
                "intervention_follow_up",
            }
            unavailable = any(
                "No workforce" in warning for warning in result.warnings
            )
            ok = result.evidence.get("readOnly") is True and (
                bool(result.rows) or optional_workforce
            )
            detail = f"rows={len(result.rows)}; readOnly={result.evidence.get('readOnly')}"
        except Exception as exc:
            ok = False
            detail = str(exc)
        checks.append(AuditCheck(f"step_3_tool:{name}", ok, detail))

    try:
        run_tool(db, "production_loss_ranking", {"limit": 101})
        checks.append(AuditCheck("step_3_limits", False, "invalid limit was accepted"))
    except AnalyticsInputError:
        checks.append(AuditCheck("step_3_limits", True, "invalid limit rejected"))

    try:
        run_tool(db, "production_loss_ranking", {"unexpected": True})
        checks.append(AuditCheck("step_3_contract", False, "unknown parameter was accepted"))
    except AnalyticsInputError:
        checks.append(AuditCheck("step_3_contract", True, "unknown parameter rejected"))

    observer_counts = [
        db[CHECKPOINTS_COLLECTION].count_documents({}),
        db[RUNS_COLLECTION].count_documents({}),
        db[FINDINGS_COLLECTION].count_documents({}),
    ]
    checks.append(AuditCheck(
        "step_4_observer_memory",
        all(count > 0 for count in observer_counts) or not any(observer_counts),
        (
            f"checkpoints={observer_counts[0]}; runs={observer_counts[1]}; "
            f"findings={observer_counts[2]}"
        ),
    ))
    investigation_documents = list(db[INVESTIGATIONS_COLLECTION].find({}))
    investigations = len(investigation_documents)
    invalid_investigations = [
        str(document.get("_id"))
        for document in investigation_documents
        if not document.get("promptVersion")
        or not document.get("findingFingerprint")
        or any(
            run.get("evidence", {}).get("readOnly") is not True
            for run in document.get("toolRuns", [])
        )
    ]
    checks.append(AuditCheck(
        "step_5_investigation_memory",
        not invalid_investigations,
        f"investigations={investigations}; invalid={invalid_investigations}",
    ))
    reports = list(db[REPORTS_COLLECTION].find({}, {"_id": 1}))
    if reports:
        verifications = [ReportGenerator(db).verify(report["_id"]) for report in reports]
        invalid_reports = [
            verification["reportId"]
            for verification in verifications
            if not verification["ok"]
        ]
        checks.append(AuditCheck(
            "step_6_report_reconstruction",
            not invalid_reports,
            f"reports={len(reports)}; invalid={invalid_reports}",
        ))
    else:
        checks.append(AuditCheck(
            "step_6_report_reconstruction",
            True,
            "report generator available; no persisted report to verify yet",
        ))
    question_documents = list(db[QUESTIONS_COLLECTION].find({}))
    questions = len(question_documents)
    allowed_statuses = {"answered", "unsupported", "forbidden", "invalid_parameters"}
    invalid_questions = [
        str(document.get("_id"))
        for document in question_documents
        if document.get("contractVersion") != NL_CONTRACT_VERSION
        or document.get("status") not in allowed_statuses
        or (
            document.get("status") in {"unsupported", "forbidden", "invalid_parameters"}
            and bool(document.get("evidence"))
        )
    ]
    checks.append(AuditCheck(
        "step_7_controlled_nl_trace",
        not invalid_questions,
        (
            f"contract={NL_CONTRACT_VERSION}; persistedQuestions={questions}; "
            f"invalid={invalid_questions}"
        ),
    ))
    evaluations = list(db[EVALUATIONS_COLLECTION].find({}))
    invalid_evaluations = [
        str(document.get("_id"))
        for document in evaluations
        if document.get("evaluationVersion") != EVALUATION_VERSION
        or document.get("status") not in {"passed", "failed"}
        or not document.get("checks")
    ]
    latest_evaluation = max(
        evaluations,
        key=lambda document: document.get("createdAt"),
        default=None,
    )
    checks.append(AuditCheck(
        "step_8_evaluation_memory",
        (
            not evaluations and db.name.startswith("mip_demo")
        ) or (
            bool(evaluations)
            and not invalid_evaluations
            and latest_evaluation.get("status") == "passed"
        ),
        (
            f"evaluations={len(evaluations)}; invalid={invalid_evaluations}; "
            f"latestStatus={latest_evaluation.get('status') if latest_evaluation else None}; "
            f"feedback={db[FEEDBACK_COLLECTION].count_documents({})}"
        ),
    ))
    latest_stream_run = db[STREAM_RUNS_COLLECTION].find_one(
        {}, sort=[("startedAt", -1)]
    )
    pending_events = db[EVENTS_COLLECTION].count_documents({
        "status": {"$in": ["deferred", "failed"]}
    })
    dead_letters = db[DEAD_LETTERS_COLLECTION].count_documents({})
    checkpoint_count = db[STREAM_CHECKPOINTS_COLLECTION].count_documents({})
    checks.append(AuditCheck(
        "step_9_incremental_ingestion",
        bool(latest_stream_run)
        and latest_stream_run.get("status") == "completed"
        and pending_events == 0
        and dead_letters == 0,
        (
            f"contract={STREAM_CONTRACT_VERSION}; "
            f"latestStatus={latest_stream_run.get('status') if latest_stream_run else None}; "
            f"checkpoints={checkpoint_count}; pending={pending_events}; "
            f"deadLetters={dead_letters}"
        ),
    ))
    workforce_documents = [
        document
        for collection in (
            WORKFORCE_PROFILES_COLLECTION,
            WORKFORCE_EVENTS_COLLECTION,
            WORKFORCE_INTERVENTIONS_COLLECTION,
        )
        for document in db[collection].find({})
    ]
    forbidden = {"name", "email", "username", "employeeId", "createdBy", "userId"}
    invalid_workforce = [
        str(document.get("_id"))
        for document in workforce_documents
        if document.get("synthetic") is not True or forbidden.intersection(document)
    ]
    allowed_database = db.name.startswith("mip_demo") or not workforce_documents
    checks.append(AuditCheck(
        "step_10_workforce_context",
        allowed_database and not invalid_workforce,
        (
            f"database={db.name}; documents={len(workforce_documents)}; "
            f"invalid={invalid_workforce}"
        ),
    ))
    action_plans = list(db[ACTION_PLANS_COLLECTION].find({}))
    invalid_action_plans = [
        str(plan.get("_id"))
        for plan in action_plans
        if plan.get("contractVersion") != ACTION_PLAN_VERSION
        or plan.get("baseline", {}).get("tool") not in TOOLS
        or any(validation.get("readOnly") is not True for validation in plan.get("validations", []))
        or (
            plan.get("status") == "completed"
            and not ActionPlanService(db).verify(str(plan["_id"])).get("ok")
        )
    ]
    checks.append(AuditCheck(
        "step_11_action_plans",
        not invalid_action_plans,
        (
            f"contract={ACTION_PLAN_VERSION}; plans={len(action_plans)}; "
            f"invalid={invalid_action_plans}"
        ),
    ))
    incidents = list(db[INCIDENTS_COLLECTION].find({"mergedInto": None}))
    memberships = [
        fingerprint for incident in incidents for fingerprint in incident.get("findingFingerprints", [])
    ]
    open_findings = [
        item["fingerprint"] for item in db[FINDINGS_COLLECTION].find(
            {"observer": "production_intelligence_v1", "status": "open"}, {"fingerprint": 1}
        )
    ]
    invalid_incidents = [
        str(incident.get("_id")) for incident in incidents
        if incident.get("contractVersion") != INCIDENT_VERSION
        or not incident.get("findingFingerprints")
    ]
    invalid_incident_investigations = [
        str(item.get("_id")) for item in db[INCIDENT_INVESTIGATIONS_COLLECTION].find({})
        if len(item.get("toolRuns", [])) > 3
        or any(run.get("evidence", {}).get("readOnly") is not True for run in item.get("toolRuns", []))
    ]
    invalid_incident_plans = [
        str(item.get("_id")) for item in db[INCIDENT_PLANS_COLLECTION].find({})
        if len(item.get("baselines", [])) > 3
        or any(metric.get("readOnly") is not True for validation in item.get("validations", [])
               for metric in validation.get("metrics", []))
    ]
    membership_ok = sorted(memberships) == sorted(open_findings) and len(memberships) == len(set(memberships))
    incident_applicable = db.name.startswith("mip_demo") or bool(incidents)
    checks.append(AuditCheck(
        "step_12_incident_intelligence",
        (not incident_applicable or membership_ok)
        and not invalid_incidents and not invalid_incident_investigations and not invalid_incident_plans,
        (
            f"incidents={len(incidents)}; findings={len(open_findings)}; "
            f"applicable={incident_applicable}; uniqueMembership={membership_ok}; "
            f"invalid={invalid_incidents + invalid_incident_investigations + invalid_incident_plans}"
        ),
    ))
    full_evaluations = list(db[FULL_EVALUATIONS_COLLECTION].find({}))
    invalid_full_evaluations = [
        str(item.get("_id")) for item in full_evaluations
        if item.get("contractVersion") != FULL_EVALUATION_VERSION
        or item.get("status") not in {"technical_pass_human_pending", "passed", "failed"}
        or not item.get("checks") or not item.get("metrics")
    ]
    checks.append(AuditCheck(
        "step_13_full_tfm_evaluation",
        not invalid_full_evaluations,
        f"evaluations={len(full_evaluations)}; invalid={invalid_full_evaluations}",
    ))

    return AuditReport(all(check.ok for check in checks), checks)
