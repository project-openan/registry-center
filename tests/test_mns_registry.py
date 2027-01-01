# SPDX-License-Identifier: Apache-2.0
import json
import os
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mns_fixtures import DN, PROFILE, ROOT, fixture_bundle, pm_data, pm_service

from agent_registry.mns.api import mount_mns
from agent_registry.persistence.sqlite_storage import SQLiteStorage

pytestmark = pytest.mark.unit


def test_pm_data_leads_to_registered_request_and_report_services():
    app = FastAPI()
    storage = SQLiteStorage(sqlite3.connect(":memory:", check_same_thread=False))
    mount_mns(app, PROFILE, storage, fixture_bundle())

    @app.middleware("http")
    async def verified_certificate(request, call_next):
        request.scope["tls_peer_cert"] = {"subject": ((("commonName", "vendor"),),)}
        return await call_next(request)

    with TestClient(app) as client:
        for resource in (pm_service("request"), pm_service("report"), pm_data()):
            response = client.put(f'{ROOT}/{resource["objectClass"]}={resource["id"]}', json=resource)
            assert response.status_code == 201, response.text
        response = client.get(ROOT, params={
            "scopeType": "BASE_ALL",
            "filter": '/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"][supportedReportingMethod="FILE"]',
        })
        assert response.json()["MgmtDataInfo"] == [pm_data()]
        assert client.get(f"{ROOT}/MnsInfo=report").json() == pm_service("report")


@pytest.fixture
def app(tmp_path_factory):
    # Keep tests independent of external SQL/IAM and exercise the production router.
    app = FastAPI()
    storage = SQLiteStorage(sqlite3.connect(":memory:", check_same_thread=False))
    config = {
        **PROFILE,
        "mns.authz": json.dumps({"certificate": {
            "vendor": {"role": "producer"},
            "other": {"role": "producer"},
            "oss": {"role": "consumer", "read": [["certificate", "vendor"]]},
            "operator": {"role": "admin", "read": "*"},
        }}),
    }

    @app.middleware("http")
    async def verified_certificate(request, call_next):
        if principal := request.headers.get("test-principal"):
            request.scope["tls_peer_cert"] = {"subject": ((("commonName", principal),),)}
        return await call_next(request)

    from agent_registry.mns.schema import SchemaBundle

    pack = os.environ.get("OPENAN_TEST_MNS_ARCHIVE")
    service = mount_mns(app, config, storage, SchemaBundle(pack) if pack else fixture_bundle())
    yield app, service
    storage.close()


@pytest.fixture
def producer(app):
    with TestClient(app[0], headers={"test-principal": "vendor"}) as client:
        yield client


def test_both_iocs_support_post_patch_get_and_delete(producer):
    for obj in (pm_service("request"), pm_data()):
        created = producer.post(ROOT, json={**obj, "id": None})
        assert created.status_code == 201, created.text
        location = created.headers["location"]
        assert location.startswith("https://registry.example" + ROOT + "/")
        change = ({"mnsLabel": "new"} if obj["objectClass"] == "MnsInfo"
                  else {"supportedReportingMethod": ["FILE", "STREAM"]})
        patched = producer.patch(location, json=change, headers={"content-type": "application/merge-patch+json"})
        assert patched.status_code == 200, patched.text
        fetched = producer.get(location).json()
        assert fetched == {**created.json(), **change}
        assert producer.delete(location).status_code == 204
        assert producer.get(location).status_code == 404


