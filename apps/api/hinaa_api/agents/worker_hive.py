"""
Autonomous Background Worker Hive for HINAA.

Enables multi-agent parallel task execution across research, document synthesis,
presentation authoring, and creative visual generation.
"""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
import uuid
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

SUPPORTED_TASKS = {"research", "pdf", "pptx", "creative"}


class WorkerHive:
    """Orchestrates autonomous worker subagents concurrently."""

    async def execute_mission(
        self,
        mission: str,
        tasks: Optional[List[str]] = None,
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Decompose mission and execute research, PDF, PPTX, and creative subagents in parallel."""
        mission_clean = mission.strip()
        cid = conversation_id or str(uuid.uuid4())

        if tasks is not None and len(tasks) == 0:
            return {
                "status": "error",
                "mission": mission_clean,
                "conversationId": cid,
                "deliverables": {},
                "errors": ["empty_tasks"],
            }

        requested_list = tasks if tasks is not None else ["research", "pdf", "pptx", "creative"]
        requested = [t for t in requested_list if t in SUPPORTED_TASKS]
        if not requested:
            return {
                "status": "error",
                "mission": mission_clean,
                "conversationId": cid,
                "deliverables": {},
                "errors": ["unsupported_tasks"],
            }

        deliverables: Dict[str, Any] = {}
        pending: Dict[str, Any] = {}
        errors: List[str] = []

        started = time.monotonic()
        workers = {}

        async def timed(name, operation, dependencies=()):
            record = {"dependsOn": list(dependencies), "startedMs": round((time.monotonic() - started) * 1000)}
            workers[name] = record
            try:
                await operation()
            except Exception:
                logger.exception("Worker %s failed", name)
                errors.append(name)
            finally:
                record["durationMs"] = round((time.monotonic() - started) * 1000) - record["startedMs"]
                record["status"] = "processing" if name in pending else "failed" if name in errors else "completed"

        sections = None
        content_str = None

        async def research():
            nonlocal sections
            from ..tools.pdf_generate import _research_body
            sections = await _research_body(mission_clean)
            if not sections:
                errors.append("research")
            elif "research" in requested:
                deliverables["research"] = {"sectionCount": len(sections), "status": "completed", "sections": sections}

        async def documents():
            nonlocal content_str
            await timed("research", research)
            formats = [fmt for fmt in ("pdf", "pptx") if fmt in requested]
            if not sections:
                for fmt in formats:
                    errors.append(fmt)
                    workers[fmt] = {"status": "blocked", "dependsOn": ["research"]}
                return
            lines = [f"# {mission_clean}"]
            for heading, body in sections:
                lines.append(f"## {heading}")
                if isinstance(body, list):
                    lines.extend(f"- {item}" for item in body)
                else:
                    lines.append(str(body))
            content_str = "\n".join(lines)
            await asyncio.gather(*(timed(fmt, lambda fmt=fmt: _run_doc(fmt), ("research",)) for fmt in formats))

        async def _run_doc(fmt: str) -> None:
            if not sections:
                return
            from ..tools.document_generate import document_generate_handler, GenerateDocumentParams
            try:
                doc_title = f"{mission_clean}: Technical Dossier" if fmt == "pdf" else f"{mission_clean} Presentation"
                res = await document_generate_handler(GenerateDocumentParams(
                    title=doc_title,
                    topic=mission_clean,
                    content=content_str,
                    format=fmt,
                ))
                if (
                    isinstance(res, dict)
                    and res.get("status") == "success"
                    and res.get("validationStatus") == "validated"
                    and res.get("canonicalPath")
                    and Path(res["canonicalPath"]).is_file()
                ):
                    deliverables[fmt] = res
                else:
                    errors.append(fmt)
            except Exception as e:
                logger.warning("%s worker failed: %s", fmt.upper(), e)
                errors.append(fmt)

        async def _run_creative() -> None:
            from ..tools.image_generate import image_generate_handler, ImageGenerateParams
            try:
                prompt = (
                    f"Masterpiece architectural and conceptual illustration representing {mission_clean}, "
                    f"highly detailed, cinematic volumetric lighting, 8k resolution, elegant aesthetic"
                )
                res = await image_generate_handler(ImageGenerateParams(prompt=prompt))
                if isinstance(res, dict) and res.get("status") == "processing":
                    pending["creative"] = res
                elif isinstance(res, dict) and res.get("status") == "success" and (res.get("imageUrl") or res.get("url")):
                    deliverables["creative"] = res
                else:
                    errors.append("creative")
            except Exception as e:
                logger.warning("Creative worker failed: %s", e)
                errors.append("creative")

        # Creative work is independent of the shared research document.
        branches = []
        if any(t in requested for t in ("research", "pdf", "pptx")):
            branches.append(documents())
        if "creative" in requested:
            branches.append(timed("creative", _run_creative))
        await asyncio.gather(*branches)
        if pending:
            status = "processing"
        elif errors:
            status = "partial" if deliverables else "error"
        else:
            status = "success"

        result_payload: Dict[str, Any] = {
            "status": status,
            "mission": mission_clean,
            "conversationId": cid,
            "deliverables": deliverables,
            "workers": workers,
            "elapsedMs": round((time.monotonic() - started) * 1000),
        }
        if pending:
            result_payload["pending"] = pending
        if errors:
            result_payload["errors"] = errors

        result_payload["summary"] = (
            f"{len(deliverables)} ready, {len(pending)} processing, {len(errors)} failed or blocked."
        )
        return result_payload


worker_hive = WorkerHive()
