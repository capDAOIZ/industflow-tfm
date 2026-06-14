from copy import deepcopy

import pytest

from industflow_starter.db import get_db


INTERNAL_COLLECTIONS = (
    "_mip_observer_runs",
    "_mip_observer_checkpoints",
    "_mip_findings",
    "_mip_agent_runs",
    "_mip_investigations",
    "_mip_report_runs",
    "_mip_reports",
    "_mip_questions",
    "_mip_evaluations",
    "_mip_evaluation_feedback",
    "_mip_stream_events",
    "_mip_stream_checkpoints",
    "_mip_stream_runs",
    "_mip_stream_dead_letters",
    "_mip_chat_sessions",
    "_mip_chat_messages",
    "_mip_chat_runs",
    "_mip_chat_tool_calls",
    "_mip_chat_evaluations",
    "_mip_action_plans",
    "_mip_incidents",
    "_mip_incident_runs",
    "_mip_incident_investigations",
    "_mip_incident_action_plans",
    "_mip_incident_evaluations",
    "_mip_full_evaluations",
    "_mip_usability_feedback",
    "_mip_semantic_examples",
    "_mip_query_resolution_runs",
    "_mip_conversational_benchmark_v4",
)


@pytest.fixture
def preserve_internal_memory():
    """Restore operational memory after integration tests that mutate it."""
    db = get_db()
    snapshots = {
        name: deepcopy(list(db[name].find({})))
        for name in INTERNAL_COLLECTIONS
    }
    indexes = {
        name: deepcopy(db[name].index_information())
        for name in INTERNAL_COLLECTIONS
    }
    yield
    # API lifespan tests close shared clients; reacquire a valid connection
    # before restoring the operational-memory snapshot.
    db = get_db()
    for name, documents in snapshots.items():
        db[name].drop()
        if documents:
            db[name].insert_many(documents)
        for index_name, definition in indexes[name].items():
            if index_name == "_id_":
                continue
            options = {
                key: value for key, value in definition.items()
                if key not in {"v", "key", "ns"}
            }
            db[name].create_index(definition["key"], **options)