def test_discovery_projects_fields_and_distinguishes_no_matches(producer):
    assert producer.put(f"{ROOT}/MgmtDataInfo=pm", json=pm_data()).status_code == 201
    expression = '/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"]'
    query = {"scopeType": "BASE_NTH_LEVEL", "scopeLevel": "1", "filter": expression}
    result = producer.get(ROOT, params={**query, "attributes": ""})
    assert result.json() == {"id": "1", "MgmtDataInfo": [{"id": "pm"}]}
    absent = {"scopeType": "BASE_ALL", "filter": expression.replace("RRU.PrbTotDl", "other")}
    assert producer.get(ROOT, params=absent).status_code == 204
    assert producer.get(ROOT, params={**absent, "attributes": "supportedReportingMethod"}).status_code == 404
    assert producer.get(ROOT, params={"scopeType": "BASE_ALL", "filter": "/MnsRegistry/MgmtDataInfo",
                                      "scopeLevel": "0"}).status_code == 400
    assert producer.get(ROOT, params={"dataNodeSelector": "unknown"}).status_code == 400
    result = producer.get(ROOT, params=query, headers={
        "accept": "application/vnd.3gpp.object-tree-hierarchical+json, application/vnd.3gpp.error+json",
    })
    assert result.status_code == 200
    assert result.headers["content-type"] == "application/vnd.3gpp.object-tree-hierarchical+json"


def test_data_discovery_matches_metric_and_category_on_the_same_record(app, producer):
    metric = {**pm_data(), "id": "metric"}
    category = {**pm_data(), "id": "category", "supportedManagementData": [["CAPACITY"]]}
    combined = {
        **pm_data(),
        "supportedManagementData": [["RRU.PrbTotDl"], ["CAPACITY"]],
    }
    for record in (metric, category):
        response = producer.put(f'{ROOT}/MgmtDataInfo={record["id"]}', json=record)
        assert response.status_code == 201, response.text

    query = {"scopeType": "BASE_ALL", "filter": (
        '/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"]'
        '[supportedManagementData="CAPACITY"]'
    )}
    with TestClient(app[0], headers={"test-principal": "oss"}) as consumer:
        assert consumer.get(ROOT, params=query).status_code == 204

        assert producer.put(f"{ROOT}/MgmtDataInfo=pm", json=combined).status_code == 201
        response = consumer.get(ROOT, params=query)
        assert response.status_code == 200, response.text
        assert response.json()["MgmtDataInfo"] == [combined]


def test_query_budget_does_not_return_an_empty_catalog(app, producer, monkeypatch):
    assert producer.put(f"{ROOT}/MgmtDataInfo=pm", json=pm_data()).status_code == 201
    monkeypatch.setitem(app[1].query_limits, "scan", 0)
    response = producer.get(ROOT, params={"scopeType": "BASE_ALL"})
    assert response.status_code == 500
    assert response.json() == {"type": "SERVER_LIMITATION", "reason": "QUERY_PARAMS_TOO_COMPLEX"}


def test_unavailable_storage_does_not_return_an_empty_catalog(app, producer, monkeypatch):
    def unavailable(*args):
        raise OSError("temporary test storage outage")

    monkeypatch.setattr(app[1].repository, "find", unavailable)
    response = producer.get(ROOT, params={"scopeType": "BASE_ALL"})
    assert response.status_code == 503
    assert response.json()["reason"] == "REGISTRY_OPERATION_UNAVAILABLE"


def test_mns_authorization_does_not_follow_dn_references(app, producer):
    path = f"{ROOT}/MnsInfo=request"
    assert producer.put(path, json=pm_service("request")).status_code == 201
    with TestClient(app[0]) as client:
        other = {"test-principal": "other"}
        oss = {"test-principal": "oss"}
        assert client.put(f"{ROOT}/MgmtDataInfo=pm", json=pm_data(), headers=other).status_code == 201
        assert client.get(path).status_code == 401
        assert client.get(path, headers=other).status_code == 404
        assert client.get(path, headers=oss).status_code == 200
        assert client.get(f"{ROOT}/MgmtDataInfo=pm", headers=oss).status_code == 404
        assert client.delete(path, headers=oss).status_code == 403
        visible = client.get(ROOT, headers=oss, params={"scopeType": "BASE_ALL"}).json()
        assert visible["MnsInfo"][0]["mgmtDataInfoRef"] == [DN + ",MgmtDataInfo=pm"]
        assert "MgmtDataInfo" not in visible


