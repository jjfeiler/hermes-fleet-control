from pathlib import Path
import plistlib
import subprocess
import xml.etree.ElementTree as ET


def test_systemd_units_are_independent_and_hardened():
    root = Path(__file__).parents[1]
    api = (root / "deploy/systemd/hermes-fleet-api.service").read_text()
    worker = (root / "deploy/systemd/hermes-fleet-worker.service").read_text()
    node = (root / "deploy/systemd/hermes-fleet-node.service").read_text()
    for unit in (api, worker, node):
        assert "Restart=on-failure" in unit
        assert "NoNewPrivileges=true" in unit
        assert "EnvironmentFile=%h/.config/hermes-fleet-control/env" in unit
    assert "uvicorn" in api
    assert "hermes_fleet.worker" in worker


def test_launchd_agents_match_systemd_roles():
    root = Path(__file__).parents[1]
    expected = {
        "com.hermes-fleet.api": "api",
        "com.hermes-fleet.worker": "worker",
        "com.hermes-fleet.node": "node",
    }
    for label, role in expected.items():
        path = root / "deploy/launchd" / f"{label}.plist"
        with path.open("rb") as handle:
            plist = plistlib.load(handle)
        assert plist["Label"] == label
        assert plist["RunAtLoad"] is True
        assert plist["KeepAlive"] is True
        assert plist["Umask"] == 0o077
        assert plist["ProgramArguments"] == ["__HFC_REPO__/scripts/run-user-service.sh", role]
        assert plist["WorkingDirectory"] == "__HFC_REPO__"
        blob = path.read_text()
        assert "HFC_OPERATOR_TOKEN" not in blob
        assert "HFC_ENROLLMENT_SECRET" not in blob
        assert "tailscale serve reset" not in blob
        ET.parse(path)


def test_user_service_wrapper_and_install_scripts_are_valid_bash():
    root = Path(__file__).parents[1]
    for relative in (
        "scripts/run-user-service.sh",
        "scripts/install-services.sh",
        "scripts/uninstall-services.sh",
    ):
        subprocess.run(["bash", "-n", str(root / relative)], check=True)
