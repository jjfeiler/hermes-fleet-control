#!/usr/bin/env bash
set -euo pipefail
uid="$(id -u)"
os="$(uname -s)"

disable_linux() {
  systemctl --user disable --now hermes-fleet-node.service hermes-fleet-worker.service hermes-fleet-api.service || true
  rm -f "$HOME/.config/systemd/user/hermes-fleet-api.service" \
    "$HOME/.config/systemd/user/hermes-fleet-worker.service" \
    "$HOME/.config/systemd/user/hermes-fleet-node.service"
  systemctl --user daemon-reload
}

disable_darwin() {
  local label dest
  for label in com.hermes-fleet.node com.hermes-fleet.worker com.hermes-fleet.api; do
    dest="$HOME/Library/LaunchAgents/${label}.plist"
    launchctl bootout "gui/${uid}/${label}" 2>/dev/null || launchctl unload -w "$dest" 2>/dev/null || true
    rm -f "$dest"
  done
}

case "$os" in
  Darwin) disable_darwin ;;
  Linux) disable_linux ;;
  *)
    printf 'Unsupported OS: %s\n' "$os" >&2
    exit 1
    ;;
esac
printf 'Services removed. Data and secrets were preserved.\n'