def test_patch_does_not_replace_identity_or_accept_new_fields(producer):
    path = f"{ROOT}/MnsInfo=request"
    assert producer.put(path, json=pm_service("request")).status_code == 201
    for change in ({"id": "takeover"}, {"roles": ["admin"]}, {"mnsAddress": None},
                   {"unknownField": None},
                   {"mnsType": "FileDataReportingMnS"}, {"mgmtDataInfoRef": [DN + ",MnsInfo=report"]}):
        response = producer.patch(path, json=change, headers={"content-type": "application/merge-patch+json"})
        assert response.status_code == 400, response.text
        assert response.headers["content-type"] == "application/vnd.3gpp.error+json"
        assert producer.get(path).json() == pm_service("request")


@pytest.mark.parametrize("file_backed", [True, False])
def test_stale_write_cannot_reach_recreated_object(tmp_path_factory, file_backed):
    from agent_registry.mns.storage import FileRepository, Record, SqlRepository

    path = tmp_path_factory.mktemp("mns-revisions") / ("mns.json" if file_backed else "mns.db")
    storage = None if file_backed else SQLiteStorage(sqlite3.connect(path, check_same_thread=False))
    repo = FileRepository(path, DN) if file_backed else SqlRepository(storage, DN)
    try:
        assert repo.create("MnsInfo", "request", Record("a", pm_service("request")))
        old = repo.get("MnsInfo", "request")
        assert repo.change("MnsInfo", "request", old, None)
        assert repo.create("MnsInfo", "request", Record("a", pm_service("request")))
        assert not repo.change("MnsInfo", "request", old, {"mnsLabel": "stale"})
        assert repo.get("MnsInfo", "request").resource == pm_service("request")
        if file_backed:
            assert FileRepository(path, DN).get("MnsInfo", "request").resource == pm_service("request")
    finally:
        if storage:
            storage.close()


def test_official_bundle_validates_full_resources():
    from agent_registry.mns.schema import SchemaBundle, invalid_attributes

    pack = os.environ.get("OPENAN_TEST_MNS_ARCHIVE")
    if not pack:
        pytest.skip("set OPENAN_TEST_MNS_ARCHIVE to the pinned official archive")
    bundle = SchemaBundle(pack)
    for resource in (pm_service("report"), pm_data(),
                     {**pm_data(), "supportedManagementData": [["COVERAGE"]], "historicalDataPeriod": None}):
        assert invalid_attributes(bundle, resource["objectClass"], resource) == []
    assert invalid_attributes(bundle, "MnsInfo", {**pm_service("report"), "mnsType": "OTHER"}) == ["/mnsType"]


def test_catalog_to_producer_link_with_published_models(app, producer):
    if not os.environ.get("OPENAN_TEST_MNS_ARCHIVE"):
        pytest.skip("set OPENAN_TEST_MNS_ARCHIVE to test official service enums")
    test_vendor = FastAPI()

    @test_vendor.get("/pm/report")
    def pm_report():
        return {"metric": "RRU.PrbTotDl", "value": 42}

    @test_vendor.get("/fm")
    def fault_service():
        return {"activeAlarms": []}

    for ioc in (
        {**pm_service("request"), "mnsType": "PROV_MNS",
         "mnsCapability": ["PERFORMANCE_METRIC_COLLECTION_CONTROL"]},
        {**pm_service("report"), "mnsAddress": "https://vendor.example/pm/report",
         "mnsCapability": ["PERFORMANCE_METRIC_DATA_REPORT"]},
        {**pm_service("fm"), "mnsAddress": "https://vendor.example/fm",
         "mnsType": "FAULT_SUPERVISION_MNS", "mnsCapability": ["FAULT_NOTIFICATION"]},
        {**pm_service("idms"), "mnsType": "PROV_MNS", "mnsCapability": ["INTENT_DRIVEN_MANAGEMENT"]},
        {**pm_service("mdas"), "mnsType": "PROV_MNS", "mnsCapability": ["MANAGEMENT_DATA_ANALYTIC"]},
        pm_data(),
    ):
        result = producer.put(f'{ROOT}/{ioc["objectClass"]}={ioc["id"]}', json=ioc)
        assert result.status_code == 201, result.text

    with TestClient(app[0], headers={"test-principal": "oss"}) as oss, TestClient(test_vendor) as vendor:
        pm = oss.get(ROOT, params={"scopeType": "BASE_ALL", "filter":
                                 '/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"]'})
        references = pm.json()["MgmtDataInfo"][0]
        for field, expected in (("supportedDataRequestMnSRef", "request"),
                                ("supportedDataReportingMnSRef", "report")):
            linked = oss.get(ROOT + "/" + references[field][0].rsplit(",", 1)[1])
            assert linked.json()["id"] == expected
        assert vendor.get(linked.json()["mnsAddress"]).json()["value"] == 42
        for kind, expected in (("FAULT_NOTIFICATION", "fm"), ("INTENT_DRIVEN_MANAGEMENT", "idms"),
                               ("MANAGEMENT_DATA_ANALYTIC", "mdas")):
            discovered = oss.get(ROOT, params={"scopeType": "BASE_ALL",
                                               "filter": f'/MnsRegistry/MnsInfo[mnsCapability="{kind}"]'})
            assert [match["id"] for match in discovered.json()["MnsInfo"]] == [expected]
            if expected == "fm":
                assert vendor.get(discovered.json()["MnsInfo"][0]["mnsAddress"]).json() == {"activeAlarms": []}


