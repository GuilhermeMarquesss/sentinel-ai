# 0004. Durable decisions for simulated purchases

Accepted for the single-tenant synthetic demo.

## Identity and scope

Only the API receives the two bearer credentials. The configured reviewer token maps to APPROVER_ID. The API rejects missing credentials and prevents approval when the reviewer and buyer tokens coincide. The client cannot supply an actor or role in the decision body. Use independent random credentials of at least 32 characters. These local credentials do not establish individual accountability or prove that two different people hold them. Any buyer credential holder can cancel any active run in this single-tenant prototype.

## Decision lifecycle

The graph checkpoints a purchase proposal and calls LangGraph interrupt. The worker publishes awaiting_approval, evidence, an expiry and a requested event in one transaction. If it crashes between the checkpoint and publication, the next worker can publish the same interruption. Queued and running work is eligible for recovery. Awaiting work holds no HTTP connection, session lock or worker.

The SHA-256 input is compact UTF-8 JSON with sorted keys containing run_id as a UUID string, action equal to simulate_purchase and payload containing supplier_id, amount_cents and currency. Strict schemas use bounded integer amounts. The worker compares the requested arguments, MCP audit arguments and validated proposal at publication, decision and execution. Editing a proposal requires a new run. The digest detects changes under the trusted database assumption. It is not a signature.

PostgreSQL supplies the clock. The local default is 15 minutes from publication, with no extension for approval or retries. The deadline applies to both acceptance and action insertion. An idle worker sweeps expired pending requests. A queued approval that expires while the worker is down fails when processing resumes.

Decision and cancellation operations lock the run row. The first valid decision wins. An exact retry by the same identity with the original hash and key returns the original acknowledgement without requeueing. Reusing an accepted key for a different run conflicts. Rejections terminate immediately. Cancellation can win before execution commits, including after approval. It prevents the action even if an in-flight pure computation finishes. Cancelled and rejected checkpoints remain for inspection.

## Execution and audit

After approval the worker resumes the interrupt with the persisted digest. A completed graph checkpoint is recoverable before the action transaction. The transaction rechecks status, payload, decision and expiry. A foreign key requires an approved digest and a primary key permits one simulated purchase per run. The insert, completed status and audit event commit together. No external action is attempted. These guarantees cover only local PostgreSQL state.

GET returns chronological state transition events. Failed authentication and conflicting retries are not state changes and are not recorded in this history. The log is accessible to anyone with local read access and a run ID. It is not tamper-proof. Keep synthetic data only. Existing completed drafts from Phase 3 are never retroactively executed.
