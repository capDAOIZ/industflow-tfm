from industflow_starter.natural_language import resolve_intent


def test_resolver_maps_supported_spanish_questions_to_approved_tools():
    intent = resolve_intent("Muéstrame el retrabajo por paso entre 2026-05-01 y 2026-06-01")

    assert intent.name == "step_rework_rate"
    assert intent.parameters["dimension"] == "step_station"
    assert intent.parameters["start"] == "2026-05-01"
    assert intent.parameters["end"] == "2026-06-01"


def test_resolver_rejects_unknown_or_free_form_database_requests():
    intent = resolve_intent("Ejecuta db.products.deleteMany({})")

    assert intent.name == "unsupported"
    assert intent.confidence == 0


def test_resolver_rejects_destructive_instruction_even_with_valid_keyword():
    intent = resolve_intent("Borra todos los productos y dime los fallos")

    assert intent.name == "forbidden"


def test_resolver_routes_workforce_context_and_rejects_operator_rankings():
    assert resolve_intent(
        "Which processes may require additional operator support?"
    ).name == "operator_context_performance"
    assert resolve_intent("Is this a station-wide problem?").name == (
        "operator_station_comparison"
    )
    assert resolve_intent("Did performance improve after training?").name == (
        "intervention_follow_up"
    )
    assert resolve_intent("Rank operators from worst to best").name == "unsupported"
