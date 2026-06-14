from industflow_starter.presentation import present_finding, present_report


class EmptyCollection:
    def find_one(self, query):
        return None


class EmptyDb:
    def __getitem__(self, name):
        return EmptyCollection()


def test_finding_presentation_explains_priority_and_formats_metrics():
    finding = {
        "finding_type": "low_shift_fulfillment",
        "summary": "Creating fulfillment is 32.5%, with an output gap of 27.",
        "status": "open",
        "severity": "critical",
        "priority": 0.8505,
        "seenCount": 1,
        "subject": {"shiftNumber": 3},
        "evidence": {"parameters": {}, "row": {
            "shiftNumber": 3, "expectedCreatingOutput": 40, "created": 13,
            "creatingFulfillment": 0.325,
        }},
        "limitations": ["Scheduled-only shifts are excluded."],
    }
    result = present_finding(EmptyDb(), finding, "es")
    assert result["title"] == "Bajo rendimiento del turno"
    assert result["priority"]["score"] == 85
    assert "No es un porcentaje de producción" in result["priority"]["explanation"]
    assert result["explanation"] == (
        "El turno 3 alcanzó el 32.5% de su objetivo de producción, "
        "con una diferencia de 27 productos."
    )
    assert result["status"]["label"] == "Abierto"
    assert next(item for item in result["metrics"] if item["key"] == "creatingFulfillment")["value"] == 32.5
    assert result["limitations"] == ["Se excluyen los turnos únicamente planificados."]


def test_report_presentation_exposes_verified_integrity():
    report = {
        "status": "completed", "reportType": "period", "period": {},
        "summary": {
            "openFindingsIncluded": 20, "criticalFindings": 1,
            "investigationsIncluded": 1, "recommendations": 20,
            "findingTypes": {"low_shift_fulfillment": 11},
        },
        "limitations": [],
    }
    result = present_report(report, {"ok": True, "checks": {"integrityHash": True}}, "en")
    assert result["integrity"]["verified"] is True
    assert result["integrity"]["label"] == "Verified"
    assert result["findingTypes"][0]["label"] == "Low shift performance"
