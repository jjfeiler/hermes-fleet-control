# Operations and recovery

## Runtime ownership

`hermes-fleet-api`, `hermes-fleet-worker`, and `hermes-fleet-node` are independent user services. They are not children of `hermes-gateway.service`.

Linux uses systemd user units in `deploy/systemd/`. macOS uses launchd user agents in `deploy/launchd/`. Prefer `./scripts/install-services.sh` so paths and the environment file are filled in for the current machine.

```bash
# Always-on API host: control plane + worker that reads the local SQLite queue
./scripts/install-services.sh api worker

# Other Hermes machines: node connector only
./scripts/install-services.sh node
```

## Recommended layout

One always-on machine runs the API (and usually the worker). Other Linux or macOS Hermes nodes keep running Hermes as they do today; they only add the node connector.

| Role | Where | Services |
| --- | --- | --- |
| Control plane | Always-on node | `api` (+ optional Tailscale Serve), `worker` |
| Fleet member | Each Hermes machine that should appear in `/api/v1/fleet` | `node` |
| Optional local node | The API host itself | `node` as well |

The worker leases tasks from the local SQLite database next to the API. It is not a remote execution agent. Individual Hermes nodes still run without the control plane.

On node-only machines, `HFC_BASE_URL` must be the API's tailnet HTTPS origin, not loopback:

```bash
# Serve on https://<magicdns> (HFC_TAILSCALE_HTTPS_PORT=443, the default)
HFC_BASE_URL=https://api-host.tailxxxxx.ts.net

# Serve on another HTTPS port (for example 8443 if 443 is already used)
HFC_BASE_URL=https://api-host.tailxxxxx.ts.net:8443
```

Replace `api-host.tailxxxxx.ts.net` with the API host's MagicDNS name from `tailscale status`. Enrolment and heartbeats use that same origin. Trailing slashes are stripped; `http://` and `https://` are required.

## Optional Tailscale Serve

The API stays bound to `127.0.0.1:8876`. Tailscale Serve is an optional wrapper around the `tailscale` CLI, the same way Hermes exposes a local listener (`tailscale serve --bg --https=<port> http://127.0.0.1:<port>`). It is not a hard dependency and it is not Tailscale Funnel (no public internet).

On the API host, after `tailscale up`:

```bash
# Persistent: API process enables Serve on startup and disables only this HTTPS listener on shutdown
HFC_TAILSCALE_SERVE=1
HFC_TAILSCALE_HTTPS_PORT=443   # use 8443 if 443 already has another Serve route
```

Or manage the route yourself and leave `HFC_TAILSCALE_SERVE` unset:

```bash
tailscale serve --bg --https=443 http://127.0.0.1:8876
```

Shutdown of the optional helper runs `tailscale serve --https=<port> off`. It does not run `tailscale serve reset`, so unrelated Serve routes on other ports are left alone. If 443 is already used by Hermes or another app, pick `HFC_TAILSCALE_HTTPS_PORT=8443` instead of stealing that listener.

If the `tailscale` CLI is missing or not connected, startup with `HFC_TAILSCALE_SERVE=1` fails with an explicit error. Install Tailscale or unset the flag.

## Enrolment over the tailnet

Issue a token on a trusted path (API host loopback, or HTTPS on the tailnet), then enrol the remote node:

```bash
token=$(curl -fsS https://api-host.tailxxxxx.ts.net/api/v1/enrollment/tokens \
  -H "X-Enrollment-Secret: $HFC_ENROLLMENT_SECRET" \
  -H 'content-type: application/json' \
  -d '{"node_name":"studio-mac"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')

HFC_BASE_URL=https://api-host.tailxxxxx.ts.net \
  .venv/bin/python -c "from pathlib import Path; from hermes_fleet.connector import enroll_and_heartbeat; enroll_and_heartbeat('$HFC_BASE_URL', '$token', 'studio-mac', Path('data/studio-mac.json'))"
```

Then set `HFC_NODE_STATE` to that JSON file (mode `0600`) and start only the node connector on that machine.

## Local inference

Fleet-control does not proxy models. Hermes already talks to OpenAI-compatible endpoints with `provider: custom` and `base_url` (for example `http://<tailscale-host>:11434/v1` for Ollama). If a node should advertise that it can do that, set `HFC_INFERENCE_BASE_URL` on the connector; it is merged into heartbeat capabilities as `can_run_local_inference` / `inference_base_url`. Operators still configure Hermes itself to use the endpoint.

## Routine checks

Linux:

```bash
systemctl --user is-active hermes-fleet-{api,worker,node}.service
curl -fsS http://127.0.0.1:8876/healthz
sqlite3 data/fleet.db 'PRAGMA integrity_check;'
journalctl --user -u hermes-fleet-api.service -u hermes-fleet-worker.service -u hermes-fleet-node.service -n 100 --no-pager
```

macOS:

```bash
launchctl print gui/$(id -u)/com.hermes-fleet.api
curl -fsS http://127.0.0.1:8876/healthz
sqlite3 data/fleet.db 'PRAGMA integrity_check;'
tail -n 100 ~/Library/Logs/hermes-fleet-api.log
```

On a node-only Mac, check `com.hermes-fleet.node` and `HFC_BASE_URL` instead of the local API health endpoint.

## Recovery order

1. Stop node intake and worker.
2. Back up the current database even if degraded.
3. Verify the selected backup with `PRAGMA integrity_check`.
4. Stop the API and replace the database.
5. Set mode `0600`.
6. Start API, then worker, then node connector.
7. Run health, fleet and a bounded real profile task.

Never restore Hermes and fleet state as one implicit operation.

## Service removal

```bash
./scripts/uninstall-services.sh
```

Data, node state and `~/.config/hermes-fleet-control/env` are preserved. If this host enabled Tailscale Serve through `HFC_TAILSCALE_SERVE`, stopping the API disables that HTTPS listener only; remove any manually created Serve routes yourself with `tailscale serve --https=<port> off`.
