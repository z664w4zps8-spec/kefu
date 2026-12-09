"""发布给客服使用的吉客云资料版本，以及待发布的本地文档改动。"""

from __future__ import annotations

import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from jackyun_rag import JackyunKnowledge


BASE_VERSION = "v1"
VISIBILITY = {"public", "case", "case_qa", "channel_limited", "reference_only", "public_contact_pii"}


class KnowledgeLibrary:
    def __init__(self, state_path: Path, model_dir: Path | None = None):
        self.engine = JackyunKnowledge(state_dir=state_path / "engine", model_dir=model_dir)
        self.state_path = state_path
        self.state_path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.state_file = state_path / "library.json"

    def _read(self) -> dict:
        if not self.state_file.exists():
            return {
                "active": {"version": BASE_VERSION, "changes": {}},
                "previous": None,
                "draft": {},
            }
        with self.state_file.open(encoding="utf-8") as state:
            return json.load(state)

    @contextmanager
    def _edit(self):
        with (self.state_path / "library.lock").open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = self._read()
            yield state
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.state_path, delete=False,
            ) as temporary:
                path = Path(temporary.name)
                try:
                    json.dump(state, temporary, ensure_ascii=False)
                    temporary.flush()
                    os.fsync(temporary.fileno())
                    path.replace(self.state_file)
                finally:
                    path.unlink(missing_ok=True)

    @staticmethod
    def _status(state: dict) -> dict:
        previous = state["previous"]
        return {
            "version": state["active"]["version"],
            "previous_version": previous["version"] if previous else None,
            "pending": len(state["draft"]),
        }

    def status(self) -> dict:
        return self._status(self._read())

    def health(self) -> dict:
        return {**self.engine.health(), **self.status()}

    @staticmethod
    def _view_inputs(active: dict) -> dict:
        changes = active["changes"]
        return {
            "additions": [doc for doc in changes.values() if doc is not None],
            "removed_ids": set(changes),
            "version": active["version"],
        }

    def ask(self, question, history, *, tenant="default", role="reader"):
        active = self._read()["active"]
        return self.engine.ask(question, history, tenant=tenant, role=role, **self._view_inputs(active))

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        active = self._read()["active"]
        return self.engine.search(query, top_k=top_k, **self._view_inputs(active))

    def rebuild(self) -> dict:
        active = self._read()["active"]
        count = self.engine.prepare(**self._view_inputs(active))
        return {"status": "ready", "document_count": count, "version": active["version"]}

    def _documents(self, state: dict) -> dict[str, dict]:
        docs = {doc["id"]: doc for doc in self.engine.base_documents()}
        for doc_id, doc in state["active"]["changes"].items():
            if doc is None:
                docs.pop(doc_id, None)
            else:
                docs[doc_id] = doc
        return docs

    def list_documents(self, limit: int, offset: int) -> tuple[list[dict], int]:
        state = self._read()
        docs = self._documents(state)
        drafts = {}
        for doc_id, draft in state["draft"].items():
            if draft is None:
                if doc_id not in docs:
                    continue
                draft = docs[doc_id]
            drafts[doc_id] = {
                **draft,
                "metadata": {
                    **draft.get("metadata", {}),
                    "pending": True,
                    "pending_delete": state["draft"][doc_id] is None,
                },
            }
        rows = [*drafts.values(), *(doc for key, doc in docs.items() if key not in drafts)]
        return rows[offset:offset + limit], len(rows)

    @staticmethod
    def _document(doc_id: str, content: str, source: str, metadata: dict | None) -> dict:
        # Uploaded knowledge is visible to customers only after admin publication.
        meta = metadata or {}
        title = str(meta.get("title") or source or "客服补充资料")[:250]
        version_label = str(meta.get("version_label") or "")[:100]
        visibility = str(meta.get("visibility") or "public")
        if visibility not in VISIBILITY:
            raise ValueError("知识可见范围无效")
        return {
            "id": doc_id,
            "content": content,
            "source": source or title,
            "metadata": {
                "title": title,
                "version_label": version_label,
                "visibility": visibility,
                "category": str(meta.get("category") or "产品与选型")[:100],
            },
        }

    def stage_documents(self, chunks: list[str], source: str, metadata: dict | None) -> list[str]:
        ids = [f"local-{uuid4().hex}" for _ in chunks]
        with self._edit() as state:
            for doc_id, content in zip(ids, chunks, strict=True):
                state["draft"][doc_id] = self._document(doc_id, content, source, metadata)
        return ids

    def stage_update(self, doc_id: str, content, source, metadata) -> bool:
        with self._edit() as state:
            current = state["draft"].get(doc_id, self._documents(state).get(doc_id))
            if current is None:
                return False
            state["draft"][doc_id] = self._document(
                doc_id,
                current["content"] if content is None else content,
                current["source"] if source is None else source,
                {**current.get("metadata", {}), **(metadata or {})},
            )
        return True

    def stage_delete(self, doc_id: str) -> bool:
        with self._edit() as state:
            docs = self._documents(state)
            if doc_id not in docs:
                return state["draft"].pop(doc_id, None) is not None
            state["draft"][doc_id] = None
        return True

    def publish(self) -> dict:
        with self._edit() as state:
            if not state["draft"]:
                raise ValueError("没有待发布的资料")
            state["previous"] = state["active"]
            state["active"] = {
                "version": f"{BASE_VERSION}-{uuid4().hex[:12]}",
                "changes": {**state["previous"]["changes"], **state["draft"]},
            }
            if not self.engine.prepare(**self._view_inputs(state["active"])):
                raise ValueError("发布后的知识库不能为空")
            state["draft"] = {}
            return self._status(state)

    def rollback(self) -> dict:
        with self._edit() as state:
            if state["draft"]:
                raise ValueError("请发布或撤销草稿后再回滚")
            if state["previous"] is None:
                raise ValueError("没有可回滚的版本")
            self.engine.prepare(**self._view_inputs(state["previous"]))
            state["active"], state["previous"] = state["previous"], state["active"]
            return self._status(state)

    def discard(self) -> dict:
        with self._edit() as state:
            state["draft"] = {}
            return self._status(state)
