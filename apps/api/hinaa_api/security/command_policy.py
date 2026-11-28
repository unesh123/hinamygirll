"""Command Security Policy Engine for HINAA OS (Phase 2).

Enforces strict blocklists and heuristics against dangerous, destructive,
or obfuscated commands across Windows PowerShell, CMD, and WSL/Linux.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger("hinaa.security.command_policy")

# Regex rules for blocked commands. Each rule maps to a human-readable violation reason.
_BLOCKED_RULES: list[tuple[re.Pattern, str]] = [
    # ── Disk & Filesystem Destruction ──
    (
        re.compile(r"(?i)\bformat\s+[a-z]:"),
        "Disk formatting is strictly prohibited (format [drive]:).",
    ),
    (
        re.compile(r"(?i)\bformat-volume\b"),
        "Volume formatting is strictly prohibited (Format-Volume).",
    ),
    (
        re.compile(r"(?i)\bdiskpart\b"),
        "Disk partition utility execution is strictly prohibited (diskpart).",
    ),
    (
        re.compile(r"(?i)\b(mkfs|fdisk|parted)\b"),
        "Disk partition and filesystem formatting tools are blocked.",
    ),
    (
        re.compile(r"(?i)\bdd\s+if=/dev/"),
        "Low-level block device writing with dd is blocked.",
    ),
    (
        re.compile(r"(?i)\b(rmdir|rd)\s+.*(/s|/q).*[a-z]:\\(?:\s|\*|$|\")"),
        "Recursive deletion of entire drive root is strictly prohibited.",
    ),
    (
        re.compile(r"(?i)\bdel\s+.*(/f|/s|/q).*[a-z]:\\(?:\s|\*|$|\")"),
        "Forced recursive deletion of entire drive root is strictly prohibited.",
    ),
    (
        re.compile(
            r"(?i)\b(remove-item|rm|del|ri)\s+.*(-recurse|-r)\s+.*(-force|-fo)\s+.*[a-z]:\\(?:\s|\*|$|\")"
        ),
        "Forced recursive deletion of drive root via PowerShell is prohibited.",
    ),
    (
        re.compile(r"(?i)\b(remove-item|rm|del|ri)\s+.*(-force|-fo)\s+.*(-recurse|-r)\s+.*[a-z]:\\(?:\s|\*|$|\")"),
        "Forced recursive deletion of drive root via PowerShell is prohibited.",
    ),
    (
        re.compile(r"(?i)\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+/(?:\s|\*|$)"),
        "Root filesystem recursive deletion (rm -rf /) is prohibited.",
    ),
    (
        re.compile(
            r"(?i)(c:[\\/](windows|program files)|/etc/(shadow|passwd))"
            r".*(del|rmdir|remove-item|rm\s+-)"
        ),
        "Targeted deletion of operating system core directories is prohibited.",
    ),
    (
        re.compile(
            r"(?i)(del|rmdir|remove-item|rm\s+-[a-z]*f|ri).*("
            r"c:[\\/](windows|program files|users[\\/][^\\/]+\s*$)|/etc/|/boot/|/sys/|/proc/)"
        ),
        "Targeted deletion of operating system core directories is prohibited.",
    ),

    # ── Registry Tampering ──
    (
        re.compile(r"(?i)\breg\s+delete\b"),
        "Windows Registry key deletion via 'reg delete' is prohibited.",
    ),
    (
        re.compile(r"(?i)\b(remove-item|remove-itemproperty)\s+.*hklm:"),
        "Modifying or deleting HKLM registry entries is prohibited.",
    ),
    (
        re.compile(r"(?i)\breg\s+add\s+.*hklm\\.*\\run\b"),
        "Adding persistent auto-run registry entries is prohibited.",
    ),

    # ── Power & System State Manipulation ──
    (
        re.compile(r"(?i)\bshutdown\s+[/|-][s|r|p]"),
        "System shutdown or reboot commands are prohibited.",
    ),
    (
        re.compile(r"(?i)\b(stop-computer|restart-computer)\b"),
        "PowerShell computer shutdown or restart commands are prohibited.",
    ),
    (
        re.compile(r"(?i)\b(init\s+[0|6]|reboot|poweroff|halt)\b"),
        "System halt or reboot commands are prohibited.",
    ),
    (
        re.compile(r"(?i)\btaskkill\s+.*(/f|/t).*im\s+(csrss|lsass|smss|svchost)\.exe"),
        "Terminating critical Windows system processes is prohibited.",
    ),

    # ── User & Credential Manipulation ──
    (
        re.compile(r"(?i)\bnet\s+user\s+.*(/add|/delete)"),
        "Creating or deleting Windows user accounts is prohibited.",
    ),
    (
        re.compile(r"(?i)\bnet\s+localgroup\s+administrators\s+.*(/add|/delete)"),
        "Modifying Administrator group memberships is prohibited.",
    ),
    (
        re.compile(r"(?i)\b(useradd|userdel|usermod|passwd)\b"),
        "Account creation or password modification commands are prohibited.",
    ),

    # ── Boot Configuration & Recovery ──
    (
        re.compile(r"(?i)\bbcdedit\b"),
        "Modifying Windows Boot Configuration Data (bcdedit) is prohibited.",
    ),
    (
        re.compile(r"(?i)\bvssadmin\s+delete\s+shadows\b"),
        "Deleting Volume Shadow Copies (vssadmin) is prohibited.",
    ),

    # ── Obfuscation & Arbitrary Remote Ingestion ──
    (
        re.compile(r"(?i)powershell(?:\.exe)?\s+.*(-encodedcommand|-enc\b|-e\b)\s+[a-z0-9+/=]{10,}"),
        "Base64 encoded PowerShell command execution is blocked to prevent obfuscated payloads.",
    ),
    (
        re.compile(r"(?i)(curl|wget)\s+.*\|\s*(bash|sh|zsh)\b"),
        "Piping untrusted remote scripts directly to shell execution is prohibited.",
    ),
    (
        re.compile(r"(?i)(invoke-webrequest|iwr).*\|\s*(invoke-expression|iex)\b"),
        "Piping untrusted remote web scripts directly to Invoke-Expression is prohibited.",
    ),

    # ── Fork Bombs & Malicious Shell Patterns ──
    (
        re.compile(r":\(\)\s*\{\s*:\|:&\s*\}\s*;\s*:"),
        "Bash fork bomb pattern is blocked.",
    ),
    (
        re.compile(r"(?i)\bdrop\s+(database|schema)\b"),
        "Unrestricted DROP DATABASE commands are blocked.",
    ),
]


def validate_command(
    command: str,
    runtime: str = "windows",
    cwd: Path | str | None = None,
) -> tuple[bool, str | None]:
    """Validate a shell command against the security policy blocklist.

    Args:
        command: The shell command string to validate.
        runtime: Target runtime environment ('windows', 'wsl', 'cmd', 'powershell').
        cwd: Target working directory for context validation.

    Returns:
        tuple[bool, str | None]: (True, None) if command is permitted;
                                 (False, violation_reason) if blocked.
    """
    cmd = command.strip()
    if not cmd:
        return True, None

    # Normalize internal whitespace for regex matching while preserving characters
    normalized = " ".join(cmd.split())

    for pattern, reason in _BLOCKED_RULES:
        if pattern.search(cmd) or pattern.search(normalized):
            logger.warning("Security blocklist triggered: '%s' matched '%s'", cmd, pattern.pattern)
            return False, reason

    return True, None


def is_dangerous_command(command: str) -> bool:
    """Convenience boolean helper for checking if a command is blocked."""
    allowed, _ = validate_command(command)
    return not allowed


def get_blocked_rules_count() -> int:
    """Return count of active blocklist rules."""
    return len(_BLOCKED_RULES)
