# Sentinel AI implementation checklist

Use synthetic data only. For each phase run tests, document results and limitations, then wait for explicit approval before advancing.

## 1. Runtime foundation
- [x] Lock Python dependencies and provide environment defaults, local Compose and CI.
- [x] Migrate PostgreSQL with pgvector, run constraints and LangGraph checkpoints.
- [x] Validate create requests, return 202 and expose run status and evidence.
- [x] Separate deterministic mock and configurable local Ollama from workflow decisions.
- [x] Persist queued, running and terminal transitions and resume interrupted work independently of HTTP.
- [x] Test validation, transitions, failures, concurrency and restart recovery.
- [x] Document setup, architecture decisions, synthetic demo, threats and license.
- [x] Verify Compose locally and record test results.
- [x] Obtain approval for Phase 2.

## 2. Retrieval
- [x] Validate allowed document types at POST /v1/documents and persist provenance.
- [x] Chunk and embed locally with sentence-transformers and store vectors in pgvector.
- [x] Filter by metadata and bind citations to retrieved source spans.
- [x] Create synthetic policies, gold questions and missing-evidence and citation tests.
- [x] Record results and update docs.
- [x] Obtain Phase 3 approval.

## 3. Tool policy
- [x] Define strict MCP Python schemas for supplier reads and simulated purchase proposals.
- [x] Enforce allowlist, roles, argument limits, timeouts, budgets and idempotency outside model control.
- [x] Treat documents and results as untrusted. Test injection, malformed calls and unauthorized requests.
- [x] Keep purchase execution disabled until gated. Record results and update docs.
- [x] Obtain Phase 4 approval.

## 4. Durable approval
- [x] Persist awaiting_approval interrupts and authenticated decisions at POST /v1/runs/{id}/approval.
- [x] Bind expiry, exact payload hash, identity and idempotency key to audited decisions.
- [x] Resume after restart and handle rejection, cancellation and expiry.
- [x] Enforce transactional uniqueness for simulated actions. Test concurrent replay and payload changes.
- [x] Document results and limitations.
- [x] Obtain Phase 5 approval.

## 5. Observability and UI
- [x] Add OpenTelemetry spans, latency, reported token counts, retrieval scores, tool outcomes and redaction tests.
- [x] Stream progress via GET /v1/runs/{id}/events using SSE.
- [x] Show timeline, evidence, approvals and evaluation results. Test UI and capture synthetic demo.
- [x] Document results and limitations.
- [x] Obtain Phase 6 approval.

## 6. Evaluation and release
- [ ] Version at least 50 synthetic cases. Measure recall@k, citation correctness, task success and schema validity.
- [ ] Measure unauthorized call blocking, injection resistance and approval bypass separately from subjective judging.
- [ ] Compare baseline and improved configurations on identical cases. Record hardware, model versions, commands and limitations.
- [ ] Verify acceptance locally and in CI, clean checkout setup, secrets, licenses and isolation if tenancy enabled.
- [ ] Finalize README, demo media and portfolio draft. Obtain sign-off before tagging v0.1.0 or publishing.

Stretch work remains separate. Consider reranking, hybrid retrieval, tenant RBAC, remote MCP isolation, model comparison and external tracing.
