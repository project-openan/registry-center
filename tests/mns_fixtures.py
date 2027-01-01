# SPDX-License-Identifier: Apache-2.0
from types import SimpleNamespace

from jsonschema import Draft4Validator

ROOT = "/rest/v1/registry-center/ProvMnS/v1900/SubNetwork=REG1/MnsRegistry"
DN = "DC=registry.example,SubNetwork=REG1,MnsRegistry=1"
PROFILE = {
    "mns.api_version": "v1900",
    "mns.registry_dn": DN,
    "registry.public.base_url": "https://registry.example",
    "mns.authz": '{"certificate":{"vendor":{"role":"producer"}}}',
    "owner.identity.mode": "certificate",
    "owner.validation.mode": "permissive",
}


def pm_service(id_):
    return {
        "id": id_, "objectClass": "MnsInfo", "mnsLabel": id_,
        "mnsType": "FILE_DATA_REPORTING_MNS", "mnsVersion": "1",
        "mnsAddress": "https://vendor.example/pm",
        "mnsScope": [{"objectInstanceList": ["DC=vendor.example,SubNetwork=1"]}],
        "mgmtDataInfoRef": [f"{DN},MgmtDataInfo=pm"],
    }


def pm_data():
    return {
        "id": "pm", "objectClass": "MgmtDataInfo",
        "supportedManagementData": [["RRU.PrbTotDl"]],
        "supportedGranularityPeriods": [900], "supportedReportingPeriods": [900],
        "historicalDataPeriod": 3600, "supportedReportingMethod": ["FILE"],
        "supportedDataRequestMnSRef": [f"{DN},MnsInfo=request"],
        "supportedDataReportingMnSRef": [f"{DN},MnsInfo=report"],
    }


def fixture_bundle():
    fields = {"MnsInfo": set(pm_service("request")), "MgmtDataInfo": set(pm_data())}
    validators = {}
    for ioc, names in fields.items():
        properties = {name: {} for name in names}
        if ioc == "MnsInfo":
            properties["mnsType"] = {"enum": ["FILE_DATA_REPORTING_MNS"]}
        validators[ioc] = Draft4Validator({"type": "object", "properties": properties})
    return SimpleNamespace(validators=validators, fields=fields)
