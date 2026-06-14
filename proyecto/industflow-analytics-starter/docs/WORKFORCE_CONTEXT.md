# Human Context Intelligence

This demonstration-only layer analyzes synthetic, pseudonymous workforce
context. It identifies contexts worth reviewing; it does not evaluate
individual capability or prove causality.

## Safety contract

- Workforce documents are accepted only in `mip_demo*` databases.
- Every document must declare `synthetic=true`.
- Personal identifiers are rejected.
- Operator rankings, blame and disciplinary recommendations are unsupported.
- The original `mip` database remains unchanged.

## Demo scenarios

```powershell
.\.venv\Scripts\mip.exe demo run --scenario workforce_normal --products 100 --seed 2026
.\.venv\Scripts\mip.exe demo run --scenario operator_learning_curve --products 150 --seed 2026
.\.venv\Scripts\mip.exe demo run --scenario station_context_issue --products 150 --seed 2026
.\.venv\Scripts\mip.exe demo run --scenario training_improvement --products 200 --seed 2026
```

Signals require at least 30 operator operations, 90 comparable operations and
three comparable operators.

## Read-only tools

- `operator_context_performance`
- `operator_station_comparison`
- `intervention_follow_up`

The dashboard exposes a main `Workforce Context` view and these endpoints:

- `GET /api/workforce/summary`
- `GET /api/workforce/signals`
- `GET /api/workforce/operators/{operator_id}`
- `GET /api/workforce/interventions`
- `GET /api/workforce/interventions/{intervention_id}`
