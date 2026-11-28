"""Workspace Continuity Store (Phases 41-58).

Persists active repository directories, virtual environments, detected local
toolchains, async background job history, and generated artifact manifests under
`.hina/workspace_state.json` so multi-turn workflows keep state cleanly across
topic switches.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("hinaa.cognitive.workspace_continuity")


class WorkspaceContinuityStore:
    """Thread-safe disk-backed continuity store inside workspace_root/.hina/."""

    def __init__(self, workspace_root: str | Path = ".") -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.state_path = self.workspace_root / ".hina" / "workspace_state.json"
        self._lock = threading.RLock()
        self._state: dict[str, Any] = self._load_locked()

    def _default_state(self) -> dict[str, Any]:
        return {
            "version": 1,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "toolchains": {},
            "sessions": {},
        }

    def _load_locked(self) -> dict[str, Any]:
        if self.state_path.is_file():
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    raw.setdefault("version", 1)
                    raw.setdefault("toolchains", {})
                    raw.setdefault("sessions", {})
                    return raw
            except Exception as exc:
                logger.warning("Failed to parse workspace_state.json, resetting: %s", exc)
        return self._default_state()

    def _save_locked(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._state["updated_at"] = datetime.now(timezone.utc).isoformat()
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.state_path)

    def _ensure_session_locked(self, session_id: str) -> dict[str, Any]:
        sid = (session_id or "default").strip() or "default"
        sessions = self._state.setdefault("sessions", {})
        if sid not in sessions or not isinstance(sessions[sid], dict):
            sessions[sid] = {
                "active_repo_dir": "",
                "venv_python": "",
                "last_topic": "",
                "active_urls": {},
                "recent_jobs": [],
                "recent_artifacts": [],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        return sessions[sid]

    def get_state(self, session_id: str = "default") -> dict[str, Any]:
        with self._lock:
            self._state = self._load_locked()
            sess = dict(self._ensure_session_locked(session_id))
            return {
                "workspace_root": str(self.workspace_root),
                "updated_at": self._state.get("updated_at"),
                "toolchains": dict(self._state.get("toolchains", {})),
                "session": sess,
            }

    def update_toolchains(self, toolchains: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._state = self._load_locked()
            existing = self._state.setdefault("toolchains", {})
            existing.update(toolchains)
            self._save_locked()
            return dict(existing)

    def update_session_context(
        self,
        session_id: str = "default",
        *,
        active_repo_dir: str | None = None,
        venv_python: str | None = None,
        last_topic: str | None = None,
        active_urls: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._state = self._load_locked()
            sess = self._ensure_session_locked(session_id)
            if active_repo_dir is not None:
                sess["active_repo_dir"] = active_repo_dir
            if venv_python is not None:
                sess["venv_python"] = venv_python
            if last_topic is not None:
                sess["last_topic"] = last_topic
            if active_urls:
                urls = sess.setdefault("active_urls", {})
                urls.update({str(k): str(v) for k, v in active_urls.items() if v})
            sess["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save_locked()
            return dict(sess)

    def record_job(
        self,
        session_id: str = "default",
        *,
        job_id: str,
        tool_name: str,
        target: str,
        status: str,
        summary: str = "",
    ) -> None:
        with self._lock:
            self._state = self._load_locked()
            sess = self._ensure_session_locked(session_id)
            jobs = list(sess.get("recent_jobs", []))
            jobs = [j for j in jobs if j.get("job_id") != job_id]
            jobs.insert(
                0,
                {
                    "job_id": job_id,
                    "tool_name": tool_name,
                    "target": target,
                    "status": status,
                    "summary": summary[:300],
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
            )
            sess["recent_jobs"] = jobs[:25]
            sess["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save_locked()

    def record_artifact(
        self,
        session_id: str = "default",
        *,
        path: str,
        kind: str,
        label: str,
        topic: str = "",
    ) -> None:
        with self._lock:
            self._state = self._load_locked()
            sess = self._ensure_session_locked(session_id)
            arts = list(sess.get("recent_artifacts", []))
            arts = [a for a in arts if a.get("path") != path]
            arts.insert(
                0,
                {
                    "path": path,
                    "kind": kind,
                    "label": label,
                    "topic": topic,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
            )
            sess["recent_artifacts"] = arts[:30]
            if topic:
                sess["last_topic"] = topic
            sess["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save_locked()

    def format_continuity_summary(self, session_id: str = "default") -> str:
        state = self.get_state(session_id)
        sess = state["session"]
        lines = [f"Workspace root: {state['workspace_root']}"]
        if sess.get("active_repo_dir"):
            lines.append(f"Active repo dir: {sess['active_repo_dir']}")
        if sess.get("venv_python"):
            lines.append(f"Active venv Python: {sess['venv_python']}")
        if sess.get("last_topic"):
            lines.append(f"Last topic: {sess['last_topic']}")
        if sess.get("active_urls"):
            lines.append(f"Active local URLs: {json.dumps(sess['active_urls'])}")
        if sess.get("recent_artifacts"):
            top_arts = ", ".join(a["path"] for a in sess["recent_artifacts"][:5])
            lines.append(f"Recent artifacts: {top_arts}")
        return "\n".join(lines)


_STORE_CACHE: dict[str, WorkspaceContinuityStore] = {}
_CACHE_LOCK = threading.Lock()


def get_workspace_continuity_store(workspace_root: str | Path = ".") -> WorkspaceContinuityStore:
    key = str(Path(workspace_root).resolve())
    with _CACHE_LOCK:
        store = _STORE_CACHE.get(key)
        if store is None:
            store = WorkspaceContinuityStore(key)
            _STORE_CACHE[key] = store
        return store
