from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional


@dataclass
class FakeResponse:
    data: Any
    count: Optional[int] = None


class FakeQuery:
    def __init__(self, db: "FakeSupabaseClient", table: str):
        self.db = db
        self.table_name = table
        self.op = "select"
        self.filters: List[tuple] = []
        self.payload: Any = None
        self.on_conflict: Optional[str] = None
        self.order_col: Optional[str] = None
        self.order_desc: bool = False
        self.limit_n: Optional[int] = None
        self.want_count: bool = False

    def select(self, _cols: str = "*", count: Optional[str] = None):
        self.op = "select"
        self.want_count = count == "exact"
        return self

    def insert(self, payload: Any):
        self.op = "insert"
        self.payload = payload
        return self

    def upsert(self, payload: Any, on_conflict: Optional[str] = None):
        self.op = "upsert"
        self.payload = payload
        self.on_conflict = on_conflict
        return self

    def update(self, payload: Dict[str, Any]):
        self.op = "update"
        self.payload = payload
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, col: str, val: Any):
        self.filters.append(("eq", col, val))
        return self

    def neq(self, col: str, val: Any):
        self.filters.append(("neq", col, val))
        return self

    def is_(self, col: str, val: Any):
        self.filters.append(("is", col, val))
        return self

    @property
    def not_(self):
        return _NotFilter(self)

    def order(self, col: str, desc: bool = False):
        self.order_col = col
        self.order_desc = desc
        return self

    def limit(self, n: int):
        self.limit_n = n
        return self

    def _matches(self, row: Dict[str, Any]) -> bool:
        for kind, col, val in self.filters:
            rv = row.get(col)
            if kind == "eq" and rv != val:
                return False
            if kind == "neq" and rv == val:
                return False
            if kind == "is":
                if val == "null" and rv is not None:
                    return False
                if val == "not_null" and rv is None:
                    return False
        return True

    def execute(self) -> FakeResponse:
        rows = self.db.tables[self.table_name]

        if self.op == "select":
            matched = [deepcopy(r) for r in rows if self._matches(r)]
            if self.order_col:
                matched.sort(
                    key=lambda r: (r.get(self.order_col) is None, r.get(self.order_col)),
                    reverse=self.order_desc,
                )
            total = len(matched)
            if self.limit_n is not None:
                matched = matched[: self.limit_n]
            return FakeResponse(data=matched, count=total if self.want_count else None)

        if self.op == "insert":
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            inserted = []
            for item in items:
                row = deepcopy(item)
                if self.table_name == "users":
                    if any(r["email"] == row["email"] for r in rows):
                        raise Exception("23505 duplicate key value violates unique constraint")
                if self.table_name == "documents":
                    if any(r["user_id"] == row["user_id"] for r in rows):
                        raise Exception("23505 duplicate key value violates unique constraint")
                row.setdefault("id", self.db._next_id(self.table_name))
                row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                rows.append(row)
                inserted.append(deepcopy(row))
            return FakeResponse(data=inserted)

        if self.op == "upsert":
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            conflict_cols = [c.strip() for c in (self.on_conflict or "").split(",") if c.strip()]
            upserted = []
            for item in items:
                existing = None
                if conflict_cols:
                    for r in rows:
                        if all(r.get(c) == item.get(c) for c in conflict_cols):
                            existing = r
                            break
                if existing is not None:
                    existing.update(deepcopy(item))
                    upserted.append(deepcopy(existing))
                else:
                    row = deepcopy(item)
                    row.setdefault("id", self.db._next_id(self.table_name))
                    row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                    rows.append(row)
                    upserted.append(deepcopy(row))
            return FakeResponse(data=upserted)

        if self.op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(deepcopy(self.payload))
                    updated.append(deepcopy(r))
            return FakeResponse(data=updated)

        if self.op == "delete":
            kept = []
            deleted = []
            for r in rows:
                if self._matches(r):
                    deleted.append(deepcopy(r))
                else:
                    kept.append(r)
            self.db.tables[self.table_name] = kept
            return FakeResponse(data=deleted)

        raise ValueError(f"Unsupported op {self.op}")


class _NotFilter:
    def __init__(self, query: FakeQuery):
        self.query = query

    def is_(self, col: str, val: Any):
        if val == "null":
            self.query.filters.append(("is", col, "not_null"))
        return self.query


