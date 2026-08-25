# Hermes Fleet Control

Secure, local-first control plane for a distributed Hermes Agent network.

It provides durable task dispatch, authenticated node enrolment, event replay, observability and independent workers without making individual Hermes nodes depend on the control plane for local operation.

## Verified status

- **32 tests passing** across security, migrations, adapters, systemd/launchd service files, Tailscale Serve, enrolment URLs and orchestration
- SQLite WAL integrity checks and schema-versioned migrations
- production startup refusal for default enrolment/operator secrets
- single-use enrolment and per-node HMAC-signed heartbeats
- backend-confirmed fleet dashboard, REST event replay and authenticated WebSocket stream
- optional Tailscale Serve via the `tailscale` CLI; macOS launchd user agents alongside Linux systemd

## Implemented foundation

- FastAPI control plane with typed Pydantic boundaries
- durable SQLite task queue with idempotency keys
- bounded independent worker execution
- versioned Hermes CLI adapter using `hermes --profile NAME -z PROMPT`
- correlation IDs, authenticated metrics and replayable events
- capability merge semantics and local node connector
- independent hardened systemd user services and launchd user agents for API, worker and connector
- optional Tailscale Serve on the API host (`HFC_TAILSCALE_SERVE`)
- five validated typed orchestration templates

## Architecture

```mermaid
flowchart LR
    O[Operator] -->|Bearer auth| A[FastAPI control plane]
    A --> D[(SQLite WAL)]
    A --> Q[Durable task queue]
    Q --> W[Bounded worker]
    W --> H[Hermes CLI adapter]
    N[Node connector] -->|Single-use enrolment| A
    N -->|HMAC heartbeat| A
    TS[Optional Tailscale Serve] -->|tailnet HTTPS| A
    A --> E[REST + WebSocket events]
    A --> M[Authenticated metrics]
```

Typical mesh: one always-on Linux or Mac runs the API (loopback) plus optional Tailscale Serve and the worker. Other Hermes machines run only the node connector, with `HFC_BASE_URL` set to the API host MagicDNS origin.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
```

## Production configuration

Create secrets locally; never commit the generated environment file:

```bash
mkdir -p ~/.config/hermes-fleet-control
umask 077
cat > ~/.config/hermes-fleet-control/env <<EOF
HFC_ENVIRONMENT=production
HFC_DATABASE_PATH=$PWD/data/fleet.db
HFC_ENROLLMENT_SECRET=$(openssl rand -hex 32)
HFC_OPERATOR_TOKEN=$(openssl rand -hex 32)
HFC_HERMES_BINARY=$HOME/.local/bin/hermes
HFC_BIND_HOST=127.0.0.1
HFC_PORT=8876
HFC_BASE_URL=http://127.0.0.1:8876
HFC_NODE_STATE=$PWD/data/local-node.json
HFC_HEARTBEAT_SECONDS=30
# API host only, after `tailscale up`:
# HFC_TAILSCALE_SERVE=1
# HFC_TAILSCALE_HTTPS_PORT=443
EOF
chmod 600 ~/.config/hermes-fleet-control/env
```

On node-only machines, keep the same secrets out of git and point at the API over the tailnet:

```bash
HFC_BASE_URL=https://api-host.tailxxxxx.ts.net
```

Use `https://api-host.tailxxxxx.ts.net:8443` if Serve is on a non-443 HTTPS port. `./scripts/install-services.sh` writes a mode-`0600` env file when one does not already exist.

## Launch

Prefer the installer, which detects Linux systemd vs macOS launchd and rewrites unit paths for this checkout:

```bash
# Always-on API host
./scripts/install-services.sh api worker

# Other Hermes nodes (Linux or macOS)
./scripts/install-services.sh node

curl -fsS http://127.0.0.1:8876/healthz   # API host only
```

Linux units are also in `deploy/systemd/`; macOS agents are in `deploy/launchd/`. Do not remove systemd when running on a Mac — both are first-class.

Manual Linux copy (edit `WorkingDirectory` / `ExecStart` if this is not the original host path):

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/hermes-fleet-{api,worker,node}.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now \
  hermes-fleet-api.service \
  hermes-fleet-worker.service \
  hermes-fleet-node.service
```

Endpoints on the API host:

- API: `http://127.0.0.1:8876`
- OpenAPI: `http://127.0.0.1:8876/docs`
- dashboard: `http://127.0.0.1:8876/ui`

Over Tailscale Serve (default HTTPS 443): `https://<api-host-magicdns>/` and `/docs` / `/ui` on that origin. The process still listens on loopback; Serve is the only tailnet listener.

## Dispatch semantics

Task creation confirms durable queueing only. A client must poll or consume the event stream until the worker records a terminal state.

```bash
curl -fsS -X POST http://127.0.0.1:8876/api/v1/tasks \
  -H "Authorization: Bearer $HFC_OPERATOR_TOKEN" \
  -H 'content-type: application/json' \
  -H "Idempotency-Key: manual-$(date +%s%N)" \
  -d '{"node_id":"NODE_ID","profile":"default","prompt":"Return only: FLEET_OK"}'
```

The worker runs next to the SQLite file on the API host. Remote connectors advertise presence; they do not pull tasks.

## Operations

See [`docs/OPERATIONS.md`](docs/OPERATIONS.md) for the API-host vs node-only layout, Tailscale Serve, enrolment, dispatch, event streaming, metrics, backup, upgrade, rollback and service removal.

Project state and Hermes state remain separate backups and separate failure domains.

Hermes already reaches local OpenAI-compatible servers (`provider: custom`, `base_url` such as `http://<tailscale-host>:11434/v1` for Ollama). Fleet-control does not proxy models. A connector may set `HFC_INFERENCE_BASE_URL` so heartbeats advertise `can_run_local_inference` / `inference_base_url`.

## Honest limitations

- Remote HTTPS enrolment uses a separately secured network path. Tailscale Serve is the documented optional helper (`HFC_TAILSCALE_SERVE`); Funnel and public internet exposure are not claimed.
- Shared HMAC node credentials are mode-`0600`, but are not yet replaced by mTLS.
- Typed workflow templates exist; persistent multi-step workflow-run scheduling is not yet wired to the task queue.
- SQLite fits the current fleet scale; PostgreSQL has not been added without measured need.
- OIDC and multi-user RBAC are not claimed. Current operator access uses one strong bearer token.

## Licence

MIT.
