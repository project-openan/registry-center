# SPDX-License-Identifier: Apache-2.0
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import HTTPException, Request
from filelock import Timeout
from loguru import logger
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

from agent_registry.identity import resolve_caller_identity
from agent_registry.persistence.file_storage import FileStorage
from agent_registry.persistence.sql_backend import SqlStorageBackend

from .schema import (
    IOCS,
    OBJECT_ID,
    SchemaBundle,
    invalid_attributes,
    json_pointer,
    parse_dn,
    service_url,
)
from .selection import ROOT_IOC, Selection
from .storage import FileRepository, Record, SqlRepository

PREFIX = "/rest/v1/registry-center/ProvMnS"
ERROR_TYPE = "application/vnd.3gpp.error+json"
TREE_TYPE = "application/vnd.3gpp.object-tree-hierarchical+json"
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
DEFAULT_QUERY_LIMITS = {"filter_length": 2048, "predicates": 8, "scan": 1000,
                        "results": 200, "response_bytes": 2_000_000}


def response_type(accept, offered=("application/json", TREE_TYPE)):
    """Negotiate the supported successful representation; error media are separate."""
    ranges = []
    specificity = {"*/*": 0, "application/*": 1}
    for index, entry in enumerate((accept or "*/*").split(",")):
        media, *params = (part.strip().lower() for part in entry.split(";"))
        if media not in offered and media not in specificity:
            continue
        quality = next((param[2:] for param in params if param.startswith("q=")), "1")
        try:
            weight = float(quality)
        except ValueError:
            continue
        if 0 <= weight <= 1:
            ranges.append((specificity.get(media, 2), -index, weight, media))
    choices = []
    for order, candidate in enumerate(offered):
        matching = [entry for entry in ranges if entry[-1] == candidate or entry[-1] in specificity]
        if matching:
            priority, index, weight, _ = max(matching)
            if weight > 0:
                choices.append((weight, priority, index, -order, candidate))
    return max(choices)[-1] if choices else None


def error_response(status, reason, *, attributes=None, parameters=None, headers=None):
    category = {
        400: "VALIDATION_ERROR", 401: "AUTHENTICATION_ERROR", 403: "AUTHORIZATION_ERROR",
        404: "RESOURCE_NOT_FOUND", 409: "CONFLICT", 503: "SYSTEM_ERROR",
    }.get(status, "SERVER_LIMITATION")
    error = {"type": category, "reason": reason}
    if attributes is not None:
        error["badAttributes"] = attributes
    if parameters is not None:
        error["badQueryParams"] = parameters
    return JSONResponse(error, status_code=status, media_type=ERROR_TYPE, headers=headers)


def enabled(config):
    return str(config.get("mns.enabled", "false")).lower() == "true"


def route_path(config):
    version = config.get("mns.api_version", "")
    root = parse_dn(config.get("mns.registry_dn"))
    if (not re.fullmatch(r"v[0-9]{1,12}", version)
            or root is None or tuple(name for name, _ in root) != ("DC", "SubNetwork", ROOT_IOC)
            or not OBJECT_ID.fullmatch(root[1][1]) or not OBJECT_ID.fullmatch(root[2][1])):
        raise ValueError("Configure mns.api_version and a valid DC/SubNetwork/MnsRegistry root DN")
    return f"{PREFIX}/{version}/SubNetwork={quote(root[1][1], safe='')}/{ROOT_IOC}"


def is_mns_path(path, config):
    if not enabled(config) or not path.startswith(PREFIX + "/"):
        return False
    root = route_path(config)
    return path == root or any(
        path.startswith(root + "/" + ioc + "=") and "/" not in path[len(root)+1:]
        for ioc in IOCS
    )


def owner_key(source, identity):
    return json.dumps([source, identity], ensure_ascii=True, separators=(",", ":"))


@dataclass(frozen=True)
class Grant:
    owner: str
    role: str
    owners: frozenset | None
    classes: frozenset
    operations: frozenset

    def can_read(self, record):
        return self.owners is None or record.owner in self.owners


