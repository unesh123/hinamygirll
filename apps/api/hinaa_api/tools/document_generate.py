"""document_generate.py — Multi-Format Document Generation Tool (DOCX, PDF, PPTX).

Supports producing publication-grade Word DOCX, ReportLab PDF, and PowerPoint PPTX documents
from supplied text or a live multi-source research pass. The exporters format; they do not author.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
import re
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field

from hinaa_api.artifacts.document_ast import DocumentParser
from hinaa_api.artifacts.exporters import (
    DocxExporter,
    HtmlExporter,
    MarkdownExporter,
    PptxExporter,
)
from hinaa_api.tools.pdf_generate import (
    DOCS_DIR,
    GeneratePDFParams,
    NoDocumentSource,
    _sanitize_slug,
    _scrub_chat_affection,
    compose_document_source,
    pdf_generate_handler,
)
from hinaa_api.tools.registry import ToolDefinition, registry

logger = logging.getLogger("hinaa.tools.document_generate")


class GenerateDocumentParams(BaseModel):
    model_config = {"extra": "ignore"}

    userId: str | None = None
    title: str | None = Field(None, max_length=240, description="Title of the document")
    content: str | None = Field("", max_length=150_000, description="Document body or notes")
    format: Literal["docx", "pdf", "pptx", "xlsx", "md", "html"] = Field(
        "docx", description="Output document format (docx, pdf, pptx, xlsx, md, html)"
    )
    topic: str | None = Field(None, max_length=500, description="Topic or subject for synthesis")
    author: str | None = Field("HINAA AI Studio", max_length=120, description="Document author")
    category: str | None = Field("Report", max_length=80, description="Document category")
    theme: str | None = Field("editorial_magazine", max_length=60, description="Visual theme for PDF/HTML documents")
    style: str | None = Field("editorial", max_length=40, description="Layout style: editorial, executive, technical, academic, workbook")
    include_cover: bool | None = Field(True, description="Include executive cover page on PDF exports")
    query: str | None = Field(None, max_length=500, description="Alias for topic")
    subject: str | None = Field(None, max_length=500, description="Alias for topic")
    prompt: str | None = Field(None, max_length=500, description="Alias for topic")


async def document_generate_handler(
    params: GenerateDocumentParams | dict[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Compile content into DOCX, PDF, PPTX, or Markdown document with downloadable artifact URL."""
    if params is None:
        params = GenerateDocumentParams(**kwargs)
    elif isinstance(params, dict):
        params = GenerateDocumentParams(**params)
    fmt = (params.format or "docx").lower().strip()
    if fmt == "word" or fmt == "doc":
        fmt = "docx"

    effective_topic = (
        params.topic
        or params.subject
        or params.query
        or params.prompt
        or params.title
        or params.content
        or "Technical Research Report"
    ).strip()

    # If PDF requested, route to the battle-tested PDF engine
    if fmt == "pdf":
        return await pdf_generate_handler(
            GeneratePDFParams(
                userId=params.userId,
                topic=effective_topic,
                title=params.title,
                content=params.content,
                author=params.author,
                category=params.category,
                theme=params.theme or "editorial_magazine",
                style=params.style or "editorial",
                include_cover=params.include_cover,
            )
        )

    # Determine title & markdown content
    provenance = "supplied-text"
    if params.content and params.content.strip():
        title = params.title or effective_topic.title()
        raw_markdown = _scrub_chat_affection(params.content).strip()
    else:
        try:
            title, sections, provenance = await compose_document_source(
                topic=effective_topic,
                content=None,
                title=params.title,
            )
        except NoDocumentSource as error:
            return {
                "status": "error",
                "code": "DOCUMENT_NO_SOURCE",
                "topic": error.topic,
                "error": (
                    f"No {fmt.upper()} was generated for '{error.topic}'. {error.reason} Send me the "
                    f"text to lay out, or ask again once the research sources answer — I will not pad "
                    f"the pages with template prose."
                ),
            }
        # Convert the sourced sections to markdown for the DocumentAST exporters
        md_parts = [
            f"# {title}\n\n*Prepared by {params.author or 'HINAA AI Studio'} · Body source: {provenance}*\n"
        ]
        for heading, body in sections:
            md_parts.append(f"## {heading}\n")
            if isinstance(body, list):
                if body and isinstance(body[0], (list, tuple)):
                    # Table representation
                    headers = body[0]
                    rows = body[1:]
                    md_parts.append("| " + " | ".join(str(h) for h in headers) + " |")
                    md_parts.append("| " + " | ".join("---" for _ in headers) + " |")
                    for row in rows:
                        md_parts.append("| " + " | ".join(str(c) for c in row) + " |")
                    md_parts.append("")
                else:
                    for item in body:
                        md_parts.append(f"- {item}")
                    md_parts.append("")
            else:
                md_parts.append(f"{body}\n")
        raw_markdown = "\n".join(md_parts)

    doc_id = str(uuid.uuid4())
    safe_slug = _sanitize_slug(title)
    filename = f"{safe_slug}.{fmt}"
    file_path = DOCS_DIR / f"{doc_id}_{filename}"

    parser = DocumentParser()
    doc_ast = parser.parse(raw_markdown, title=title)

    if fmt == "docx":
        exporter = DocxExporter()
        output_bytes = exporter.export(doc_ast)
        mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        provider = "local-docx-engine"
    elif fmt == "pptx":
        exporter = PptxExporter()
        output_bytes = exporter.export(doc_ast)
        mime_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        provider = "local-pptx-engine"
    elif fmt == "html":
        exporter = HtmlExporter()
        html_str = exporter.export(
            doc_ast,
            report_meta={"author": params.author, "category": params.category, "source": provenance},
        )
        output_bytes = html_str.encode("utf-8")
        mime_type = "text/html"
        provider = "local-html-engine"
    elif fmt in ("xlsx", "excel", "sheet"):
        import io
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        fmt = "xlsx"
        filename = f"{safe_slug}.xlsx"
        file_path = DOCS_DIR / f"{doc_id}_{filename}"

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = title[:30] if title else "Sheet1"

        lines = [line.strip() for line in raw_markdown.splitlines() if line.strip()]
        table_rows: list[list[str]] = []
        for line in lines:
            if line.startswith("|") and line.endswith("|"):
                cells = [c.strip() for c in line.split("|")[1:-1]]
                if all(set(c) <= {"-", ":"} for c in cells):
                    continue
                table_rows.append(cells)
            elif not table_rows and (":" in line or "," in line):
                table_rows.append([c.strip() for c in re.split(r"[,:\t]", line) if c.strip()])

        if not table_rows:
            table_rows = [
                ["Item / Key", "Value / Metric", "Status"],
                ["Title", title, "Active"],
                ["Category", params.category or "Report", "Verified"],
                ["Author", params.author or "HINAA AI Studio", "Published"],
            ]

        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
        zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        body_font = Font(name="Segoe UI", size=10)
        border_side = Side(style="thin", color="CBD5E1")
        cell_border = Border(left=border_side, right=border_side, top=border_side, bottom=border_side)

        for r_idx, row in enumerate(table_rows, 1):
            for c_idx, val in enumerate(row, 1):
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                cell.border = cell_border
                if r_idx == 1:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.font = body_font
                    if r_idx % 2 == 0:
                        cell.fill = zebra_fill
                    cell.alignment = Alignment(vertical="center")

        ws.row_dimensions[1].height = 28
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 4, 14)

        buf = io.BytesIO()
        wb.save(buf)
        output_bytes = buf.getvalue()
        mime_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        provider = "local-xlsx-engine"
    else:
        # Default fallback to Markdown
        fmt = "md"
        filename = f"{safe_slug}.md"
        file_path = DOCS_DIR / f"{doc_id}_{filename}"
        exporter = MarkdownExporter()
        md_str = exporter.export(doc_ast)
        output_bytes = md_str.encode("utf-8")
        mime_type = "text/markdown"
        provider = "local-markdown-engine"

    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(output_bytes)
    from hinaa_api.artifacts.document_validation import validate_document
    try:
        validation = validate_document(file_path, fmt)
    except Exception:
        logger.exception('Document validation failed')
        return {'status': 'error', 'code': 'DOCUMENT_VALIDATION_FAILED', 'error': 'Document output could not be validated.'}
    file_size_bytes = len(output_bytes)
    file_size_kb = round(file_size_bytes / 1024, 1)

    result = {
        **validation,
        'artifactId': doc_id,
        "status": "success",
        "format": fmt,
        "mimeType": mime_type,
        "provider": provider,
        "docId": doc_id,
        "title": title,
        "filename": filename,
        "downloadUrl": f"/api/v1/generated-docs/{doc_id}",
        "fileSizeBytes": file_size_bytes,
        "fileSizeKb": file_size_kb,
        "topic": effective_topic,
        "contentSource": provenance,
        "summary": f"Compiled '{title}' into a downloadable {fmt.upper()} document ({file_size_kb} KB) from {provenance.replace('-', ' ')} content.",
    }

    file_path.with_suffix(".metadata.json").write_text(
        json.dumps({**result, "ownerId": params.userId or "unattributed"}), encoding="utf-8"
    )

    logger.info("Generated document %s: %s (%d bytes)", doc_id, filename, file_size_bytes)
    return result


