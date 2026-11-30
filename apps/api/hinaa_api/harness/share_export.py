"""Self-contained Share Preview & Export ZIP packager with SHA-256 manifest ledger (P31)."""

from __future__ import annotations

import hashlib
import html
import json
import mimetypes
import re
import shutil
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..runtime_paths import project_root

_VALID_ID_RE = re.compile(r"^[A-Za-z0-9._-]{3,80}$")


def exports_dir(dest_dir: Path | None = None) -> Path:
    base = dest_dir.resolve() if dest_dir is not None else (project_root() / "apps" / "data" / "exports").resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _safe_arcname(raw: str) -> str:
    cleaned = str(raw or "").replace("\\", "/").strip("/")
    parts = [p for p in cleaned.split("/") if p not in ("", ".", "..")]
    if not parts:
        return "artifact.bin"
    return "/".join(re.sub(r"[^A-Za-z0-9._\-]", "_", p) for p in parts)


def _inline_site_html(site_html: str, file_bytes_map: dict[str, bytes]) -> str:
    """Inline relative styles.css / app.js into index.html so opened standalone or unzipped it works offline."""
    out = site_html
    css = file_bytes_map.get("styles.css")
    if css is not None:
        css_text = css.decode("utf-8", errors="replace")
        out = re.sub(
            r'<link[^>]+href=["\'](?:\./)?styles\.css["\'][^>]*>',
            lambda _: f"<style>\n{css_text}\n</style>",
            out,
            count=1,
            flags=re.IGNORECASE,
        )
    js = file_bytes_map.get("app.js")
    if js is not None:
        js_text = js.decode("utf-8", errors="replace")
        out = re.sub(
            r'<script[^>]+src=["\'](?:\./)?app\.js["\'][^>]*>\s*</script>',
            lambda _: f"<script>\n{js_text}\n</script>",
            out,
            count=1,
            flags=re.IGNORECASE,
        )
    return out