def test_main_token_policy_uses_dedicated_mns_grants(monkeypatch):
    from fastapi import Request

    from agent_registry import main_auth
    from common.util.authenticate_util import CallerRole, Principal

    app = FastAPI()
    storage = SQLiteStorage(sqlite3.connect(":memory:", check_same_thread=False))
    config = {
        **PROFILE, "mns.enabled": "true", "owner.identity.mode": "token",
        "mns.authz": json.dumps({"token": {'["issuer","vendor"]': {"role": "producer"}}}),
    }
    mount_mns(app, config, storage, fixture_bundle())

    async def authenticated_principal(request, handler):
        return Principal("127.0.0.1", identity="principal", issuer="issuer",
                         subject=request.headers["test-subject"], role=CallerRole.VENDOR_AGENT)

    policy = main_auth.MainTokenPolicy()
    policy.handler = object()
    monkeypatch.setattr("agent_registry.integration.app.authenticate_request", authenticated_principal)
    monkeypatch.setattr(main_auth, "main_token_policy", policy)

    @app.middleware("http")
    async def auth(request: Request, call_next):
        return await main_auth.main_token_middleware(request, call_next, config)

    try:
        with TestClient(app) as client:
            created = client.put(f"{ROOT}/MnsInfo=request", json=pm_service("request"),
                                 headers={"test-subject": "vendor"})
            assert created.status_code == 201, created.text
            denied = client.get(f"{ROOT}/MnsInfo=request", headers={"test-subject": "card-only"})
            assert denied.status_code == 403
    finally:
        storage.close()


