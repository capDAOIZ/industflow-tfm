# Technical Evaluation Evidence

Run the complete, reproducible TFM evaluation:

```powershell
.\.venv\Scripts\mip.exe --uri mongodb://localhost:27017/mip_demo evaluate full
```

The evaluation persists:

- a 100-case bilingual conversational benchmark;
- security, read-only, numeric-fidelity and local-latency evidence;
- controlled Incident Intelligence scenarios and invariants;
- integrated system evaluation and audit results;
- a pending or completed real-participant usability study.

The technical score and human score remain separate. The overall score remains
pending until at least three real participants submit usability feedback.

The evaluation is intentionally not displayed in the product interface. Use
`GET /api/evaluations/latest` for the latest persisted result and
`GET /api/evaluations/{id}/export` for Markdown evidence suitable for the TFM.
