import json
import subprocess
from pathlib import Path

import pytest

from hermes_fleet.config import Settings
from hermes_fleet.tailscale_serve import (
    ServeHandle,
    TailscaleServeError,
    enable_serve,
    loopback_backend_url,
    require_tailscale,
    serve_start_command,
    serve_status_command,
    serve_stop_command,
)


def test_serve_commands_match_hermes_cli_and_never_reset():
    start = serve_start_command(443, "http://127.0.0.1:8876")
    stop = serve_stop_command(443)
    status = serve_status_command()
    assert start == ["tailscale", "serve", "--bg", "--https=443", "http://127.0.0.1:8876"]
    assert stop == ["tailscale", "serve", "--https=443", "off"]
    assert status == ["tailscale", "status", "--json"]
    for command in (start, stop, status):
        assert "reset" not in command
    assert loopback_backend_url(8876) == "http://127.0.0.1:8876"


def test_missing_tailscale_binary_fails_clearly(monkeypatch):
    with pytest.raises(TailscaleServeError, match="Tailscale CLI not found"):
        require_tailscale(which=lambda _name: None)


def test_unauthenticated_tailscale_fails_clearly():
    def run(command, **_kwargs):
        return subprocess.CompletedProcess(command, 0, json.dumps({"BackendState": "NeedsLogin"}), "")

    with pytest.raises(TailscaleServeError, match="not connected"):
        require_tailscale(which=lambda _name: "/usr/bin/tailscale", run=run)


def test_enable_serve_starts_loopback_proxy_and_disable_only_that_listener():
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        if command[1] == "status":
            payload = {"BackendState": "Running", "Self": {"DNSName": "api-host.tail1234.ts.net."}}
            return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")
        return subprocess.CompletedProcess(command, 0, "", "")

    settings = Settings(
        database_path=Path("data/unused.db"),
        enrollment_secret="enrollment-secret-strong",
        operator_token="operator-token-strong",
        tailscale_serve=True,
        tailscale_https_port=443,
        port=8876,
    )
    handle = enable_serve(settings, which=lambda _name: "/usr/bin/tailscale", run=run)
    assert handle.public_url == "https://api-host.tail1234.ts.net"
    assert handle.backend_url == "http://127.0.0.1:8876"
    assert calls[0] == ["/usr/bin/tailscale", "status", "--json"]
    assert calls[1] == ["/usr/bin/tailscale", "serve", "--bg", "--https=443", "http://127.0.0.1:8876"]
    handle.disable(run=run)
    assert calls[-1] == ["/usr/bin/tailscale", "serve", "--https=443", "off"]
    for command in calls:
        assert "reset" not in command


def test_disable_is_idempotent_and_skips_reset():
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    handle = ServeHandle(https_port=8443, backend_url="http://127.0.0.1:8876", public_url="", binary="/usr/bin/tailscale")
    handle.disable(run=run)
    handle.disable(run=run)
    assert calls == [["/usr/bin/tailscale", "serve", "--https=8443", "off"]]
