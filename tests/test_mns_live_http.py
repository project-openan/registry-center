# SPDX-License-Identifier: Apache-2.0
"""V1.4 A01–A10 against a real local Registry listener, using HTTP and Bearer auth."""

import contextlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from mns_fixtures import DN, ROOT, pm_data, pm_service

from agent_registry.integration.authn import token_fingerprint

pytestmark = pytest.mark.integration
REPO = Path(__file__).resolve().parents[1]
APP = """
import sys
import uvicorn
from common.util import app_config
app_config.get_root_path = lambda: sys.argv[1]
from agent_registry.server import app
uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[2]), access_log=False)
"""


@contextlib.contextmanager
def registry_listener(workdir, client, port):
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith("REGISTRY_") and key.upper() != "PERSISTENCE_MODE"}
    env.update(PYTHONPATH=str(REPO), LLM_CONFIG_FILE=str(REPO / "tests/fixtures/models.yaml"))
    with (workdir / "listener.log").open("ab") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", APP, str(workdir), str(port)],
            cwd=workdir, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if client.get("/health").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                pytest.fail((workdir / "listener.log").read_text(encoding="utf-8", errors="replace")[-6000:])
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def configure(workdir, origin, archive):
    conf = workdir / "etc" / "conf"
    conf.mkdir(parents=True)
    keys = {name: secrets.token_urlsafe(24) for name in ("producer", "oss", "other")}
    hmac_key = secrets.token_urlsafe(24)
    identities = {name: json.dumps(["", name], separators=(",", ":")) for name in keys}
    policy = {"token": {
        identities["producer"]: {"role": "producer"},
        identities["oss"]: {"role": "consumer", "read": [["token", identities["producer"]]]},
        identities["other"]: {"role": "producer"},
    }}
    settings = {
        "owner.identity.mode": "token",
        "integration.auth.mode": "static_bearer",
        "integration.auth.fingerprint_key": hmac_key,
        "integration.auth.static.hmac_key": hmac_key,
        "integration.credential.file": str(conf / "credentials.conf"),
        "mns.enabled": "true",
        "mns.api_version": "v1900",
        "mns.registry_dn": DN,
        "mns.contract_bundle": str(archive.resolve()),
        "mns.authz": json.dumps(policy),
        "registry.public.base_url": origin,
        "registry.sign.enabled": "false",
    }
    (conf / "server.conf").write_text(
        "".join(f"{key}={value}\n" for key, value in settings.items()), encoding="utf-8")
    (conf / "server.properties").touch()
    (conf / "persistence.conf").write_text("persistence.mode=sqlite\n", encoding="utf-8")
    roles = {"producer": "vendor_agent", "oss": "partner_service", "other": "vendor_agent"}
    (conf / "credentials.conf").write_text("".join(
        f"credential.{name}.identity={name}\n"
        f"credential.{name}.role={roles[name]}\n"
        f"credential.{name}.token_hash={token_fingerprint(value, hmac_key)}\n"
        for name, value in keys.items()
    ), encoding="utf-8")
    return {name: {"Authorization": f"Bearer {value}"} for name, value in keys.items()}


