# Verified operational action plans

Action plans convert persisted findings into structured, measurable decision
support. They never change production and are created only after explicit user
confirmation.

## Contract and safety

- Collection: `_mip_action_plans`
- Contract: `action_plan_v1`
- Responsible parties are functional roles, never personal identities.
- Baselines are copied verbatim from persisted finding evidence.
- Validation repeats only the approved read-only tool and parameters.
- Completion requires at least one validation and does not prove causality.
- Completed plans receive a tamper-evident integrity hash.

## API

```text
POST  /api/action-plans
GET   /api/action-plans
GET   /api/action-plans/{plan_id}
PATCH /api/action-plans/{plan_id}/status
POST  /api/action-plans/{plan_id}/validate
```

The supported lifecycle is:

```text
open -> in_progress -> validation_pending -> completed
  \          \               \
   ---------------------------> dismissed
```

Validation results are `improved`, `unchanged`, `worsened`, or
`insufficient_evidence`. A user must review the result before completing the
plan.