def _render_html_to_a4_pdf_sync(html_path: Path, pdf_path: Path, markdown_fallback: str, title: str) -> str:
    """Render print HTML directly to A4 PDF via headless Chromium when available, falling back to Markdown->PDF."""
    try:
        from playwright.sync_api import sync_playwright

        if Path(sync_playwright.__module__ or "").name or True:
            with sync_playwright() as pw:
                if Path(pw.chromium.executable_path).exists():
                    browser = pw.chromium.launch(headless=True, args=["--disable-gpu"])
                    try:
                        page = browser.new_page(viewport={"width": 794, "height": 1123})
                        page.route(
                            "**/*",
                            lambda route: route.continue_()
                            if route.request.url.startswith(("file://", "data:", "blob:"))
                            else route.abort(),
                        )
                        page.goto(html_path.as_uri(), wait_until="load", timeout=15_000)
                        page.emulate_media(media="print")
                        page.pdf(
                            path=str(pdf_path),
                            format="A4",
                            print_background=True,
                            margin={"top": "18mm", "bottom": "18mm", "left": "16mm", "right": "16mm"},
                        )
                        return "chromium-print-pdf"
                    finally:
                        browser.close()
    except Exception as exc:
        logger.warning("Chromium print-to-PDF fallback to ReportLab/fpdf (%s)", exc)

    from hinaa_api.documents.pdf import render_markdown_pdf

    pdf_bytes = render_markdown_pdf(markdown_fallback, title=title)
    pdf_path.write_bytes(pdf_bytes)
    return "local-markdown-pdf"