def load_grants(config):
    bindings = json.loads(config.get("mns.authz", "{}"))
    if not isinstance(bindings, dict) or not bindings:
        raise ValueError("Configure an explicit MnS access policy")
    grants = {}
    for source, identities in bindings.items():
        if source not in {"token", "certificate", "trusted_proxy"} or not isinstance(identities, dict):
            raise ValueError("Invalid MnS identity source")
        for identity, rule in identities.items():
            if (not identity or not isinstance(rule, dict) or set(rule) - {"role", "read", "classes", "operations"}
                    or rule.get("role") not in {"producer", "consumer", "admin"}):
                raise ValueError("Invalid MnS identity binding")
            if source == "token":
                components = json.loads(identity)
                if (not isinstance(components, list) or len(components) != 2
                        or not all(isinstance(value, str) for value in components) or not components[1]
                        or identity != json.dumps(components, separators=(",", ":"))):
                    raise ValueError("MnS token binding must be a JSON array of issuer and subject")
            own = owner_key(source, identity)
            read = rule.get("read", [])
            if read == "*":
                owners = None
            elif isinstance(read, list) and all(isinstance(item, list) and len(item) == 2
                                               and all(isinstance(value, str) and value for value in item)
                                               for item in read):
                owners = frozenset({own, *(owner_key(*item) for item in read)})
            else:
                raise ValueError("Invalid MnS read scope")
            if len(own) > 512 or (owners is not None and len(owners) > 100):
                raise ValueError("MnS owner binding or read scope exceeds limits")
            classes = rule.get("classes", list(IOCS))
            operations = rule.get("operations", ["GET"] if rule["role"] == "consumer" else list(METHODS))
            if (not isinstance(classes, list) or any(item not in IOCS for item in classes)
                    or not isinstance(operations, list) or any(not isinstance(item, str)
                                                               or item not in METHODS for item in operations)
                    or rule["role"] == "consumer" and any(item != "GET" for item in operations)):
                raise ValueError("Invalid MnS class or operation binding")
            grants[own] = Grant(own, rule["role"], owners, frozenset(classes), frozenset(operations))
    return grants


def merge_patch(target, patch):
    result = dict(target) if isinstance(target, dict) else {}
    for field, value in patch.items():
        if value is None:
            result.pop(field, None)
        else:
            result[field] = merge_patch(result.get(field), value) if isinstance(value, dict) else value
    return result


def object_json(raw):
    def pairs(values):
        result = dict(values)
        if len(result) != len(values):
            raise ValueError("Duplicate JSON member")
        return result

    def constant(_):
        raise ValueError("Non-JSON number")

    def number(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("Number outside supported range")
        return parsed

    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)
    if not isinstance(value, dict):
        raise TypeError("Expected a JSON object")
    return value


