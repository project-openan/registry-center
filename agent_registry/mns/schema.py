# SPDX-License-Identifier: Apache-2.0
import hashlib
import io
import json
import re
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from zipfile import ZipFile

import yaml
from jsonschema import Draft4Validator
from referencing import Registry
from referencing.jsonschema import DRAFT4

IOCS = ("MnsInfo", "MgmtDataInfo")
NRM = "TS28623_MnSRegistryNrm.yaml"
CONTRACT_MANIFEST = Path(__file__).with_name("contract.json")
OBJECT_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}")
# The supported DN subset permits ordered class=value RDNs with escaped
# separators. It excludes loose names, URLs, incomplete escapes and controls.
RDN = re.compile(r"([A-Za-z][A-Za-z0-9_-]*)=((?:\\[ ,=+\\#]|[^\\,=+\x00-\x20])+)")
REFERENCES = {
    "MnsInfo": ("mgmtDataInfoRef",),
    "MgmtDataInfo": ("supportedDataRequestMnSRef", "supportedDataReportingMnSRef"),
}
REQUIRED = {
    "MnsInfo": ("mnsLabel", "mnsType", "mnsVersion", "mnsAddress", "mnsScope", "mgmtDataInfoRef"),
    "MgmtDataInfo": ("supportedReportingMethod", "supportedDataRequestMnSRef",
                     "supportedDataReportingMnSRef"),
}


def parse_dn(value):
    if not isinstance(value, str) or not 0 < len(value) <= 512:
        return None
    parts = []
    cursor = 0
    while (match := RDN.match(value, cursor)) is not None:
        parts.append(match.groups())
        cursor = match.end()
        if cursor == len(value):
            return tuple(parts)
        if value[cursor] != ",":
            break
        cursor += 1
    return None


def service_url(value):
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme in ("http", "https") and url.hostname and url.username is None and not url.fragment:
            _ = url.port
            return url
    except ValueError:
        pass
    return None


def _oas_to_draft4(value):
    if isinstance(value, list):
        return [_oas_to_draft4(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: _oas_to_draft4(item) for key, item in value.items()}
    if result.pop("nullable", False) and isinstance(result.get("type"), str):
        result["type"] = [result["type"], "null"]
    return result


class SchemaBundle:
    """Load the original 3GPP archive offline. Never retrieve remote references."""

    def __init__(self, archive_path):
        manifest = json.loads(CONTRACT_MANIFEST.read_text(encoding="utf-8"))
        archive = Path(archive_path).read_bytes()
        if hashlib.sha256(archive).hexdigest() != manifest["sha256"]:
            raise ValueError("MnS schema archive does not match the pinned Rel-20 snapshot")
        with ZipFile(io.BytesIO(archive)) as source:
            schemas = {
                PurePosixPath(name).name: _oas_to_draft4(yaml.safe_load(source.read(name)))
                for name in source.namelist()
                if "/OpenAPI/" in name and name.endswith(".yaml")
            }
        for filename, expected in manifest["documents"].items():
            if schemas[filename]["info"]["version"] != expected:
                raise ValueError(f"Unexpected MnS schema version for {filename}")
        nrm = schemas[NRM]["components"]["schemas"]
        # The Rel-20 SS names each scope branch, but leaves the selectors
        # optional in every oneOf alternative. Require the selected key so
        # an instance of one branch cannot also match the other two.
        for scope in nrm["MnsScope"]["oneOf"]:
            scope["required"] = list(scope["properties"])
            scope["additionalProperties"] = False
        # IS explicitly permits null for the unsupported history case. The
        # SS describes that value in prose but its schema omits nullable.
        nrm["MgmtDataInfo-Single"]["allOf"][1]["properties"]["historicalDataPeriod"]["type"] = [
            "integer", "null",
        ]
        # Published SS branches overlap for category strings. Reserve the
        # category literals for their own branch, retaining a single choice.
        definitions = schemas["TS28623_ManagementDataCollectionNrm.yaml"]["components"]["schemas"]
        data = definitions["ManagementData"]
        category, measurement = data["oneOf"]
        allowed_categories = definitions["mgtDataCategory"]["oneOf"][0]["enum"]
        # Limit phase one to the explicit standard category vocabulary.
        category["items"] = {"enum": allowed_categories}
        measurement["items"] = {"type": "string", "minLength": 1, "not": {"enum": allowed_categories}}
        category["minItems"] = measurement["minItems"] = 1
        registry = Registry().with_resources(
            ("https://schema.openan.invalid/" + name, DRAFT4.create_resource(document))
            for name, document in schemas.items()
        )
        top = schemas["TS28623_GenericNrm.yaml"]["components"]["schemas"]["Top"]["properties"]
        self.fields = {}
        self.validators = {}
        for ioc in IOCS:
            name = ioc + "-Single"
            self.fields[ioc] = set(top) | set(nrm[name]["allOf"][1]["properties"])
            self.validators[ioc] = Draft4Validator(
                {"$ref": "https://schema.openan.invalid/" + NRM + "#/components/schemas/" + name},
                registry=registry,
            )


def json_pointer(path):
    return "".join("/" + part.replace("~", "~0").replace("/", "~1") for part in path)


def invalid_attributes(bundle, ioc, resource):
    invalid = set(resource) - bundle.fields[ioc]
    invalid.update(field for field in REQUIRED[ioc] if field not in resource)
    if ioc == "MnsInfo" and service_url(resource.get("mnsAddress")) is None:
        invalid.add("mnsAddress")
    if ioc == "MnsInfo":
        for field in ("mnsLabel", "mnsVersion"):
            if not isinstance(resource.get(field), str) or not resource[field].strip():
                invalid.add(field)
        scopes = resource.get("mnsScope")
        if not isinstance(scopes, list) or not scopes or any(
            not isinstance(scope, dict) or set(scope) != {"objectInstanceList"}
            or not isinstance(scope["objectInstanceList"], list) or not scope["objectInstanceList"]
            or not all(parse_dn(value) for value in scope["objectInstanceList"])
            for scope in scopes
        ):
            invalid.add("mnsScope")
    else:
        methods = resource.get("supportedReportingMethod")
        if not isinstance(methods, list) or not methods or any(method not in ("FILE", "STREAM") for method in methods):
            invalid.add("supportedReportingMethod")
    expected = "MgmtDataInfo" if ioc == "MnsInfo" else "MnsInfo"
    for field in REFERENCES[ioc]:
        values = resource.get(field)
        if (
            not isinstance(values, list) or not values or not all(
                (parsed := parse_dn(value)) and parsed[-1][0] == expected
                for value in values
            )
        ):
            invalid.add(field)
    for field in ("supportedGranularityPeriods", "supportedReportingPeriods"):
        values = resource.get(field)
        if isinstance(values, list) and any(type(value) is not int or value <= 0 for value in values):
            invalid.add(field)
    history = resource.get("historicalDataPeriod")
    if history is not None and (type(history) is not int or history < 0):
        invalid.add("historicalDataPeriod")
    paths = {(field,) for field in invalid}
    paths.update(tuple(str(part) for part in error.absolute_path)
                 for error in bundle.validators[ioc].iter_errors(resource))
    return sorted(json_pointer(path) for path in paths)
