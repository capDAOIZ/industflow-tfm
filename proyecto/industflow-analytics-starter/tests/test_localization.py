from industflow_starter.localization import localize_step_name, present_tool_rows


def test_czech_step_is_localized_without_changing_source_evidence():
    original = {"stepName": "Vložení nádrže 616102", "samples": 30}

    presented = present_tool_rows([original], "es")

    assert presented[0]["stepName"] == "Inserción del depósito 616102"
    assert original["stepName"] == "Vložení nádrže 616102"


def test_unknown_czech_step_gets_safe_readable_alias():
    label = localize_step_name("Neznámá výrobní operace 4421", "en")
    assert label.startswith("Production operation 4421 · ref ")
    assert label == localize_step_name("Neznámá výrobní operace 4421", "en")
