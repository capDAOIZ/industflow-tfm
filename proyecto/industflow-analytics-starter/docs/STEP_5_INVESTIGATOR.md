# Step 5: Controlled investigator

The investigator expands prioritized observer findings without giving the
language model direct database access.

## Safety and evidence contract

- Every investigation starts from a persisted `_mip_findings` document.
- Plans are deterministic and use only tools registered in `analytics.py`.
- Step findings are drilled down by exact step name and station ID.
- Every tool call, parameter, row, warning, prompt version, and model is stored.
- Facts contain verbatim structured tool output. Hypotheses are labelled and
  never presented as demonstrated causality.
- Investigations stop with `insufficient_evidence` when tools return no rows.
- Dynamic MongoDB queries are disabled. The existing read-only pipeline
  validator remains the safety gate for a future constrained query tool.
- The authoritative narrative is deterministic and derived from stored counts.
  Ollama writes only a non-authoritative `llmDraft` from structured evidence.
  When Ollama is unavailable, the investigation still completes.

## Persistence

- `_mip_investigations`: evidence, facts, hypotheses, limitations, narrative.
- `_mip_agent_runs`: execution status and traceability.
- `_mip_findings`: reference to the latest investigation.

An investigation is deduplicated by finding fingerprint and source token.
Use `--force` to rebuild it after changing investigation logic.

## Commands

```bash
uv run mip investigate next --limit 1 --no-llm
uv run mip investigate next --limit 1
uv run mip investigate finding <fingerprint> --no-llm
uv run mip investigate list --json
```

Ollama defaults to `http://localhost:11434` and `qwen2.5:1.5b`, selected because
it runs reliably on the current development machine. Configure
it with `MIP_OLLAMA_URL`, `MIP_OLLAMA_MODEL`, and
`MIP_OLLAMA_TIMEOUT_SECONDS`.
