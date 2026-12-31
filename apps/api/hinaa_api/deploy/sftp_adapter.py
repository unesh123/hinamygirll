"""Scoped FTPS / SFTP deployment adapter with strict safety guards.

Rules:
- Prefers encrypted **SFTP** (when `paramiko` is available) or stdlib **FTPS** (`ftplib.FTP_TLS`).
- Refuses plaintext unencrypted FTP unless `allow_insecure_ftp=True` is explicitly set.
- Rejects dangerous remote root/system paths (`/`, `/etc`, `/root`, `/var`, `/usr`, `/bin`, `..`).
- Always supports a `dry_run` diff plan (`upload` / `overwrite` / `unchanged` / `skipped`)
  and requires explicit `approved=True` before transmitting any file.
"""

from __future__ import annotations

import ftplib
import io
import posixpath
from pathlib import PurePosixPath
from typing import Any, Literal

Protocol = Literal["sftp", "ftps", "ftp"]

_FORBIDDEN_ROOTS = frozenset({
    "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/proc",
    "/root", "/run", "/sbin", "/sys", "/tmp", "/usr", "/var",
})


def validate_remote_dir(remote_dir: str) -> str:
    """Validate and normalize a scoped remote deployment directory."""
    raw = (remote_dir or "").strip().replace("\\", "/")
    if not raw:
        raise ValueError("Remote directory cannot be empty (e.g. '/public_html/app').")
    if ".." in PurePosixPath(raw).parts or "\x00" in raw:
        raise ValueError(f"Unsafe remote directory path: {remote_dir!r}")
    norm = posixpath.normpath("/" + raw.lstrip("/"))
    if norm in _FORBIDDEN_ROOTS:
        raise ValueError(f"Refusing to sync to protected system path '{norm}'. Use a scoped subdirectory.")
    return norm


def build_local_sync_plan(
    *,
    files: list[dict[str, Any]],
    remote_dir: str,
    protocol: Protocol = "ftps",
    allow_insecure_ftp: bool = False,
    remote_sizes: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Compute a deterministic dry-run upload/overwrite/unchanged plan before any transfer."""
    proto = protocol.lower()
    if proto == "ftp" and not allow_insecure_ftp:
        raise PermissionError(
            "Plaintext unencrypted FTP is blocked by default. Switch protocol to 'ftps' or 'sftp' "
            "(or pass allow_insecure_ftp=true explicitly)."
        )
    if proto not in {"sftp", "ftps", "ftp"}:
        raise ValueError(f"Unsupported protocol: {protocol!r}")
    safe_dir = validate_remote_dir(remote_dir)

    actions: list[dict[str, Any]] = []
    counts = {"upload": 0, "overwrite": 0, "unchanged": 0, "skipped": 0}
    remote_map = remote_sizes or {}

    for item in sorted(files, key=lambda x: str(x.get("path") or "")):
        rel = str(item.get("path") or "").lstrip("/")
        if not rel or ".." in PurePosixPath(rel).parts:
            counts["skipped"] += 1
            actions.append({"path": rel, "action": "skipped", "reason": "unsafe_path"})
            continue
        sz = int(item.get("size_bytes") or 0)
        remote_path = posixpath.join(safe_dir, rel)
        if rel in remote_map:
            if remote_map[rel] == sz:
                counts["unchanged"] += 1
                actions.append({"path": rel, "remotePath": remote_path, "action": "unchanged", "sizeBytes": sz})
            else:
                counts["overwrite"] += 1
                actions.append({"path": rel, "remotePath": remote_path, "action": "overwrite", "sizeBytes": sz, "remoteSizeBytes": remote_map[rel]})
        else:
            counts["upload"] += 1
            actions.append({"path": rel, "remotePath": remote_path, "action": "upload", "sizeBytes": sz})

    return {
        "mode": "dry_run",
        "protocol": proto,
        "remoteDir": safe_dir,
        "counts": counts,
        "fileCount": len(actions),
        "actions": actions[:120],
        "sftpDriverAvailable": _has_paramiko(),
    }


def _has_paramiko() -> bool:
    try:
        import paramiko  # noqa: F401
        return True
    except ImportError:
        return False


def _ensure_ftp_dirs(ftp: ftplib.FTP, remote_file_path: str) -> None:
    parent = posixpath.dirname(remote_file_path)
    parts = [p for p in parent.split("/") if p]
    cur = ""
    for part in parts:
        cur = f"{cur}/{part}"
        try:
            ftp.mkd(cur)
        except ftplib.error_perm:
            pass


def execute_sync(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    remote_dir: str,
    files: list[dict[str, Any]],
    protocol: Protocol = "ftps",
    allow_insecure_ftp: bool = False,
    approved: bool = False,
) -> dict[str, Any]:
    """Execute a scoped FTPS/SFTP upload (ONLY when `approved=True`)."""
    if not approved:
        raise PermissionError("Explicit user approval (approved=true) is required before remote file upload.")
    if not host or not username or not password:
        raise ValueError("Host, username, and password are required.")
    plan = build_local_sync_plan(
        files=files,
        remote_dir=remote_dir,
        protocol=protocol,
        allow_insecure_ftp=allow_insecure_ftp,
    )
    safe_dir = plan["remoteDir"]
    proto = plan["protocol"]
    uploaded: list[str] = []

    if proto == "sftp":
        try:
            import paramiko
        except ImportError as exc:
            raise RuntimeError(
                "SFTP requires optional package 'paramiko' on the API server. "
                "Install 'paramiko' or switch protocol to 'ftps' (built-in TLS)."
            ) from exc
        transport = paramiko.Transport((host, int(port or 22)))
        try:
            transport.connect(username=username, password=password)
            sftp = paramiko.SFTPClient.from_transport(transport)
            for item in files:
                rel = str(item.get("path") or "").lstrip("/")
                raw: bytes | None = item.get("bytes")
                if not rel or raw is None or ".." in PurePosixPath(rel).parts:
                    continue
                target = posixpath.join(safe_dir, rel)
                parent = posixpath.dirname(target)
                parts = [p for p in parent.split("/") if p]
                cur = ""
                for part in parts:
                    cur = f"{cur}/{part}"
                    try:
                        sftp.stat(cur)
                    except OSError:
                        sftp.mkdir(cur)
                with sftp.file(target, "wb") as fh:
                    fh.write(raw)
                uploaded.append(rel)
            sftp.close()
        finally:
            transport.close()
    else:
        ftp_cls = ftplib.FTP_TLS if proto == "ftps" else ftplib.FTP
        with ftp_cls(timeout=20) as ftp:
            ftp.connect(host, int(port or 21))
            ftp.login(user=username, passwd=password)
            if isinstance(ftp, ftplib.FTP_TLS):
                ftp.prot_p()
            for item in files:
                rel = str(item.get("path") or "").lstrip("/")
                raw = item.get("bytes")
                if not rel or raw is None or ".." in PurePosixPath(rel).parts:
                    continue
                target = posixpath.join(safe_dir, rel)
                _ensure_ftp_dirs(ftp, target)
                ftp.storbinary(f"STOR {target}", io.BytesIO(raw))
                uploaded.append(rel)

    return {
        "mode": "live",
        "protocol": proto,
        "remoteDir": safe_dir,
        "uploadedCount": len(uploaded),
        "uploaded": uploaded[:120],
    }
