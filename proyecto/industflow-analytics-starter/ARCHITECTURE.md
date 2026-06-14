# Architecture

```text
historical source mip (read-only analytics)
              |
              v
synthetic simulator -> incremental events -> mip_demo*
                                            |-> approved read-only tools
question -> safety -> semantic planning -----|-> verified evidence -> explanation
                                            |-> observer/incidents/plans/reports
```

Mongo clients are reused per URI and closed during API shutdown. Chat runs are persisted,
claimed atomically by a local worker, and stale leases can be recovered after restart.

No LLM output is executed as MongoDB. Ollama proposes bounded plans and explanations only.
