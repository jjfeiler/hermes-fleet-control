from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Callable

from .config import Settings
from .urls import public_serve_url

Runner = Callable[..., subprocess.CompletedProcess]
Which = Callable[[str], str | None]


class TailscaleServeError(RuntimeError):
    """Raised when optional Tailscale Serve cannot be enabled."""


def serve_start_command(https_port: int, backend_url: str, binary: str = "tailscale") -> list[str]:
    return [binary, "serve", "--bg", f"--https={https_port}", backend_url]


def serve_stop_command(https_port: int, binary: str = "tailscale") -> list[str]:
    # Disable only this HTTPS listener. Never `tailscale serve reset`.
    return [binary, "serve", f"--https={https_port}", "off"]


def serve_status_command(binary: str = "tailscale") -> list[str]:
    return [binary, "status", "--json"]


def loopback_backend_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def _run(run: Runner, command: list[str], *, timeout: int = 20) -> subprocess.CompletedProcess:
    return run(command, capture_output=True, text=True, check=False, timeout=timeout)


def _output(result: subprocess.CompletedProcess) -> str:
    return (result.stderr or result.stdout or "").strip()


def require_tailscale(*, which: Which = shutil.which, run: Runner = subprocess.run) -> tuple[str, dict[str, Any]]:
    binary = which("tailscale")
    if not binary:
        raise TailscaleServeError(
            "Tailscale CLI not found on PATH. Install Tailscale from https://tailscale.com/download "
            "and run `tailscale up`, or unset HFC_TAILSCALE_SERVE."
        )
    try:
        result = _run(run, serve_status_command(binary))
    except FileNotFoundError as exc:
        raise TailscaleServeError(
            "Tailscale CLI not found on PATH. Install Tailscale or unset HFC_TAILSCALE_SERVE."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise TailscaleServeError("Timed out waiting for `tailscale status --json`.") from exc
    if result.returncode != 0:
        raise TailscaleServeError(
            "tailscale status failed. Is Tailscale installed and authenticated? "
            f"{_output(result) or f'exit {result.returncode}'}"
        )
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise TailscaleServeError("tailscale status --json returned invalid JSON.") from exc
    state = payload.get("BackendState")
    if state != "Running":
        raise TailscaleServeError(
            f"Tailscale is not connected (BackendState={state!r}). Run `tailscale up` "
            "or unset HFC_TAILSCALE_SERVE."
        )
    return binary, payload


@dataclass
class ServeHandle:
    https_port: int
    backend_url: str
    public_url: str
    binary: str = "tailscale"
    enabled: bool = True

    def disable(self, *, run: Runner = subprocess.run) -> None:
        if not self.enabled:
            return
        command = serve_stop_command(self.https_port, self.binary)
        try:
            result = _run(run, command)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            print(f"hermes-fleet: failed to disable Tailscale Serve https:{self.https_port}: {exc}", file=sys.stderr)
            self.enabled = False
            return
        if result.returncode != 0:
            print(
                "hermes-fleet: failed to disable Tailscale Serve "
                f"https:{self.https_port}: {_output(result) or f'exit {result.returncode}'}. "
                "Other Serve routes were not reset.",
                file=sys.stderr,
            )
        self.enabled = False


def enable_serve(
    settings: Settings,
    *,
    which: Which = shutil.which,
    run: Runner = subprocess.run,
) -> ServeHandle:
    binary, status = require_tailscale(which=which, run=run)
    backend_url = loopback_backend_url(settings.port)
    public_url = public_serve_url(status.get("Self", {}).get("DNSName", ""), settings.tailscale_https_port)
    command = serve_start_command(settings.tailscale_https_port, backend_url, binary)
    try:
        result = _run(run, command)
    except subprocess.TimeoutExpired as exc:
        raise TailscaleServeError("Timed out waiting for `tailscale serve`.") from exc
    if result.returncode != 0:
        raise TailscaleServeError(
            "tailscale serve failed. "
            f"{_output(result) or f'exit {result.returncode}'}"
        )
    handle = ServeHandle(
        https_port=settings.tailscale_https_port,
        backend_url=backend_url,
        public_url=public_url,
        binary=binary,
    )
    advertised = public_url or f"https://<magicdns>:{settings.tailscale_https_port}"
    if settings.tailscale_https_port == 443:
        advertised = public_url or "https://<magicdns>"
    print(f"hermes-fleet: Tailscale Serve {advertised} -> {backend_url}", file=sys.stderr)
    print(f"hermes-fleet: set HFC_BASE_URL={advertised} on node connectors", file=sys.stderr)
    return handle