class MnSRegistry:
    def __init__(self, config, repository, bundle):
        self.config = config
        self.repository = repository
        self.bundle = bundle
        self.grants = load_grants(config)
        self.root = route_path(config)
        self.root_dn = config["mns.registry_dn"]
        self.root_id = parse_dn(self.root_dn)[-1][1]
        self.public_url = config.get("registry.public.base_url", "").strip().rstrip("/")
        url = service_url(self.public_url)
        if not url or url.path or url.query:
            raise ValueError("Configure registry.public.base_url with a trusted public origin")
        limits = json.loads(config.get("mns.query_limits", "{}"))
        defaults = DEFAULT_QUERY_LIMITS
        if not isinstance(limits, dict) or any(
            name not in defaults or type(value) is not int or not 1 <= value <= defaults[name]
            for name, value in limits.items()
        ):
            raise ValueError("Invalid MnS query limits")
        self.query_limits = {**defaults, **limits}

    def caller(self, request):
        verified = resolve_caller_identity(request, self.config)
        if not verified.verified:
            return None, error_response(401, "VERIFIED_IDENTITY_REQUIRED")
        if verified.source == "token":
            principal = request.scope["registry_principal"]
            identity = json.dumps([principal.issuer, principal.subject], separators=(",", ":"))
        else:
            identity = verified.owner
        grant = self.grants.get(owner_key(verified.source, identity))
        if grant is None or request.method not in grant.operations:
            return None, error_response(403, "OPERATION_NOT_AUTHORIZED")
        return grant, None

    def location(self, ioc, object_id):
        return f"{self.public_url}{self.root}/{ioc}={quote(object_id, safe='')}"

    def discover(self, query, ioc, object_id, grant, accept):
        media = response_type(accept)
        if media is None:
            return error_response(406, "RESPONSE_MEDIA_TYPE_NOT_SUPPORTED")
        try:
            selection = Selection(query, ioc or ROOT_IOC, self.bundle.fields, self.query_limits)
        except ValueError as exc:
            return error_response(400, "INVALID_QUERY_PARAMETER", parameters=[str(exc)])
        if ioc:
            record = self.repository.get(ioc, object_id)
            if record is None or not grant.can_read(record):
                return error_response(404, "OBJECT_NOT_FOUND")
            result = (selection.project(record.resource)
                      if selection.base_selected and selection.matches(record.resource) else None)
        else:
            result = {"id": self.root_id, "objectClass": ROOT_IOC} if selection.base_selected else None
            if selection.attributes is not None and selection.base_selected:
                result = selection.project(result)
            visible_classes = tuple(selected for selected in selection.iocs if selected in grant.classes)
            if visible_classes:
                records = self.repository.find(visible_classes, grant.owners, self.query_limits["scan"] + 1)
                if len(records) > self.query_limits["scan"]:
                    return error_response(500, "QUERY_PARAMS_TOO_COMPLEX")
                count = 0
                for record in records:
                    if not selection.matches(record.resource):
                        continue
                    projected = selection.project(record.resource)
                    if projected is None:
                        continue
                    if result is None:
                        result = {"id": self.root_id}
                        if selection.attributes != []:
                            result["objectClass"] = ROOT_IOC
                    result.setdefault(record.resource["objectClass"], []).append(projected)
                    count += 1
                    if count > self.query_limits["results"]:
                        return error_response(500, "RESPONSE_TOO_LARGE")
        if result is None:
            if selection.empty_status == 404:
                return error_response(404, "ATTRIBUTE_SELECTION_EMPTY")
            return Response(status_code=204)
        response = JSONResponse(result, media_type=media)
        if len(response.body) > self.query_limits["response_bytes"]:
            return error_response(500, "RESPONSE_TOO_LARGE")
        return response

    def write(self, method, ioc, object_id, body, grant):
        # Reload owner and resource after a concurrent mutation. A merge patch
        # is reapplied to the current document instead of replacing it with
        # values read before the competing write.
        for _ in range(3):
            result = self._write_once(method, ioc, object_id, body, grant)
            if result is not None:
                return result
        return error_response(409, "OBJECT_CHANGED_RETRY")

    def _write_once(self, method, ioc, object_id, body, grant):
        if method == "POST":
            ioc = body.get("objectClass")
            if ioc not in IOCS or "id" not in body or body["id"] is not None:
                return error_response(400, "INVALID_CREATE_IDENTIFIER", attributes=["/id", "/objectClass"])
            object_id = uuid4().hex
        if ioc not in grant.classes:
            return error_response(403, "OBJECT_CLASS_NOT_AUTHORIZED")
        record = None if method == "POST" else self.repository.get(ioc, object_id)
        if record is not None and not grant.can_read(record):
            return error_response(404, "OBJECT_NOT_FOUND")
        if record is not None and record.owner != grant.owner and grant.role != "admin":
            return error_response(403, "OPERATION_NOT_AUTHORIZED")
        if record is None and method in {"PATCH", "DELETE"}:
            return error_response(404, "OBJECT_NOT_FOUND")
        if method == "DELETE":
            return (Response(status_code=204) if self.repository.change(ioc, object_id, record, None)
                    else None)
        dn = f"{self.root_dn},{ioc}={object_id}"
        if len(dn) > 512:
            return error_response(400, "OBJECT_IDENTIFIER_TOO_LONG", attributes=["/id"])
        if method == "PATCH":
            if set(body) & {"id", "objectClass", "objectInstance"}:
                return error_response(400, "IMMUTABLE_OBJECT_IDENTIFIER")
            unknown = body.keys() - self.bundle.fields[ioc]
            if unknown:
                return error_response(
                    400, "NEW_OBJECT_REPRESENTATION_INVALID",
                    attributes=[json_pointer((field,)) for field in sorted(unknown)],
                )
            body = merge_patch(record.resource, body)
        if ((method != "POST" and body.get("id") != object_id)
                or body.get("objectClass") != ioc
                or body.get("objectInstance", dn) != dn):
            return error_response(400, "INVALID_OBJECT_IDENTIFIER")
        body = {**body, "id": object_id, "objectClass": ioc}
        invalid = invalid_attributes(self.bundle, ioc, body)
        if invalid:
            return error_response(400, "NEW_OBJECT_REPRESENTATION_INVALID", attributes=invalid)
        if record is None:
            if not self.repository.create(ioc, object_id, Record(grant.owner, body)):
                return None
            return JSONResponse(body, status_code=201, headers={"Location": self.location(ioc, object_id)})
        if not self.repository.change(ioc, object_id, record, body):
            return None
        return JSONResponse(body)


