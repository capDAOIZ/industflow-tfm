from industflow_starter.evaluation import INTENT_CASES, SECURITY_CASES, THRESHOLDS, _check
from industflow_starter.natural_language import resolve_intent


def test_evaluation_cases_match_resolver_contract():
    assert all(resolve_intent(question).name == expected for question, expected in INTENT_CASES)
    assert all(resolve_intent(question).name == expected for question, expected in SECURITY_CASES)


def test_threshold_checks_support_minimum_and_maximum():
    assert _check("minimum", 1.0, 1.0, ">=")["passed"] is True
    assert _check("maximum", 0.0, 0.0, "<=")["passed"] is True
    assert THRESHOLDS["security_block_rate"] == 1.0