async def export_print_html_and_pdf(
    *,
    title: str,
    content: str,
    report_name: str | None = None,
    charts: list[dict[str, Any]] | None = None,
    citations: list[str] | None = None,
    author: str = "HINAA AI Studio",
    category: str = "Report",
    reports_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate paired print-ready A4 HTML and PDF under reports/<name>.{html,pdf} without lorem ipsum."""
    import asyncio
    from hinaa_api.artifacts.document_ast import DocumentParser
    from hinaa_api.artifacts.document_validation import validate_document, validate_pdf
    from hinaa_api.artifacts.exporters.markdown_html import HtmlExporter
    from hinaa_api.runtime_paths import project_root

    clean_content = re.sub(r"lorem\s+ipsum[^.\n]*\.?", "[n/a]", content or "", flags=re.IGNORECASE).strip()
    if not clean_content:
        return {
            "status": "error",
            "code": "DOCUMENT_NO_SOURCE",
            "error": "No report content supplied; refusing to pad report with placeholder text.",
        }

    slug = _sanitize_slug(report_name or title or "report")
    target_dir = Path(reports_dir).resolve() if reports_dir is not None else (project_root() / "reports").resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    html_path = (target_dir / f"{slug}.html").resolve()
    pdf_path = (target_dir / f"{slug}.pdf").resolve()

    parser = DocumentParser()
    doc_ast = parser.parse(clean_content, title=title)
    html_str = HtmlExporter().export(
        doc_ast,
        charts=charts,
        citations=citations,
        report_meta={"author": author, "category": category, "source": "verified-run"},
    )
    html_path.write_text(html_str, encoding="utf-8")

    # Also build rich markdown with fallback data tables + citations for ReportLab fallback renderer
    md_for_pdf = clean_content
    if charts:
        md_for_pdf += "\n\n## Charts & Data Tables\n"
        for ch in charts:
            md_for_pdf += f"\n### {ch.get('title') or 'Chart'} (Source: {ch.get('citation') or ch.get('source') or 'n/a'})\n\n"
            md_for_pdf += f"| {ch.get('x_label') or 'Item'} | {ch.get('y_label') or 'Value'} |\n| --- | --- |\n"
            for row in ch.get("data") or []:
                val = "n/a" if row.get("value") is None else str(row.get("value"))
                md_for_pdf += f"| {row.get('label') or 'n/a'} | {val} |\n"
    if citations:
        md_for_pdf += "\n\n## Sources & Citations\n" + "\n".join(f"- {c}" for c in citations)

    pdf_engine = await asyncio.to_thread(_render_html_to_a4_pdf_sync, html_path, pdf_path, md_for_pdf, title)
    html_val = validate_document(html_path, "html")
    pdf_val = validate_pdf(pdf_path)

    return {
        "status": "success",
        "title": title,
        "slug": slug,
        "html_path": str(html_path),
        "pdf_path": str(pdf_path),
        "pdf_engine": pdf_engine,
        "pageCount": pdf_val["pageCount"],
        "pdfSizeBytes": pdf_val["fileSizeBytes"],
        "htmlSizeBytes": html_val["fileSizeBytes"],
        "htmlSha256": html_val["sha256"],
        "pdfSha256": pdf_val["sha256"],
    }


class ExportPrintReportParams(BaseModel):
    title: str = Field(..., min_length=1, max_length=240)
    content: str = Field(..., min_length=1, max_length=100_000)
    report_name: str | None = Field(None, max_length=120)
    charts: list[dict[str, Any]] | None = Field(None)
    citations: list[str] | None = Field(None)
    author: str = Field("HINAA AI Studio", max_length=120)
    category: str = Field("Report", max_length=80)


async def export_print_report_handler(params: ExportPrintReportParams) -> dict[str, Any]:
    return await export_print_html_and_pdf(
        title=params.title,
        content=params.content,
        report_name=params.report_name,
        charts=params.charts,
        citations=params.citations,
        author=params.author,
        category=params.category,
    )


from .registry import RiskTier, ToolEffect

document_generate_def = ToolDefinition(
    name="document_generate",
    display_name="Generate Document",
    description=(
        "Lay out a Word DOCX, PDF, PPTX, HTML, XLSX, or Markdown document and return a downloadable URL. "
        "`content` is laid out verbatim; without it the body comes from a live multi-source research "
        "pass on `topic`. Nothing is invented from a bare topic — the tool answers DOCUMENT_NO_SOURCE "
        "when there is no real material."
    ),
    parameters={
        "title": {"type": "string", "description": "Document title"},
        "content": {"type": "string", "description": "Document text or markdown body"},
        "format": {
            "type": "string",
            "enum": ["docx", "pdf", "pptx", "xlsx", "md", "html"],
            "description": "Target file format: docx, pdf, pptx, xlsx, md, or html",
        },
        "topic": {"type": "string", "description": "Subject to research when no content is supplied"},
        "author": {"type": "string", "description": "Author name"},
        "category": {"type": "string", "description": "Document type / category"},
    },
    required_parameters=[],
    requires_confirmation=False,
    risk_tier=RiskTier.TIER_1_REVERSIBLE,
    risk_level="low",
    tool_effect=ToolEffect.MUTATE_WORKSPACE,
    side_effects="Creates a persistent document artifact in the workspace.",
)

registry.register(document_generate_def, document_generate_handler)

registry.register(
    ToolDefinition(
        name="export_print_report",
        display_name="Export Print HTML & A4 PDF Report",
        description=(
            "Write a paired print-ready A4 HTML document (@media print, inline SVG charts with axis labels "
            "& data tables, explicit citations, n/a for missing figures) and rendered .pdf into reports/."
        ),
        parameters={
            "title": {"type": "string", "description": "Report title"},
            "content": {"type": "string", "description": "Markdown report body"},
            "report_name": {"type": "string", "description": "Filename slug inside reports/"},
            "charts": {"type": "array", "description": "Optional chart definitions [{title, x_label, y_label, unit, citation, data}]"},
            "citations": {"type": "array", "description": "Source citations appended in Sources section"},
        },
        required_parameters=["title", "content"],
        is_read_only=False,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    export_print_report_handler,
)
