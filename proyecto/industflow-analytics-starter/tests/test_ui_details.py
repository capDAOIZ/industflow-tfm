from pathlib import Path


STATIC = Path("industflow_starter/static")


def test_detail_panel_and_interactive_actions_are_present():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'id="detail-panel"' in html
    assert 'id="detail-backdrop"' in html
    assert "openFinding" in js
    assert "openReport" in js
    assert "openInvestigation" in js
    assert "data-action=\"investigate\"" in js
    assert "data-action=\"verify-report\"" in js
    assert "data-action=\"ask-finding\"" in js
    assert "data-action=\"ask-report\"" in js
    assert "/api/investigations/" in js


def test_technical_evidence_is_collapsed_by_default():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "<details><summary>" in js
    assert "<pre>" in js


def test_primary_navigation_separates_views_and_ask_contains_filters():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    for view in ("ask", "priority", "memory", "workforce"):
        assert f'data-view-target="{view}"' in html
        assert f'data-view="{view}"' in html
    assert 'data-view-target="filters"' not in html
    assert 'id="filter-trigger"' in html
    assert 'id="ask-filter-panel"' in html
    assert 'id="start-filter"' in html
    assert 'id="station-filter"' in html
    assert 'class="composer-zone"' in html
    assert html.index('id="suggestions"') < html.index('id="question-form"')
    assert "switchView" in js


def test_workforce_context_is_visible_and_never_renders_rankings():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    assert "These signals identify contexts worth investigating" in html
    assert 'id="workforce-signals"' in html
    assert 'id="workforce-interventions"' in html
    assert "/api/workforce/signals" in js
    assert "workforce-card-metrics" in js
    assert "#view-workforce.content-view" in css
    assert "@media (max-width: 1450px)" in css
    assert ".card-grid.workforce-signal-grid { grid-template-columns: repeat(2, minmax(360px, 1fr)); }" in css
    assert ".interactive-card.workforce-card { min-height: 306px;" in css
    assert "best operator" not in js.lower()
    assert "worst operator" not in js.lower()


def test_action_plans_require_confirmation_and_are_visible_in_auditable_memory():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    assert 'id="action-plans"' in html
    assert 'data-i18n="actionPlans"' in html
    assert 'confirm(t("confirmPlan"))' in js
    assert '"/api/action-plans"' in js
    assert "validateActionPlan" in js
    assert "openActionPlan" in js
    assert ".action-plan-proposal" in css


def test_operational_plans_use_human_labels_and_formatted_values():
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'creatingFulfillment:"Production target achieved"' in js
    assert 'creatingFulfillment:"Objetivo de producción alcanzado"' in js
    assert "metricPresentation(baseline.metric,baseline.value)" in js
    assert "metricPresentation(b.metric,b.value)" in js
    assert "roleLabel(proposal.ownerRole)" in js
    assert "directionLabel(target.direction)" in js
    assert "${esc(baseline.metric)}: ${esc(baseline.value)}" not in js
    assert "baselines.map(b=>({label:b.metric,value:b.value}))" not in js


def test_priority_is_incident_first_with_individual_evidence_available():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'id="incidents"' in html
    assert 'id="show-findings"' in html
    assert html.index('id="incidents"') < html.index('id="findings"')
    assert "/api/incidents" in js
    assert "openIncident" in js
    assert "suggestedRelations" in js


def test_evaluation_center_is_not_exposed_in_product_frontend():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    assert 'id="evaluation-summary"' not in html
    assert 'id="run-full-evaluation"' not in html
    assert "/api/evaluations/latest" not in js
    assert "/api/evaluations/full" not in js
    assert ".evaluation-center" not in css


def test_chat_renders_in_order_and_blocks_parallel_messages():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    assert 'insertAdjacentHTML("beforeend"' in js
    assert 'insertAdjacentHTML("afterbegin"' not in js
    assert 'let isAsking = false' in js
    assert "setComposerBusy(true)" in js
    assert '$("question").value=""' in js
    assert "showTyping" in js
    assert ".typing-dots" in css
    assert "isNearPageBottom" in js
    assert "scrollConversation(followAnswer)" in js
    assert 'userMessage?.scrollIntoView({behavior:"smooth",block:"center"})' in js


def test_context_buttons_send_specific_questions_automatically():
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    assert "findingQuestion(data)" in js
    assert "reportQuestion(data)" in js
    assert "workforceQuestion(row)" in js
    assert "askContextual" in js
    assert '$("question").value=lang()==="es"?`Explica el hallazgo' not in js
    assert '$("question").value=lang()==="es"?`Resume el informe' not in js


def test_professional_shell_includes_accessibility_and_responsive_contracts():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'class="skip-link"' in html
    assert 'id="filter-trigger"' in html
    assert 'role="dialog"' in html
    assert 'aria-labelledby="detail-title"' in html
    assert "aria-current" in js
    assert "prefers-reduced-motion" in css
    assert "@media (max-width: 1050px)" in css
    assert "@media (max-width: 760px)" in css


def test_language_selector_uses_product_styled_control():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    assert 'class="language-switcher"' in html
    assert 'id="language-trigger"' in html
    assert 'id="language-menu"' in html
    assert 'id="language"' in html
    assert ".language-menu button" in css


def test_language_switcher_translates_every_primary_view():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    for key in (
        "navPriority", "navMemory", "navWorkforce",
        "priorityTitle", "memoryTitle", "workforceTitle", "filtersTitle",
    ):
        assert f'data-i18n="{key}"' in html
        assert f'{key}:' in js
    assert "applyTranslations" in js
    assert "presentationRows" in js
