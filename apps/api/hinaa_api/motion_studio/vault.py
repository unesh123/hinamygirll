"""Strictly opt-in, path-confined local stock media indexer (`MediaVault`).

Security and scope guarantees:
- Configured roots default to empty `()`: zero filesystem directories are scanned automatically.
- `index_roots()` resolves symlinks and rejects any path escaping its declared root.
- Stores clean dimensions, duration, SHA-256, orientation, and tags in SQLite for fast search
  and workspace staging into `MotionLayer` `image`/`video`/`audio` inputs.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Sequence

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

MEDIA_EXTENSIONS: dict[str, Literal["image", "video", "audio"]] = {
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".mp4": "video",
    ".webm": "video",
    ".wav": "audio",
    ".mp3": "audio",
}


class VaultAsset(BaseModel):
    """Indexed metadata row describing one explicitly permitted local media asset."""

    model_config = ConfigDict(extra="forbid")

    asset_id: str
    root_label: str
    rel_path: str
    abs_path: str
    filename: str
    media_type: Literal["image", "video", "audio"]
    extension: str
    width: int | None = None
    height: int | None = None
    orientation: Literal["portrait", "landscape", "square", "audio"] = "audio"
    duration_seconds: float | None = None
    size_bytes: int
    sha256: str
    tags: list[str] = Field(default_factory=list)
    source_license: str = "local_user_provided"
    indexed_at: str


def _classify_orientation(width: int | None, height: int | None) -> Literal["portrait", "landscape", "square", "audio"]:
    if not width or not height:
        return "audio"
    if height > width:
        return "portrait"
    if width > height:
        return "landscape"
    return "square"


def _probe_av_metadata(file_path: Path) -> tuple[int | None, int | None, float | None]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None, None, None
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(file_path)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode != 0:
            return None, None, None
        parsed = json.loads(proc.stdout or "{}")
        streams = parsed.get("streams") or []
        v = next((s for s in streams if s.get("codec_type") == "video"), None)
        w = int(v["width"]) if v and v.get("width") else None
        h = int(v["height"]) if v and v.get("height") else None
        dur_raw = parsed.get("format", {}).get("duration")
        dur = round(float(dur_raw), 3) if dur_raw is not None else None
        return w, h, dur
    except Exception:
        return None, None, None


class MediaVault:
    """Opt-in SQLite index over explicitly approved local media folders."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            from ..runtime_paths import project_root

            self.db_path = project_root() / "apps" / "api" / "data" / "motion_vault.db"
        else:
            self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._configured_roots: tuple[Path, ...] = ()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vault_assets (
                    asset_id TEXT PRIMARY KEY,
                    root_label TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    abs_path TEXT NOT NULL UNIQUE,
                    filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    extension TEXT NOT NULL,
                    width INTEGER,
                    height INTEGER,
                    orientation TEXT NOT NULL,
                    duration_seconds REAL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    source_license TEXT NOT NULL,
                    indexed_at TEXT NOT NULL
                )
                """
            )

    @property
    def configured_roots(self) -> tuple[str, ...]:
        return tuple(str(r) for r in self._configured_roots)

    def index_roots(
        self,
        roots: Sequence[str | Path],
        *,
        source_license: str = "local_user_provided",
        max_files_per_root: int = 5000,
    ) -> dict[str, Any]:
        """Index explicitly provided directories without traversing symlinks outside each root."""
        resolved_roots: list[Path] = []
        for r in roots:
            p = Path(r).resolve()
            if not p.is_dir():
                raise ValueError(f"Stock root directory does not exist: {r}")
            resolved_roots.append(p)
        self._configured_roots = tuple(resolved_roots)

        indexed = 0
        skipped = 0
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for root in resolved_roots:
                count_in_root = 0
                for candidate in root.rglob("*"):
                    if count_in_root >= max_files_per_root:
                        break
                    try:
                        resolved_file = candidate.resolve(strict=True)
                    except OSError:
                        skipped += 1
                        continue
                    if resolved_file != root and root not in resolved_file.parents:
                        skipped += 1
                        continue
                    if not resolved_file.is_file():
                        continue
                    ext = resolved_file.suffix.lower()
                    media_type = MEDIA_EXTENSIONS.get(ext)
                    if not media_type:
                        continue

                    count_in_root += 1
                    stat = resolved_file.stat()
                    digest = hashlib.sha256(resolved_file.read_bytes()).hexdigest()
                    width: int | None = None
                    height: int | None = None
                    duration_s: float | None = None
                    if media_type == "image":
                        try:
                            with Image.open(resolved_file) as im:
                                width, height = im.size
                        except Exception:
                            skipped += 1
                            continue
                    else:
                        width, height, duration_s = _probe_av_metadata(resolved_file)

                    orientation = _classify_orientation(width, height)
                    rel = resolved_file.relative_to(root)
                    parts_tags = [p.lower().replace("_", " ") for p in rel.parts[:-1] if p]
                    stem_tags = [w.lower() for w in resolved_file.stem.replace("-", "_").split("_") if len(w) >= 2]
                    tags = sorted(set(parts_tags + stem_tags + [media_type, orientation]))
                    asset_id = f"vault_{hashlib.sha256(str(resolved_file).encode('utf-8')).hexdigest()[:12]}"

                    conn.execute(
                        """
                        INSERT INTO vault_assets (
                            asset_id, root_label, rel_path, abs_path, filename, media_type, extension,
                            width, height, orientation, duration_seconds, size_bytes, sha256,
                            tags_json, source_license, indexed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(asset_id) DO UPDATE SET
                            size_bytes=excluded.size_bytes,
                            sha256=excluded.sha256,
                            width=excluded.width,
                            height=excluded.height,
                            orientation=excluded.orientation,
                            duration_seconds=excluded.duration_seconds,
                            tags_json=excluded.tags_json,
                            source_license=excluded.source_license,
                            indexed_at=excluded.indexed_at
                        """,
                        (
                            asset_id,
                            root.name,
                            rel.as_posix(),
                            str(resolved_file),
                            resolved_file.name,
                            media_type,
                            ext,
                            width,
                            height,
                            orientation,
                            duration_s,
                            stat.st_size,
                            digest,
                            json.dumps(tags),
                            source_license,
                            now_iso,
                        ),
                    )
                    indexed += 1
        return {
            "roots_configured": self.configured_roots,
            "indexed": indexed,
            "skipped": skipped,
        }

    def search(
        self,
        query: str = "",
        *,
        media_type: Literal["image", "video", "audio"] | None = None,
        orientation: Literal["portrait", "landscape", "square", "audio"] | None = None,
        limit: int = 24,
    ) -> list[VaultAsset]:
        clauses: list[str] = []
        params: list[Any] = []
        if media_type:
            clauses.append("media_type = ?")
            params.append(media_type)
        if orientation:
            clauses.append("orientation = ?")
            params.append(orientation)
        if query.strip():
            tokens = [t.strip().lower() for t in query.split() if t.strip()]
            for tok in tokens[:5]:
                clauses.append("(LOWER(filename) LIKE ? OR LOWER(tags_json) LIKE ?)")
                like = f"%{tok}%"
                params.extend([like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM vault_assets {where} ORDER BY indexed_at DESC, filename ASC LIMIT ?"
        params.append(max(1, min(100, int(limit))))
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [
            VaultAsset(
                asset_id=r["asset_id"],
                root_label=r["root_label"],
                rel_path=r["rel_path"],
                abs_path=r["abs_path"],
                filename=r["filename"],
                media_type=r["media_type"],
                extension=r["extension"],
                width=r["width"],
                height=r["height"],
                orientation=r["orientation"],
                duration_seconds=r["duration_seconds"],
                size_bytes=r["size_bytes"],
                sha256=r["sha256"],
                tags=json.loads(r["tags_json"]),
                source_license=r["source_license"],
                indexed_at=r["indexed_at"],
            )
            for r in rows
        ]

    def get_asset(self, asset_id: str) -> VaultAsset | None:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            r = conn.execute("SELECT * FROM vault_assets WHERE asset_id = ?", (asset_id,)).fetchone()
        if not r:
            return None
        return VaultAsset(
            asset_id=r["asset_id"],
            root_label=r["root_label"],
            rel_path=r["rel_path"],
            abs_path=r["abs_path"],
            filename=r["filename"],
            media_type=r["media_type"],
            extension=r["extension"],
            width=r["width"],
            height=r["height"],
            orientation=r["orientation"],
            duration_seconds=r["duration_seconds"],
            size_bytes=r["size_bytes"],
            sha256=r["sha256"],
            tags=json.loads(r["tags_json"]),
            source_license=r["source_license"],
            indexed_at=r["indexed_at"],
        )

    def stage_into_workspace(self, asset_id: str, workspace_root: Path, subdir: str = "vault-media") -> str:
        """Copy an indexed asset safely inside `workspace_root/subdir/` and return relative path."""
        asset = self.get_asset(asset_id)
        if asset is None:
            raise ValueError(f"Vault asset not found: {asset_id}")
        src = Path(asset.abs_path).resolve()
        if not src.is_file():
            raise ValueError(f"Indexed source file missing on disk: {asset.rel_path}")
        if self._configured_roots and not any(
            src == root or root in src.parents for root in self._configured_roots
        ):
            raise ValueError("Source asset falls outside currently approved vault roots")
        ws = workspace_root.resolve()
        dest_dir = (ws / subdir).resolve()
        if dest_dir != ws and ws not in dest_dir.parents:
            raise ValueError("Staging directory escapes workspace")
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = (dest_dir / f"{asset.asset_id}_{src.name}").resolve()
        if ws not in dest_file.parents:
            raise ValueError("Staged file escapes workspace")
        shutil.copy2(src, dest_file)
        return dest_file.relative_to(ws).as_posix()


_VAULT_SINGLETON: MediaVault | None = None


def get_media_vault() -> MediaVault:
    """Return process-wide opt-in MediaVault (starts with zero scanned roots)."""
    global _VAULT_SINGLETON
    if _VAULT_SINGLETON is None:
        _VAULT_SINGLETON = MediaVault()
    return _VAULT_SINGLETON
