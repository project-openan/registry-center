# SPDX-License-Identifier: Apache-2.0
import json
import re

from .schema import IOCS

ROOT_IOC = "MnsRegistry"
FIELDS = {
    "MnsInfo": {"mnsLabel", "mnsType", "mnsVersion", "mnsCapability", "mnsScope", "mgmtDataInfoRef"},
    "MgmtDataInfo": {
        "supportedManagementData", "supportedReportingMethod", "supportedDataScope",
        "supportedGranularityPeriods", "supportedReportingPeriods", "historicalDataPeriod",
        "supportedDataRequestMnSRef", "supportedDataReportingMnSRef",
    },
}
PREDICATE = re.compile(r'\[([A-Za-z][A-Za-z0-9]*)=("([^"\\]|\\.)*"|-?[0-9]+|null)\]')
ATTRIBUTE = re.compile(r"[A-Za-z][A-Za-z0-9]*")


def _elements(value):
    if isinstance(value, list):
        for member in value:
            yield from _elements(member)
    else:
        yield value


class Selection:
    def __init__(self, query, base_ioc, fields, limits):
        keys = set()
        for name, _ in query.multi_items():
            if name in keys or name not in {"scopeType", "scopeLevel", "filter", "attributes"}:
                raise ValueError(name)
            keys.add(name)
        scope = query.get("scopeType", "BASE_ONLY")
        level = query.get("scopeLevel")
        if scope in {"BASE_ONLY", "BASE_ALL"}:
            if level is not None:
                raise ValueError("scopeLevel")
            depth = 0 if scope == "BASE_ONLY" else 1
        elif scope in {"BASE_NTH_LEVEL", "BASE_SUBTREE"}:
            if level is None or re.fullmatch(r"[0-9]{1,9}", level) is None:
                raise ValueError("scopeLevel")
            depth = int(level)
        else:
            raise ValueError("scopeType")
        self.base_selected = depth == 0 or scope in {"BASE_ALL", "BASE_SUBTREE"}
        self.iocs = IOCS if base_ioc == ROOT_IOC and (depth == 1 or scope == "BASE_SUBTREE" and depth > 1) else ()
        self.conditions = []
        expression = query.get("filter")
        if expression is not None:
            if len(expression) > limits["filter_length"]:
                raise ValueError("filter")
            if base_ioc == ROOT_IOC:
                match = re.match(r"^/MnsRegistry/(MnsInfo|MgmtDataInfo)", expression)
            else:
                match = re.match(rf"^/({base_ioc})", expression)
            if match is None:
                raise ValueError("filter")
            ioc = match[1]
            self.iocs = tuple(selected for selected in self.iocs if selected == ioc)
            if base_ioc == ROOT_IOC:
                self.base_selected = False
            tail = expression[match.end():]
            while tail:
                term = PREDICATE.match(tail)
                if term is None or term[1] not in FIELDS[ioc] or len(self.conditions) >= limits["predicates"]:
                    raise ValueError("filter")
                try:
                    value = json.loads(term[2])
                except ValueError as exc:
                    raise ValueError("filter") from exc
                numeric = term[1] in {
                    "supportedGranularityPeriods", "supportedReportingPeriods", "historicalDataPeriod",
                }
                if (numeric and not (type(value) is int or value is None and term[1] == "historicalDataPeriod")
                        or not numeric and (not isinstance(value, str) or not value)):
                    raise ValueError("filter")
                self.conditions.append((term[1], value))
                tail = tail[term.end():]
        attrs = query.get("attributes")
        self.attributes = None if attrs is None else ([] if attrs == "" else attrs.split(","))
        if self.attributes is not None:
            known = fields[base_ioc] if base_ioc != ROOT_IOC else set.union(*fields.values())
            if (len(set(self.attributes)) != len(self.attributes)
                    or not all(ATTRIBUTE.fullmatch(name) and name in known for name in self.attributes)):
                raise ValueError("attributes")

    def matches(self, resource):
        conditions = {}
        for field, value in self.conditions:
            conditions.setdefault(field, []).append(value)
        for field, requested in conditions.items():
            if field not in resource:
                return False
            value = resource[field]
            if field == "mnsScope":
                value = [scope["objectInstanceList"] for scope in value]
            if field in {"supportedManagementData", "mnsScope"}:
                if value is None or not any(
                    all(item in tuple(_elements(choice)) for item in requested) for choice in value
                ):
                    return False
            elif not all(item in tuple(_elements(value)) for item in requested):
                return False
        return True

    @property
    def empty_status(self):
        return 404 if self.attributes else 204

    def project(self, resource):
        if self.attributes is None:
            return resource
        if self.attributes and not any(name in resource for name in self.attributes):
            return None
        return {"id": resource["id"], **{name: resource[name] for name in self.attributes if name in resource}}