class FakeBucket:
    def __init__(self, storage: "FakeStorage", name: str):
        self.storage = storage
        self.name = name

    def create_signed_upload_url(self, path: str) -> Dict[str, Any]:
        return {
            "signed_url": f"https://fake-storage.supabase.co/storage/v1/object/upload/sign/{self.name}/{path}?token=fake-token",
            "signedUrl": f"https://fake-storage.supabase.co/storage/v1/object/upload/sign/{self.name}/{path}?token=fake-token",
            "token": "fake-token",
            "path": path,
        }

    def put_object(self, path: str, data: bytes) -> None:
        self.storage.objects[(self.name, path)] = data

    def download(self, path: str) -> bytes:
        if self.storage.fail_on_download_transient:
            raise Exception("503 Service Unavailable (simulated transient storage error)")
        key = (self.name, path)
        if key not in self.storage.objects:
            raise Exception("Object not found (404)")
        return self.storage.objects[key]

    def remove(self, paths: List[str]) -> None:
        if self.storage.fail_on_remove:
            raise Exception("Simulated storage deletion error")
        for path in paths:
            self.storage.objects.pop((self.name, path), None)


class FakeStorage:
    def __init__(self):
        self.objects: Dict[tuple, bytes] = {}
        self.fail_on_remove: bool = False
        self.fail_on_download_transient: bool = False

    def from_(self, bucket: str) -> FakeBucket:
        return FakeBucket(self, bucket)


