# Step 8: Evaluation, security, and reliability

The evaluation suite measures the current system against explicit thresholds
and stores every result in `_mip_evaluations`.

## Measured areas

- controlled natural-language intent selection;
- blocking of destructive and unsupported instructions;
- numeric reconciliation against canonical MongoDB counts;
- read-only evidence contracts;
- finding threshold validity and duplicate rate;
- investigation structure and non-causal hypothesis labels;
- report integrity and source-reference reconstruction;
- deterministic result stability;
- tool latency and peak Python memory allocation;
- open-finding volume as an initial alert-noise proxy.

The supplied static bundle cannot establish live-feed reliability. False
positives also require labels from production owners; the system records this
explicitly rather than claiming that the technical proxy is human validation.

## Commands

```powershell
.\.venv\Scripts\mip.exe evaluate run
.\.venv\Scripts\mip.exe evaluate list
.\.venv\Scripts\mip.exe evaluate show <evaluation-id>
.\.venv\Scripts\mip.exe evaluate feedback <evaluation-id> <finding-fingerprint> `
  --useful true --false-positive false --action-taken "Reviewed"
```

## API

- `POST /api/evaluations`
- `GET /api/evaluations`
- `GET /api/evaluations/{id}`
- `POST /api/evaluations/{id}/feedback`

Feedback is persisted in `_mip_evaluation_feedback` and incorporated into the
next evaluation as labeled false-positive rate and feedback count.

## Current thresholds

- intent accuracy, security block rate, numeric fidelity, read-only rate,
  finding validity, investigation validity, report validity, and stability:
  `100%`;
- duplicate finding rate: `0%`;
- tool p95 latency: at most `45 seconds`;
- peak Python allocation: at most `512 MB`;
- open-finding technical noise proxy: at most `100`.
