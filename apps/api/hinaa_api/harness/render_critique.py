"""Render -> Look -> Fix critique loop reusing VerifierBrain, Playwright DOM/screenshot checks, and motion QC (P26)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from PIL import Image, ImageStat
from pydantic import BaseModel, Field

from .verifier_brain import VerifierBrain

_MAX_CRITIQUE_ATTEMPTS = 2

DefectKind = Literal[
    "overflow",
    "contrast",
    "text_clipped",
    "blank_frame",
    "duration_mismatch",
    "audio_loudness",
    "verifier_brain",
]

SeverityLevel = Literal["none", "minor", "major", "critical"]


class Finding(BaseModel):
    defect: DefectKind
    severity: Literal["minor", "major", "critical"]
    message: str
    element: str | None = None
    ratio: float | None = None
    suggestion: str | None = None


class Critique(BaseModel):
    passed: bool
    severity: SeverityLevel
    findings: list[Finding] = Field(default_factory=list)
    suggested_edits: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class CritiqueLoopResult(BaseModel):
    passed: bool
    attempts: int
    fixed: bool
    initial_critique: Critique
    final_critique: Critique
    summary: str


def _parse_rgb_string(color_str: str) -> tuple[int, int, int, float] | None:
    s = (color_str or "").strip().lower()
    m = re.match(r"rgba?\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)(?:\s*,\s*(\d+(?:\.\d+)?))?\s*\)", s)
    if m:
        r = max(0, min(255, int(round(float(m.group(1))))))
        g = max(0, min(255, int(round(float(m.group(2))))))
        b = max(0, min(255, int(round(float(m.group(3))))))
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return r, g, b, a
    if s.startswith("#") and len(s) in (4, 7):
        if len(s) == 4:
            r, g, b = (int(s[1] * 2, 16), int(s[2] * 2, 16), int(s[3] * 2, 16))
        else:
            r, g, b = (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
        return r, g, b, 1.0
    return None


def _rel_luminance(rgb: tuple[int, int, int]) -> float:
    def _chan(v: int) -> float:
        c = v / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def contrast_ratio(fg: tuple[int, int, int] | str, bg: tuple[int, int, int] | str) -> float:
    """Compute WCAG 2.1 contrast ratio (1.0 .. 21.0)."""
    fg_rgb = fg[:3] if isinstance(fg, tuple) else (_parse_rgb_string(fg) or (255, 255, 255, 1.0))[:3]
    bg_rgb = bg[:3] if isinstance(bg, tuple) else (_parse_rgb_string(bg) or (0, 0, 0, 1.0))[:3]
    l1 = _rel_luminance(fg_rgb)
    l2 = _rel_luminance(bg_rgb)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def _worst_severity(findings: list[Finding]) -> SeverityLevel:
    order = {"none": 0, "minor": 1, "major": 2, "critical": 3}
    top = "none"
    for f in findings:
        if order[f.severity] > order[top]:
            top = f.severity
    return top  # type: ignore[return-value]


def inspect_image_blankness(image_path: str | Path) -> Finding | None:
    """Detect monochrome / blank rendered images via luminance standard deviation."""
    with Image.open(image_path) as im:
        rgb = im.convert("RGB")
        stat = ImageStat.Stat(rgb)
        avg_std = sum(stat.stddev) / 3.0
        if avg_std < 1.5:
            return Finding(
                defect="blank_frame",
                severity="critical",
                message=f"Rendered frame appears blank/monochrome (stddev={avg_std:.2f} < 1.5).",
                suggestion="Ensure foreground elements/canvas draw visibly inside the viewport.",
            )
    return None


def inspect_html_render_sync(
    html_source: str | Path,
    *,
    width: int = 1280,
    height: int = 800,
    min_contrast: float = 4.5,
) -> Critique:
    """Render an HTML document or file in Playwright Chromium and inspect overflow, contrast, clipping, and blankness."""
    from playwright.sync_api import sync_playwright

    is_file = isinstance(html_source, Path) or (
        isinstance(html_source, str) and len(html_source) < 400 and "\n" not in html_source and Path(html_source).exists()
    )
    findings: list[Finding] = []
    metrics: dict[str, Any] = {"width": width, "height": height}

    with tempfile.TemporaryDirectory(prefix="hina_critique_") as tmp:
        tmp_dir = Path(tmp)
        target_html = Path(html_source).resolve() if is_file else (tmp_dir / "render_check.html")
        raw_text = target_html.read_text(encoding="utf-8", errors="replace") if is_file else str(html_source)
        if not is_file:
            target_html.write_text(raw_text, encoding="utf-8")

        shot_path = tmp_dir / "viewport.png"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--disable-gpu", "--hide-scrollbars"])
            try:
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                page.route(
                    "**/*",
                    lambda route: route.continue_()
                    if route.request.url.startswith(("file://", "data:", "blob:"))
                    else route.abort(),
                )
                page.goto(target_html.as_uri(), wait_until="load", timeout=15_000)
                page.wait_for_timeout(150)

                dom_audit = page.evaluate(
                    """() => {
                        const vw = window.innerWidth;
                        const sw = document.documentElement.scrollWidth;
                        const bodySw = document.body ? document.body.scrollWidth : sw;
                        const overflows = [];
                        if (Math.max(sw, bodySw) > vw + 1) {
                            overflows.push({
                                tag: 'documentElement',
                                scrollWidth: Math.max(sw, bodySw),
                                viewportWidth: vw,
                            });
                        }
                        const clipped = [];
                        const textNodes = [];
                        const candidates = Array.from(document.querySelectorAll('body *'));
                        for (const el of candidates) {
                            const cs = window.getComputedStyle(el);
                            if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
                            const rect = el.getBoundingClientRect();
                            if (rect.width <= 0 || rect.height <= 0) continue;
                            if (rect.right > vw + 2) {
                                overflows.push({
                                    tag: el.tagName.toLowerCase() + (el.id ? '#' + el.id : ''),
                                    right: Math.round(rect.right),
                                    viewportWidth: vw,
                                });
                            }
                            if ((cs.overflowX === 'hidden' || cs.overflow === 'hidden' || cs.textOverflow === 'ellipsis')
                                && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 4) {
                                clipped.push({
                                    tag: el.tagName.toLowerCase() + (el.id ? '#' + el.id : ''),
                                    scrollWidth: el.scrollWidth,
                                    clientWidth: el.clientWidth,
                                });
                            }
                            const hasDirectText = Array.from(el.childNodes).some(
                                n => n.nodeType === 3 && n.textContent && n.textContent.trim().length > 0
                            );
                            if (hasDirectText) {
                                let bg = cs.backgroundColor;
                                let cur = el;
                                while (cur && (bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent')) {
                                    cur = cur.parentElement;
                                    bg = cur ? window.getComputedStyle(cur).backgroundColor : 'rgb(255, 255, 255)';
                                }
                                textNodes.push({
                                    tag: el.tagName.toLowerCase() + (el.id ? '#' + el.id : ''),
                                    text: el.textContent.trim().slice(0, 48),
                                    color: cs.color,
                                    backgroundColor: bg === 'rgba(0, 0, 0, 0)' ? 'rgb(255, 255, 255)' : bg,
                                    fontSize: parseFloat(cs.fontSize || '16'),
                                });
                            }
                        }
                        return {
                            scrollWidth: Math.max(sw, bodySw),
                            viewportWidth: vw,
                            overflows: overflows.slice(0, 6),
                            clipped: clipped.slice(0, 6),
                            textNodes: textNodes.slice(0, 30),
                        };
                    }"""
                )
                page.screenshot(path=str(shot_path), type="png", full_page=False)
            finally:
                browser.close()

        metrics["scrollWidth"] = dom_audit.get("scrollWidth", 0)
        metrics["viewportWidth"] = dom_audit.get("viewportWidth", width)
        for ov in dom_audit.get("overflows") or []:
            findings.append(
                Finding(
                    defect="overflow",
                    severity="critical",
                    element=ov.get("tag"),
                    message=f"Horizontal overflow on {ov.get('tag')} (right/scrollWidth={ov.get('right') or ov.get('scrollWidth')} > viewport {ov.get('viewportWidth')}).",
                    suggestion="Constrain elements to max-width: 100%, box-sizing: border-box, and overflow-wrap: anywhere.",
                )
            )
            break

        for cl in dom_audit.get("clipped") or []:
            findings.append(
                Finding(
                    defect="text_clipped",
                    severity="major",
                    element=cl.get("tag"),
                    message=f"Text clipped in {cl.get('tag')} (scrollWidth={cl.get('scrollWidth')} > clientWidth={cl.get('clientWidth')}).",
                    suggestion="Allow text wrapping or widen container instead of clipping overflowing text.",
                )
            )
            break

        min_seen_ratio = 21.0
        for node in dom_audit.get("textNodes") or []:
            fg_parsed = _parse_rgb_string(node.get("color", ""))
            bg_parsed = _parse_rgb_string(node.get("backgroundColor", ""))
            if not fg_parsed or not bg_parsed or fg_parsed[3] <= 0.1:
                continue
            ratio = contrast_ratio(fg_parsed[:3], bg_parsed[:3])
            min_seen_ratio = min(min_seen_ratio, ratio)
            if ratio < min_contrast:
                findings.append(
                    Finding(
                        defect="contrast",
                        severity="critical",
                        element=node.get("tag"),
                        ratio=ratio,
                        message=f"WCAG contrast {ratio:.2f}:1 on {node.get('tag')} ('{node.get('text')}') is below {min_contrast}:1.",
                        suggestion=f"Adjust foreground/background colors so contrast ratio is at least {min_contrast}:1.",
                    )
                )
                break
        metrics["minContrastRatio"] = min_seen_ratio

        blank_finding = inspect_image_blankness(shot_path)
        if blank_finding is not None:
            findings.append(blank_finding)

        vb_report = VerifierBrain.verify_candidate_output(
            raw_text[:2000],
            is_speech_chunk=False,
            file_path=str(target_html),
            language="html",
        )
        if not vb_report.valid:
            findings.append(
                Finding(
                    defect="verifier_brain",
                    severity="minor",
                    message="; ".join(vb_report.issues[:3]) or "VerifierBrain flagged rendered output.",
                    suggestion="; ".join(vb_report.suggested_repairs[:2]) if vb_report.suggested_repairs else "Review rendered HTML.",
                )
            )

    suggestions = list(dict.fromkeys(f.suggestion for f in findings if f.suggestion))
    sev = _worst_severity(findings)
    return Critique(
        passed=len([f for f in findings if f.severity in ("major", "critical")]) == 0,
        severity=sev,
        findings=findings,
        suggested_edits=suggestions,
        metrics=metrics,
    )


def inspect_video_render_sync(
    video_path: str | Path,
    *,
    expected_duration: float | None = None,
    tolerance_seconds: float = 0.5,
) -> Critique:
    """Inspect a rendered MP4 for duration mismatch, blank frames, and ffprobe stream presence."""
    findings: list[Finding] = []
    metrics: dict[str, Any] = {}
    vpath = Path(video_path)
    if not vpath.exists():
        f = Finding(defect="blank_frame", severity="critical", message=f"Rendered video missing: {vpath}")
        return Critique(passed=False, severity="critical", findings=[f], suggested_edits=["Re-render output file."])

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if ffprobe:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(vpath)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            actual_dur = float((data.get("format") or {}).get("duration") or 0.0)
            metrics["duration"] = actual_dur
            if expected_duration is not None and abs(actual_dur - expected_duration) > tolerance_seconds:
                findings.append(
                    Finding(
                        defect="duration_mismatch",
                        severity="critical",
                        message=f"Rendered duration {actual_dur:.2f}s differs from expected {expected_duration:.2f}s.",
                        suggestion="Adjust timeline duration or FFmpeg -t clamp to match expected duration.",
                    )
                )

    if ffmpeg:
        with tempfile.TemporaryDirectory(prefix="hina_vqc_") as tmp:
            sample = Path(tmp) / "mid.png"
            subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", str(vpath), "-frames:v", "1", str(sample)],
                check=False, timeout=20,
            )
            if sample.exists():
                blank_f = inspect_image_blankness(sample)
                if blank_f is not None:
                    findings.append(blank_f)

    suggestions = list(dict.fromkeys(f.suggestion for f in findings if f.suggestion))
    sev = _worst_severity(findings)
    return Critique(
        passed=len([f for f in findings if f.severity in ("major", "critical")]) == 0,
        severity=sev,
        findings=findings,
        suggested_edits=suggestions,
        metrics=metrics,
    )


def auto_fix_html_for_critique(html_text: str, critique: Critique) -> str:
    """Deterministically patch common overflow, clipped text, and low-contrast defects in HTML."""
    defects = {f.defect for f in critique.findings}
    if not defects:
        return html_text

    patch_rules: list[str] = [
        "html, body { max-width: 100vw !important; overflow-x: hidden !important; box-sizing: border-box !important; }",
        "*, *::before, *::after { box-sizing: border-box !important; max-width: 100% !important; }",
    ]
    if "text_clipped" in defects:
        patch_rules.append(
            "* { overflow-x: visible !important; text-overflow: clip !important; white-space: normal !important; overflow-wrap: anywhere !important; }"
        )
    if "contrast" in defects:
        patch_rules.append(
            "html, body { background: #0b1120 !important; color: #f8fafc !important; }"
            " body * { color: #f8fafc !important; background-color: transparent !important; }"
        )

    style_block = f"<style id=\"hina-critique-autofix\">\n{chr(10).join(patch_rules)}\n</style>"
    if "</head>" in html_text.lower():
        return re.sub(r"</head>", style_block + "\n</head>", html_text, count=1, flags=re.IGNORECASE)
    return style_block + "\n" + html_text


async def critique_and_fix_html(
    html_path: str | Path,
    *,
    width: int = 1280,
    height: int = 800,
    max_attempts: int = _MAX_CRITIQUE_ATTEMPTS,
    fixer: Callable[[Critique], Awaitable[bool] | bool] | None = None,
) -> CritiqueLoopResult:
    """Inspect rendered HTML -> at most 1 automatic fix pass -> re-inspect (hard capped at 2 attempts)."""
    path = Path(html_path)
    capped_attempts = max(1, min(int(max_attempts), _MAX_CRITIQUE_ATTEMPTS))
    initial = await asyncio.to_thread(inspect_html_render_sync, path, width=width, height=height)
    if initial.passed or capped_attempts < 2:
        return CritiqueLoopResult(
            passed=initial.passed,
            attempts=1,
            fixed=False,
            initial_critique=initial,
            final_critique=initial,
            summary="Passed initial render critique." if initial.passed else f"Failed render critique ({len(initial.findings)} finding(s)).",
        )

    did_fix = False
    if fixer is not None:
        out = fixer(initial)
        did_fix = bool(await out if asyncio.iscoroutine(out) else out)
    else:
        original = path.read_text(encoding="utf-8", errors="replace")
        patched = auto_fix_html_for_critique(original, initial)
        if patched != original:
            path.write_text(patched, encoding="utf-8")
            did_fix = True

    final = await asyncio.to_thread(inspect_html_render_sync, path, width=width, height=height)
    return CritiqueLoopResult(
        passed=final.passed,
        attempts=2,
        fixed=did_fix and final.passed,
        initial_critique=initial,
        final_critique=final,
        summary=(
            f"Auto-fixed {len(initial.findings)} render defect(s) in 1 fix pass."
            if final.passed
            else f"Render critique still failing after {capped_attempts} attempts: {[f.defect for f in final.findings]}"
        ),
    )


async def critique_action_outcome(
    action: dict[str, Any],
    detail: str,
    workspace_dir: Path,
    *,
    max_attempts: int = _MAX_CRITIQUE_ATTEMPTS,
) -> CritiqueLoopResult | None:
    """Hook called by agent_step after `build_website` or `render_*` actions (never > 2 attempts)."""
    kind = str(action.get("type") or "")
    if kind != "build_website" and not kind.startswith("render_"):
        return None

    candidate_html: Path | None = None
    for key in ("html_path", "path", "file_path", "entry", "output_html"):
        raw = action.get(key)
        if isinstance(raw, str) and raw.strip().lower().endswith((".html", ".htm")):
            p = (workspace_dir / raw).resolve()
            if p.exists() and p.is_file() and (workspace_dir.resolve() in p.parents or p == workspace_dir.resolve()):
                candidate_html = p
                break

    if candidate_html is None and kind == "build_website":
        target = action.get("path") or action.get("dir") or "."
        p = (workspace_dir / str(target) / "index.html").resolve()
        if p.exists() and p.is_file():
            candidate_html = p

    if candidate_html is not None:
        return await critique_and_fix_html(candidate_html, max_attempts=max_attempts)

    # Check video path if returned cleanly in detail JSON or action
    m = re.search(r'([^\s"\'<>]+\.mp4)', detail or "")
    if m:
        mp4_p = Path(m.group(1))
        if not mp4_p.is_absolute():
            mp4_p = (workspace_dir / mp4_p).resolve()
        if mp4_p.exists():
            exp_dur = action.get("duration_seconds") or action.get("duration")
            c = await asyncio.to_thread(
                inspect_video_render_sync,
                mp4_p,
                expected_duration=float(exp_dur) if isinstance(exp_dur, (int, float)) else None,
            )
            return CritiqueLoopResult(
                passed=c.passed,
                attempts=1,
                fixed=False,
                initial_critique=c,
                final_critique=c,
                summary="Video render QC passed." if c.passed else f"Video render QC failed: {[f.defect for f in c.findings]}",
            )
    return None