def test_a01_to_a10_over_http(tmp_path_factory):
    archive = os.environ.get("OPENAN_TEST_MNS_ARCHIVE")
    if not archive:
        pytest.skip("set OPENAN_TEST_MNS_ARCHIVE to the pinned Rel-20 archive")
    workdir = tmp_path_factory.mktemp("mns-live")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    creds = configure(workdir, origin, Path(archive))
    producer, oss, other = (creds[key] for key in ("producer", "oss", "other"))
    merge = {**producer, "Content-Type": "application/merge-patch+json"}
    request_service = {**pm_service("request"), "mnsType": "PROV_MNS"}
    report = {**pm_service("report"), "mnsCapability": ["PERFORMANCE_METRIC_DATA_REPORT"]}
    data = {**pm_data(), "supportedManagementData": [["RRU.PrbTotDl"], ["CAPACITY"]]}
    s = ROOT + "/MnsInfo=report"
    d = ROOT + "/MgmtDataInfo=pm"
    service_query = {"scopeType": "BASE_ALL", "filter": (
        '/MnsRegistry/MnsInfo[mnsType="FILE_DATA_REPORTING_MNS"]'
        '[mnsCapability="PERFORMANCE_METRIC_DATA_REPORT"]'
    ), "attributes": "mnsLabel,mnsAddress"}
    data_query = {"scopeType": "BASE_ALL", "filter": (
        '/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"]'
        '[supportedManagementData="CAPACITY"]'
        '[supportedReportingMethod="FILE"][supportedGranularityPeriods=900]'
    )}

    def check(response, status, step):
        assert response.status_code == status, f"{step}: {response.status_code}, {response.text}"
        print(f"{step}: HTTP {status}")
        return response

    with httpx.Client(base_url=origin, timeout=4, trust_env=False) as client:
        with registry_listener(workdir, client, port):
            assigned = {}
            for obj, category in ((report, "service"), (data, "data")):
                reply = check(client.post(ROOT, json={**obj, "id": None}, headers=producer), 201, f"A01 {category}")
                obj_id = reply.json()["id"]
                assigned[category] = reply.headers["Location"]
                assert assigned[category] == f'{origin}{ROOT}/{obj["objectClass"]}={obj_id}'
                assert client.get(assigned[category], headers=producer).json() == {**obj, "id": obj_id}
            assert assigned["service"] != assigned["data"]
            for location in assigned.values():
                assert client.delete(location, headers=producer).status_code == 204

            check(client.put(ROOT + "/MnsInfo=request", json=request_service, headers=producer), 201, "A02 request service")
            check(client.put(s, json=report, headers=producer), 201, "A02 report service")
            updated_report = {key: value for key, value in report.items() if key != "mnsCapability"}
            assert check(client.put(s, json=updated_report, headers=producer), 200, "A02 full replacement").json() == updated_report

            check(client.put(d, json={**data, "supportedDataScope": ["PLMN"]}, headers=producer),
                  201, "A03 data capability")
            assert check(client.put(d, json=data, headers=producer), 200, "A03 full replacement").json() == data
            assert check(client.put(d, json=data, headers=producer), 200, "A03 repeat PUT").json() == data
            check(client.put(d, json={**data, "id": "wrong-id"}, headers=producer), 400, "A03 mismatched ID")

            projected = check(client.get(s, params={"attributes": "mnsLabel,mnsAddress"}, headers=oss), 200, "A04 projection")
            assert projected.json() == {"id": "report", "mnsLabel": "report", "mnsAddress": report["mnsAddress"]}
            assert check(client.get(d, headers=oss), 200, "A05 data record").json() == data

            change = {"mnsLabel": "PM Report North", "mnsCapability": report["mnsCapability"]}
            assert check(client.patch(s, json=change, headers=merge), 200, "A06 merge PATCH").json() == {**updated_report, **change}
            assert check(client.patch(d, json={"supportedReportingPeriods": [900, 1800]}, headers=merge),
                         200, "A07 merge PATCH").json()["supportedReportingPeriods"] == [900, 1800]
            check(client.patch(d, json={"supportedReportingMethod": []}, headers=merge), 400, "A07 invalid merge")
            assert client.get(d, headers=oss).json()["supportedReportingMethod"] == ["FILE"]

            found = check(client.get(ROOT, params=service_query, headers=oss), 200, "A10 management service").json()
            assert found["MnsInfo"] == [{"id": "report", "mnsLabel": "PM Report North", "mnsAddress": report["mnsAddress"]}]
            for name, kind, capability in (
                ("fm", "FAULT_SUPERVISION_MNS", "FAULT_NOTIFICATION"),
                ("idms", "PROV_MNS", "INTENT_DRIVEN_MANAGEMENT"),
            ):
                obj = {**pm_service(name), "mnsType": kind, "mnsCapability": [capability]}
                check(client.put(ROOT + f"/MnsInfo={name}", json=obj, headers=producer), 201, f"A02 {name}")
                matches = check(client.get(ROOT, params={
                    "scopeType": "BASE_ALL", "filter": f'/MnsRegistry/MnsInfo[mnsCapability="{capability}"]',
                }, headers=oss), 200, f"A10 {name} discovery")
                assert matches.json()["MnsInfo"] == [obj]
            found_data = check(client.get(ROOT, params=data_query, headers=oss), 200,
                               "A10 management data across metric and category groups").json()
            assert len(found_data["MgmtDataInfo"]) == 1
            assert found_data["MgmtDataInfo"][0]["id"] == data["id"]
            for field, expected in (("supportedDataRequestMnSRef", "request"), ("supportedDataReportingMnSRef", "report")):
                ref = found_data["MgmtDataInfo"][0][field][0]
                assert ref.startswith(DN + ",MnsInfo=")
                linked = check(client.get(ROOT + "/" + ref.removeprefix(DN + ","), headers=oss), 200, f"A04 linked {expected}")
                assert linked.json()["id"] == expected
                assert linked.json()["mnsAddress"] == report["mnsAddress"]
                assert linked.json()["mgmtDataInfoRef"] == [f"{DN},MgmtDataInfo=pm"]

            missing = {"scopeType": "BASE_ALL", "filter": '/MnsRegistry/MgmtDataInfo[supportedReportingMethod="STREAM"]'}
            assert not check(client.get(ROOT, params=missing, headers=oss), 204, "A10 no match").content
            check(client.get(ROOT, params={**missing, "attributes": "supportedReportingMethod"}, headers=oss),
                  404, "A10 empty projection")
            check(client.get(ROOT, params={"filter": "/MnsRegistry/MnsInfo[unknown=1]"}, headers=oss), 400, "A10 unsupported filter")

            check(client.get(s), 401, "Anonymous read")
            check(client.put(s, json=report, headers=oss), 403, "Consumer write")
            check(client.put(s, json=report, headers=other), 404, "Other owner write")
            contested = ROOT + "/MnsInfo=concurrent"
            with ThreadPoolExecutor(max_workers=2) as executor:
                writes = [executor.submit(client.put, contested, json=pm_service("concurrent"), headers=actor)
                          for actor in (producer, other)]
                assert sorted(call.result().status_code for call in writes) == [201, 404]
            check(client.get("/rest/v1/registry-center/agent-cards", headers=oss), 200, "AgentCard compatibility")

        with registry_listener(workdir, client, port):
            assert check(client.get(s, headers=oss), 200, "A04 persisted after restart").json()["mnsLabel"] == "PM Report North"
            assert check(client.get(d, headers=oss), 200, "A05 persisted after restart").json()["supportedReportingPeriods"] == [900, 1800]
            assert not check(client.delete(s, headers=producer), 204, "A08 service deregistration").content
            check(client.get(s, headers=oss), 404, "A04 service deleted")
            assert client.get(d, headers=oss).json()["supportedDataReportingMnSRef"] == [f"{DN},MnsInfo=report"]
            assert not check(client.delete(d, headers=producer), 204, "A09 data deregistration").content
            check(client.get(d, headers=oss), 404, "A05 data deleted")
            source = check(client.get(ROOT + "/MnsInfo=request", headers=oss), 200, "A04 service survives data deletion")
            assert source.json()["mgmtDataInfoRef"] == [f"{DN},MgmtDataInfo=pm"]