def _build_share_preview_page(
    *,
    title: str,
    export_id: str,
    entries: list[dict[str, Any]],
    download_url: str,
    asset_prefix: str,
    site_entry: str | None = None,
    video_entry: str | None = None,
    report_html_entry: str | None = None,
    report_pdf_entry: str | None = None,
) -> str:
    safe_title = html.escape(title)
    rows_html = "".join(
        f"<tr><td><code>{html.escape(e['arcname'])}</code></td><td>{e['bytes']:,} B</td>"
        f"<td><code>{e['sha256'][:16]}...</code></td>"
        f"<td><a class='btn-link' href='{asset_prefix}{html.escape(e['arcname'])}' target='_blank' rel='noopener'>Open</a></td></tr>"
        for e in entries
    )
    video_block = (
        f"<section class='card'><h2>Rendered Video</h2>"
        f"<video controls playsinline preload='metadata' style='width:100%;max-height:420px;border-radius:10px;background:#020617;' "
        f"src='{asset_prefix}{html.escape(video_entry)}'></video></section>"
        if video_entry
        else ""
    )
    site_block = (
        f"<section class='card'><h2>Interactive Site Preview</h2>"
        f"<iframe title='Site Preview' src='{asset_prefix}{html.escape(site_entry)}' "
        f"style='width:100%;height:380px;border:1px solid #334155;border-radius:10px;background:#0f172a;'></iframe></section>"
        if site_entry
        else ""
    )
    report_links: list[str] = []
    if report_html_entry:
        report_links.append(
            f"<a class='pill-btn' href='{asset_prefix}{html.escape(report_html_entry)}' target='_blank' rel='noopener'>Print HTML Report</a>"
        )
    if report_pdf_entry:
        report_links.append(
            f"<a class='pill-btn' href='{asset_prefix}{html.escape(report_pdf_entry)}' target='_blank' rel='noopener'>A4 PDF Report</a>"
        )
    report_actions = (
        f"<div class='actions'>{''.join(report_links)}</div>" if report_links else ""
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title} · Share Preview</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; max-width: 100%; overflow-x: hidden; background: #090d16; color: #f8fafc; font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; line-height: 1.5; }}
    .wrap {{ max-width: 1100px; margin: 0 auto; padding: 20px 16px 48px; }}
    header {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 16px; border-bottom: 1px solid #1e293b; margin-bottom: 20px; }}
    h1 {{ margin: 0; font-size: clamp(1.25rem, 3vw, 1.75rem); color: #f8fafc; }}
    h2 {{ margin: 0 0 12px; font-size: 1.05rem; color: #e2e8f0; }}
    .meta {{ font-size: 0.85rem; color: #cbd5e1; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    .pill-btn {{ display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px; border-radius: 999px; background: #4f46e5; color: #ffffff; text-decoration: none; font-size: 0.85rem; font-weight: 600; }}
    .pill-btn.secondary {{ background: #1e293b; border: 1px solid #475569; color: #f8fafc; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 16px; margin-bottom: 18px; }}
    .card {{ background: #0f172a; border: 1px solid #1e293b; border-radius: 12px; padding: 14px; overflow: hidden; }}
    .table-wrap {{ width: 100%; overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.85rem; }}
    th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #1e293b; color: #e2e8f0; }}
    th {{ color: #cbd5e1; background: #111827; }}
    .btn-link {{ color: #38bdf8; font-weight: 600; text-decoration: none; }}
    code {{ color: #a5f3fc; font-family: ui-monospace, Consolas, monospace; font-size: 0.8rem; word-break: break-all; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>{safe_title}</h1>
        <div class="meta">Export ID: <code>{html.escape(export_id)}</code> · {len(entries)} bundled artifact(s)</div>
      </div>
      <div class="actions">
        <a class="pill-btn" href="{html.escape(download_url)}" download>Download Self-Contained ZIP</a>
        {report_actions}
      </div>
    </header>
    <div class="grid">
      {site_block}
      {video_block}
    </div>
    <section class="card">
      <h2>SHA-256 Verified Artifact Manifest</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>File</th><th>Size</th><th>SHA-256</th><th>Action</th></tr></thead>
          <tbody>{rows_html}</tbody>
        </table>
      </div>
    </section>
  </div>
</body>
</html>"""


def build_share_export_bundle(
    *,
    title: str,
    files: list[Path | tuple[str, bytes | Path]],
    slug: str = "share-bundle",
    task_id: str | None = None,
    dest_dir: Path | None = None,
) -> dict[str, Any]:
    """Package files into a verified self-contained ZIP + Share Preview + apps/data/exports/manifest.jsonl entry."""
    target_root = exports_dir(dest_dir)
    clean_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", (slug or title or "bundle").lower()).strip("_")[:48] or "bundle"
    export_id = f"exp_{clean_slug}_{uuid.uuid4().hex[:8]}"

    collected: dict[str, bytes] = {}
    for item in files:
        if isinstance(item, tuple):
            arcname_raw, content = item
            arcname = _safe_arcname(arcname_raw)
            data = content.read_bytes() if isinstance(content, Path) else bytes(content)
        else:
            p = Path(item)
            if not p.is_file():
                continue
            arcname = _safe_arcname(p.name)
            data = p.read_bytes()
        collected[arcname] = data

    if not collected:
        raise ValueError("Cannot create empty export bundle: no valid files provided")

    # Inline CSS/JS into index.html if present so opened standalone or extracted works offline cleanly
    if "index.html" in collected:
        collected["index.html"] = _inline_site_html(
            collected["index.html"].decode("utf-8", errors="replace"),
            collected,
        ).encode("utf-8")

    stage_dir = target_root / export_id
    stage_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    site_entry = "index.html" if "index.html" in collected else next((k for k in collected if k.endswith(".html") and "report" not in k), None)
    video_entry = next((k for k in collected if k.endswith((".mp4", ".webm"))), None)
    report_html_entry = next((k for k in collected if k.endswith(".html") and k != site_entry), None)
    report_pdf_entry = next((k for k in collected if k.endswith(".pdf")), None)

    for arcname, raw_bytes in collected.items():
        digest = hashlib.sha256(raw_bytes).hexdigest()
        mime, _ = mimetypes.guess_type(arcname)
        entries.append(
            {
                "arcname": arcname,
                "sha256": digest,
                "bytes": len(raw_bytes),
                "mime_type": mime or "application/octet-stream",
            }
        )
        out_file = (stage_dir / arcname).resolve()
        if stage_dir.resolve() not in out_file.parents:
            continue
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_bytes(raw_bytes)

    download_url = f"/api/exports/{export_id}/download"
    share_preview_url = f"/api/exports/{export_id}/preview"

    # Build Share Preview HTML both for live server AND bundled offline index inside ZIP
    zip_preview_html = _build_share_preview_page(
        title=title,
        export_id=export_id,
        entries=entries,
        download_url="./manifest.json",
        asset_prefix="./",
        site_entry=site_entry,
        video_entry=video_entry,
        report_html_entry=report_html_entry,
        report_pdf_entry=report_pdf_entry,
    )
    server_preview_html = _build_share_preview_page(
        title=title,
        export_id=export_id,
        entries=entries,
        download_url=download_url,
        asset_prefix=f"/api/exports/{export_id}/files/",
        site_entry=site_entry,
        video_entry=video_entry,
        report_html_entry=report_html_entry,
        report_pdf_entry=report_pdf_entry,
    )
    (stage_dir / "share_preview.html").write_text(server_preview_html, encoding="utf-8")

    manifest_obj = {
        "export_id": export_id,
        "ts": datetime.now(timezone.utc).isoformat(),
        "task_id": task_id,
        "title": title,
        "entries": entries,
    }
    manifest_bytes = json.dumps(manifest_obj, indent=2).encode("utf-8")
    (stage_dir / "manifest.json").write_bytes(manifest_bytes)

    temp_zip = target_root / f".{export_id}.zip.part"
    with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, raw_bytes in collected.items():
            zf.writestr(arcname, raw_bytes)
        zf.writestr("share_preview.html", zip_preview_html.encode("utf-8"))
        zf.writestr("manifest.json", manifest_bytes)

    zip_bytes = temp_zip.read_bytes()
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()
    zip_filename = f"{clean_slug}-{zip_sha[:12]}.zip"
    zip_path = (target_root / zip_filename).resolve()
    temp_zip.replace(zip_path)

    record = {
        "ts": manifest_obj["ts"],
        "export_id": export_id,
        "task_id": task_id,
        "title": title,
        "filename": zip_filename,
        "zip_path": str(zip_path),
        "zip_sha256": zip_sha,
        "size_bytes": len(zip_bytes),
        "stage_dir": str(stage_dir),
        "share_preview_url": share_preview_url,
        "download_url": download_url,
        "entries": entries,
    }
    manifest_jsonl = target_root / "manifest.jsonl"
    with manifest_jsonl.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")

    return {"status": "success", **record, "manifest_jsonl": str(manifest_jsonl)}


def load_export_manifest(dest_dir: Path | None = None) -> list[dict[str, Any]]:
    manifest_jsonl = exports_dir(dest_dir) / "manifest.jsonl"
    if not manifest_jsonl.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in manifest_jsonl.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except Exception:
            continue
    return records


def get_export_record(export_id: str, dest_dir: Path | None = None) -> dict[str, Any] | None:
    if not _VALID_ID_RE.fullmatch(export_id or ""):
        return None
    for rec in reversed(load_export_manifest(dest_dir)):
        if rec.get("export_id") == export_id:
            return rec
    return None
