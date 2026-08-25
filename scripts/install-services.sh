#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
config_dir="${HOME}/.config/hermes-fleet-control"
env_file="${config_dir}/env"
uid="$(id -u)"

usage() {
  printf 'usage: %s [api] [worker] [node]\n' "$(basename "$0")" >&2
  printf '  With no arguments, install api+worker. The node connector is included when local node state already exists.\n' >&2
  exit 2
}

roles=()
if [[ $# -eq 0 ]]; then
  roles=(api worker)
  if [[ -f "$repo/data/local-node.json" || -f "$repo/data/parrot-local.json" ]]; then
    roles+=(node)
  fi
else
  for arg in "$@"; do
    case "$arg" in
      api|worker|node) roles+=("$arg") ;;
      -h|--help) usage ;;
      *) printf 'Unknown role: %s\n' "$arg" >&2; usage ;;
    esac
  done
fi

mkdir -p "$config_dir"
if [[ ! -f "$env_file" ]]; then
  node_state="$repo/data/local-node.json"
  [[ -f "$repo/data/parrot-local.json" ]] && node_state="$repo/data/parrot-local.json"
  umask 077
  cat > "$env_file" <<EOF
HFC_ENVIRONMENT=production
HFC_DATABASE_PATH=$repo/data/fleet.db
HFC_ENROLLMENT_SECRET=$(openssl rand -hex 32)
HFC_OPERATOR_TOKEN=$(openssl rand -hex 32)
HFC_HERMES_BINARY=$HOME/.local/bin/hermes
HFC_BIND_HOST=127.0.0.1
HFC_PORT=8876
HFC_BASE_URL=http://127.0.0.1:8876
HFC_NODE_STATE=$node_state
HFC_HEARTBEAT_SECONDS=30
# Optional Tailscale Serve (API host only). Uncomment after \`tailscale up\`.
# HFC_TAILSCALE_SERVE=1
# HFC_TAILSCALE_HTTPS_PORT=443
# On other nodes, set HFC_BASE_URL to the API host MagicDNS name, for example:
# HFC_BASE_URL=https://api-host.tailxxxxx.ts.net
# Optional: advertise a local OpenAI-compatible endpoint. Fleet-control does not proxy it.
# HFC_INFERENCE_BASE_URL=http://127.0.0.1:11434/v1
EOF
fi
chmod 600 "$env_file"
chmod +x "$repo/scripts/run-user-service.sh"

install_linux() {
  local units="$HOME/.config/systemd/user"
  mkdir -p "$units"
  local role
  for role in "${roles[@]}"; do
    sed "s|/home/parrot/repos/hermes-fleet-control|${repo}|g" \
      "$repo/deploy/systemd/hermes-fleet-${role}.service" \
      > "$units/hermes-fleet-${role}.service"
  done
  systemctl --user daemon-reload
  for role in "${roles[@]}"; do
    systemctl --user enable --now "hermes-fleet-${role}.service"
  done
}

install_darwin() {
  local agents="$HOME/Library/LaunchAgents"
  mkdir -p "$agents" "$HOME/Library/Logs"
  local role label dest
  for role in "${roles[@]}"; do
    label="com.hermes-fleet.${role}"
    dest="${agents}/${label}.plist"
    sed -e "s|__HFC_REPO__|${repo}|g" -e "s|__HFC_HOME__|${HOME}|g" \
      "$repo/deploy/launchd/${label}.plist" > "$dest"
    chmod 644 "$dest"
    launchctl bootout "gui/${uid}/${label}" 2>/dev/null || launchctl unload -w "$dest" 2>/dev/null || true
    if ! launchctl bootstrap "gui/${uid}" "$dest" 2>/dev/null; then
      launchctl load -w "$dest"
    fi
    launchctl enable "gui/${uid}/${label}" 2>/dev/null || true
    launchctl kickstart -k "gui/${uid}/${label}" 2>/dev/null || true
  done
}

os="$(uname -s)"
case "$os" in
  Darwin) install_darwin ;;
  Linux) install_linux ;;
  *)
    printf 'Unsupported OS: %s (install systemd or launchd units by hand)\n' "$os" >&2
    exit 1
    ;;
esac

if [[ " ${roles[*]} " == *" api "* ]]; then
  curl -fsS "http://127.0.0.1:${HFC_PORT:-8876}/healthz"
  printf '\n'
fi
printf 'Installed: %s\n' "${roles[*]}"
