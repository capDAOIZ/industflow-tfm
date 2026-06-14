from datetime import datetime, timedelta, timezone

import pytest
from bson import DBRef, ObjectId

from industflow_starter.db import get_db
from industflow_starter.simulator import (
    DEMO_RUNS_COLLECTION,
    DemoEnvironment,
    ProductionSimulator,
)


pytestmark = pytest.mark.integration


def _seed_source(db):
    now = datetime.now(timezone.utc)
    station_id = ObjectId()
    line_id = ObjectId()
    step_id = ObjectId()
    product_id = ObjectId()
    db.stations.insert_one({
        "_id": station_id, "name": "station_1", "deleted": False,
        "createdAt": now, "modifiedAt": now,
    })
    db.lines.insert_one({
        "_id": line_id, "name": "line_1", "deleted": False,
        "createdAt": now, "modifiedAt": now,
    })
    db.defectcode.insert_one({
        "_id": ObjectId(), "entityType": "product", "code": "001",
        "deleted": False, "createdAt": now, "modifiedAt": now,
    })
    attempt = {
        "createdAt": now, "startAt": now, "endAt": now + timedelta(seconds=20),
        "createdFrom": station_id, "status": True, "done": True, "skipped": False,
    }
    db["products.steps"].insert_one({
        "_id": step_id,
        "persistedStepDefinition": {"name": "test"},
        "done": True, "status": True, "skipped": False,
        "lastData": attempt, "stepData": [attempt], "groupId": "group",
        "createdAt": now, "modifiedAt": now, "deleted": False,
    })
    db.products.insert_one({
        "_id": product_id, "abas": "prod_1", "done": True, "status": True,
        "steps": [step_id],
        "groups": {"group": {"persistedSteps": [
            DBRef("platform.products.steps", step_id)
        ]}},
        "createdFrom": station_id, "createdAt": now, "modifiedAt": now,
        "deleted": False,
    })
    db.workshifts.insert_one({
        "_id": ObjectId(), "line": DBRef("platform.lines", line_id),
        "date": now, "startedAt": now, "endedAt": now + timedelta(hours=8),
        "shiftTime": 480, "shiftNumber": 1, "expectedCreatingOutput": 10,
        "expectedPackingOutput": 10, "created": 1, "finished": 1,
        "downtimes": [], "createdProducts": [product_id],
        "finishedProducts": [product_id], "createdAt": now, "modifiedAt": now,
        "deleted": False,
    })


def test_simulator_builds_isolated_profile_and_ingests_coherent_events():
    client = get_db().client
    source_name = "mip_simulator_source_test"
    demo_name = "mip_demo_simulator_test"
    client.drop_database(source_name)
    client.drop_database(demo_name)
    source = client[source_name]
    _seed_source(source)
    try:
        environment = DemoEnvironment(source, demo_name)
        initialized = environment.initialize()
        source_counts = {
            name: source[name].count_documents({})
            for name in ["products", "products.steps", "workshifts"]
        }
        result = ProductionSimulator(environment, seed=7).run(
            scenario="normal",
            cycles=2,
            products_per_cycle=2,
            trigger_observer=False,
        )

        assert initialized["initialized"] is True
        assert result.status == "completed"
        assert result.generated_products == 4
        assert result.generated_steps == 4
        assert result.generated_shifts == 2
        assert all(run["status"] == "completed" for run in result.stream_runs)
        assert environment.demo_db.products.count_documents({}) == 5
        generated = environment.demo_db.products.find_one(
            {"_id": {"$ne": next(source.products.find({}, {"_id": 1}))["_id"]}},
        )
        assert generated["steps"]
        assert environment.demo_db["products.steps"].count_documents({
            "_id": {"$in": generated["steps"]}
        }) == len(generated["steps"])
        assert environment.demo_db.stations.count_documents({
            "_id": generated["createdFrom"]
        }) == 1
        generated_steps = list(environment.demo_db["products.steps"].find({
            "_id": {"$in": generated["steps"]}
        }))
        assert all(
            environment.demo_db.stations.count_documents({
                "_id": step["lastData"]["createdFrom"]
            }) == 1
            for step in generated_steps
        )
        normal_shift = environment.demo_db.workshifts.find_one(
            {}, sort=[("startedAt", -1)]
        )
        assert normal_shift["created"] == normal_shift["expectedCreatingOutput"]
        assert source_counts == {
            name: source[name].count_documents({})
            for name in ["products", "products.steps", "workshifts"]
        }
    finally:
        client.drop_database(source_name)
        client.drop_database(demo_name)


