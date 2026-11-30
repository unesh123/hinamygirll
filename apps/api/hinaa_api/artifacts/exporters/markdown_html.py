"""Phase 14 — Artifact OS: Markdown and HTML Exporters."""
from __future__ import annotations

import html
from typing import Any

from ..document_ast import (
    ASTNode,
    CalloutNode,
    CodeBlockNode,
    DividerNode,
    DocumentAST,
    HeadingNode,
    ImageNode,
    InlineSpan,
    ListNode,
    PageBreakNode,
    ParagraphNode,
    TableNode,
)
from ..models import ArtifactFormat
from .base import BaseExporter


def _spans_to_md(spans: list[InlineSpan]) -> str:
    parts: list[str] = []
    for s in spans:
        t = s.text
        if s.code:
            t = f"`{t}`"
        if s.bold and s.italic:
            t = f"***{t}***"
        elif s.bold:
            t = f"**{t}**"
        elif s.italic:
            t = f"*{t}*"
        if s.strikethrough:
            t = f"~~{t}~~"
        if s.link_url:
            t = f"[{t}]({s.link_url})"
        parts.append(t)
    return "".join(parts)


def _spans_to_html(spans: list[InlineSpan]) -> str:
    parts: list[str] = []
    for s in spans:
        t = html.escape(s.text)
        if s.code:
            t = f"<code>{t}</code>"
        if s.bold:
            t = f"<strong>{t}</strong>"
        if s.italic:
            t = f"<em>{t}</em>"
        if s.strikethrough:
            t = f"<del>{t}</del>"
        if s.link_url:
            safe_url = html.escape(s.link_url, quote=True)
            t = f'<a href="{safe_url}" target="_blank" rel="noopener">{t}</a>'
        parts.append(t)
    return "".join(parts)


class MarkdownExporter(BaseExporter):
    """Serializes DocumentAST into standard GitHub-Flavored Markdown."""

    format = ArtifactFormat.MD

    def export(self, doc: DocumentAST, **kwargs: Any) -> str:
        lines: list[str] = []

        for node in doc.children:
            if isinstance(node, HeadingNode):
                prefix = "#" * node.level
                lines.append(f"\n{prefix} {_spans_to_md(node.spans)}\n")

            elif isinstance(node, ParagraphNode):
                lines.append(f"\n{_spans_to_md(node.spans)}\n")

            elif isinstance(node, ListNode):
                lines.append("")
                for idx, item in enumerate(node.items, start=node.start):
                    bullet = f"{idx}." if node.ordered else "-"
                    check = ""
                    if item.checked is True:
                        check = "[x] "
                    elif item.checked is False:
                        check = "[ ] "
                    lines.append(f"{bullet} {check}{_spans_to_md(item.spans)}")
                lines.append("")

            elif isinstance(node, TableNode):
                lines.append("")
                if node.headers:
                    h_cells = [_spans_to_md(c.spans) for c in node.headers.cells]
                    lines.append("| " + " | ".join(h_cells) + " |")
                    lines.append("| " + " | ".join(["---"] * len(h_cells)) + " |")
                for row in node.rows:
                    r_cells = [_spans_to_md(c.spans) for c in row.cells]
                    lines.append("| " + " | ".join(r_cells) + " |")
                lines.append("")

            elif isinstance(node, CodeBlockNode):
                lang = node.language or ""
                lines.append(f"\n```{lang}\n{node.code}\n```\n")

            elif isinstance(node, CalloutNode):
                lines.append(f"\n> [!{node.kind.value}] {node.title}")
                for b in node.blocks:
                    if isinstance(b, ParagraphNode):
                        for subline in _spans_to_md(b.spans).split("\n"):
                            lines.append(f"> {subline}")
                lines.append("")

            elif isinstance(node, ImageNode):
                lines.append(f"\n![{node.alt_text or node.caption}]({node.url})\n")

            elif isinstance(node, DividerNode):
                lines.append("\n---\n")

            elif isinstance(node, PageBreakNode):
                lines.append("\n<!-- pagebreak -->\n")

        return "\n".join(lines).strip() + "\n"


