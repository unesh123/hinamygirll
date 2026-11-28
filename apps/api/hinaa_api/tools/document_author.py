"""Draft original, self-contained documents before sending them to the file exporters."""
from __future__ import annotations

import asyncio
import json
import re

from pydantic import BaseModel, Field

from ..artifacts.document_design import DocumentDesign
from .request_contract import interpret_request


class DocumentDraft(BaseModel):
    design: DocumentDesign = Field(default_factory=DocumentDesign)
    title: str = Field(min_length=1, max_length=240)
    body: str = Field(min_length=60, max_length=90_000)


def original_document_formats(text: str) -> list[str]:
    clauses = interpret_request(text).clauses
    if len(clauses) != 1 or clauses[0].mode != "execute":
        return []
    formats = clauses[0].deliverables
    if not formats or set(formats) - {"pdf", "docx"}:
        return []
    # A standalone writing brief has a named subject and a creation verb.
    # Conversion, supplied material and sourced research use their existing paths.
    if not re.search(r"\b(?:write|draft|prepare|create|make|generate|design)\b", text, re.I):
        return []
    has_subject = re.search(r"\b(?:about|for|on|teaching|explaining|covering)\s+\S", text, re.I)
    has_genre = re.search(r"\b(?:flyer|poster|workbook|worksheet|guide|invitation|brochure|newsletter|proposal|handbook)\b", text, re.I)
    if not (has_subject or has_genre):
        return []
    if re.search(r"\b(?:research|citations?|sources?|latest|current|based on|above|previous|attached|supplied|following|exact|our conversation)\b", text, re.I):
        return []
    return formats


def _long_form(brief: str) -> bool:
    """Apply the depth check to teaching and reference documents with room to expand."""
    if re.search(
        r"\b(?:short|concise|brief|flyer|poster|invitation|one[- ]pager|summary|cheat sheet)\b|"
        r"\b(?:one|single|1)[- ]pages?\b|\b\d+[\s-]*(?:words?|pages?)\b", brief, re.I
    ):
        return False
    if re.search(
        r"\b(?:guide|handbook|manual|tutorial|lesson|workbook|report|detailed|comprehensive|in[- ]depth)\b",
        brief, re.I,
    ):
        return True
    return bool(re.search(r"\b(?:document|pdf|docx)\s+(?:about|on|explaining|teaching)\b", brief, re.I))


def _word_limits(brief: str) -> tuple[int, int] | None:
    """Resolve explicit length bounds before falling back to the long-guide preference."""
    number = r"(\d[\d,]*)"
    unit = r"[\s-]*words?\b"
    def value(match, group=1):
        return int(match[group].replace(",", ""))

    span = re.search(number + r"\s*(?:to|through|[-–—])\s*" + number + unit, brief, re.I)
    if span:
        low, high = value(span), value(span, 2)
        return (low, high) if 0 < low <= high else None

    lower = re.search(r"\b(more than|over|at least|minimum of)\s+" + number + unit, brief, re.I)
    upper = re.search(r"\b(under|less than|at most|up to|no more than)\s+" + number + unit, brief, re.I)
    if lower and upper and upper.start() <= lower.start() < upper.end():
        lower = None
    if lower or upper:
        low = value(lower, 2) + (lower[1].lower() in {"more than", "over"}) if lower else 1
        high = value(upper, 2) - (upper[1].lower() in {"under", "less than"}) if upper else max(1800, low + low // 2)
        return (low, high) if low <= high else None

    return None


def _body_words(body: str) -> int:
    # Markdown pipes, list markers and separator rules are typography, not words.
    return len(re.findall(r"[^\W_]+(?:[’'-][^\W_]+)*", body, re.UNICODE))


def _depth_feedback(body: str) -> str:
    if re.search(r"\$\$|\\(?:times|div|frac|cdot|begin)\b", body):
        return "Rewrite equations in readable plain text, using parentheses, /, ×, and %. These exporters do not typeset LaTeX."
    # Look at actual prose. Repeating a paragraph or listing headings cannot pass this check.
    paragraphs = {
        line.strip().casefold() for line in body.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "|"))
    }
    prose = " ".join(paragraphs)
    # Unsegmented scripts can convey a full explanation without spaces.
    if len(re.findall(r"[぀-ヿ㐀-鿿฀-๿]", prose)) >= 650:
        return ""
    if len(prose.split()) < 350:
        return ("Develop the draft into a usable reference. Explain the steps and their rationale, "
                "work through a concrete example, and show how the reader checks their result.")
    return ""


class EditorialReview(BaseModel):
    corrections: list[str] = Field(max_length=5)


_EDITOR_REVIEW = (
    'Act as a copy editor checking a finished practical guide against its brief. Return only JSON '
    '{"corrections": []}. Include at most five concrete corrections. Quote the affected text and '
    'describe the fix. Check that every quantity has the right unit, and independently recompute '
    'worked examples. Flag invented minimums, acceptable losses, universal settings or deadlines '
    'presented as requirements. After a discrepancy, distinguish the expected balance from what '
    'was actually observed. For a task shared by people, check whether the reader knows who checks '
    'the result and what to hand over. A clearly labeled example or optional suggestion is fine. '
    'Flag ceremonial introductions when an actual first action is available. Do not demand more '
    'sections for their own sake. An empty list means you found no material defect.'
)


