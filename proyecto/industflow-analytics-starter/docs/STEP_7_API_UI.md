# Step 7: Controlled natural language API and interface

Step 7 exposes the verified production-intelligence flow to non-technical
users without granting arbitrary database access.

## Safety contract

- Natural-language questions resolve to a fixed intent registry.
- Analytical intents execute only registered read-only tools.
- Memory intents read persisted findings, investigations, reports, or audits.
- Unknown questions and database instructions are rejected without tool calls.
- Every question, resolved intent, answer, evidence, and limitation is stored
  in `_mip_questions` under contract version `controlled_nl_v1`.
- Responses always separate the answer, evidence, tool trace, and limitations.

Supported question areas:

- findings and alerts;
- reports and investigations;
- integrated audit;
- production loss and defects;
- shift fulfillment;
- step failures and repeated attempts;
- cycle-time anomalies.

## API

Run locally:

```powershell
.\.venv\Scripts\mip.exe serve
```

Open `http://127.0.0.1:8000`. Interactive API documentation is available at
`http://127.0.0.1:8000/docs`.

Primary endpoints:

- `GET /api/health`
- `GET /api/findings`
- `POST /api/findings/{fingerprint}/investigate`
- `GET /api/investigations`
- `GET /api/reports`
- `GET /api/reports/{id}`
- `GET /api/reports/{id}/verify`
- `GET /api/audit`
- `POST /api/questions`
- `GET /api/questions`

## CLI

```powershell
.\.venv\Scripts\mip.exe ask "¿Cuáles son los principales fallos?"
.\.venv\Scripts\mip.exe ask "Muéstrame el retrabajo por paso" --json
```

The initial web interface displays system status, prioritized findings,
auditable reports, a controlled question form, evidence, and limitations.
