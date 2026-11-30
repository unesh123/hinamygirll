from __future__ import annotations

from pathlib import Path
import pytest

from hinaa_api.tools import document_generate, pdf_generate


@pytest.mark.asyncio
async def test_document_generator_docx_export(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(document_generate, "DOCS_DIR", tmp_path)
    result = await document_generate.document_generate_handler(
        document_generate.GenerateDocumentParams(
            topic="Quantum Computing and Shor Algorithm",
            content="# Quantum Foundations\n\nThese supplied notes are the source for this document export.",
            title="Quantum Foundations",
            format="docx",
        )
    )

    assert result["status"] == "success"
    assert result["format"] == "docx"
    assert result["downloadUrl"].startswith("/api/v1/generated-docs/")
    assert result["fileSizeBytes"] > 1000
    doc_file = tmp_path / f"{result['docId']}_{result['filename']}"
    assert doc_file.exists()


@pytest.mark.asyncio
async def test_document_generator_pdf_delegation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(document_generate, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(pdf_generate, "DOCS_DIR", tmp_path)
    result = await document_generate.document_generate_handler(
        document_generate.GenerateDocumentParams(
            topic="World War II Causes",
            content="# Historical Notes\n\nThese supplied notes are the source for this PDF export.",
            format="pdf",
        )
    )

    assert result["status"] == "success"
    assert result["format"] == "pdf"
    assert result["downloadUrl"].startswith("/api/v1/generated-docs/")


@pytest.mark.asyncio
async def test_print_html_and_paired_a4_pdf_with_svg_chart_citations_and_no_clipping(tmp_path: Path) -> None:
    import asyncio
    from pypdf import PdfReader

    from hinaa_api.harness.loop_tools import validate_action
    from hinaa_api.harness.render_critique import inspect_html_render_sync
    from hinaa_api.harness.tool_surface import build_surface

    res = await document_generate.export_print_html_and_pdf(
        title="HINA Quarterly Telemetry & Export Audit",
        content=(
            "## Executive Summary\n\n"
            "All subsystems completed end-to-end verification checks. Missing benchmark rows remain marked explicitly.\n\n"
            "## Performance Table\n\n"
            "| Subsystem | Score | Notes |\n"
            "| --- | --- | --- |\n"
            "| Beat Sync | 98.4% | Verified against 15s FFmpeg render |\n"
            "| Pending External | | Awaiting upstream sync |\n"
        ),
        report_name="audit_sample",
        charts=[
            {
                "title": "Render Latency by Stage",
                "x_label": "Stage",
                "y_label": "Duration",
                "unit": "s",
                "citation": "Internal pytest benchmark harness (run #42)",
                "data": [
                    {"label": "Asset Fetch", "value": 1.4},
                    {"label": "Motion Render", "value": 6.2},
                    {"label": "Deferred Job", "value": None, "citation": "Not yet measured"},
                ],
            }
        ],
        citations=[
            "Internal pytest benchmark harness (run #42)",
            "FFmpeg EBU R128 loudness verification log",
        ],
        reports_dir=tmp_path,
    )

    assert res["status"] == "success"
    html_file = Path(res["html_path"])
    pdf_file = Path(res["pdf_path"])
    assert html_file.exists() and html_file.name == "audit_sample.html"
    assert pdf_file.exists() and pdf_file.name == "audit_sample.pdf"
    assert res["pageCount"] >= 1

    html_text = html_file.read_text(encoding="utf-8")
    assert "@page" in html_text
    assert "size: A4" in html_text
    assert "@media print" in html_text
    assert "break-inside: avoid" in html_text
    assert "<svg" in html_text
    assert "Stage" in html_text and "Duration" in html_text
    assert "<table>" in html_text
    assert ">n/a<" in html_text
    assert "Internal pytest benchmark harness (run #42)" in html_text
    assert "lorem ipsum" not in html_text.lower()

    reader = PdfReader(pdf_file)
    assert len(reader.pages) >= 1
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "HINA Quarterly" in extracted or "Executive Summary" in extracted

    # Verify HTML at A4 viewport (794x1123 px at 96dpi) has zero horizontal clipping/overflow
    critique = await asyncio.to_thread(inspect_html_render_sync, html_file, width=794, height=1123)
    assert critique.metrics["scrollWidth"] <= 794
    assert not any(f.defect in ("overflow", "text_clipped", "blank_frame") for f in critique.findings)

    # Verify Runtime A surface reachability for document_generate, pdf_generate, and export_print_report
    surface = {s.name: s for s in build_surface()}
    for name in ("document_generate", "pdf_generate", "export_print_report"):
        assert name in surface
    ok_spec, _, ok_err = validate_action(
        {"type": "export_print_report", "title": "R", "content": "Real notes", "confirm": True},
        surface=surface,
    )
    assert ok_spec is not None and ok_err is None
    bad_spec, _, bad_err = validate_action(
        {"type": "export_print_report", "title": "R", "content": "Real notes", "confirm": True},
        surface={s.name: s for s in build_surface(enabled={"read_file"})},
    )
    assert bad_spec is None and bad_err and "unknown action type" in bad_err