async def draft_document(brief, settings):
    from .coding_agent_tool import _configured_code_backends, _extract_json_object, _llm_text

    system = (
        'Write the finished document for the intended reader. Return JSON with "title", "design", and '
        '"body" (Markdown). Carry out every requirement in the brief. Choose headings and '
        'examples appropriate to the audience. Set design.layout to editorial (brief or essay), workbook '
        '(hands-on guide or exercises), or poster (flyer, invitation or announcement). Set design.palette '
        'to indigo, botanical, berry, ocean, amber or mono, honoring explicit color preferences. '
        'For a poster, give it the event name as title. Put the date, time, and venue on plain text lines. Use the supplied facts only; never invent event logistics, costs or supplies. '
        'For an editorial brief, lead with a concrete finding or recommendation.  For a worksheet include actual exercises '
        'and checked solutions when requested. Avoid chat introductions, promises, placeholder '
        'sections, unsupported statistics and invented references. Omit the title from the body.'
    )
    system += (
        " Edit for the reader's decision or task. Preserve given names, quantities, units and constraints. "
        "When comparing alternatives or measurements, use a Markdown table with labeled columns and units "
        "if it makes the comparison easier. Interpret a table only where the reader has a decision to make. State a limitation only if it changes that decision. "
        "Label hypothetical data as an example. For instructions, state what to record and what a successful "
        "result looks like. If conditions vary, explain how to choose the appropriate conditions rather than "
        "inventing a universal cutoff. Use readable plain-text formulas rather than LaTeX. Check the arithmetic and match each exercise to its answer before returning."
    )
    limits = _word_limits(brief)
    long_form = _long_form(brief) or bool(limits and limits[0] >= 350)
    if long_form and limits is None:
        limits = (1001, 1800)
    if long_form:
        system += (
            " This is a substantive reference document. Build a coherent argument and carry an example across sections unless "
            "the brief specifies otherwise. Develop each requested topic with the reasoning a reader "
            "needs, concrete actions, and examples. For teaching material, carry an example from "
            "inputs through intermediate steps to the answer, explain one likely mistake and its "
            "correction, and include practice with a way to check the result. For an operational "
            "guide, show a realistic decision, who acts, and how to verify success. Choose details "
            "specific to this subject. Give each person a check they can perform and something concrete "
            "to hand over. Derive numerical limits from the brief or label them as examples. Open with "
            "an action the reader can picture. For example, change 'Quality control is critical' to "
            "'Fold the first copy and read it in order before loading the rest of the paper.' Use this "
            "as an editing example, adapting the action to the actual subject. Do not pad the introduction."
        )
    if limits:
        system += (f" Write between {limits[0]} and {limits[1]} words of document content. "
                   "Aim well inside the bounds. Prefer precise section titles and varied paragraph lengths. "
                   "Use a real comparison table when requested, including units and row labels. "
                   "Open with a concrete situation, use plain descriptive headings, and end with the last useful action. Avoid stock conclusions, promotional metaphors, and repeated captions. Use editorial typography for a long feature or guide, and workbook styling for write-in activities.")
    table_request = re.search(r"\b(one|two|three|[1-9])\s+(?:(?:useful|comparison|summary|data)\s+)*tables?\b", brief, re.I)
    required_tables = 0
    if table_request:
        quantity = table_request[1].lower()
        required_tables = int(quantity) if quantity.isdigit() else {"one": 1, "two": 2, "three": 3}[quantity]
    backends = _configured_code_backends(settings)
    async with asyncio.timeout(145 if long_form else 85):
        for backend in backends:
            try:
                prompt = brief
                attempts = 3 if long_form else (2 if limits or required_tables else 1)
                for attempt in range(attempts):
                    raw, provider = await _llm_text([backend], system, prompt, timeout=60 if long_form else 18)
                    draft = DocumentDraft.model_validate(_extract_json_object(raw))
                    feedback = _depth_feedback(draft.body) if long_form else ""
                    if limits:
                        count = _body_words(draft.body)
                        if not limits[0] <= count <= limits[1]:
                            feedback += f" The body contains {count} words. Revise to {limits[0]}–{limits[1]} words."
                    if required_tables:
                        tables = re.findall(r"^\s*\|(?:\s*:?-{3,}:?\s*\|)+[ \t]*$", draft.body, re.M)
                        if len(tables) < required_tables:
                            feedback += f" Supply the requested {required_tables} Markdown tables with headers, separator rows and real data."
                    if long_form and not feedback:
                        review_raw, _ = await _llm_text(
                            [backend], _EDITOR_REVIEW, json.dumps({"brief": brief, "draft": draft.body}, ensure_ascii=False),
                            timeout=24,
                        )
                        review = EditorialReview.model_validate(_extract_json_object(review_raw))
                        feedback = "\n".join(review.corrections)
                    if not feedback:
                        return draft, provider
                    if attempt + 1 < attempts:
                        prompt = f"{brief}\n\nRevise the draft below. {feedback}\n\n{draft.body}"
            except (RuntimeError, ValueError):
                continue
    raise RuntimeError("No configured writer returned a complete document")
