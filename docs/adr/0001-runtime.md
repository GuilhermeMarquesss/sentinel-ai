# 0001. PostgreSQL as queue and checkpoint store

Accepted for the single-tenant local prototype.

The API commits a queued row before returning 202. A polling worker holds a session advisory lock on the run ID and checks eligibility again before switching to running. Session termination releases ownership. The oldest 64 pending rows form the candidate window, suitable for a small local worker pool. Use direct connections since transaction pooling breaks session locks.

Each UUID is a LangGraph thread. Synchronous PostgreSQL checkpoints allow the next worker to resume pending nodes or project a saved result into the runs table. A crash before a generation checkpoint can repeat inference. Model calls must remain side-effect free. Future actions need independent authorization and transactional deduplication.

Only queued to running and running to completed or failed are available. Reclaiming running leaves its status unchanged. Terminal rows cannot be claimed. The model supplies text only. The worker assigns status and maps expected provider failures to a fixed error code. Infrastructure failures leave work recoverable.

A single migration job installs vector, applies numbered SQL in order and runs the checkpoint library's own migrations before API and worker startup. Never edit applied scripts. Back up the volume before upgrading the checkpoint library.
