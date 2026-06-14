# Incident Intelligence

Incident Intelligence converts open observer findings into deterministic, auditable
operational incidents without modifying the source findings.

## Correlation rules

- Failure, rework, cycle-time and workforce-context signals are grouped only when
  station and operation match.
- Low-shift signals are grouped only when line and shift match.
- Every remaining finding becomes a visible single-signal incident.
- Partial context matches are displayed as unconfirmed suggested relations.
- Correlation indicates shared context, never a demonstrated common cause.

## Lifecycle

Incidents move through `new`, `investigating`, `acting`, `monitoring` and
`resolved`. Investigation, action and monitoring are user-driven. Resolution
requires explicit confirmation and a validated incident action plan. A later
related detection reopens a resolved incident as `monitoring`.

## Safety

Consolidated investigations execute at most three registered read-only tools.
Incident plans use at most three baselines derived directly from linked findings.
Original findings and their evidence remain unchanged and independently auditable.
