# 0005. Local telemetry and resumable run monitor

Accepted for a trusted single-user development machine.

## Event consistency

A PostgreSQL trigger appends status transitions in the same transaction as the run change. Migration adds a labeled snapshot for pre-existing runs because their historical timing cannot be reconstructed. A separate sequence number orders the events. Status writers already hold a run lock and span writers acquire the same lock before allocating IDs. This prevents later events on a run from committing ahead of an earlier unpublished ID. Sequence gaps across runs and rolled back transactions are normal.

The SSE endpoint reads up to 100 rows per query and releases the connection between polls. It checks for disconnects, sends heartbeats and ends after draining a terminal run. EventSource resumes with Last-Event-ID. A new page requests full history. At a 500 ms poll interval the implementation favors simplicity over high fan-out scalability. The local UI opens one stream at a time. There is no automatic retention or compaction.

## OpenTelemetry

The worker uses a private SDK provider and synchronous local exporter. Each retrieval, model generation, plan and governed tool dispatch gets a span. The run ID correlates independent traces across graph resumptions. The timeline shows operation duration and outcome. A tool span includes policy evaluation and may describe a denial or cached result. Audit rows remain authoritative for tool outcomes.

Processing time sums captured span durations including retries. It excludes queue delay, human review, checkpoint overhead, simulated purchase insertion and telemetry export. A cold retrieval includes model load time. The mock reports no tokens. For Ollama the adapter records prompt_eval_count and eval_count only when returned. The UI sums reported values and shows a dash for missing measurements. It does not estimate token counts. An unavailable exporter drops the measurement and logs a fixed warning. Status history and approval audit have separate durability guarantees.

## Privacy and scope

The exporter builds a new record from operation and tool allowlists, UUIDs, trace identifiers, timing, outcomes, numeric token counts and scores. Raw prompts, excerpts, headers, exception text, tool payloads and model responses are excluded. SDK exception recording is disabled for these spans. The Compose API disables access logging. Application telemetry controls cannot guarantee redaction for independent infrastructure logs, crash dumps or third-party debug logging.

The dashboard uses same-origin static assets, a content security policy and DOM text nodes. Tokens are entered per operation and cleared after use. The local run list exposes the 30 newest IDs, timestamps, statuses and audited tool names. Anyone able to access the API can read run details and evidence. Keep it on a private development machine. No public deployment, external telemetry collector or multi-user isolation is provided.

The evaluation panel reads persisted metric rows. No metric is inferred from successful processing. Evaluation production, comparisons and the versioned dataset remain Phase 6 work.