def test_main_startup_mounts_v14_root_and_uses_shared_audit(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from agent_registry import server

    pack = os.environ.get("OPENAN_TEST_MNS_ARCHIVE")
    if not pack:
        pytest.skip("set OPENAN_TEST_MNS_ARCHIVE for the production startup path")
    storage = SQLiteStorage(sqlite3.connect(":memory:", check_same_thread=False))
    app = FastAPI(lifespan=server._service_lifespan)
    audit = SimpleNamespace(handle=AsyncMock())
    config = {**PROFILE, "mns.enabled": "true", "mns.contract_bundle": pack}
    monkeypatch.setattr(server, "config", config)
    monkeypatch.setattr(server, "app", app)
    monkeypatch.setattr(server, "audit_handle", audit)
    monkeypatch.setattr(server, "initialize_registry", lambda: None)
    monkeypatch.setattr(server, "get_registry", lambda: SimpleNamespace(storage=storage))
    monkeypatch.setattr(server, "_STARTUP_HOOKS", [server._initialize_registry_guarded])
    monkeypatch.setattr(server, "_SHUTDOWN_HOOKS", [storage.close])

    app.middleware("http")(server.main_auth_middleware)
    app.middleware("http")(server.security_middleware)

    @app.middleware("http")
    async def certificate(request, call_next):
        request.scope["tls_peer_cert"] = {"subject": ((("commonName", "vendor"),),)}
        return await call_next(request)

    with TestClient(app) as client:
        created = client.put(f"{ROOT}/MnsInfo=report", json=pm_service("report"))
        assert created.status_code == 201, created.text
        assert created.headers["location"] == f"https://registry.example{ROOT}/MnsInfo=report"
        assert client.get(ROOT, params={"scopeType": "BASE_ALL"}).json()["objectClass"] == "MnsRegistry"
        assert client.get(ROOT.replace("/SubNetwork=REG1", "")).status_code == 404
    audit.handle.assert_awaited_once()
    assert audit.handle.call_args.args[0]["object_name"] == "MnsInfo"


def test_v14_scope_shape_and_reference_discovery(app, producer):
    resource = pm_service("report")
    assert producer.put(f"{ROOT}/MnsInfo=report", json=resource).status_code == 201
    for invalid in ({**resource, "mnsScope": [["SubNetwork=1"]]},
                    {**resource, "mgmtDataInfoRef": []}):
        result = producer.put(f"{ROOT}/MnsInfo=report", json=invalid)
        assert result.status_code == 400, result.text
    scope = resource["mnsScope"][0]["objectInstanceList"][0]
    ref = resource["mgmtDataInfoRef"][0]
    result = producer.get(ROOT, params={
        "scopeType": "BASE_ALL",
        "filter": f'/MnsRegistry/MnsInfo[mnsScope="{scope}"][mgmtDataInfoRef="{ref}"]',
        "attributes": "mnsLabel,mnsAddress",
    })
    assert result.json() == {"id": "1", "objectClass": "MnsRegistry", "MnsInfo": [{
        "id": "report", "mnsLabel": "report", "mnsAddress": resource["mnsAddress"],
    }]}


def test_dn_parser_handles_escaped_separators():
    from agent_registry.mns.schema import parse_dn

    assert parse_dn(r"DC=example,SubNetwork=a\,b,MnsInfo=c") == (
        ("DC", "example"), ("SubNetwork", r"a\,b"), ("MnsInfo", "c"),
    )
    assert parse_dn(r"DC=example,SubNetwork=a\q,MnsInfo=c") is None


def test_nullable_management_data_does_not_break_other_discovery_results(producer):
    no_metrics = {**pm_data(), "id": "no-metrics", "supportedManagementData": None}
    assert producer.put(f"{ROOT}/MgmtDataInfo=no-metrics", json=no_metrics).status_code == 201
    assert producer.put(f"{ROOT}/MgmtDataInfo=pm", json=pm_data()).status_code == 201
    response = producer.get(ROOT, params={
        "scopeType": "BASE_ALL",
        "filter": '/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"]',
    })
    assert response.status_code == 200
    assert response.json()["MgmtDataInfo"] == [pm_data()]


def test_unsupported_accept_rejects_mutation_before_writing(producer):
    endpoint = f"{ROOT}/MnsInfo=report"
    headers = {"Accept": "application/xml"}
    assert producer.post(ROOT, json={**pm_service("report"), "id": None}, headers=headers).status_code == 406
    assert "MnsInfo" not in producer.get(ROOT, params={"scopeType": "BASE_ALL"}).json()
    assert producer.post(ROOT, json={**pm_service("report"), "id": None}, headers={
        "Accept": "application/json;q=0, */*",
    }).status_code == 406
    assert producer.put(endpoint, json=pm_service("report"), headers=headers).status_code == 406
    assert producer.get(endpoint).status_code == 404
    assert producer.put(endpoint, json=pm_service("report")).status_code == 201
    headers.update({"Content-Type": "application/merge-patch+json"})
    assert producer.patch(endpoint, json={"mnsLabel": "changed"}, headers=headers).status_code == 406
    assert producer.get(endpoint).json()["mnsLabel"] == "report"
