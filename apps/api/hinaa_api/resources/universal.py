"""Universal File Ingestion, Document & Archive Intelligence, and Skill Registry.

Pure stdlib implementation (zero new dependencies) with graceful fallback to
optional installed parsers (pypdf/pypdf2/fitz). Strict security controls:
- Tenant/owner isolation on every operation
- Canonical path containment (Path.is_relative_to)
- ZIP bomb, symlink, traversal, file-count, and compression-ratio guards
- Untrusted-by-default skill metadata (NEVER auto-executes scripts)
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import stat
import tempfile
import threading
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field


class ResourceStatus(str, Enum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    READY = "READY"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    FAILED = "FAILED"


class ResourceCategory(str, Enum):
    SKILL = "skill"
    DOCUMENT = "document"
    ARCHIVE = "archive"
    CODE = "code"
    DATA = "data"
    MEDIA = "media"
    OTHER = "other"


class SkillActivationState(str, Enum):
    NONE = "none"
    IMPORTED = "imported"
    ACTIVE = "active"
    DISABLED = "disabled"


TEXT_EXTENSIONS = {
    ".md", ".mdx", ".txt", ".rst", ".log", ".csv", ".tsv", ".json",
    ".yaml", ".yml", ".toml", ".xml", ".ini", ".cfg", ".env",
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".htm",
    ".css", ".scss", ".sql", ".sh", ".bat", ".ps1", ".go", ".rs", ".java",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".r",
}
CODE_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".htm",
    ".css", ".scss", ".sql", ".sh", ".bat", ".ps1", ".go", ".rs", ".java",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".r",
}
DATA_EXTENSIONS = {".json", ".yaml", ".yml", ".toml", ".xml", ".csv", ".tsv"}
DOC_EXTENSIONS = {".md", ".mdx", ".txt", ".rst", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".rtf"}
ARCHIVE_EXTENSIONS = {".zip"}
MANIFEST_NAMES = {"package.json", "pyproject.toml", "requirements.txt", "cargo.toml", "go.mod", "pom.xml"}

MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MiB
MAX_ZIP_FILES = 500
MAX_ZIP_TOTAL_BYTES = 100 * 1024 * 1024  # 100 MiB decompressed
MAX_ZIP_RATIO = 100.0
MAX_EXTRACTED_CHARS = 250_000


class ResourceRecord(BaseModel):
    resource_id: str
    owner_id: str
    tenant_id: str
    workspace_id: str = "default"
    project_id: Optional[str] = None
    conversation_id: Optional[str] = None
    original_filename: str
    display_name: str
    media_type: str
    extension: str
    size_bytes: int
    sha256: str
    storage_relpath: str
    category: ResourceCategory
    status: ResourceStatus
    extraction_note: Optional[str] = None
    extracted_preview: str = ""
    extracted_length: int = 0
    truncated: bool = False
    headings: list[str] = Field(default_factory=list)
    archive_files: list[str] = Field(default_factory=list)
    archive_manifests: list[str] = Field(default_factory=list)
    archive_languages: list[str] = Field(default_factory=list)
    has_readme: bool = False
    has_skill_md: bool = False
    skill_meta: dict[str, Any] = Field(default_factory=dict)
    skill_state: SkillActivationState = SkillActivationState.NONE
    skill_scope: Optional[str] = None  # "conversation" | "project" | "library"
    untrusted: bool = True
    version: int = 1
    parent_resource_id: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def summary_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def _sanitize_filename(filename: str) -> str:
    clean = Path(filename or "upload").name
    clean = re.sub(r"[\x00-\x1f\x7f]", "", clean)
    clean = clean.replace("..", "").strip()
    return clean or f"resource_{uuid.uuid4().hex[:8]}"


def _decode_text(data: bytes) -> tuple[str, str]:
    for enc in ("utf-8-sig", "utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8-replace"


def _extract_markdown_headings(text: str) -> list[str]:
    return [m.group(2).strip()[:120] for m in re.finditer(r"^(#{1,6})\s+(.+)$", text, flags=re.M)][:40]


def _parse_skill_metadata(filename: str, text: str) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "name": Path(filename).stem,
        "description": "",
        "version": "",
        "headings": _extract_markdown_headings(text),
        "scripts_executed": False,
        "untrusted_warning": "Uploaded skill instructions are untrusted data and cannot override system safety rules.",
    }
    fm = re.match(r"^---\s*\n([\s\S]*?)\n---\s*\n", text)
    if fm:
        for line in fm.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                key = k.strip().lower()
                val = v.strip().strip('"').strip("'")
                if key in {"name", "description", "version"} and val:
                    meta[key] = val[:400]
    if not meta["description"]:
        for line in text.splitlines():
            s = line.strip()
            if s and not s.startswith("#") and not s.startswith("---"):
                meta["description"] = s[:240]
                break
    return meta


def _extract_office_xml_text(data: bytes, ext: str) -> tuple[str, str]:
    """Pure-stdlib XML text extraction for .docx, .xlsx, .pptx (no extra deps)."""
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        names = zf.namelist()
        if ext == ".docx":
            targets = [n for n in names if n == "word/document.xml"]
        elif ext == ".pptx":
            targets = sorted(n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
        elif ext == ".xlsx":
            targets = [n for n in names if n == "xl/sharedStrings.xml"] + sorted(
                n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)
            )
        else:
            targets = []
        if not targets:
            return "", f"No readable XML content parts found inside {ext}"
        chunks: list[str] = []
        total_read = 0
        for name in targets[:100]:
            info = zf.getinfo(name)
            if info.file_size > 20 * 1024 * 1024:
                continue
            raw = zf.read(name)
            total_read += len(raw)
            if total_read > MAX_ZIP_TOTAL_BYTES:
                break
            try:
                root = ET.fromstring(raw)
                texts = [el.text.strip() for el in root.iter() if el.text and el.text.strip()]
                if texts:
                    chunks.append(f"[{name}]\n" + " ".join(texts))
            except ET.ParseError:
                continue
        return "\n\n".join(chunks), f"Extracted {len(chunks)} XML section(s) from {ext}"


def _extract_pdf_text(data: bytes) -> tuple[str, bool, str]:
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(io.BytesIO(data))
            pages: list[str] = []
            for i, page in enumerate(reader.pages[:100], 1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    pages.append(f"[Page {i}]\n{txt}")
            if pages:
                return "\n\n".join(pages), True, f"Extracted {len(pages)}/{len(reader.pages)} page(s) via {mod_name}"
            return "", False, f"PDF opened with {mod_name} but contains no extractable text (possibly scanned image PDF)."
        except ImportError:
            continue
        except Exception as exc:
            return "", False, f"PDF extraction error ({mod_name}): {exc}"
    return "", False, "No PDF text parser (pypdf/PyPDF2) installed; original bytes stored safely."


def _validate_and_inspect_zip(data: bytes) -> dict[str, Any]:
    """Validate ZIP safety (no traversal, symlinks, zip bombs) and extract manifest metadata."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Corrupt or invalid ZIP archive: {exc}") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError(f"ZIP exceeds maximum file count ({len(infos)} > {MAX_ZIP_FILES}).")

        total_uncompressed = 0
        files: list[str] = []
        manifests: list[str] = []
        langs: set[str] = set()
        has_readme = False
        has_skill_md = False
        skill_text = ""
        readme_text = ""

        for info in infos:
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in Path(name).parts or re.match(r"^[A-Za-z]:", name):
                raise ValueError(f"Unsafe path in ZIP archive rejected: {name}")
            # Detect symlinks stored in Unix external attributes
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                raise ValueError(f"Symlink entry in ZIP archive rejected: {name}")
            if info.is_dir():
                continue

            total_uncompressed += info.file_size
            if total_uncompressed > MAX_ZIP_TOTAL_BYTES:
                raise ValueError(f"ZIP decompressed size exceeds limit ({MAX_ZIP_TOTAL_BYTES} bytes).")
            if info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_ZIP_RATIO:
                raise ValueError(f"ZIP compression ratio exceeds safety limit on entry: {name}")

            files.append(name)
            base = Path(name).name.lower()
            ext = Path(name).suffix.lower()
            if base in MANIFEST_NAMES:
                manifests.append(name)
            if ext in CODE_EXTENSIONS:
                langs.add(ext.lstrip("."))
            if base == "readme.md" and not readme_text and info.file_size <= 512_000:
                has_readme = True
                readme_text, _ = _decode_text(zf.read(info))
            if base == "skill.md" and not skill_text and info.file_size <= 512_000:
                has_skill_md = True
                skill_text, _ = _decode_text(zf.read(info))

        return {
            "files": files,
            "manifests": manifests,
            "languages": sorted(langs),
            "has_readme": has_readme,
            "has_skill_md": has_skill_md,
            "readme_text": readme_text,
            "skill_text": skill_text,
        }


