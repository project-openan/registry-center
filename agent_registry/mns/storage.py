# SPDX-License-Identifier: Apache-2.0
import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from agent_registry.persistence.sql_backend import SqlStorageBackend


@dataclass(frozen=True)
class Record:
    owner: str
    resource: dict
    revision: str = field(default_factory=lambda: uuid4().hex)


class SqlRepository:
    def __init__(self, storage: SqlStorageBackend, root_dn: str):
        self.storage = storage
        self.root_dn = root_dn
        self.p = storage.param_ph
        # Binary comparison preserves case-sensitive IDs and ownership on MySQL.
        compare = " CHARACTER SET utf8mb4 COLLATE utf8mb4_bin" if storage.dialect == "mysql" else ""
        json_type = "LONGTEXT" if storage.dialect == "mysql" else "TEXT"
        timestamp_type = {"mysql": "DATETIME(6)", "sqlite": "TEXT"}.get(storage.dialect, "TIMESTAMPTZ")
        storage._execute_write(
            "CREATE TABLE IF NOT EXISTS mns_registry_object ("
            f"dn VARCHAR(512){compare} NOT NULL PRIMARY KEY,"
            f" ioc_class VARCHAR(32){compare} NOT NULL, id VARCHAR(255){compare} NOT NULL,"
            f" owner_key VARCHAR(512){compare} NOT NULL, resource_json {json_type} NOT NULL,"
            f" created_at {timestamp_type} NOT NULL, updated_at {timestamp_type} NOT NULL,"
            " revision VARCHAR(32) NOT NULL, UNIQUE (ioc_class, id),"
            " CHECK (ioc_class IN ('MnsInfo', 'MgmtDataInfo')))"
        )
        storage.ensure_index(
            "CREATE INDEX IF NOT EXISTS idx_mns_registry_owner_class ON mns_registry_object (owner_key, ioc_class)",
            "CREATE INDEX idx_mns_registry_owner_class ON mns_registry_object (owner_key, ioc_class)",
        )
        existing = storage._execute_read_one("SELECT dn FROM mns_registry_object LIMIT 1")
        if existing and not existing[0].startswith(root_dn + ","):
            raise ValueError("The configured MnS root differs from the stored registry")

    def _dn(self, ioc, object_id):
        return f"{self.root_dn},{ioc}={object_id}"

    def _timestamp(self):
        now = datetime.now(timezone.utc)
        if self.storage.dialect == "sqlite":
            return now.isoformat()
        if self.storage.dialect == "mysql":
            return now.replace(tzinfo=None)
        return now

    @staticmethod
    def _record(row):
        return Record(row[0], json.loads(row[1]), row[2])

    def get(self, ioc, object_id):
        row = self.storage._execute_read_one(
            f"SELECT owner_key, resource_json, revision FROM mns_registry_object "
            f"WHERE dn={self.p}", (self._dn(ioc, object_id),),
        )
        return self._record(row) if row else None

    def find(self, iocs, owners, limit):
        params = list(iocs)
        classes = ", ".join([self.p] * len(iocs))
        clauses = [f"ioc_class IN ({classes})"]
        if owners is not None:
            authorized = ", ".join([self.p] * len(owners))
            clauses.append(f"owner_key IN ({authorized})")
            params.extend(owners)
        rows = self.storage._execute_read_all(
            "SELECT owner_key, resource_json, revision FROM mns_registry_object "
            f"WHERE {' AND '.join(clauses)} ORDER BY ioc_class, id LIMIT {self.p}",
            (*params, limit),
        )
        return [self._record(row) for row in rows]

    def create(self, ioc, object_id, record):
        placeholders = ", ".join([self.p] * 8)
        now = self._timestamp()
        try:
            self.storage._execute_write(
                "INSERT INTO mns_registry_object (dn, ioc_class, id, owner_key, resource_json,"
                " created_at, updated_at, revision) "
                f"VALUES ({placeholders})",
                (self._dn(ioc, object_id), ioc, object_id, record.owner,
                 json.dumps(record.resource, separators=(",", ":")), now, now, record.revision),
            )
        except self.storage._integrity_error:
            if self.get(ioc, object_id) is None:
                raise
            return False
        return True

    def change(self, ioc, object_id, old, new):
        # Compare the record's revision and owner in the same write that commits
        # the change. A stale patch never overwrites a concurrent update.
        predicate = f"WHERE dn={self.p} AND owner_key={self.p} AND revision={self.p}"
        params = (self._dn(ioc, object_id), old.owner, old.revision)
        if new is None:
            return self.storage._execute_write("DELETE FROM mns_registry_object " + predicate, params) == 1
        return self.storage._execute_write(
            f"UPDATE mns_registry_object SET resource_json={self.p}, updated_at={self.p}, revision={self.p} " + predicate,
            (json.dumps(new, separators=(",", ":")), self._timestamp(), uuid4().hex, *params),
        ) == 1


class FileRepository:
    def __init__(self, path, root_dn):
        self.path = Path(path)
        self.root_dn = root_dn
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = FileLock(str(self.path) + ".lock", timeout=5)
        with self.lock:
            if any(not dn.startswith(root_dn + ",") for dn in self._read()):
                raise ValueError("The configured MnS root differs from the stored registry")

    def _dn(self, ioc, object_id):
        return f"{self.root_dn},{ioc}={object_id}"

    @staticmethod
    def _record(value):
        return Record(value["owner_key"], value["resource_json"], value["revision"])

    def _read(self):
        try:
            with self.path.open(encoding="utf-8") as source:
                return json.load(source)
        except FileNotFoundError:
            return {}

    def _write(self, records):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix=".mns-", delete=False) as target:
                temporary = Path(target.name)
                json.dump(records, target, separators=(",", ":"))
                target.flush()
                os.fsync(target.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def get(self, ioc, object_id):
        with self.lock:
            value = self._read().get(self._dn(ioc, object_id))
            return self._record(value) if value is not None else None

    def find(self, iocs, owners, limit):
        with self.lock:
            records = self._read()
            result = []
            for _, value in sorted(records.items()):
                if value["ioc_class"] in iocs and (owners is None or value["owner_key"] in owners):
                    result.append(self._record(value))
                    if len(result) >= limit:
                        break
            return result

    def create(self, ioc, object_id, record):
        key = self._dn(ioc, object_id)
        with self.lock:
            records = self._read()
            if key in records:
                return False
            now = datetime.now(timezone.utc).isoformat()
            records[key] = {
                "dn": key, "ioc_class": ioc, "id": object_id, "owner_key": record.owner,
                "resource_json": record.resource, "revision": record.revision,
                "created_at": now, "updated_at": now,
            }
            self._write(records)
            return True

    def change(self, ioc, object_id, old, new):
        key = self._dn(ioc, object_id)
        with self.lock:
            records = self._read()
            current = records.get(key)
            if current is None or self._record(current) != old:
                return False
            if new is None:
                del records[key]
            else:
                current.update(resource_json=new, revision=uuid4().hex,
                               updated_at=datetime.now(timezone.utc).isoformat())
            self._write(records)
            return True
