"""File Sandbox and Containment Engine for HINAA OS (Phase 2).

Enforces strict directory boundary containment, directory traversal prevention,
symlink escape guards, and Windows forbidden device name protections.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Sequence

logger = logging.getLogger("hinaa.security.file_sandbox")

# Windows reserved device names that must never be created or opened as files
_RESERVED_DEVICE_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
}


def _get_project_root() -> Path:
    """Resolve HINAA repository root."""
    return Path(__file__).resolve().parents[4]


def get_default_workspace_roots() -> list[Path]:
    """Retrieve allowed sandbox workspace roots from settings or default project root."""
    env_ws = os.environ.get("HINAA_LOCAL_WORKSPACE_DIR")
    if env_ws and Path(env_ws).exists():
        return [Path(env_ws).resolve()]

    try:
        from ..config import get_settings
        settings = get_settings()
        roots = list(settings.workspace_roots)
        if roots:
            return roots
    except Exception:
        pass

    # Fallback to project root and user ~/.hinaa/workspace
    fallback = [_get_project_root().resolve()]
    local_dir = Path.home() / ".hinaa" / "workspace"
    if local_dir.exists():
        fallback.append(local_dir.resolve())
    return fallback


def is_path_in_sandbox(
    file_path: str | Path,
    allowed_roots: Sequence[Path] | None = None,
) -> bool:
    """Return True if the target path resolves safely inside an allowed workspace root."""
    try:
        resolve_sandboxed_path(file_path, allowed_roots=allowed_roots)
        return True
    except (PermissionError, ValueError):
        return False


def resolve_sandboxed_path(
    file_path: str | Path,
    allowed_roots: Sequence[Path] | None = None,
    must_exist: bool = False,
) -> Path:
    """Resolve and validate a file or directory path against allowed sandbox roots.

    Args:
        file_path: Target path string or Path object (relative or absolute).
        allowed_roots: List of allowed Path roots. If None, uses default roots.
        must_exist: If True, raises FileNotFoundError if target does not exist.

    Returns:
        Path: The fully resolved, validated Path object.

    Raises:
        ValueError: For null bytes, alternate data streams, or reserved device names.
        PermissionError: If path attempts directory traversal outside sandbox roots.
        FileNotFoundError: If must_exist is True and the file is not on disk.
    """
    raw_str = str(file_path).strip()
    if not raw_str:
        raise ValueError("Cannot resolve empty path in file sandbox.")

    # 1. Null byte check
    if "\0" in raw_str:
        raise ValueError("Null bytes in file paths are prohibited.")

    # 2. Windows Alternate Data Streams check (e.g. file.txt:secret)
    # Exclude drive letter colon (e.g. C:\)
    normalized = raw_str.replace("\\", "/")
    drive_prefix = ""
    rest = normalized
    if len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha():
        drive_prefix = normalized[:2]
        rest = normalized[2:]

    if ":" in rest:
        raise ValueError(f"Alternate data streams are prohibited: '{raw_str}'")

    # 3. Reserved Windows device names
    path_obj = Path(raw_str)
    stem_upper = path_obj.stem.upper()
    name_upper = path_obj.name.upper()
    if stem_upper in _RESERVED_DEVICE_NAMES or name_upper in _RESERVED_DEVICE_NAMES:
        raise ValueError(f"Reserved device name prohibited: '{path_obj.name}'")

    # 4. Resolve sandbox roots
    roots = list(allowed_roots) if allowed_roots else get_default_workspace_roots()
    if not roots:
        roots = [_get_project_root().resolve()]

    # Canonicalize roots (resolve symlinks, lower-case on Windows for comparison)
    canonical_roots = [r.resolve() for r in roots]
    primary_root = canonical_roots[0]

    # 5. Resolve candidate path
    if not path_obj.is_absolute():
        # Primary root takes precedence
        primary_cand = (primary_root / path_obj).resolve()
        if primary_cand.exists():
            candidate = primary_cand
        else:
            # Check secondary allowed roots
            candidate = None
            for r in canonical_roots[1:]:
                cand = (r / path_obj).resolve()
                if cand.exists():
                    candidate = cand
                    break
            if candidate is None:
                candidate = primary_cand
    else:
        candidate = path_obj.resolve()

    # 6. Verify candidate lies within AT LEAST ONE allowed root
    # Use os.path.realpath to follow any intermediate symlinks
    real_candidate = Path(os.path.realpath(candidate))

    contained = False
    for root in canonical_roots:
        real_root = Path(os.path.realpath(root))
        try:
            # Check if real_candidate is within real_root
            if os.name == "nt":
                # On Windows, drive and case insensitive comparison
                c_str = str(real_candidate).lower()
                r_str = str(real_root).lower()
                if c_str == r_str or c_str.startswith(r_str + os.sep) or c_str.startswith(r_str + "/"):
                    contained = True
                    break
            else:
                real_candidate.relative_to(real_root)
                contained = True
                break
        except ValueError:
            continue

    if not contained:
        roots_repr = ", ".join(str(r) for r in canonical_roots)
        logger.warning(
            "Sandbox violation: '%s' (resolved '%s') outside roots [%s]",
            raw_str,
            real_candidate,
            roots_repr,
        )
        raise PermissionError(
            f"Access denied: path '{raw_str}' (resolves to '{real_candidate}') is outside allowed sandbox roots."
        )

    # 7. Check existence if required
    if must_exist and not real_candidate.exists():
        raise FileNotFoundError(f"Path does not exist: '{real_candidate}'")

    return real_candidate