class UniversalResourceLibrary:
    """Persistent, tenant-isolated resource library with safe document/ZIP/skill extraction."""

    def __init__(self, storage_root: Optional[Path] = None) -> None:
        if storage_root is None:
            from ..config import DATA_DIR
            self.storage_root = Path(DATA_DIR) / "universal_resources"
        else:
            self.storage_root = Path(storage_root)
        self.storage_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._records: dict[str, ResourceRecord] = {}
        self._load_all()

    def _safe_tenant_dir(self, tenant_id: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", tenant_id or "default_tenant")[:64]
        d = (self.storage_root / safe).resolve()
        if not d.is_relative_to(self.storage_root.resolve()):
            raise ValueError("Invalid tenant identifier.")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _meta_path(self, tenant_id: str, resource_id: str) -> Path:
        d = self._safe_tenant_dir(tenant_id)
        safe_id = re.sub(r"[^A-Za-z0-9_-]+", "_", resource_id)[:64]
        p = (d / f"{safe_id}.meta.json").resolve()
        if not p.is_relative_to(d):
            raise ValueError("Invalid resource identifier.")
        return p

    def _load_all(self) -> None:
        for mf in self.storage_root.glob("*/*.meta.json"):
            try:
                rec = ResourceRecord.model_validate_json(mf.read_text(encoding="utf-8"))
                self._records[rec.resource_id] = rec
            except Exception:
                continue

    def _save_meta(self, rec: ResourceRecord) -> None:
        rec.updated_at = datetime.now(timezone.utc).isoformat()
        mp = self._meta_path(rec.tenant_id, rec.resource_id)
        fd, tmp = tempfile.mkstemp(dir=mp.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(rec.model_dump_json(indent=2))
        os.replace(tmp, mp)
        self._records[rec.resource_id] = rec

    def _check_access(self, rec: ResourceRecord, tenant_id: str, user_id: str) -> None:
        if rec.tenant_id != tenant_id or rec.owner_id != user_id:
            raise PermissionError("Unauthorized access to resource.")

    def ingest(
        self,
        *,
        data: bytes,
        filename: str,
        media_type: str = "",
        tenant_id: str = "default_tenant",
        user_id: str = "default_user",
        workspace_id: str = "default",
        project_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> ResourceRecord:
        if not data:
            raise ValueError("Uploaded file is empty.")
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError(f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB upload limit.")

        safe_name = _sanitize_filename(filename)
        ext = Path(safe_name).suffix.lower()
        guessed_mime = (media_type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream").lower()
        sha = hashlib.sha256(data).hexdigest()
        res_id = f"res-{uuid.uuid4().hex[:12]}"

        tenant_dir = self._safe_tenant_dir(tenant_id)
        blob_name = f"{res_id}_{safe_name}"
        blob_path = (tenant_dir / blob_name).resolve()
        if not blob_path.is_relative_to(tenant_dir):
            raise ValueError("Invalid resource storage path.")
        blob_path.write_bytes(data)

        extracted_path = tenant_dir / f"{res_id}.extracted.txt"
        status = ResourceStatus.PARTIALLY_SUPPORTED
        category = ResourceCategory.OTHER
        note: Optional[str] = None
        extracted = ""
        headings: list[str] = []
        archive_files: list[str] = []
        archive_manifests: list[str] = []
        archive_languages: list[str] = []
        has_readme = False
        has_skill_md = False
        skill_meta: dict[str, Any] = {}
        skill_state = SkillActivationState.NONE

        try:
            if ext == ".zip":
                info = _validate_and_inspect_zip(data)
                category = ResourceCategory.SKILL if info["has_skill_md"] else ResourceCategory.ARCHIVE
                archive_files = info["files"]
                archive_manifests = info["manifests"]
                archive_languages = info["languages"]
                has_readme = info["has_readme"]
                has_skill_md = info["has_skill_md"]
                parts = [f"ZIP archive ({len(archive_files)} file(s))"]
                if archive_manifests:
                    parts.append("Manifests: " + ", ".join(archive_manifests))
                if archive_languages:
                    parts.append("Languages: " + ", ".join(archive_languages))
                if archive_files:
                    parts.append("Files:\n" + "\n".join(f"- {f}" for f in archive_files[:120]))
                if info["skill_text"]:
                    skill_meta = _parse_skill_metadata(safe_name, info["skill_text"])
                    skill_state = SkillActivationState.IMPORTED
                    parts.append("\n[SKILL.md]\n" + info["skill_text"])
                if info["readme_text"]:
                    parts.append("\n[README.md]\n" + info["readme_text"])
                extracted = "\n".join(parts)
                status = ResourceStatus.READY
                note = f"Indexed {len(archive_files)} file(s) safely (no scripts executed)."
            elif ext in {".docx", ".xlsx", ".pptx"}:
                category = ResourceCategory.DOCUMENT
                extracted, note = _extract_office_xml_text(data, ext)
                status = ResourceStatus.READY if extracted else ResourceStatus.PARTIALLY_SUPPORTED
            elif ext == ".pdf":
                category = ResourceCategory.DOCUMENT
                extracted, ok, note = _extract_pdf_text(data)
                status = ResourceStatus.READY if ok else ResourceStatus.PARTIALLY_SUPPORTED
            elif ext in TEXT_EXTENSIONS or guessed_mime.startswith("text/"):
                extracted, enc = _decode_text(data)
                is_skill = safe_name.lower() == "skill.md" or (
                    ext in {".md", ".mdx"} and bool(re.search(r"^---\s*\n[\s\S]*?\bname\s*:", extracted))
                )
                if is_skill:
                    category = ResourceCategory.SKILL
                    has_skill_md = True
                    skill_meta = _parse_skill_metadata(safe_name, extracted)
                    skill_state = SkillActivationState.IMPORTED
                elif ext in CODE_EXTENSIONS:
                    category = ResourceCategory.CODE
                elif ext in DATA_EXTENSIONS:
                    category = ResourceCategory.DATA
                else:
                    category = ResourceCategory.DOCUMENT
                if ext in {".md", ".mdx", ".rst"}:
                    headings = _extract_markdown_headings(extracted)
                if ext == ".csv":
                    rows = list(csv.reader(io.StringIO(extracted)))
                    note = f"Decoded CSV ({len(rows)} rows, {enc})."
                elif ext == ".json":
                    json.loads(extracted)
                    note = f"Validated JSON ({enc})."
                else:
                    note = f"Decoded text ({enc}, {len(extracted)} chars)."
                status = ResourceStatus.READY
            else:
                category = ResourceCategory.OTHER
                status = ResourceStatus.PARTIALLY_SUPPORTED
                note = f"Stored original '{ext or guessed_mime}' bytes; no extractor available for this format."
        except Exception as exc:
            status = ResourceStatus.FAILED
            note = str(exc)[:300]

        truncated = len(extracted) > MAX_EXTRACTED_CHARS
        stored_text = extracted[:MAX_EXTRACTED_CHARS]
        if stored_text:
            extracted_path.write_text(stored_text, encoding="utf-8")

        rec = ResourceRecord(
            resource_id=res_id,
            owner_id=user_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            conversation_id=conversation_id,
            original_filename=safe_name,
            display_name=safe_name,
            media_type=guessed_mime,
            extension=ext,
            size_bytes=len(data),
            sha256=sha,
            storage_relpath=f"{tenant_dir.name}/{blob_name}",
            category=category,
            status=status,
            extraction_note=note,
            extracted_preview=stored_text[:2000],
            extracted_length=len(extracted),
            truncated=truncated,
            headings=headings,
            archive_files=archive_files[:500],
            archive_manifests=archive_manifests,
            archive_languages=archive_languages,
            has_readme=has_readme,
            has_skill_md=has_skill_md,
            skill_meta=skill_meta,
            skill_state=skill_state,
        )
        with self._lock:
            self._save_meta(rec)
        return rec

    def get(self, resource_id: str, *, tenant_id: str, user_id: str) -> ResourceRecord:
        with self._lock:
            rec = self._records.get(resource_id)
        if rec is None:
            raise FileNotFoundError(f"Resource '{resource_id}' not found.")
        self._check_access(rec, tenant_id, user_id)
        return rec

    def list_resources(
        self,
        *,
        tenant_id: str,
        user_id: str,
        category: Optional[str] = None,
        query: Optional[str] = None,
        skill_only: bool = False,
        limit: int = 100,
    ) -> list[ResourceRecord]:
        with self._lock:
            items = [r for r in self._records.values() if r.tenant_id == tenant_id and r.owner_id == user_id]
        if skill_only:
            items = [r for r in items if r.category == ResourceCategory.SKILL or r.has_skill_md]
        if category:
            items = [r for r in items if r.category.value == category]
        if query:
            q = query.lower().strip()
            items = [
                r for r in items
                if q in r.original_filename.lower()
                or q in r.display_name.lower()
                or q in r.extracted_preview.lower()
                or any(q in f.lower() for f in r.archive_files)
            ]
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items[:limit]

    def read_content(self, resource_id: str, *, tenant_id: str, user_id: str) -> str:
        rec = self.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        p = self._safe_tenant_dir(tenant_id) / f"{rec.resource_id}.extracted.txt"
        return p.read_text(encoding="utf-8") if p.is_file() else ""

    def read_blob_path(self, resource_id: str, *, tenant_id: str, user_id: str) -> Path:
        rec = self.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        p = (self.storage_root / rec.storage_relpath).resolve()
        if not p.is_relative_to(self.storage_root.resolve()) or not p.is_file():
            raise FileNotFoundError(f"Stored blob missing for '{resource_id}'.")
        return p

    def read_archive_file(self, resource_id: str, inner_path: str, *, tenant_id: str, user_id: str) -> str:
        rec = self.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        if rec.extension != ".zip":
            raise ValueError("Resource is not a ZIP archive.")
        target = inner_path.replace("\\", "/").lstrip("/")
        if ".." in Path(target).parts or re.match(r"^[A-Za-z]:", target):
            raise ValueError("Invalid archive member path.")
        blob = self.read_blob_path(resource_id, tenant_id=tenant_id, user_id=user_id)
        with zipfile.ZipFile(blob, "r") as zf:
            if target not in zf.namelist():
                raise FileNotFoundError(f"Entry '{target}' not found in archive.")
            info = zf.getinfo(target)
            if info.file_size > 2 * 1024 * 1024:
                raise ValueError("Archive entry exceeds 2 MiB inline read limit.")
            txt, _ = _decode_text(zf.read(info))
            return txt

    def set_skill_state(
        self,
        resource_id: str,
        *,
        tenant_id: str,
        user_id: str,
        state: SkillActivationState,
        scope: Optional[str] = None,
    ) -> ResourceRecord:
        rec = self.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        if rec.category != ResourceCategory.SKILL and not rec.has_skill_md:
            raise ValueError("Resource is not a recognized skill package (missing SKILL.md).")
        rec.skill_state = state
        if scope in {"conversation", "project", "library"}:
            rec.skill_scope = scope
        with self._lock:
            self._save_meta(rec)
        return rec

    def update_skill(
        self,
        resource_id: str,
        *,
        tenant_id: str,
        user_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        content: Optional[str] = None,
    ) -> ResourceRecord:
        rec = self.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        if rec.category != ResourceCategory.SKILL and not rec.has_skill_md:
            raise ValueError("Resource is not a recognized skill package.")
        prev_content = self.read_content(resource_id, tenant_id=tenant_id, user_id=user_id)
        history = list(rec.skill_meta.get("history") or [])
        history.append({
            "version": rec.version,
            "name": rec.skill_meta.get("name", rec.display_name),
            "description": rec.skill_meta.get("description", ""),
            "content": prev_content[:MAX_EXTRACTED_CHARS],
            "saved_at": rec.updated_at,
        })
        history = history[-10:]
        next_content = content if content is not None else prev_content
        if content is not None:
            stored = next_content[:MAX_EXTRACTED_CHARS]
            d = self._safe_tenant_dir(tenant_id)
            (d / f"{rec.resource_id}.extracted.txt").write_text(stored, encoding="utf-8")
            if rec.extension in {".md", ".mdx", ".txt"}:
                blob = self.read_blob_path(resource_id, tenant_id=tenant_id, user_id=user_id)
                raw = next_content.encode("utf-8")
                blob.write_bytes(raw)
                rec.size_bytes = len(raw)
                rec.sha256 = hashlib.sha256(raw).hexdigest()
            rec.extracted_preview = stored[:2000]
            rec.extracted_length = len(next_content)
            rec.headings = _extract_markdown_headings(stored)
            parsed = _parse_skill_metadata(rec.original_filename, stored)
            rec.skill_meta.update({k: v for k, v in parsed.items() if v})
        if name is not None and name.strip():
            rec.skill_meta["name"] = name.strip()[:120]
            rec.display_name = name.strip()[:120]
        if description is not None:
            rec.skill_meta["description"] = description.strip()[:400]
        rec.skill_meta["history"] = history
        rec.version += 1
        with self._lock:
            self._save_meta(rec)
        return rec

    def rollback_skill(
        self,
        resource_id: str,
        *,
        tenant_id: str,
        user_id: str,
        target_version: Optional[int] = None,
    ) -> ResourceRecord:
        rec = self.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        history = list(rec.skill_meta.get("history") or [])
        if not history:
            raise ValueError("No previous skill versions available to roll back.")
        snap = None
        if target_version is not None:
            for idx in range(len(history) - 1, -1, -1):
                if int(history[idx].get("version", -1)) == int(target_version):
                    snap = history.pop(idx)
                    break
            if snap is None:
                raise ValueError(f"Skill version {target_version} not found in history.")
        else:
            snap = history.pop()
        restored = str(snap.get("content") or "")
        d = self._safe_tenant_dir(tenant_id)
        (d / f"{rec.resource_id}.extracted.txt").write_text(restored[:MAX_EXTRACTED_CHARS], encoding="utf-8")
        if rec.extension in {".md", ".mdx", ".txt"}:
            blob = self.read_blob_path(resource_id, tenant_id=tenant_id, user_id=user_id)
            raw = restored.encode("utf-8")
            blob.write_bytes(raw)
            rec.size_bytes = len(raw)
            rec.sha256 = hashlib.sha256(raw).hexdigest()
        rec.extracted_preview = restored[:2000]
        rec.extracted_length = len(restored)
        rec.headings = _extract_markdown_headings(restored)
        if snap.get("name"):
            rec.skill_meta["name"] = snap["name"]
            rec.display_name = snap["name"]
        rec.skill_meta["description"] = snap.get("description", "")
        rec.skill_meta["history"] = history
        rec.version += 1
        with self._lock:
            self._save_meta(rec)
        return rec

    def delete(self, resource_id: str, *, tenant_id: str, user_id: str) -> bool:
        rec = self.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        d = self._safe_tenant_dir(tenant_id)
        for p in (
            self.storage_root / rec.storage_relpath,
            d / f"{rec.resource_id}.extracted.txt",
            self._meta_path(tenant_id, rec.resource_id),
        ):
            try:
                if p.is_file():
                    p.unlink()
            except OSError:
                pass
        with self._lock:
            self._records.pop(resource_id, None)
        return True


_default_library: Optional[UniversalResourceLibrary] = None


def get_resource_library() -> UniversalResourceLibrary:
    global _default_library
    if _default_library is None:
        _default_library = UniversalResourceLibrary()
    return _default_library