def render_svg_chart_block(chart: dict[str, Any]) -> str:
    """Render an inline SVG bar chart with explicit axes/ticks, citation, 'n/a' nulls, and HTML table fallback."""
    title = html.escape(str(chart.get("title") or "Metric Breakdown"))
    x_label = html.escape(str(chart.get("x_label") or "Category"))
    y_label = html.escape(str(chart.get("y_label") or "Value"))
    unit = html.escape(str(chart.get("unit") or ""))
    citation = html.escape(str(chart.get("citation") or chart.get("source") or "n/a"))
    series = list(chart.get("data") or [])

    numeric_vals = [float(item["value"]) for item in series if item.get("value") is not None]
    max_val = max(numeric_vals) if numeric_vals else 1.0
    if max_val <= 0:
        max_val = 1.0

    w, h = 640, 260
    pad_l, pad_r, pad_t, pad_b = 72, 24, 34, 58
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    n = max(1, len(series))
    slot_w = plot_w / n
    bar_w = max(18.0, min(64.0, slot_w * 0.56))

    svg_parts = [
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{title}" style="width:100%;max-width:640px;height:auto;display:block;margin:0.5rem auto;">',
        f'<title>{title}</title>',
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="#ffffff" rx="6" />',
        # Plot axes
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#475569" stroke-width="1.5" />',
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" y2="{pad_t + plot_h}" stroke="#475569" stroke-width="1.5" />',
        f'<text x="16" y="{pad_t + plot_h / 2:.1f}" fill="#334155" font-size="11" font-family="sans-serif" text-anchor="middle" transform="rotate(-90 16 {pad_t + plot_h / 2:.1f})">{y_label}{(" (" + unit + ")") if unit else ""}</text>',
        f'<text x="{pad_l + plot_w / 2:.1f}" y="{h - 8}" fill="#334155" font-size="11" font-family="sans-serif" text-anchor="middle">{x_label}</text>',
    ]
    # Horizontal Y ticks
    for tick_idx in range(3):
        frac = tick_idx / 2.0
        y_pos = pad_t + plot_h * (1.0 - frac)
        val_lbl = f"{max_val * frac:.1f}".rstrip("0").rstrip(".") or "0"
        svg_parts.append(
            f'<line x1="{pad_l}" y1="{y_pos:.1f}" x2="{pad_l + plot_w}" y2="{y_pos:.1f}" stroke="#e2e8f0" stroke-width="1" />'
        )
        svg_parts.append(
            f'<text x="{pad_l - 8}" y="{y_pos + 4:.1f}" fill="#475569" font-size="10" font-family="sans-serif" text-anchor="end">{val_lbl}</text>'
        )

    table_rows: list[str] = []
    for idx, item in enumerate(series):
        raw_lbl = str(item.get("label") or f"Item {idx + 1}")
        lbl = html.escape(raw_lbl)
        raw_val = item.get("value")
        cx = pad_l + slot_w * (idx + 0.5)
        if raw_val is None:
            val_display = "n/a"
            svg_parts.append(
                f'<text x="{cx:.1f}" y="{pad_t + plot_h - 8:.1f}" fill="#64748b" font-size="10" font-family="sans-serif" text-anchor="middle">n/a</text>'
            )
        else:
            fval = float(raw_val)
            bar_h = max(2.0, (fval / max_val) * plot_h)
            bx = cx - bar_w / 2.0
            by = pad_t + plot_h - bar_h
            val_display = html.escape(f"{fval:g}{(' ' + unit) if unit else ''}")
            svg_parts.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" fill="#4f46e5" rx="3" />'
            )
            svg_parts.append(
                f'<text x="{cx:.1f}" y="{max(pad_t + 10, by - 4):.1f}" fill="#0f172a" font-size="10" font-family="sans-serif" text-anchor="middle">{val_display}</text>'
            )
        svg_parts.append(
            f'<text x="{cx:.1f}" y="{pad_t + plot_h + 16:.1f}" fill="#334155" font-size="10" font-family="sans-serif" text-anchor="middle">{lbl[:18]}</text>'
        )
        row_source = html.escape(str(item.get("citation") or citation or "n/a"))
        table_rows.append(f"<tr><td>{lbl}</td><td>{val_display}</td><td>{row_source}</td></tr>")

    svg_parts.append("</svg>")
    table_html = (
        f'<table><thead><tr><th>{x_label}</th><th>{y_label}</th><th>Source</th></tr></thead>'
        f'<tbody>{"".join(table_rows) if table_rows else "<tr><td colspan=3>n/a</td></tr>"}</tbody></table>'
    )
    return (
        f'<figure class="chart-block">\n'
        f'  <figcaption><strong>{title}</strong> · Source: {citation}</figcaption>\n'
        f'  {"".join(svg_parts)}\n'
        f'  {table_html}\n'
        f'</figure>'
    )


