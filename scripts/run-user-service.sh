#!/usr/bin/env bash
set -euo pipefail
role=${1:?usage: run-user-service.sh api|worker|node}
root="$(cd "$(dirname "$0")/.." && pwd)"
env_file="${HFC_ENV_FILE:-$HOME/.config/hermes-fleet-control/env}"
if [[ ! -f "$env_file" ]]; then
  printf 'Missing environment file %s\n' "$env_file" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
source "$env_file"
set +a
cd "$root"
python="$root/.venv/bin/python"
case "$role" in
  api)
    exec "$root/.venv/bin/uvicorn" hermes_fleet.app:app \
      --host "${HFC_BIND_HOST:-127.0.0.1}" \
      --port "${HFC_PORT:-8876}"
    ;;
  worker)
    exec "$python" -m hermes_fleet.worker
    ;;
  node)
    exec "$python" -m hermes_fleet.node_agent
    ;;
  *)
    printf 'Unknown role: %s\n' "$role" >&2
    exit 1
    ;;
esac