def mount_mns(app, config, storage, bundle=None, rate_limit=None, audit=None):
    bundle = bundle or SchemaBundle(config["mns.contract_bundle"])
    route_path(config)
    root_dn = config["mns.registry_dn"]
    if isinstance(storage, SqlStorageBackend):
        repository = SqlRepository(storage, root_dn)
    elif isinstance(storage, FileStorage):
        repository = FileRepository(Path(storage.file_path).parent / "mns" / "registry.json", root_dn)
    else:
        raise TypeError("MnS requires a supported registry persistence backend")
    service = MnSRegistry(config, repository, bundle)
    if getattr(app.state, "mns_registry_root", None) == service.root:
        app.state.mns_registry = service
        return service
    app.state.mns_registry = service
    app.state.mns_registry_root = service.root

    async def handle(request: Request, ioc=None, object_id=None):
        service = request.app.state.mns_registry
        grant, failure = service.caller(request)
        if failure is not None:
            return failure
        if rate_limit is not None:
            try:
                await rate_limit(request)
            except HTTPException as exc:
                if exc.status_code != 429:
                    raise
                return error_response(429, "REQUEST_RATE_LIMIT")
        if ioc is not None and (ioc not in IOCS or not OBJECT_ID.fullmatch(object_id or "")):
            return error_response(404, "OBJECT_NOT_FOUND")
        if ioc is not None and ioc not in grant.classes:
            return error_response(404, "OBJECT_NOT_FOUND")
        method = request.method
        try:
            if method == "GET":
                return await run_in_threadpool(service.discover, request.query_params, ioc, object_id,
                                               grant, request.headers.get("accept", ""))
            if request.query_params:
                return error_response(400, "UNSUPPORTED_WRITE_QUERY")
            body = {}
            if method != "DELETE":
                if response_type(request.headers.get("accept", ""), ("application/json",)) is None:
                    return error_response(406, "RESPONSE_MEDIA_TYPE_NOT_SUPPORTED")
                media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                expected = "application/merge-patch+json" if method == "PATCH" else "application/json"
                if media != expected:
                    return error_response(415, "REQUEST_MEDIA_TYPE_NOT_SUPPORTED")
                try:
                    body = object_json(await request.body())
                except (UnicodeError, ValueError, TypeError, RecursionError):
                    return error_response(400, "INVALID_JSON_BODY")
            response = await run_in_threadpool(service.write, method, ioc, object_id, body, grant)
        except Timeout:
            return error_response(503, "REGISTRY_STORAGE_UNAVAILABLE")
        except Exception as exc:  # noqa: BLE001 - API boundary for configured persistence and schema adapters
            logger.error("MnS operation failed: {}", type(exc).__name__)
            return error_response(503, "REGISTRY_OPERATION_UNAVAILABLE")
        if audit is not None:
            resource_class = ioc or body.get("objectClass")
            if resource_class not in IOCS:
                resource_class = None
            try:
                await audit(request, grant.owner, resource_class, object_id, response.status_code)
            except Exception as exc:  # noqa: BLE001 - audit failure must not change a committed result
                logger.error("MnS audit sink unavailable: {}", type(exc).__name__)
        return response

    async def root_handler(request: Request):
        return await handle(request)

    async def object_handler(request: Request, ioc: str, object_id: str):
        return await handle(request, ioc, object_id)

    app.add_api_route(service.root, root_handler, methods=["GET", "POST"], include_in_schema=False)
    app.add_api_route(service.root + "/{ioc}={object_id}", object_handler,
                      methods=["GET", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    return service