def test_underperformance_scenario_reduces_shift_output():
    client = get_db().client
    source_name = "mip_simulator_underperformance_source_test"
    demo_name = "mip_demo_underperformance_test"
    client.drop_database(source_name)
    client.drop_database(demo_name)
    source = client[source_name]
    _seed_source(source)
    try:
        environment = DemoEnvironment(source, demo_name)
        environment.initialize()
        ProductionSimulator(environment, seed=8).run(
            scenario="shift_underperformance",
            products_per_cycle=4,
            trigger_observer=False,
        )
        shift = environment.demo_db.workshifts.find_one({}, sort=[("startedAt", -1)])

        assert shift["created"] < shift["expectedCreatingOutput"]
        assert shift["finished"] < shift["expectedPackingOutput"]
        assert shift["downtimes"]
    finally:
        client.drop_database(source_name)
        client.drop_database(demo_name)


def test_station_slowdown_records_a_real_target_station():
    client = get_db().client
    source_name = "mip_simulator_station_source_test"
    demo_name = "mip_demo_station_test"
    client.drop_database(source_name)
    client.drop_database(demo_name)
    source = client[source_name]
    _seed_source(source)
    try:
        environment = DemoEnvironment(source, demo_name)
        environment.initialize()
        result = ProductionSimulator(environment, seed=8).run(
            scenario="station_slowdown",
            products_per_cycle=2,
            trigger_observer=False,
        )

        assert result.target_station_id
        assert environment.demo_db.stations.count_documents({
            "_id": ObjectId(result.target_station_id)
        }) == 1
    finally:
        client.drop_database(source_name)
        client.drop_database(demo_name)


def test_same_seed_and_start_generate_the_same_documents():
    client = get_db().client
    source_name = "mip_simulator_repro_source_test"
    demo_a = "mip_demo_repro_a_test"
    demo_b = "mip_demo_repro_b_test"
    for name in (source_name, demo_a, demo_b):
        client.drop_database(name)
    source = client[source_name]
    _seed_source(source)
    start = datetime(2026, 6, 10, 8, 0, tzinfo=timezone.utc)
    try:
        env_a = DemoEnvironment(source, demo_a)
        env_b = DemoEnvironment(source, demo_b)
        env_a.initialize()
        env_b.initialize()
        ProductionSimulator(env_a, seed=99).run(
            products_per_cycle=1, trigger_observer=False, start_at=start
        )
        ProductionSimulator(env_b, seed=99).run(
            products_per_cycle=1, trigger_observer=False, start_at=start
        )
        baseline_id = source.products.find_one({})["_id"]
        product_a = env_a.demo_db.products.find_one({"_id": {"$ne": baseline_id}})
        product_b = env_b.demo_db.products.find_one({"_id": {"$ne": baseline_id}})

        assert product_a == product_b
    finally:
        for name in (source_name, demo_a, demo_b):
            client.drop_database(name)