class HtmlExporter(BaseExporter):
    """Renders DocumentAST into responsive, modern, print-ready A4 HTML5."""

    format = ArtifactFormat.HTML

    def export(
        self,
        doc: DocumentAST,
        *,
        charts: list[dict[str, Any]] | None = None,
        citations: list[str] | None = None,
        report_meta: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        body_parts: list[str] = []

        for node in doc.children:
            if isinstance(node, HeadingNode):
                tag = f"h{min(node.level, 6)}"
                aid = f' id="{html.escape(node.anchor_id)}"' if node.anchor_id else ""
                body_parts.append(f"<{tag}{aid}>{_spans_to_html(node.spans)}</{tag}>")

            elif isinstance(node, ParagraphNode):
                align_style = f' style="text-align: {node.align};"' if node.align != "left" else ""
                body_parts.append(f"<p{align_style}>{_spans_to_html(node.spans)}</p>")

            elif isinstance(node, ListNode):
                tag = "ol" if node.ordered else "ul"
                items: list[str] = []
                for item in node.items:
                    check_html = ""
                    if item.checked is True:
                        check_html = '<input type="checkbox" checked disabled> '
                    elif item.checked is False:
                        check_html = '<input type="checkbox" disabled> '
                    items.append(f"<li>{check_html}{_spans_to_html(item.spans)}</li>")
                body_parts.append(f"<{tag}>\n  " + "\n  ".join(items) + f"\n</{tag}>")

            elif isinstance(node, TableNode):
                rows_html: list[str] = []
                if node.headers:
                    th_cells = "".join(f"<th>{_spans_to_html(c.spans)}</th>" for c in node.headers.cells)
                    rows_html.append(f"  <thead><tr>{th_cells}</tr></thead>")
                tbody_rows: list[str] = []
                for row in node.rows:
                    rendered_cells: list[str] = []
                    for c in row.cells:
                        cell_html = _spans_to_html(c.spans).strip()
                        rendered_cells.append(f"<td>{cell_html or 'n/a'}</td>")
                    tbody_rows.append(f"  <tr>{''.join(rendered_cells)}</tr>")
                rows_html.append("  <tbody>\n  " + "\n  ".join(tbody_rows) + "\n  </tbody>")
                caption_html = f"<caption>{html.escape(node.caption)}</caption>\n" if node.caption else ""
                body_parts.append(f"<table>\n{caption_html}" + "\n".join(rows_html) + "\n</table>")

            elif isinstance(node, CodeBlockNode):
                lang_cls = f' class="language-{html.escape(node.language)}"' if node.language else ""
                escaped_code = html.escape(node.code)
                body_parts.append(f"<pre><code{lang_cls}>{escaped_code}</code></pre>")

            elif isinstance(node, CalloutNode):
                kind_lower = node.kind.value.lower()
                content_html: list[str] = []
                for b in node.blocks:
                    if isinstance(b, ParagraphNode):
                        content_html.append(f"<p>{_spans_to_html(b.spans)}</p>")
                inner = "".join(content_html)
                title_html = f'<div class="callout-title"><strong>{html.escape(node.title)}</strong></div>'
                body_parts.append(f'<div class="callout callout-{kind_lower}">\n{title_html}\n{inner}\n</div>')

            elif isinstance(node, ImageNode):
                safe_url = html.escape(node.url, quote=True)
                safe_alt = html.escape(node.alt_text or node.caption, quote=True)
                caption = f"<figcaption>{html.escape(node.caption)}</figcaption>" if node.caption else ""
                body_parts.append(f'<figure><img src="{safe_url}" alt="{safe_alt}">{caption}</figure>')

            elif isinstance(node, DividerNode):
                body_parts.append("<hr>")

            elif isinstance(node, PageBreakNode):
                body_parts.append('<div class="page-break"></div>')

        if charts:
            body_parts.append("<h2>Charts &amp; Data Tables</h2>")
            for ch in charts:
                body_parts.append(render_svg_chart_block(ch))

        if citations:
            items_html = "".join(f"<li>{html.escape(str(c))}</li>" for c in citations if str(c).strip())
            if items_html:
                body_parts.append(f"<section class=\"citations\"><h2>Sources &amp; Citations</h2><ol>{items_html}</ol></section>")

        content_html_str = "\n".join(body_parts)
        safe_title = html.escape(doc.title)
        meta = report_meta or {}
        meta_line = html.escape(
            f"Author: {meta.get('author') or 'HINAA Studio'} · Category: {meta.get('category') or 'Report'} · Source: {meta.get('source') or 'Verified Output'}"
        )

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{safe_title}</title>
  <style>
    @page {{
      size: A4;
      margin: 18mm 16mm;
    }}
    :root {{
      --font-sans: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace;
      --bg: #ffffff;
      --fg: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --accent: #4f46e5;
      --code-bg: #f8fafc;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0f172a;
        --fg: #f8fafc;
        --muted: #cbd5e1;
        --border: #334155;
        --code-bg: #1e293b;
      }}
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    html, body {{
      margin: 0 auto;
      max-width: 100%;
      overflow-x: hidden;
      font-family: var(--font-sans);
      color: var(--fg);
      background-color: var(--bg);
      line-height: 1.55;
      overflow-wrap: anywhere;
    }}
    body {{
      max-width: 780px;
      padding: 2rem 1.5rem;
    }}
    .report-meta {{ color: var(--muted); font-size: 0.9rem; margin-top: 0.25rem; }}
    h1, h2, h3, h4, h5, h6 {{ line-height: 1.25; margin-top: 1.35em; margin-bottom: 0.5em; font-weight: 600; break-after: avoid; page-break-after: avoid; }}
    h1 {{ font-size: 2rem; border-bottom: 2px solid var(--border); padding-bottom: 0.3em; margin-top: 0; }}
    h2 {{ font-size: 1.45rem; border-bottom: 1px solid var(--border); padding-bottom: 0.2em; }}
    h3 {{ font-size: 1.15rem; }}
    code {{ font-family: var(--font-mono); background: var(--code-bg); padding: 0.15em 0.35em; border-radius: 4px; font-size: 0.88em; }}
    pre {{ background: var(--code-bg); border: 1px solid var(--border); padding: 0.85rem; border-radius: 8px; overflow-x: auto; white-space: pre-wrap; break-inside: avoid; page-break-inside: avoid; }}
    pre code {{ background: none; padding: 0; }}
    table {{ width: 100%; border-collapse: collapse; margin: 1.2rem 0; break-inside: avoid; page-break-inside: avoid; }}
    thead {{ display: table-header-group; }}
    th, td {{ border: 1px solid var(--border); padding: 0.6rem; text-align: left; font-size: 0.92rem; }}
    th {{ background: var(--code-bg); font-weight: 600; }}
    figure, .chart-block {{ margin: 1.25rem 0; padding: 0.75rem; border: 1px solid var(--border); border-radius: 8px; break-inside: avoid; page-break-inside: avoid; background: #ffffff; color: #0f172a; }}
    figcaption {{ font-size: 0.9rem; color: #334155; margin-bottom: 0.5rem; }}
    img, svg {{ max-width: 100%; height: auto; }}
    hr {{ border: 0; border-top: 1px solid var(--border); margin: 1.5rem 0; }}
    .callout {{ border-left: 4px solid #3b82f6; background: rgba(59, 130, 246, 0.08); padding: 0.9rem; border-radius: 0 8px 8px 0; margin: 1.2rem 0; break-inside: avoid; page-break-inside: avoid; }}
    .callout-tip {{ border-color: #10b981; background: rgba(16, 185, 129, 0.08); }}
    .callout-important {{ border-color: #8b5cf6; background: rgba(139, 92, 246, 0.08); }}
    .callout-warning {{ border-color: #f59e0b; background: rgba(245, 158, 11, 0.08); }}
    .callout-caution {{ border-color: #ef4444; background: rgba(239, 68, 68, 0.08); }}
    .page-break {{ break-after: page; page-break-after: always; }}
    @media print {{
      :root {{
        --bg: #ffffff;
        --fg: #0f172a;
        --muted: #334155;
        --border: #cbd5e1;
        --code-bg: #f8fafc;
      }}
      body {{ max-width: 100%; width: 100%; padding: 0; font-size: 10.5pt; color: #0f172a; background: #ffffff; }}
      .page-break {{ break-after: page; page-break-after: always; }}
    }}
  </style>
</head>
<body>
<header>
  <h1>{safe_title}</h1>
  <p class="report-meta">{meta_line}</p>
</header>
<main>
{content_html_str}
</main>
</body>
</html>
"""
