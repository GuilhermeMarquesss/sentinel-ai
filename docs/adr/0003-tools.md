# 0003. Explicit requests and local MCP policy

Accepted for Phase 3.

## Authority

A client requests at most one typed operation per run. FastAPI derives reader or buyer from an optional bearer token. The buyer token requires at least 32 characters. Only the API container receives it. The worker reads the persisted role and requested operation from PostgreSQL. Role assignment is a submission-time snapshot. Rotating the token affects new submissions only. A shared token cannot identify individual approvers.

The mock returns the requested object. Ollama is asked for a JSON candidate. The graph checkpoints that output before dispatch. The policy rejects unknown operations, duplicate JSON keys, extra arguments, coercions and mismatches against the original request. Model text outside the planning path is inert. No role, target, timeout or authorization decision comes from model output.

## Tool boundary

The MCP SDK connects a client and FastMCP server in memory without a listening port. Only trusted local handlers run in the worker. This is not a sandbox. The server must remain private to the dispatcher. The MCP request parameter wraps the typed arguments. The result must match a strict schema and echo the relevant input fields. Results are returned as data and never interpreted as further commands.

Both roles may look up synthetic SUP-001 and SUP-002. Only buyers can propose for an active supplier. The demo accepts integer USD cents from 1 through 1,000,000. The three-second cooperative timeout covers session setup and invocation. CPU-bound or hostile extensions would require process isolation. No purchase execution or payment handler exists. Prompt injection is still possible. Tests check that model instructions cannot expand the allowed operation.

## Recovery

The budget is one decision per run, including denials and timeouts. A row lock serializes dispatchers and a primary key on tool_audit enforces one durable outcome. The audit row stores the requested tool, arguments, SHA-256 of the raw candidate, timestamp and validated result or safe error. Different candidate bytes after a decision exhaust the budget. An identical retry returns the saved outcome.

A crash before commit can repeat a pure lookup or draft calculation. A crash after commit reuses the saved outcome even if the graph checkpoint was interrupted. Separate POST requests create separate runs. This contract is insufficient for side effects. Phase 4 requires an independent approval record, payload binding, expiration and transactional action uniqueness.
