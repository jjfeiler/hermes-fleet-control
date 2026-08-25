import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from hermes_fleet.app import create_app
from hermes_fleet.config import Settings
from hermes_fleet.connector import capability_manifest, enroll_and_heartbeat
from hermes_fleet.node_agent import heartbeat_once
from hermes_fleet.urls import api_url, normalize_base_url, public_serve_url


def test_normalize_base_url_accepts_tailnet_https_and_strips_slash():
    assert normalize_base_url("https://api-host.tail1234.ts.net/") == "https://api-host.tail1234.ts.net"
    assert normalize_base_url(" http://127.0.0.1:8876 ") == "http://127.0.0.1:8876"
    assert api_url("https://api-host.tail1234.ts.net/", "api/v1/nodes", "abc", "heartbeat") == (
        "https://api-host.tail1234.ts.net/api/v1/nodes/abc/heartbeat"
    )
    assert public_serve_url("api-host.tail1234.ts.net.", 443) == "https://api-host.tail1234.ts.net"
    assert public_serve_url("api-host.tail1234.ts.net.", 8443) == "https://api-host.tail1234.ts.net:8443"


@pytest.mark.parametrize(
    "value",
    ["", "api-host.tail1234.ts.net", "ftp://api-host", "//api-host.tail1234.ts.net"],
)
def test_normalize_base_url_rejects_unusable_values(value: str):
    with pytest.raises(ValueError, match="HFC_BASE_URL"):
        normalize_base_url(value)


def test_enroll_and_heartbeat_uses_normalized_https_base(monkeypatch, tmp_path: Path):
    seen: list[object] = []

    class FakeResponse:
        def __init__(self, payload: dict):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class FakeClient:
        def __init__(self, base_url: str, timeout: int):
            seen.append(base_url)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def post(self, path: str, json=None, headers=None):
            seen.append(path)
            if path == "/api/v1/nodes/enroll":
                return FakeResponse({"node_id": "node-1", "node_secret": "secret-1"})
            return FakeResponse({"accepted": True})

    monkeypatch.setattr(httpx, "Client", FakeClient)
    result = enroll_and_heartbeat(
        "https://api-host.tail1234.ts.net/",
        "token",
        "mac-node",
        tmp_path / "state.json",
    )
    assert seen[0] == "https://api-host.tail1234.ts.net"
    assert seen[1] == "/api/v1/nodes/enroll"
    assert result["enrollment"]["node_id"] == "node-1"
    assert json.loads((tmp_path / "state.json").read_text())["node_secret"] == "secret-1"


def test_heartbeat_once_joins_tailnet_url(monkeypatch, tmp_path: Path):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"node_id": "node-1", "node_secret": "secret-1"}))
    captured: dict[str, str] = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"accepted": True}

    def fake_post(url: str, **_kwargs):
        captured["url"] = url
        return FakeResponse()

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr("hermes_fleet.node_agent.os.getloadavg", lambda: (0.1, 0.0, 0.0))
    heartbeat_once("https://api-host.tail1234.ts.net/", state)
    assert captured["url"] == "https://api-host.tail1234.ts.net/api/v1/nodes/node-1/heartbeat"


def test_inference_capability_is_optional(monkeypatch):
    monkeypatch.delenv("HFC_INFERENCE_BASE_URL", raising=False)
    assert "can_run_local_inference" not in capability_manifest()
    monkeypatch.setenv("HFC_INFERENCE_BASE_URL", "http://gpu-host:11434/v1/")
    manifest = capability_manifest()
    assert manifest["can_run_local_inference"] is True
    assert manifest["inference_base_url"] == "http://gpu-host:11434/v1"


def test_api_lifespan_enables_and_disables_serve(tmp_path: Path, monkeypatch):
    calls: list[object] = []

    class FakeHandle:
        public_url = "https://api-host.tail1234.ts.net"

        def disable(self) -> None:
            calls.append("disable")

    def fake_enable(settings: Settings):
        calls.append(("enable", settings.tailscale_https_port, settings.port))
        return FakeHandle()

    monkeypatch.setattr("hermes_fleet.app.enable_serve", fake_enable)
    settings = Settings(
        database_path=tmp_path / "fleet.db",
        enrollment_secret="enrollment-secret-strong",
        operator_token="operator-token-strong",
        tailscale_serve=True,
        tailscale_https_port=443,
        port=8876,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/healthz").status_code == 200
        assert calls[0] == ("enable", 443, 8876)
    assert calls[-1] == "disable"