def test_repeating_exact_run_is_idempotent():
    client = get_db().client
    source_name = "mip_simulator_idempotent_source_test"
    demo_name = "mip_demo_idempotent_test"
    client.drop_database(source_name)
    client.drop_database(demo_name)
    source = client[source_name]
    _seed_source(source)
    start = datetime(2026, 6, 10, 8, 0, tzinfo=timezone.utc)
    try:
        environment = DemoEnvironment(source, demo_name)
        environment.initialize()
        simulator = ProductionSimulator(environment, seed=55)
        first = simulator.run(
            products_per_cycle=2, trigger_observer=False, start_at=start
        )
        counts = {
            name: environment.demo_db[name].count_documents({})
            for name in ["products", "products.steps", "workshifts"]
        }
        second = simulator.run(
            products_per_cycle=2, trigger_observer=False, start_at=start
        )

        assert first == second
        assert environment.demo_db[DEMO_RUNS_COLLECTION].count_documents({}) == 1
        assert counts == {
            name: environment.demo_db[name].count_documents({})
            for name in ["products", "products.steps", "workshifts"]
        }
    finally:
        client.drop_database(source_name)
        client.drop_database(demo_name)


def test_same_seed_at_different_times_creates_distinct_products():
    client = get_db().client
    source_name = "mip_simulator_distinct_source_test"
    demo_name = "mip_demo_distinct_test"
    client.drop_database(source_name)
    client.drop_database(demo_name)
    source = client[source_name]
    _seed_source(source)
    try:
        environment = DemoEnvironment(source, demo_name)
        environment.initialize()
        simulator = ProductionSimulator(environment, seed=55)
        simulator.run(
            products_per_cycle=1, trigger_observer=False,
            start_at=datetime(2026, 6, 10, 8, 0, tzinfo=timezone.utc),
        )
        simulator.run(
            products_per_cycle=1, trigger_observer=False,
            start_at=datetime(2026, 6, 10, 9, 0, tzinfo=timezone.utc),
        )

        assert environment.demo_db.products.count_documents({}) == 3
        assert environment.demo_db[DEMO_RUNS_COLLECTION].count_documents({}) == 2
    finally:
        client.drop_database(source_name)
        client.drop_database(demo_name)


def test_same_seed_and_time_with_different_scenarios_creates_distinct_products():
    client = get_db().client
    source_name = "mip_simulator_scenario_source_test"
    demo_name = "mip_demo_scenario_test"
    client.drop_database(source_name)
    client.drop_database(demo_name)
    source = client[source_name]
    _seed_source(source)
    start = datetime(2026, 6, 10, 8, 0, tzinfo=timezone.utc)
    try:
        environment = DemoEnvironment(source, demo_name)
        environment.initialize()
        simulator = ProductionSimulator(environment, seed=55)
        simulator.run(
            scenario="normal", products_per_cycle=1,
            trigger_observer=False, start_at=start,
        )
        simulator.run(
            scenario="defect_spike", products_per_cycle=1,
            trigger_observer=False, start_at=start,
        )

        assert environment.demo_db.products.count_documents({}) == 3
        assert environment.demo_db[DEMO_RUNS_COLLECTION].count_documents({}) == 2
    finally:
        client.drop_database(source_name)
        client.drop_database(demo_name)


def test_failed_simulation_run_is_recorded(monkeypatch):
    client = get_db().client
    source_name = "mip_simulator_failure_source_test"
    demo_name = "mip_demo_failure_test"
    client.drop_database(source_name)
    client.drop_database(demo_name)
    source = client[source_name]
    _seed_source(source)
    try:
        environment = DemoEnvironment(source, demo_name)
        environment.initialize()
        simulator = ProductionSimulator(environment, seed=55)
        monkeypatch.setattr(
            simulator.ingestor, "process",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("failure")),
        )

        with pytest.raises(RuntimeError, match="failure"):
            simulator.run(products_per_cycle=1, trigger_observer=False)

        run = environment.demo_db[DEMO_RUNS_COLLECTION].find_one({})
        assert run["status"] == "failed"
        assert run["error"] == "failure"
    finally:
        client.drop_database(source_name)
        client.drop_database(demo_name)
