"""`mip` CLI: import the JSONL slice and run a few headline queries."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from bson.json_util import dumps as bson_dumps
from pymongo.errors import PyMongoError
from tabulate import tabulate

from .analytics import AnalyticsInputError, list_tools, run_tool
from .audit import build_integrated_audit
from .config import get_settings
from .db import get_db
from .chat_worker import ChatWorker
from .semantic_retrieval import SemanticCapabilityService
from .domain import semantic_catalog
from .health import run_configured_health_checks
from .importer import create_indexes, import_all
from .investigator import INVESTIGATIONS_COLLECTION, Investigator
from .observer import Observer
from .quality import build_quality_report
from .reports import ReportGenerator
from .natural_language import NaturalLanguageService
from .evaluation import SystemEvaluator
from .full_evaluation import FullEvaluationService
from .streaming import IncrementalIngestor, load_jsonl_events
from .simulator import DemoEnvironment, ProductionSimulator, SCENARIOS
from . import queries


def cmd_import(args: argparse.Namespace) -> int:
    import_all(data_dir=args.data, uri=args.uri, batch_size=args.batch_size,
               confirm_source_write=args.confirm_source_write)
    if args.indexes:
        print()
        create_indexes(uri=args.uri, confirm_source_write=args.confirm_source_write)
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    report = run_configured_health_checks(
        uri=args.uri,
        expected_counts_path=Path(args.expected_counts),
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        rows = [
            {"status": "PASS" if check.ok else "FAIL", "check": check.name,
             "detail": check.detail}
            for check in report.checks
        ]
        _print_table(rows)
        print(f"\nOverall: {'HEALTHY' if report.ok else 'UNHEALTHY'}")
    return 0 if report.ok else 1


def cmd_catalog(args: argparse.Namespace) -> int:
    catalog = semantic_catalog()
    if args.json:
        print(json.dumps(catalog, indent=2))
        return 0
    print("\n# Entities\n")
    _print_table(catalog["entities"])
    print("\n# KPI definitions\n")
    _print_table(catalog["kpis"])
    return 0


def cmd_quality(args: argparse.Namespace) -> int:
    report = build_quality_report(get_db(args.uri))
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        rows = [
            {
                "severity": finding.severity.upper(),
                "finding": finding.name,
                "value": finding.value,
                "detail": finding.detail,
            }
            for finding in report.findings
        ]
        _print_table(rows)
        print(f"\nStructural status: {'PASS' if report.ok else 'FAIL'}")
    return 0 if report.ok else 1


def cmd_tools(args: argparse.Namespace) -> int:
    tools = list_tools()
    if args.json:
        print(json.dumps(tools, indent=2))
    else:
        _print_table(tools)
    return 0


def _analysis_parameters(args: argparse.Namespace) -> dict:
    parameters: dict = {}
    if args.params:
        decoded = json.loads(args.params)
        if not isinstance(decoded, dict):
            raise AnalyticsInputError("--params must decode to a JSON object")
        parameters.update(decoded)
    for item in args.param:
        if "=" not in item:
            raise AnalyticsInputError("--param must use key=value")
        key, value = item.split("=", 1)
        if not key:
            raise AnalyticsInputError("--param key cannot be empty")
        try:
            parameters[key] = json.loads(value)
        except json.JSONDecodeError:
            parameters[key] = value
    return parameters


def cmd_analyze(args: argparse.Namespace) -> int:
    try:
        parameters = _analysis_parameters(args)
        result = run_tool(get_db(args.uri), args.tool, parameters)
    except (json.JSONDecodeError, AnalyticsInputError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(bson_dumps(result.to_dict(), indent=2))
    else:
        print(f"\n# {result.tool}\n")
        _print_table(result.rows)
        print("\n# Evidence\n")
        _print_table([result.evidence])
        if result.warnings:
            print("\n# Warnings\n")
            for warning in result.warnings:
                print(f"- {warning}")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    report = build_integrated_audit(
        get_db(args.uri),
        Path(args.expected_counts),
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        _print_table([
            {
                "status": "PASS" if check.ok else "FAIL",
                "check": check.name,
                "detail": check.detail,
            }
            for check in report.checks
        ])
        print(f"\nIntegrated audit: {'PASS' if report.ok else 'FAIL'}")
    return 0 if report.ok else 1


def cmd_observe_run(args: argparse.Namespace) -> int:
    result = Observer(get_db(args.uri)).run_once(force=args.force)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        _print_table([result.to_dict()])
    return 0


def cmd_observe_loop(args: argparse.Namespace) -> int:
    results = Observer(get_db(args.uri)).run_loop(
        interval_seconds=args.interval,
        max_cycles=args.cycles,
    )
    if args.json:
        print(json.dumps([result.to_dict() for result in results], indent=2))
    else:
        _print_table([result.to_dict() for result in results])
    return 0


def cmd_observe_status(args: argparse.Namespace) -> int:
    status = Observer(get_db(args.uri)).status()
    if args.json:
        print(bson_dumps(status, indent=2))
    else:
        print(bson_dumps(status, indent=2))
    return 0


def cmd_observe_findings(args: argparse.Namespace) -> int:
    findings = Observer(get_db(args.uri)).list_findings(
        limit=args.limit,
        status=args.status,
    )
    if args.json:
        print(bson_dumps(findings, indent=2))
    else:
        rows = [
            {
                "severity": finding["severity"],
                "priority": finding["priority"],
                "type": finding["finding_type"],
                "title": finding["title"],
                "summary": finding["summary"],
                "seenCount": finding["seenCount"],
            }
            for finding in findings
        ]
        _print_table(rows)
    return 0


def cmd_investigate_next(args: argparse.Namespace) -> int:
    results = Investigator(get_db(args.uri)).next(
        limit=args.limit,
        force=args.force,
        use_llm=not args.no_llm,
    )
    if args.json:
        print(json.dumps([result.to_dict() for result in results], indent=2))
    else:
        _print_table([result.to_dict() for result in results])
    return 0


def cmd_investigate_finding(args: argparse.Namespace) -> int:
    result = Investigator(get_db(args.uri)).investigate_fingerprint(
        args.fingerprint,
        force=args.force,
        use_llm=not args.no_llm,
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        _print_table([result.to_dict()])
    return 0


def cmd_investigate_list(args: argparse.Namespace) -> int:
    rows = Investigator(get_db(args.uri)).list(limit=args.limit)
    if args.json:
        print(bson_dumps(rows, indent=2))
    else:
        _print_table(rows)
    return 0


def cmd_report_generate(args: argparse.Namespace) -> int:
    result = ReportGenerator(get_db(args.uri)).generate(
        args.type,
        start=args.start,
        end=args.end,
        limit=args.limit,
        force=args.force,
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        _print_table([result.to_dict()])
    return 0


def cmd_report_list(args: argparse.Namespace) -> int:
    rows = ReportGenerator(get_db(args.uri)).list(limit=args.limit)
    print(bson_dumps(rows, indent=2) if args.json else bson_dumps(rows, indent=2))
    return 0


def cmd_report_show(args: argparse.Namespace) -> int:
    print(bson_dumps(ReportGenerator(get_db(args.uri)).get(args.report_id), indent=2))
    return 0


def cmd_report_verify(args: argparse.Namespace) -> int:
    result = ReportGenerator(get_db(args.uri)).verify(args.report_id)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


def cmd_ask(args: argparse.Namespace) -> int:
    result = NaturalLanguageService(get_db(args.uri)).ask(args.question)
    if args.json:
        print(bson_dumps(result, indent=2))
    else:
        print(result["answer"])
        if result["limitations"]:
            print("\nLimitations:")
            for limitation in result["limitations"]:
                print(f"- {limitation}")
        print("\nEvidence:")
        print(bson_dumps(result["evidence"], indent=2))
    return 0 if result["status"] == "answered" else 2


def cmd_serve(args: argparse.Namespace) -> int:
    if args.uri:
        os.environ["MONGO_URI"] = args.uri
    import uvicorn
    uvicorn.run(
        "industflow_starter.api:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )
    return 0


def cmd_chat_recover(args: argparse.Namespace) -> int:
    result = ChatWorker(get_db(args.uri)).recover_stale(args.stale_after)
    print(json.dumps(result, indent=2))
    return 0


def cmd_semantic_prepare(args: argparse.Namespace) -> int:
    settings = get_settings()
    service = SemanticCapabilityService(get_db(args.uri), settings.ollama_url)
    print(json.dumps(service.seed(include_embeddings=not args.no_embeddings), indent=2))
    return 0


def cmd_semantic_status(args: argparse.Namespace) -> int:
    settings = get_settings()
    result = SemanticCapabilityService(get_db(args.uri), settings.ollama_url).status()
    print(json.dumps(result, indent=2))
    return 0 if result["prepared"] else 2


def cmd_evaluate_run(args: argparse.Namespace) -> int:
    result = SystemEvaluator(get_db(args.uri)).run()
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        _print_table([result.to_dict()])
    return 0 if result.passed else 1


def cmd_evaluate_list(args: argparse.Namespace) -> int:
    print(bson_dumps(SystemEvaluator(get_db(args.uri)).list(args.limit), indent=2))
    return 0


def cmd_evaluate_show(args: argparse.Namespace) -> int:
    print(bson_dumps(SystemEvaluator(get_db(args.uri)).get(args.evaluation_id), indent=2))
    return 0


def cmd_evaluate_feedback(args: argparse.Namespace) -> int:
    result = SystemEvaluator(get_db(args.uri)).add_feedback(
        args.evaluation_id,
        args.finding_fingerprint,
        args.useful == "true",
        args.false_positive == "true",
        args.action_taken,
        args.comment,
    )
    print(bson_dumps(result, indent=2))
    return 0


def cmd_evaluate_full(args: argparse.Namespace) -> int:
    result = FullEvaluationService(get_db(args.uri)).run()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_table([{
            "evaluation_id": result["_id"], "status": result["status"],
            "technical_score": result["score"]["technical"],
            "overall_score": result["score"]["overall"],
            "human_validation": result["usability"]["status"],
        }])
        print("\n" + FullEvaluationService(get_db(args.uri)).export_markdown(result["_id"]))
    return 0 if result["status"] != "failed" else 1


def cmd_stream_ingest(args: argparse.Namespace) -> int:
    result = IncrementalIngestor(get_db(args.uri)).process(
        load_jsonl_events(Path(args.file)),
        trigger_observer=not args.no_observer,
    )
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.failed == 0 and result.deferred == 0 else 1


def cmd_stream_retry(args: argparse.Namespace) -> int:
    result = IncrementalIngestor(get_db(args.uri)).retry(
        trigger_observer=not args.no_observer
    )
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.failed == 0 and result.deferred == 0 else 1


def cmd_stream_status(args: argparse.Namespace) -> int:
    print(bson_dumps(IncrementalIngestor(get_db(args.uri)).status(), indent=2))
    return 0


def cmd_stream_loop(args: argparse.Namespace) -> int:
    results = IncrementalIngestor(get_db(args.uri)).run_directory_loop(
        Path(args.directory),
        interval_seconds=args.interval,
        max_cycles=args.cycles,
    )
    print(json.dumps([result.to_dict() for result in results], indent=2))
    return 0 if all(
        result.failed == 0 and result.deferred == 0 for result in results
    ) else 1


def _demo_environment(args: argparse.Namespace) -> DemoEnvironment:
    return DemoEnvironment(get_db(args.uri), args.database)


def cmd_demo_init(args: argparse.Namespace) -> int:
    print(bson_dumps(_demo_environment(args).initialize(), indent=2))
    return 0


def cmd_demo_status(args: argparse.Namespace) -> int:
    print(bson_dumps(_demo_environment(args).status(), indent=2))
    return 0


def cmd_demo_prepare(args: argparse.Namespace) -> int:
    """Idempotently leave a demo database ready for use and verification."""
    environment = _demo_environment(args)
    status = environment.status()
    actions: list[str] = []
    if not status["initialized"]:
        status = environment.initialize()
        actions.append("initialized_demo")
    if status["simulationRuns"] == 0:
        result = ProductionSimulator(environment, seed=args.seed).run(
            scenario="normal",
            cycles=1,
            products_per_cycle=args.products,
            interval_seconds=0,
            trigger_observer=True,
        )
        if any(
            run["failed"] or run["deferred"] for run in result.stream_runs
        ):
            raise RuntimeError("minimum demo cycle completed with stream errors")
        actions.append("generated_minimum_cycle")
    if environment.demo_db[INVESTIGATIONS_COLLECTION].count_documents({}) == 0:
        results = Investigator(environment.demo_db).next(limit=1, use_llm=False)
        if not results:
            raise RuntimeError("minimum demo cycle produced no finding to investigate")
        actions.append("created_initial_investigation")
    payload = {
        "status": "ready",
        "database": environment.demo_db.name,
        "actions": actions,
        "changed": bool(actions),
        "demo": environment.status(),
        "investigations": environment.demo_db[
            INVESTIGATIONS_COLLECTION
        ].count_documents({}),
    }
    if args.quiet:
        payload = {
            "status": payload["status"],
            "database": payload["database"],
            "actions": payload["actions"],
            "changed": payload["changed"],
            "simulationRuns": payload["demo"]["simulationRuns"],
            "investigations": payload["investigations"],
        }
    print(bson_dumps(payload, indent=2))
    return 0


def cmd_demo_run(args: argparse.Namespace) -> int:
    environment = _demo_environment(args)
    result = ProductionSimulator(environment, seed=args.seed).run(
        scenario=args.scenario,
        cycles=args.cycles,
        products_per_cycle=args.products,
        interval_seconds=args.interval,
        trigger_observer=not args.no_observer,
        start_at=datetime.fromisoformat(args.start_at) if args.start_at else None,
    )
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if all(
        run["failed"] == 0 and run["deferred"] == 0 for run in result.stream_runs
    ) else 1


def _print_table(rows, headers="keys"):
    if not rows:
        print("(no rows)")
        return
    print(tabulate(rows, headers=headers, floatfmt=".3f", tablefmt="github"))


def cmd_summary(args: argparse.Namespace) -> int:
    db = get_db(args.uri)

    print("\n# Document counts\n")
    counts = []
    for name in sorted(db.list_collection_names()):
        counts.append({"collection": name, "count": db[name].estimated_document_count()})
    _print_table(counts)

    print("\n# Outcomes (done × status)\n")
    _print_table(queries.outcomes(db))

    print("\n# Top defect codes\n")
    _print_table(queries.loss_by_defect(db, limit=10))

    print("\n# Downtime by reason\n")
    _print_table(queries.downtime_by_reason(db))

    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    settings = get_settings()
    ap = argparse.ArgumentParser(prog="mip")
    ap.add_argument("--uri", help="Mongo URI (default $MONGO_URI)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_import = sub.add_parser("import", help="Drop & reload all collections from data/")
    p_import.add_argument("--data", default=str(settings.data_dir),
                          help="Directory holding the .jsonl files (default $MIP_DATA_DIR)")
    p_import.add_argument("--batch-size", type=int, default=1000)
    p_import.add_argument("--confirm-source-write", action="store_true",
                          help="Explicitly allow replacing a protected source database")
    p_import.add_argument("--no-indexes", dest="indexes", action="store_false",
                          help="Skip index creation after import")
    p_import.set_defaults(func=cmd_import)

    p_summary = sub.add_parser("summary", help="Quick health check + headline numbers")
    p_summary.set_defaults(func=cmd_summary)

    p_health = sub.add_parser("health", help="Validate MongoDB, imported counts, and indexes")
    p_health.add_argument(
        "--expected-counts",
        default=str(settings.expected_counts_path),
        help="Frozen expected-counts JSON (default $MIP_EXPECTED_COUNTS)",
    )
    p_health.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_health.set_defaults(func=cmd_health)

    p_catalog = sub.add_parser("catalog", help="Show the executable domain and KPI contract")
    p_catalog.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_catalog.set_defaults(func=cmd_catalog)

    p_quality = sub.add_parser("quality", help="Profile data quality and analytical limitations")
    p_quality.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_quality.set_defaults(func=cmd_quality)

    p_tools = sub.add_parser("tools", help="List available read-only analytics tools")
    p_tools.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_tools.set_defaults(func=cmd_tools)

    p_analyze = sub.add_parser("analyze", help="Run one read-only analytics tool")
    p_analyze.add_argument("tool", help="Tool name from `mip tools`")
    p_analyze.add_argument(
        "--params",
        default=None,
        help="Tool parameters as a JSON object",
    )
    p_analyze.add_argument(
        "--param",
        action="append",
        default=[],
        help="Repeatable key=value parameter; convenient in PowerShell",
    )
    p_analyze.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_analyze.set_defaults(func=cmd_analyze)

    p_audit = sub.add_parser("audit", help="Verify implemented steps individually and together")
    p_audit.add_argument(
        "--expected-counts",
        default=str(settings.expected_counts_path),
        help="Frozen expected-counts JSON (default $MIP_EXPECTED_COUNTS)",
    )
    p_audit.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_audit.set_defaults(func=cmd_audit)

    p_observe = sub.add_parser("observe", help="Run and inspect the persistent observer")
    observe_sub = p_observe.add_subparsers(dest="observe_cmd", required=True)

    p_observe_run = observe_sub.add_parser("run", help="Run one observation cycle")
    p_observe_run.add_argument("--force", action="store_true", help="Run even without source changes")
    p_observe_run.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_observe_run.set_defaults(func=cmd_observe_run)

    p_observe_loop = observe_sub.add_parser("loop", help="Run scheduled observation cycles")
    p_observe_loop.add_argument(
        "--interval",
        type=int,
        default=settings.observer_interval_seconds,
        help="Seconds between cycles (default $MIP_OBSERVER_INTERVAL_SECONDS)",
    )
    p_observe_loop.add_argument(
        "--cycles",
        type=int,
        default=None,
        help="Stop after N cycles; omit to run continuously",
    )
    p_observe_loop.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_observe_loop.set_defaults(func=cmd_observe_loop)

    p_observe_status = observe_sub.add_parser("status", help="Show checkpoint and latest run")
    p_observe_status.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_observe_status.set_defaults(func=cmd_observe_status)

    p_observe_findings = observe_sub.add_parser("findings", help="List prioritized findings")
    p_observe_findings.add_argument("--limit", type=int, default=20)
    p_observe_findings.add_argument("--status", default="open", choices=["open", "all"])
    p_observe_findings.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p_observe_findings.set_defaults(func=cmd_observe_findings)

    p_investigate = sub.add_parser(
        "investigate", help="Expand findings through approved analytics tools"
    )
    investigate_sub = p_investigate.add_subparsers(dest="investigate_cmd", required=True)

    p_investigate_next = investigate_sub.add_parser(
        "next", help="Investigate the highest-priority open findings"
    )
    p_investigate_next.add_argument("--limit", type=int, default=1)
    p_investigate_next.add_argument("--force", action="store_true")
    p_investigate_next.add_argument("--no-llm", action="store_true")
    p_investigate_next.add_argument("--json", action="store_true")
    p_investigate_next.set_defaults(func=cmd_investigate_next)

    p_investigate_finding = investigate_sub.add_parser(
        "finding", help="Investigate one finding by fingerprint"
    )
    p_investigate_finding.add_argument("fingerprint")
    p_investigate_finding.add_argument("--force", action="store_true")
    p_investigate_finding.add_argument("--no-llm", action="store_true")
    p_investigate_finding.add_argument("--json", action="store_true")
    p_investigate_finding.set_defaults(func=cmd_investigate_finding)

    p_investigate_list = investigate_sub.add_parser(
        "list", help="List persisted investigations"
    )
    p_investigate_list.add_argument("--limit", type=int, default=20)
    p_investigate_list.add_argument("--json", action="store_true")
    p_investigate_list.set_defaults(func=cmd_investigate_list)

    p_report = sub.add_parser("report", help="Generate and verify auditable reports")
    report_sub = p_report.add_subparsers(dest="report_cmd", required=True)

    p_report_generate = report_sub.add_parser("generate", help="Generate a report snapshot")
    p_report_generate.add_argument("--type", required=True, choices=["shift", "day", "period"])
    p_report_generate.add_argument("--start")
    p_report_generate.add_argument("--end")
    p_report_generate.add_argument("--limit", type=int, default=20)
    p_report_generate.add_argument("--force", action="store_true")
    p_report_generate.add_argument("--json", action="store_true")
    p_report_generate.set_defaults(func=cmd_report_generate)

    p_report_list = report_sub.add_parser("list", help="List persisted reports")
    p_report_list.add_argument("--limit", type=int, default=20)
    p_report_list.add_argument("--json", action="store_true")
    p_report_list.set_defaults(func=cmd_report_list)

    p_report_show = report_sub.add_parser("show", help="Show a complete report")
    p_report_show.add_argument("report_id")
    p_report_show.set_defaults(func=cmd_report_show)

    p_report_verify = report_sub.add_parser("verify", help="Verify report integrity and references")
    p_report_verify.add_argument("report_id")
    p_report_verify.set_defaults(func=cmd_report_verify)

    p_ask = sub.add_parser("ask", help="Ask a controlled natural-language question")
    p_ask.add_argument("question")
    p_ask.add_argument("--json", action="store_true")
    p_ask.set_defaults(func=cmd_ask)

    p_serve = sub.add_parser("serve", help="Run the local API and web interface")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--reload", action="store_true")
    p_serve.set_defaults(func=cmd_serve)

    p_chat = sub.add_parser("chat", help="Operate persistent conversational runs")
    chat_sub = p_chat.add_subparsers(dest="chat_cmd", required=True)
    p_chat_recover = chat_sub.add_parser("recover", help="Recover stale conversational runs")
    p_chat_recover.add_argument("--stale-after", type=int, default=60)
    p_chat_recover.set_defaults(func=cmd_chat_recover)

    p_semantic = sub.add_parser("semantic", help="Prepare and inspect local semantic retrieval")
    semantic_sub = p_semantic.add_subparsers(dest="semantic_cmd", required=True)
    p_semantic_prepare = semantic_sub.add_parser("prepare", help="Prepare semantic examples")
    p_semantic_prepare.add_argument("--no-embeddings", action="store_true")
    p_semantic_prepare.set_defaults(func=cmd_semantic_prepare)
    p_semantic_status = semantic_sub.add_parser("status", help="Show semantic preparation status")
    p_semantic_status.set_defaults(func=cmd_semantic_status)

    p_evaluate = sub.add_parser("evaluate", help="Measure correctness, safety, and reliability")
    evaluate_sub = p_evaluate.add_subparsers(dest="evaluate_cmd", required=True)

    p_evaluate_run = evaluate_sub.add_parser("run", help="Run the repeatable evaluation suite")
    p_evaluate_run.add_argument("--json", action="store_true")
    p_evaluate_run.set_defaults(func=cmd_evaluate_run)

    p_evaluate_full = evaluate_sub.add_parser(
        "full", help="Run and persist the complete TFM evaluation"
    )
    p_evaluate_full.add_argument("--json", action="store_true")
    p_evaluate_full.set_defaults(func=cmd_evaluate_full)

    p_evaluate_list = evaluate_sub.add_parser("list", help="List persisted evaluations")
    p_evaluate_list.add_argument("--limit", type=int, default=20)
    p_evaluate_list.set_defaults(func=cmd_evaluate_list)

    p_evaluate_show = evaluate_sub.add_parser("show", help="Show one complete evaluation")
    p_evaluate_show.add_argument("evaluation_id")
    p_evaluate_show.set_defaults(func=cmd_evaluate_show)

    p_evaluate_feedback = evaluate_sub.add_parser(
        "feedback", help="Record production-owner feedback for one finding"
    )
    p_evaluate_feedback.add_argument("evaluation_id")
    p_evaluate_feedback.add_argument("finding_fingerprint")
    p_evaluate_feedback.add_argument("--useful", required=True, choices=["true", "false"])
    p_evaluate_feedback.add_argument(
        "--false-positive", required=True, choices=["true", "false"]
    )
    p_evaluate_feedback.add_argument("--action-taken", default="")
    p_evaluate_feedback.add_argument("--comment", default="")
    p_evaluate_feedback.set_defaults(func=cmd_evaluate_feedback)

    p_stream = sub.add_parser("stream", help="Process incremental production events")
    stream_sub = p_stream.add_subparsers(dest="stream_cmd", required=True)

    p_stream_ingest = stream_sub.add_parser("ingest", help="Ingest one JSONL event batch")
    p_stream_ingest.add_argument("file")
    p_stream_ingest.add_argument("--no-observer", action="store_true")
    p_stream_ingest.set_defaults(func=cmd_stream_ingest)

    p_stream_retry = stream_sub.add_parser("retry", help="Retry deferred and failed events")
    p_stream_retry.add_argument("--no-observer", action="store_true")
    p_stream_retry.set_defaults(func=cmd_stream_retry)

    p_stream_status = stream_sub.add_parser("status", help="Show stream health and checkpoints")
    p_stream_status.set_defaults(func=cmd_stream_status)

    p_stream_loop = stream_sub.add_parser("loop", help="Continuously consume a JSONL directory")
    p_stream_loop.add_argument("directory")
    p_stream_loop.add_argument("--interval", type=int, default=settings.stream_poll_seconds)
    p_stream_loop.add_argument("--cycles", type=int)
    p_stream_loop.set_defaults(func=cmd_stream_loop)

    p_demo = sub.add_parser("demo", help="Run isolated synthetic production scenarios")
    demo_sub = p_demo.add_subparsers(dest="demo_cmd", required=True)

    p_demo_init = demo_sub.add_parser(
        "init", help="Create an isolated demo database and historical profile"
    )
    p_demo_init.add_argument("--database", default="mip_demo")
    p_demo_init.set_defaults(func=cmd_demo_init)

    p_demo_status = demo_sub.add_parser("status", help="Show demo and stream status")
    p_demo_status.add_argument("--database", default="mip_demo")
    p_demo_status.set_defaults(func=cmd_demo_status)

    p_demo_prepare = demo_sub.add_parser(
        "prepare",
        help="Idempotently initialize and seed the minimum verifiable demo state",
    )
    p_demo_prepare.add_argument("--database", default="mip_demo")
    p_demo_prepare.add_argument("--products", type=int, default=5)
    p_demo_prepare.add_argument("--seed", type=int, default=42)
    p_demo_prepare.add_argument("--quiet", action="store_true")
    p_demo_prepare.set_defaults(func=cmd_demo_prepare)

    p_demo_run = demo_sub.add_parser("run", help="Generate and ingest synthetic production")
    p_demo_run.add_argument("--database", default="mip_demo")
    p_demo_run.add_argument("--scenario", choices=sorted(SCENARIOS), default="normal")
    p_demo_run.add_argument("--cycles", type=int, default=1)
    p_demo_run.add_argument("--products", type=int, default=5)
    p_demo_run.add_argument("--interval", type=float, default=0)
    p_demo_run.add_argument("--seed", type=int, default=42)
    p_demo_run.add_argument(
        "--start-at",
        help="ISO timestamp for exactly reproducible simulated time",
    )
    p_demo_run.add_argument("--no-observer", action="store_true")
    p_demo_run.set_defaults(func=cmd_demo_run)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, OSError, PyMongoError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
