# Week-one execution plan

> This document is a possible execution schedule, not the product scope.
> The authoritative project sequence and complete vision live in `ROADMAP.md`.

## Demo target

By the end of the week, deliver one working local application that:

1. Imports and validates the supplied Industflow bundle.
2. Answers five predefined production questions with verified data.
3. Detects basic cycle-time and KPI deviations.
4. Generates one shift-end narrative from aggregated evidence.
5. Shows the evidence and audit trail behind every AI answer.

This is a vertical proof of concept. It is not autonomous production control,
unrestricted natural-language-to-MongoDB, predictive maintenance, or a
production-ready deployment.

## Questions guaranteed by the demo

1. Where did we lose the most time?
2. Which shifts performed worst against expected output?
3. Which steps have the lowest First Pass Yield?
4. Which defect codes explain the most product loss?
5. Which steps show abnormal cycle times?

## Daily plan

### Day 1: Reproducible data foundation

- Start MongoDB 7 with Docker Compose.
- Import the supplied bundle.
- Run the starter summary and all seven existing queries.
- Add data-health checks and freeze expected collection counts.

**Exit:** anyone can reproduce the database and headline metrics.

### Day 2: Safe analytics tools

- Parameterize queries by date range, line, station, shift, and product type.
- Add tools for loss ranking, shift comparison, rework, and anomalies.
- Define typed input/output contracts and hard result limits.
- Add unit and integration tests.

**Exit:** all five demo questions can be answered without an LLM.

### Day 3: Local AI agent

- Select and run an Ollama model with tool-calling support.
- Implement a constrained agent that can only call approved analytics tools.
- Add the production-analyst system prompt and structured answer contract.
- Reject unsupported questions instead of guessing.

**Exit:** the agent selects the correct tool for the five demo questions.

### Day 4: Shift report and audit

- Build a deterministic shift-report evidence package.
- Generate a short shift-end narrative through Ollama.
- Persist question, tool calls, parameters, results, model, prompt version,
  and final answer.
- Add citations to the evidence shown to the user.

**Exit:** every number in the report is traceable to an executed query.

### Day 5: Demo interface

- Build a small Streamlit interface.
- Add the five question shortcuts and free-text input.
- Display answer, evidence, filters, and audit information.
- Add loading, empty-result, and unsupported-question states.

**Exit:** a non-technical user can run the complete flow.

### Day 6: Evaluation and hardening

- Create a versioned evaluation set of 30-50 questions.
- Test correct tool selection, numerical faithfulness, and refusal behavior.
- Fix the highest-impact errors.
- Verify read-only behavior and query limits.

**Exit:** no fabricated figures and at least 90% correct tool selection on the
agreed evaluation set.

### Day 7: Final demo package

- Run a clean install and import from scratch.
- Prepare the demonstration script and screenshots.
- Document limitations, architecture, and next-phase recommendations.
- Record final results and unresolved risks.

**Exit:** reproducible end-to-end demonstration with documented evidence.

## Scope controls

The following are explicitly postponed:

- Arbitrary LLM-generated MongoDB pipelines.
- Analysis by worker identity.
- Predictive maintenance and causal recommendations.
- Cloud migration.
- Authentication, multi-tenancy, and production deployment.
- Polished custom frontend.

## Working agreement

- Deterministic analytics before AI narration.
- No new feature until the current vertical flow has a test.
- Every AI number must exist in tool output.
- Unsupported questions receive an explicit limitation.
- The demo remains local-first and read-only.