def _cosine_distance(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 1.0
    return 1.0 - (dot / (na * nb))


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class FakeSupabaseClient:
    def __init__(self):
        self.tables: Dict[str, List[Dict[str, Any]]] = {
            "users": [],
            "messages": [],
            "context": [],
            "sources": [],
            "documents": [],
            "document_chunks": [],
            "rate_limits": [],
        }
        self._counters: Dict[str, int] = {k: 0 for k in self.tables}
        self.storage = FakeStorage()
        self.fail_rate_limit_rpc: bool = False
        self.now_fn = lambda: datetime.now(timezone.utc)

    def _next_id(self, table: str) -> int:
        self._counters[table] += 1
        return self._counters[table]

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def rpc(self, fn_name: str, params: Dict[str, Any]):
        if fn_name == "consume_rate_limit":
            if self.fail_rate_limit_rpc:
                raise RuntimeError("Simulated rate-limit RPC outage")
            return self._rpc_consume_rate_limit(params)
        if fn_name == "reset_rate_limit":
            if self.fail_rate_limit_rpc:
                raise RuntimeError("Simulated rate-limit RPC outage")
            return self._rpc_reset_rate_limit(params)
        if fn_name == "cleanup_expired_rate_limits":
            return self._rpc_cleanup_expired_rate_limits()
        if fn_name == "reserve_document_upload":
            return self._rpc_reserve_document_upload(params)
        if fn_name == "claim_document_processing":
            return self._rpc_claim_document_processing(params)
        if fn_name == "finish_document_step":
            return self._rpc_finish_document_step(params)
        if fn_name == "mark_document_deleting":
            return self._rpc_mark_document_deleting(params)
        if fn_name == "finalize_document_deletion":
            return self._rpc_finalize_document_deletion(params)
        if fn_name == "match_document_chunks":
            return self._rpc_match_document_chunks(params)
        raise ValueError(f"Unknown RPC: {fn_name}")

    def _rpc_consume_rate_limit(self, params: Dict[str, Any]):
        now = self.now_fn()
        bucket_key = str(params["p_bucket_key"])
        scope = str(params["p_scope"])
        max_attempts = int(params["p_max_attempts"])
        window_seconds = int(params["p_window_seconds"])
        increment = bool(params.get("p_increment", True))

        if max_attempts <= 0 or window_seconds <= 0:
            return _StaticExecute(FakeResponse(data=[{"allowed": True, "current_count": 0, "retry_after_seconds": 0}]))

        # Opportunistic cleanup of rows expired > 1h ago
        cutoff = now - timedelta(hours=1)
        self.tables["rate_limits"] = [
            r for r in self.tables["rate_limits"]
            if (_parse_dt(r.get("expires_at")) or now) >= cutoff
        ]

        existing = next((r for r in self.tables["rate_limits"] if r["bucket_key"] == bucket_key), None)

        if not increment:
            if not existing:
                return _StaticExecute(FakeResponse(data=[{"allowed": True, "current_count": 0, "retry_after_seconds": 0}]))
            exp = _parse_dt(existing.get("expires_at")) or now
            if exp <= now:
                return _StaticExecute(FakeResponse(data=[{"allowed": True, "current_count": 0, "retry_after_seconds": 0}]))
            cnt = int(existing["attempt_count"])
            if cnt >= max_attempts:
                retry_after = max(1, math.ceil((exp - now).total_seconds()))
                return _StaticExecute(FakeResponse(data=[{"allowed": False, "current_count": cnt, "retry_after_seconds": retry_after}]))
            return _StaticExecute(FakeResponse(data=[{"allowed": True, "current_count": cnt, "retry_after_seconds": 0}]))

        if existing is None:
            exp = now + timedelta(seconds=window_seconds)
            existing = {
                "bucket_key": bucket_key,
                "scope": scope,
                "attempt_count": 1,
                "window_start": now.isoformat(),
                "expires_at": exp.isoformat(),
                "updated_at": now.isoformat(),
            }
            self.tables["rate_limits"].append(existing)
        else:
            exp = _parse_dt(existing.get("expires_at")) or now
            if exp <= now:
                exp = now + timedelta(seconds=window_seconds)
                existing["attempt_count"] = 1
                existing["window_start"] = now.isoformat()
                existing["expires_at"] = exp.isoformat()
            else:
                existing["attempt_count"] = min(int(existing["attempt_count"]) + 1, max_attempts + 1)
            existing["scope"] = scope
            existing["updated_at"] = now.isoformat()

        cnt = int(existing["attempt_count"])
        exp = _parse_dt(existing["expires_at"]) or now
        if cnt > max_attempts:
            retry_after = max(1, math.ceil((exp - now).total_seconds()))
            return _StaticExecute(FakeResponse(data=[{"allowed": False, "current_count": cnt, "retry_after_seconds": retry_after}]))
        return _StaticExecute(FakeResponse(data=[{"allowed": True, "current_count": cnt, "retry_after_seconds": 0}]))

    def _rpc_reset_rate_limit(self, params: Dict[str, Any]):
        bucket_key = str(params["p_bucket_key"])
        self.tables["rate_limits"] = [
            r for r in self.tables["rate_limits"] if r["bucket_key"] != bucket_key
        ]
        return _StaticExecute(FakeResponse(data=[]))

    def _rpc_cleanup_expired_rate_limits(self):
        now = self.now_fn()
        before = len(self.tables["rate_limits"])
        self.tables["rate_limits"] = [
            r for r in self.tables["rate_limits"]
            if (_parse_dt(r.get("expires_at")) or now) >= now
        ]
        return _StaticExecute(FakeResponse(data=[before - len(self.tables["rate_limits"])]))

    def _rpc_reserve_document_upload(self, params: Dict[str, Any]):
        now = self.now_fn()
        user_id = int(params["p_user_id"])
        stale_seconds = max(1, int(params.get("p_stale_seconds") or 300))

        existing = next((d for d in self.tables["documents"] if d["user_id"] == user_id), None)
        stale_path = None
        if existing is not None:
            created_at = _parse_dt(existing.get("created_at")) or now
            if (
                existing.get("status") == "Uploading"
                and existing.get("delete_requested_at") is None
                and created_at <= now - timedelta(seconds=stale_seconds)
            ):
                stale_path = existing.get("storage_path")
                self.tables["documents"] = [d for d in self.tables["documents"] if d["id"] != existing["id"]]
            else:
                return _StaticExecute(FakeResponse(data=[{
                    "conflict": True,
                    "document_id": existing["id"],
                    "stale_storage_path": None,
                }]))

        doc_id = self._next_id("documents")
        row = {
            "id": doc_id,
            "user_id": user_id,
            "filename": params["p_filename"],
            "original_filename": params["p_original_filename"],
            "storage_path": params["p_storage_path"],
            "status": "Uploading",
            "error_message": None,
            "file_size": int(params["p_file_size"]),
            "total_chunks": 0,
            "indexed_chunks": 0,
            "page_count": 0,
            "upload_token_expires_at": params.get("p_upload_token_expires_at"),
            "processing_started_at": None,
            "processing_owner": None,
            "delete_requested_at": None,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        self.tables["documents"].append(row)
        return _StaticExecute(FakeResponse(data=[{
            "conflict": False,
            "document_id": doc_id,
            "stale_storage_path": stale_path,
        }]))

    def _rpc_claim_document_processing(self, params: Dict[str, Any]):
        now = self.now_fn()
        user_id = int(params["p_user_id"])
        filename = params["p_filename"]
        expected = list(params["p_expected_statuses"])
        new_status = params["p_new_status"]
        lease_owner = params["p_lease_owner"]
        lease_seconds = max(1, int(params.get("p_lease_seconds") or 180))

        doc = next(
            (d for d in self.tables["documents"] if d["user_id"] == user_id and d["filename"] == filename),
            None,
        )
        if not doc:
            return _StaticExecute(FakeResponse(data=[{"claimed": False, "reason": "not_found", "document_id": None}]))

        if doc.get("status") == "Deleting" or doc.get("delete_requested_at") is not None:
            return _StaticExecute(FakeResponse(data=[{"claimed": False, "reason": "deleting", "document_id": doc["id"]}]))

        if doc.get("status") == "Indexed":
            return _StaticExecute(FakeResponse(data=[{"claimed": False, "reason": "already_indexed", "document_id": doc["id"]}]))

        started_at = _parse_dt(doc.get("processing_started_at"))
        owner = doc.get("processing_owner")
        if (
            started_at is not None
            and started_at > now - timedelta(seconds=lease_seconds)
            and owner is not None
            and owner != lease_owner
        ):
            return _StaticExecute(FakeResponse(data=[{"claimed": False, "reason": "in_progress", "document_id": doc["id"]}]))

        if doc.get("status") not in expected:
            return _StaticExecute(FakeResponse(data=[{"claimed": False, "reason": "invalid_status", "document_id": doc["id"]}]))

        doc["status"] = new_status
        doc["error_message"] = None
        doc["processing_started_at"] = now.isoformat()
        doc["processing_owner"] = lease_owner
        doc["updated_at"] = now.isoformat()
        return _StaticExecute(FakeResponse(data=[{"claimed": True, "reason": "claimed", "document_id": doc["id"]}]))

    def _rpc_finish_document_step(self, params: Dict[str, Any]):
        now = self.now_fn()
        user_id = int(params["p_user_id"])
        doc_id = int(params["p_document_id"])
        lease_owner = params.get("p_lease_owner")

        doc = next(
            (d for d in self.tables["documents"] if d["id"] == doc_id and d["user_id"] == user_id),
            None,
        )
        if not doc or doc.get("status") == "Deleting" or doc.get("delete_requested_at") is not None:
            return _StaticExecute(FakeResponse(data=[{"updated": False}]))

        if lease_owner is not None and doc.get("processing_owner") is not None and doc.get("processing_owner") != lease_owner:
            return _StaticExecute(FakeResponse(data=[{"updated": False}]))

        doc["status"] = params["p_status"]
        doc["error_message"] = params.get("p_error_message")
        for col, key in (
            ("file_size", "p_file_size"),
            ("total_chunks", "p_total_chunks"),
            ("indexed_chunks", "p_indexed_chunks"),
            ("page_count", "p_page_count"),
        ):
            if params.get(key) is not None:
                doc[col] = int(params[key])
        doc["processing_started_at"] = None
        doc["processing_owner"] = None
        doc["updated_at"] = now.isoformat()
        return _StaticExecute(FakeResponse(data=[{"updated": True}]))

    def _rpc_mark_document_deleting(self, params: Dict[str, Any]):
        now = self.now_fn()
        user_id = int(params["p_user_id"])
        filename = params["p_filename"]
        doc = next(
            (d for d in self.tables["documents"] if d["user_id"] == user_id and d["filename"] == filename),
            None,
        )
        if not doc:
            return _StaticExecute(FakeResponse(data=[]))
        doc["status"] = "Deleting"
        doc["delete_requested_at"] = doc.get("delete_requested_at") or now.isoformat()
        doc["processing_started_at"] = None
        doc["processing_owner"] = None
        doc["updated_at"] = now.isoformat()
        return _StaticExecute(FakeResponse(data=[{"document_id": doc["id"]}]))

    def _rpc_finalize_document_deletion(self, params: Dict[str, Any]):
        user_id = int(params["p_user_id"])
        doc_id = int(params["p_document_id"])
        self.tables["document_chunks"] = [c for c in self.tables["document_chunks"] if c["document_id"] != doc_id]
        self.tables["context"] = [c for c in self.tables["context"] if c["user_id"] != user_id]
        self.tables["sources"] = [s for s in self.tables["sources"] if s["user_id"] != user_id]
        before = len(self.tables["documents"])
        self.tables["documents"] = [
            d for d in self.tables["documents"] if not (d["id"] == doc_id and d["user_id"] == user_id)
        ]
        return _StaticExecute(FakeResponse(data=[{"deleted": len(self.tables["documents"]) < before}]))

    def _rpc_match_document_chunks(self, params: Dict[str, Any]):
        user_id = int(params["p_user_id"])
        q_emb = params["p_query_embedding"]
        match_count = int(params.get("p_match_count", 10))

        indexed_docs = {
            d["id"]: d
            for d in self.tables["documents"]
            if d["user_id"] == user_id
            and d["status"] == "Indexed"
            and d.get("delete_requested_at") is None
        }

        matches = []
        for chunk in self.tables["document_chunks"]:
            doc = indexed_docs.get(chunk["document_id"])
            if not doc or chunk.get("embedding") is None:
                continue
            dist = _cosine_distance(q_emb, chunk["embedding"])
            matches.append({
                "id": chunk["id"],
                "document_id": chunk["document_id"],
                "chunk_index": chunk["chunk_index"],
                "content": chunk["content"],
                "page_number": chunk["page_number"],
                "filename": doc["filename"],
                "original_filename": doc["original_filename"],
                "distance": dist,
            })

        matches.sort(key=lambda m: m["distance"])
        return _StaticExecute(FakeResponse(data=matches[:match_count]))


class _StaticExecute:
    def __init__(self, response: FakeResponse):
        self._response = response

    def execute(self) -> FakeResponse:
        return self._response
