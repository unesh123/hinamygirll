import pytest
from pathlib import Path
from hinaa_api.tools.document_generate import document_generate_handler


@pytest.mark.asyncio
async def test_generate_docx_document():
    content = """# Executive Briefing
This is a high-level briefing on autonomous agent capabilities.
## Key Objectives
- Secure sandbox isolation
- Native system tools
- Multi-format document generation
"""
    res = await document_generate_handler(
        title="Q4 System Architecture",
        content=content,
        format="docx",
        author="HINAA Engineering",
    )
    assert res["status"] == "success"
    assert res["format"] == "docx"
    assert res["validationStatus"] == "validated"
    assert res["fileSizeBytes"] > 1000
    assert Path(res["canonicalPath"]).exists()


@pytest.mark.asyncio
async def test_generate_pdf_document():
    content = """# Security Audit Receipt
All perimeter checks and capability tests have successfully passed.
## Verification Summary
Verified zero prompt leaks, strict sandbox bounds, and approval gating.
"""
    res = await document_generate_handler(
        title="Security Compliance Report",
        content=content,
        format="pdf",
        author="SecOps Lead",
    )
    assert res["status"] == "success"
    assert res["format"] == "pdf"
    assert res["validationStatus"] == "validated"
    assert res["pageCount"] >= 1
    assert Path(res["canonicalPath"]).exists()


@pytest.mark.asyncio
async def test_generate_pptx_presentation():
    content = """# Autonomous Agency Roadmap
## Slide 1: Foundation
Robust sandbox, ReAct loop, durable task manager.
## Slide 2: Extensibility
Native Git, Accessibility Tree, isolated Python sandbox.
"""
    res = await document_generate_handler(
        title="Agent Engine 2026",
        content=content,
        format="pptx",
        author="HINAA Studio",
    )
    assert res["status"] == "success"
    assert res["format"] == "pptx"
    assert res["validationStatus"] == "validated"
    assert Path(res["canonicalPath"]).exists()


@pytest.mark.asyncio
async def test_generate_xlsx_spreadsheet():
    content = """
| Metric Name | Q1 Target | Q2 Actual | Variance | Status |
| Latency P99 | 150ms | 120ms | -30ms | Passed |
| Security Score | 100% | 100% | 0% | Verified |
| Accuracy Baseline | 95% | 97.5% | +2.5% | Outperformed |
"""
    res = await document_generate_handler(
        title="Q2 Telemetry Summary",
        content=content,
        format="xlsx",
        author="Data Ops",
    )
    assert res["status"] == "success"
    assert res["format"] == "xlsx"
    assert res["validationStatus"] == "validated"
    assert res["visualQAPassed"] is True
    assert res["fileSizeBytes"] > 500
    assert Path(res["canonicalPath"]).exists()
