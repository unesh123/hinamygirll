from __future__ import annotations

import asyncio
import json
import os
import logging
import re
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

from .config import Settings
from .circuit_breaker import (
    CircuitBreakerState,
    get_circuit_breaker,
    peek_circuit_breaker,
)
from .brain_ledger import (
    aliases_for,
    fingerprint_for,
    newest_verdict,
    record_call,
    row_for_brain,
)
from .capabilities import brain_accepts_images
from .response.notation import MathNotationStream, ascii_math, plainify_math
from .errors import HinaaError
from .tools.search_policy import PaidSearchApprovalRequired
from .reachability import probe_gateway_models
from .memory import SessionMemory
from .models import AssistantTurnPlan, CompanionId, ProviderMode, SpeechRequest, TurnRequest, ToolRequest, Emotion, safe_extract_display_text

if TYPE_CHECKING:  # pragma: no cover
    from .memory import MemorySystem as MemoryService

from .prompts import PROMPT_VERSION, build_plan_from_text, neutral_fallback_plan
from .prompts.performance import extract_executive_voice_summary
from .prompts.turn_prompt import build_turn_prompt
from .providers.agent_router import AgentRouterOpenAIProvider, AgentRouterAnthropicProvider, ClaudeLLMProvider
from .providers.azure_speech import AzureSpeechProvider
from .providers.base import (
    LLMProvider,
    ProviderResult,
    STTProvider,
    TTSProvider,
)
from .providers.gemini import GeminiLLMProvider
from .providers.groq import GroqLLMProvider
from .providers.local import LocalLLMProvider, make_local_stt, make_local_tts
from .providers.mock import MockLLMProvider, MockSTTProvider, MockTTSProvider
from .providers.elevenlabs import (
    ElevenLabsConfig,
    ElevenLabsHTTPStreamingProvider,
    ElevenLabsSTTProvider,
    ElevenLabsWebSocketStreamingProvider,
    choose_live_tts_model,
    choose_text_tts_model,
    make_elevenlabs_provider,
)
from .providers.fish_audio import FishAudioConfig, FishAudioTTSProvider
from .providers.openai_llm import OpenAILLMProvider
from .providers.deepgram_voice import DeepgramTTSProvider, DeepgramSTTProvider
from .voice_performance import speech_text_for_tts
from .voice_profiles import resolve_calibration, resolve_voice
from .run_ledger import get_run_ledger
from .reply_guard import check_reply
from .voice_fallback import (
    fallback_voice_id,
    is_fallback_worthy,
    note_voice_failure,
    voice_on_cooldown,
)

_ELEVENLABS_PROVIDER = "elevenlabs"

logger = logging.getLogger("hinaa.conversation")

# Below this many characters the primary had not really started answering, so a
# fallback brain may still take the turn; above it the text is already on the
# user's screen and replacing it would attribute words to her she never wrote.
_MIN_STREAMED_CHARS_TO_KEEP = 400

# A dead primary brain should hand the turn to a working one, not surface an
# error. This list must track the codes providers actually raise: the per-path
# copies of it used to name PROVIDER_RATE_LIMIT / PROVIDER_KEY_INVALID (which
# nothing emits) while missing PROVIDER_UNREACHABLE and PROVIDER_RATE_LIMITED
# (which the agent-router gateway emits on every connection reset and 429), so
# the documented recovery never ran.
# SAFETY_REFUSAL and *_RESPONSE_INVALID stay out on purpose: refusal is final,
# and a malformed answer has its own neutral-plan path.
FALLBACK_ELIGIBLE_ERROR_CODES = frozenset(
    {
        "PROVIDER_UNREACHABLE",
        "PROVIDER_UNAVAILABLE",
        "PROVIDER_TIMEOUT",
        "PROVIDER_RATE_LIMIT",
        "PROVIDER_RATE_LIMITED",
        "PROVIDER_KEY_INVALID",
        "PROVIDER_AUTH_FAILED",
        "PROVIDER_ACCESS_DENIED",
        "PROVIDER_ENDPOINT_INVALID",
        "PROVIDER_MODEL_NOT_FOUND",
        "MODEL_UNAVAILABLE",
        "ENDPOINT_MISMATCH",
        "PROVIDER_MODEL_NOT_ALLOWED",
        "PROVIDER_ACCOUNT_CAPACITY_UNAVAILABLE",
    }
)


@asynccontextmanager
async def live_generation_window(
    *,
    ceiling_s: float,
    idle_s: float,
    forward: Callable[[str], Awaitable[None]],
    sink: list[str] | None = None,
    first_token_s: float | None = None,
) -> AsyncIterator[tuple[Callable[[str], Awaitable[None]], Callable[[], bool]]]:
    """Emit hook + liveness predicate for one live brain attempt.

    The idle deadline moves forward on every token, so a long answer is never
    killed merely for being long; only a silent stream is. ``ceiling_s`` remains
    as the absolute backstop against a hung connection.

    ``first_token_s`` shortens the leash ONLY until the stream has produced its
    first delta: a brain that has emitted nothing for several seconds has hung,
    not "started slowly", and the turn should fail over instead of holding him
    in silence for the whole inter-token idle budget. The first emit upgrades
    the window to the full ``idle_s``, so slow-but-alive reasoning streams are
    unaffected.
    """
    loop = asyncio.get_running_loop()
    initial_idle_s = idle_s if first_token_s is None else first_token_s
    async with asyncio.timeout(ceiling_s), asyncio.timeout(initial_idle_s) as idle_window:

        async def emit(delta: str) -> None:
            if sink is not None:
                sink.append(delta)
            idle_window.reschedule(loop.time() + idle_s)
            await forward(delta)

        yield emit, idle_window.expired


@dataclass
class ParsedCommand:
    command: str
    args: str
    raw: str


@dataclass
class ParsedContext:
    kind: str
    source_id: str
    raw: str


def parse_composer_input(text: str) -> tuple[str, list[ParsedContext], ParsedCommand | None]:
    """Parse composer input for @context references and /commands.

    Returns: (plain_text, context_references, explicit_command)
    """
    if not text:
        return "", [], None

    contexts: list[ParsedContext] = []
    command: ParsedCommand | None = None
    plain_parts: list[str] = []

    parts = text.split(" ")
    i = 0
    while i < len(parts):
        part = parts[i]

        if part.startswith("@") and len(part) > 1:
            context_spec = part[1:]
            if ":" in context_spec:
                kind, source_id = context_spec.split(":", 1)
            else:
                kind, source_id = context_spec, "current"
            contexts.append(ParsedContext(kind=kind, source_id=source_id, raw=part))
            i += 1
            continue

        if part.startswith("/") and len(part) > 1:
            cmd_name = part[1:]
            args_parts: list[str] = []
            i += 1
            while i < len(parts):
                next_part = parts[i]
                if next_part.startswith("@") or next_part.startswith("/"):
                    break
                args_parts.append(next_part)
                i += 1
            command = ParsedCommand(
                command=cmd_name,
                args=" ".join(args_parts),
                raw=part + " " + " ".join(args_parts) if args_parts else part,
            )
            continue

        plain_parts.append(part)
        i += 1

    plain_text = " ".join(plain_parts).strip()
    return plain_text, contexts, command


def _durable_content(block: str) -> str:
    """Strip the ``memory:{id}: `` prefix from an approved durable block."""
    if ": " in block:
        return block.split(": ", 1)[1].strip()
    return block.strip()


CHARACTER_ENTITY_MAP: dict[str, str] = {
    "mikasa": "Mikasa Ackerman",
    "mikasa ackerman": "Mikasa Ackerman",
    "gojo": "Gojo Satoru",
    "gojo satoru": "Gojo Satoru",
    "levi": "Levi Ackerman",
    "levi ackerman": "Levi Ackerman",
    "eren": "Eren Yeager",
    "eren yeager": "Eren Yeager",
    "tanjiro": "Tanjiro Kamado",
    "tanjiro kamado": "Tanjiro Kamado",
    "nezuko": "Nezuko Kamado",
    "nezuko kamado": "Nezuko Kamado",
    "naruto": "Naruto Uzumaki",
    "naruto uzumaki": "Naruto Uzumaki",
    "sasuke": "Sasuke Uchiha",
    "sasuke uchiha": "Sasuke Uchiha",
    "luffy": "Monkey D. Luffy",
    "monkey d luffy": "Monkey D. Luffy",
    "zoro": "Roronoa Zoro",
    "roronoa zoro": "Roronoa Zoro",
    "sukuna": "Ryomen Sukuna",
    "ryomen sukuna": "Ryomen Sukuna",
    "itadori": "Yuji Itadori",
    "yuji itadori": "Yuji Itadori",
    "goku": "Son Goku",
    "son goku": "Son Goku",
}


def _dedupe_session_facts(
    session_memories: tuple[str, ...], approved_blocks: tuple[str, ...]
) -> tuple[str, ...]:
    """Drop ephemeral session facts already stored durably (avoid double injection)."""
    if not approved_blocks:
        return session_memories
    durable_keys = {_durable_content(block).lower() for block in approved_blocks}
    return tuple(fact for fact in session_memories if fact.strip().lower() not in durable_keys)


def _fact_category(fact: str) -> str:
    lowered = fact.lower()
    if lowered.startswith("user's name"):
        return "identity"
    if lowered.startswith(("user likes", "user dislikes")):
        return "preference"
    if lowered.startswith("user context"):
        return "context"
    if lowered.startswith("asked to remember"):
        return "fact"
    return "other"


def _comparison_key(text: str) -> str:
    """Create a tolerant key for checking accidental response repetition."""
    return re.sub(r"[^\w]+", "", text.casefold(), flags=re.UNICODE)


def _image_fetch_count(text: str, *, default: int = 6) -> int:
    """How many existing pictures he asked for, capped where the tool caps.

    The search tool pools providers up to its own ceiling; a planner that always
    asked for six made that ceiling unreachable from his words.
    """
    from .tools.browser import MAX_IMAGE_RESULTS
    from .tools.intent_gate import requested_count

    count = requested_count(text or "", maximum=MAX_IMAGE_RESULTS, default=default)
    return min(max(1, count), MAX_IMAGE_RESULTS)


def _dedupe_halves(text: str) -> str:
    """If the model repeated its entire answer block verbatim or near-verbatim, collapse it."""
    s = text.strip()
    n = len(s)
    if n < 40:
        return text
    mid = n // 2
    for offset in range(-15, 16):
        m = mid + offset
        if m < 20 or m > n - 20:
            continue
        first = s[:m].strip()
        second = s[m:].strip()
        if first and second:
            if first == second:
                return first
            k1 = _comparison_key(first)
            k2 = _comparison_key(second)
            if k1 and k2 and len(k1) >= 25 and k1 == k2:
                return first
    return text


def _remove_repeated_passages(text: str) -> str:
    """Keep the first copy of an identical paragraph, sentence, or text block.

    Provider output can occasionally repeat its answer during schema recovery or
    streaming completion. This guard is intentionally conservative: it removes
    only identical normalized passages and leaves differently worded details,
    Markdown lists, and code intact.
    """
    text = _dedupe_halves(text)
    chunks = re.split(r"(\n{2,}|(?<=[.!?।])\s+)", text.strip())
    seen: set[str] = set()
    kept: list[str] = []
    pending_separator = ""
    previous_key = ""
    for chunk in chunks:
        if not chunk:
            continue
        if re.fullmatch(r"\n{2,}|\s+", chunk):
            pending_separator = chunk
            continue
        key = _comparison_key(chunk)
        # A sentence repeated immediately after itself is a padding loop, not
        # emphasis — drop it no matter how short it is ("Tokyo, babe. Tokyo,
        # babe." measured live from a model pushed at a word floor).
        if key and key == previous_key:
            continue
        if len(key) >= 20 and key in seen:
            continue
        if key:
            seen.add(key)
        if kept and pending_separator:
            kept.append(pending_separator)
        kept.append(chunk)
        pending_separator = ""
        previous_key = key
    return "".join(kept).strip()


def _spoken_summary_from_display(text: str, *, limit: int = 420) -> str:
    """Create a short natural voice route without reading Markdown syntax aloud."""
    plain = re.sub(r"```[\s\S]*?```", "", text)
    plain = re.sub(r"^\s{0,3}#{1,6}\s*", "", plain.strip(), flags=re.MULTILINE)
    plain = re.sub(r"^\s*[-*+]\s+", "", plain, flags=re.MULTILINE)
    plain = re.sub(r"^\|.*\|\s*$", "", plain, flags=re.MULTILINE)
    plain = plain.replace("`", "").replace("**", "").replace("__", "")
    plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", plain)
    sentences = [piece.strip() for piece in re.split(r"(?<=[.!?।])\s+", plain) if piece.strip()]
    summary: list[str] = []
    current_length = 0
    for sentence in sentences:
        if summary and current_length + len(sentence) + 1 > limit:
            break
        summary.append(sentence)
        current_length += len(sentence) + 1
        if len(summary) >= 3:
            break
    res = " ".join(summary).strip()
    if not res:
        res = plain[:limit].strip()
    return res


def _plain_first_sentences(text: str, limit: int = 280) -> str:
    """First one or two substantive prose sentences of a document, skipping
    conversational greetings and stripping markdown so voice summaries are natural."""
    return extract_executive_voice_summary(text, limit=limit)


def _speech_safe(text: str) -> str:
    """Strip inline markdown from the spoken channel. The document keeps its
    formatting; a voice engine reads a backtick as a hiccup and says 'asterisk'
    out loud. Measured live: she spoke `tier-a-conversation-brain-1.0.0` with
    the backticks in it because the guard only looks for triple backticks.

    Deliberately narrow: emphasis markers only count when they hug a word on
    both sides, so "2 * 3 * 4" and snake_case identifiers survive untouched.
    """
    if not text:
        return text
    safe = re.sub(r"\[([^\]\n]+)\]\([^)\n]*\)", r"\1", text)
    safe = re.sub(r"`{1,3}([^`\n]*)`{1,3}", r"\1", safe)
    safe = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", safe)
    safe = re.sub(r"(?<!\*)\*(?=[^\s*])([^*\n]*?[^\s*])\*(?!\*)", r"\1", safe)
    safe = re.sub(r"(?<![\w_])_(?=[^\s_])([^_\n]*?[^\s_])_(?![\w_])", r"\1", safe)
    safe = re.sub(r"^\s{0,3}#{1,6}\s+", "", safe, flags=re.MULTILINE)
    return re.sub(r"\s{2,}", " ", safe).strip()


def _closing_ask(display: str) -> str:
    """The last real question in a document — normally her offer to build the
    full report or deep-dive next.

    A long answer is spoken from its *first* sentences, so whatever sits at the
    end is structurally never said. Measured on production: an 8,248-character
    status answer asked "Would you like the full documented report?" on screen
    while her voice ended on a mid-document bullet about colour palettes.
    """
    if not display:
        return ""
    # Split on line breaks as well as terminators: a heading such as
    # "### Exploration Paths" carries no full stop, so terminator-only splitting
    # glued it onto the bullet underneath and dragged the literal "\n* " into
    # what she then read aloud.
    sentences = [
        re.sub(r"\s+", " ", piece.lstrip("-*•\u2192>\u00a0 ").strip())
        for piece in re.split(r"\n+|(?<=[.!?।])\s+", _speech_safe(display))
    ]
    questions = [s for s in sentences if s.endswith("?") and len(s) >= 25]
    if not questions:
        return ""
    # He asked to be offered the documented report out loud. When she writes
    # several questions, the last one can be a tangent ("...or shall we tune
    # your PyTorch loop?") while the report offer sits above it — so prefer the
    # last offer that actually names the report, and fall back to the last ask.
    for sentence in reversed(questions):
        if re.search(r"\b(report|document|write-up|writeup|brief)\b", sentence, re.I):
            return sentence
    return questions[-1]


def _with_closing_ask(text: str, display: str, limit: int) -> str:
    """Append her closing ask to a spoken summary without busting the budget."""
    ask = _closing_ask(display)
    if not ask or ask.rstrip("?").strip() in text:
        return text
    room = limit - len(ask) - 1
    if room < 200:
        return text
    body = text.strip() if len(text) <= room else (_plain_first_sentences(text, limit=room) or text[:room])
    body = body.strip()
    if body and not re.search(r"[.!?:\u0964\u0965💜✨🌟🌸💖]\s*$", body):
        body += "."
    return f"{body} {ask}" if body else ask


def _clean_natural_speech_and_display(text: str) -> tuple[str, bool]:
    """Clean leaked XML, thinking blocks, and stage directions (*laughs*, *मुस्कुराते हुए*, etc.).
    Returns (cleaned_text, had_laughter_or_smile)."""
    if not text:
        return "", False
    # Strip <think>...</think> or <thought>...</thought>
    cleaned = re.sub(r"<(?:think|thought)>[\s\S]*?</(?:think|thought)>", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"^\s*<(?:think|thought)>[\s\S]*$", "", cleaned, flags=re.IGNORECASE)
    # Strip any leaked prompt meta-reflection lines
    from .reply_guard import _strip_meta_reflection
    cleaned, _ = _strip_meta_reflection(cleaned)
    # Strip any simulated tool calls, code fences, or machine traces
    from .providers.display_stream_decoder import strip_simulated_tool_calls
    cleaned = strip_simulated_tool_calls(cleaned)
    # Strip any leaked XML tags
    cleaned = re.sub(
        r"</?(?:response|spokenText|displayText|content|message|language|emotion|performance|memoryCandidates|toolRequests)[^>]*>",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Check for laughter or smile in stage directions or cues
    had_laughter = bool(
        re.search(
            r"[*(\[](?:[^*()\]]*?(?:laugh|chuckle|giggle|smile|smiling|haha|hehe|हंस|मुस्कुरा|ख़ुश)[^*()\]]*?)[*)\]]",
            cleaned,
            re.IGNORECASE,
        )
    )
    # Strip only actual stage directions in single asterisks, e.g. *laughs*, *smiles gently*, *sighs*, *मुस्कुराते हुए*
    # NEVER strip double asterisks (**bold**), which are standard markdown formatting!
    stage_dir_pattern = (
        r"(?<!\*)\*\s*(?:laughs?|chuckles?|giggles?|smiles?|smiling|sighs?|winks?|blushes?|nodding|nods|"
        r"softly|gently|warmly|cheerful|playful|curious|pouts?|gazing|looking|thinking|"
        r"मुस्कुराते\s+हुए|हंसते\s+हुए|धीमे\s+से\s+मुस्कुराते\s+हुए|गले\s+लगाते\s+हुए)[^*]*\*(?!\*)"
    )
    cleaned = re.sub(stage_dir_pattern, "", cleaned, flags=re.IGNORECASE)
    # Strip stage direction parentheses, e.g. (laughs), (giggles), (smiling softly), (मुस्कुराते हुए)
    cleaned = re.sub(
        r"\(\s*(?:laughs?|chuckles?|giggles?|smiles?|smiling|मुस्कुराते हुए|हंसते हुए|धीमे से मुस्कुराते हुए)[^)]*\)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Strip trailing emotion annotations like (happy=0.8, valence=0.5)
    cleaned = re.sub(
        r"\s*\([a-zA-Z_]+=[0-9.]+(?:,\s*[a-zA-Z_]+=[0-9.]+)*\)\s*$",
        "",
        cleaned,
    )
    # Strip <svg>...</svg> blocks and standalone svg lines
    cleaned = re.sub(r"<svg[\s\S]*?</svg>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?im)^\s*svg\s*$\n?", "", cleaned)
    # Strip internal workflow tokens
    cleaned = re.sub(r"\b(?:workflow_mode|generation_set_id)\b\s*", "", cleaned)
    # Strip emojis, hearts, and decorative symbols
    cleaned = re.sub(
        r"[\U0001F000-\U0001FFFF\u2600-\u26FF\u2700-\u27BF\uFE00-\uFE0F]",
        "",
        cleaned,
    )
    # Strip greeting stutters (e.g. "HeyHey'm", "Hey babe, hey!", "Hey, hey")
    cleaned = re.sub(r"\bHeyHey(?:'m|’m)\b", "Hey, I'm", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bHeyHey\b", "Hey", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(Hey(?:\s+babe)?),\s*hey[!,.]?", r"\1!", cleaned, flags=re.IGNORECASE)
    # Normalize leftover whitespace, preserving indentation inside code blocks (``` and ~~~)
    fence_pattern = re.compile(r"(```[\w-]*|```|~~~[\w-]*|~~~)")
    parts = fence_pattern.split(cleaned)
    if len(parts) > 1:
        cleaned_parts = []
        in_fence = False
        for part in parts:
            if part.startswith("```") or part.startswith("~~~"):
                in_fence = not in_fence
                cleaned_parts.append(part)
            elif in_fence:
                # Inside code block: preserve exact indentation, tabs, blank lines
                cleaned_parts.append(part)
            else:
                # Outside code block: collapse redundant horizontal spaces/tabs
                cleaned_parts.append(re.sub(r"[ \t]+", " ", part))
        cleaned = "".join(cleaned_parts)
    else:
        cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n\s*\n\s*\n+", "\n\n", cleaned)
    return cleaned.strip(), had_laughter


def _truncate_at_clause_boundary(text: str, limit: int) -> str:
    """Shorten text to ≤ ``limit`` chars WITHOUT cutting mid-thought (§32).

    Preference order: keep as-is → last sentence end → last clause break
    (comma/semicolon/dash/colon) → last word boundary. Never slices into
    the middle of a word.
    """
    if len(text) <= limit:
        return text
    window = text[: limit + 1]
    # Sentence boundary: cut AFTER the terminator so the thought keeps its
    # punctuation (never ends on a bare word).
    matches = list(re.finditer(r"[.!?\u0964\u0965]", window))
    if matches:
        cut = window[: matches[-1].end()].strip()
        if len(cut) >= limit * 0.4:
            return cut
    for sep in (",", ";", "—", " -", ":"):
        idx = window.rfind(sep)
        if idx >= limit * 0.4:
            return window[:idx].rstrip(" ,;—")
    cut = window.rsplit(" ", 1)[0].rstrip(" ,;—")
    return cut


class VoiceResponseType(str, Enum):
    """Semantic voice response types (directive §32).

    SHORT_FULL — the whole answer is short; voice may speak it verbatim.
    EXECUTIVE_SUMMARY — display is a long document; voice summarizes.
    PROGRESS_UPDATE — work still running; voice reports status only.
    QUESTION — Hina is asking the user something.
    ERROR — failure path; voice explains safely.
    COMPLETION — a tool finished (artifact produced); voice announces it.
    """

    SHORT_FULL = "SHORT_FULL"
    EXECUTIVE_SUMMARY = "EXECUTIVE_SUMMARY"
    PROGRESS_UPDATE = "PROGRESS_UPDATE"
    QUESTION = "QUESTION"
    ERROR = "ERROR"
    COMPLETION = "COMPLETION"
    ARTIFACT_READY = "ARTIFACT_READY"


def plan_voice_response(
    display_text: str,
    spoken_text: str,
    *,
    has_artifact: bool = False,
    has_pdf: bool = False,
    has_image: bool = False,
    has_error: bool = False,
    is_progress: bool = False,
    artifact_title: str | None = None,
    live: bool = False,
) -> tuple[VoiceResponseType, str]:
    """Classify the turn and produce the voice text for that type.

    Long documents never get a recitation; short conversational answers
    keep their full voice text; the summary is built from whole sentences
    and never cut mid-thought.

    `live` widens every budget. In the chat window a short spoken line
    complements a long display answer the user can scroll through; in a
    hands-free call it is the only surface, so the chat clamps truncated her
    to two sentences mid-thought.
    """
    display = (display_text or "").strip()
    spoken = (spoken_text or "").strip()

    if has_error:
        # Error voice: keep the spoken line if it's already short and
        # complete; otherwise a safe generic fallback. Never recite stacks.
        if spoken and len(spoken) <= 220 and re.search(r"[.!?\u0964]", spoken):
            return VoiceResponseType.ERROR, spoken
        return VoiceResponseType.ERROR, "Something went wrong on my side — give me another try? 💜"
    if has_artifact:
        title = artifact_title or "your document"
        return VoiceResponseType.ARTIFACT_READY, f"I've created {title} for you! You can view and edit it right here. ✨"
    if has_pdf:
        return VoiceResponseType.COMPLETION, "I've generated your assignment PDF! You can download it right below. ✨"
    if has_image:
        return VoiceResponseType.COMPLETION, "Here are some pictures for you! ✨"
    if is_progress:
        if spoken and len(spoken) <= 200:
            return VoiceResponseType.PROGRESS_UPDATE, spoken
        return VoiceResponseType.PROGRESS_UPDATE, "Working on it — I'll have it ready shortly! ✨"

    # Two tiers, one reason: a call has no second surface, so her voice has to
    # carry the whole answer. ~900 characters is about a minute of fluent
    # speech, and ~1.4k is about 90s. Note which tier production actually uses:
    # main.py has one entry into the brain (stream_turn) and stream_turn always
    # calls create_live_plan, so typed web turns arrive live too — the non-live
    # tier shapes only the non-streaming path that no route reaches today. Tighten
    # it and nothing changes on his phone.
    whole_answer_ceiling = 1_400 if live else 900
    verbatim_cap = 1_400 if live else 900
    distill_limit = 1_400 if live else 900
    summary_limit = 1_200 if live else 900

    # Question: Hina asked the user something — never overwrite a question
    # with a summary, that would erase the ask. Only while the question really
    # is the whole answer. A 5,056-word report that happens to close with
    # "Shall we examine the concurrency primitives?" is an executive summary
    # with an offer on the end, and this branch used to flatten it to 380
    # characters: measured on production as 398 spoken characters for what he
    # asked to hear in full.
    if len(display) <= whole_answer_ceiling and (
        spoken.endswith("?") or (not spoken and display.rstrip().endswith("?"))
    ):
        question = spoken or display
        if any(marker in question for marker in ("```", "\n", "•", "|", "###", "##", "- ")):
            # Falling back to the display text can pull in headings and bullets
            # that must never be read aloud.
            question = _plain_first_sentences(question, limit=400) or question.replace("\n", " ")
        if len(question) <= 400:
            return VoiceResponseType.QUESTION, question
        return VoiceResponseType.QUESTION, _truncate_at_clause_boundary(question, 380)

    if len(display) <= whole_answer_ceiling:
        # Short conversational turn: keep the model's own voice text when it
        # is a complete thought; otherwise speak the display text itself.
        candidate = spoken or display
        if len(candidate) <= verbatim_cap and bool(re.search(r"[.!?:\u0964\u0965💜✨🌟🌸💖]\s*$", candidate.rstrip())):
            return VoiceResponseType.SHORT_FULL, candidate
        if len(display) <= verbatim_cap:
            return VoiceResponseType.SHORT_FULL, display
        distilled = _plain_first_sentences(display, limit=distill_limit)
        return VoiceResponseType.SHORT_FULL, distilled or "I've put the full breakdown in chat! ✨"

    # Long document: executive summary from whole substantive sentences.
    clean_spoken = spoken.strip()
    sentence_ends = len(re.findall(r"[.!?\u0964\u0965]", clean_spoken))
    # Distinct sentences, not terminators: padding one sentence out twenty
    # times satisfies a terminator count while saying nothing new.
    distinct_sentences = len(
        {
            piece.strip().casefold()
            for piece in re.split(r"(?<=[.!?।])\s+", clean_spoken)
            if piece.strip()
        }
    )
    # Below these floors the model handed over a lead-in ("Great question,
    # babe, let me be honest with you…") rather than a summary, and distilling
    # from displayText says more. Live needs half its budget because her voice
    # is the only surface. Chat keeps a near-zero floor: a real three-sentence
    # summary measured 187 characters, so any character gate high enough to
    # catch a warm-up also destroys genuine summaries — the sentence rules
    # below are what separate the two.
    #
    # That only holds for ordinary turns. For a report-length document the
    # prompt asks for 600-1,400 characters of summary, and measured on
    # production she returned 398 for a 5,056-word report: chat's 40-character
    # floor waved it through and her voice covered 20s of a 40-minute read.
    report_length_doc = len(display) > 12_000
    chat_min_substantive_chars = 600 if report_length_doc else 40
    min_substantive_chars = (
        int(summary_limit * 0.5) if live else chat_min_substantive_chars
    )
    min_substantive_sentences = 3 if live else 2
    # Announcing that she is about to read the document is not a summary of it.
    recitation_openers = (
        "here is your",
        "i have generated",
        "i will now read",
        "i'll now read",
        "let me read",
    )
    substantive_ceiling = 2_400 if live else 1_500
    is_substantive_spoken = (
        len(clean_spoken) >= min_substantive_chars
        and distinct_sentences >= min_substantive_sentences
        and sentence_ends >= min_substantive_sentences
        and len(clean_spoken) <= substantive_ceiling
        and bool(re.search(r"[.!?:\u0964\u0965💜✨🌟🌸💖]\s*$", clean_spoken))
        and not any(marker in clean_spoken for marker in ("```", "\n", "•", "|", "###", "##"))
        and not clean_spoken.lower().startswith(recitation_openers)
    )
    if is_substantive_spoken:
        return VoiceResponseType.EXECUTIVE_SUMMARY, _with_closing_ask(
            clean_spoken, display, substantive_ceiling
        )

    summary = _plain_first_sentences(display, limit=summary_limit)
    if not summary:
        summary = _truncate_at_clause_boundary(spoken or display, summary_limit)
    if summary and not re.search(r"[.!?:\u0964\u0965]\s*$", summary.rstrip()):
        # Truncating here only made her shorter and still left the sentence
        # open, so the sign-off ran straight into it when spoken aloud.
        summary = summary.rstrip() + "."
    # Ask what she actually wrote at the end of the document; the canned line is
    # only for when there was no question to keep.
    sign_off = _closing_ask(display) or (
        "Want me to walk you through the whole thing?"
        if live
        else "The full document is in chat for you! ✨"
    )
    return VoiceResponseType.EXECUTIVE_SUMMARY, _with_closing_ask(
        f"{summary} {sign_off}".strip(), display, summary_limit
    )


_DOCUMENT_TOOL_NAMES = {"pdf_generate", "document_generate"}

# The builder typesets supplied text or cited findings and adds no analysis
# tables, figures, or bibliography of its own. A toolRequest is only a request
# at this point — nothing exists yet — so a reply listing what the document
# "contains" is describing a file nobody has written.
_UNVERIFIED_DOCUMENT_CLAIM = re.compile(
    r"(?i)[,;]?\s+\b(?:with|including|featuring|complete with|packed with)\b"
    r"(?P<list>[^.;:\n]{0,120}?\b(?:analyses?|analysis|citations?|references?|tables?|"
    r"graphs?|figures?|illustrations?|bibliography|footnotes?|scholarly sources)\b"
    r"[^.;:\n]{0,60})"
)


def _strip_unverified_document_claims(text: str) -> tuple[str, bool]:
    """Drop clauses asserting contents a document builder cannot have produced."""
    stripped_count = 0

    def _drop(match: re.Match[str]) -> str:
        nonlocal stripped_count
        stripped_count += 1
        return ""

    cleaned = _UNVERIFIED_DOCUMENT_CLAIM.sub(_drop, text)
    if not stripped_count:
        return text, False
    cleaned = re.sub(r" {2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"(\w)\s+\1", r"\1", cleaned)
    return cleaned.strip(), True


def _trim_to_sentences(text: str, max_chars: int, max_sentences: int) -> str:
    """Hard-trim prose at sentence boundaries. A model that rambles past the
    budget loses the tail, never a word mid-way."""
    if len(text) <= max_chars:
        return text
    sentences = re.split(r"(?<=[.!?।॥])\s+", text.strip())
    kept: list[str] = []
    total = 0
    for sentence in sentences:
        if kept and (total + len(sentence) + 1 > max_chars or len(kept) >= max_sentences):
            break
        kept.append(sentence)
        total += len(sentence) + 1
    trimmed = " ".join(kept).strip()
    if len(trimmed) > max_chars:
        # One sentence alone ran past the budget: cut on a word boundary.
        trimmed = text[:max_chars].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return trimmed or text[:max_chars]


def _trim_display_for_chat(text: str, max_chars: int = 700) -> str:
    """Casual questions get a casual answer. A model that turns "why did that
    happen?" into a headed, tabled lecture loses everything from the first
    structural marker down, then the prose itself is sentence-trimmed."""
    if "```" in text:
        return text
    structure = re.search(r"\n\s*(?:#{1,6}\s|\|)", text)
    if structure and structure.start() > 80:
        text = text[: structure.start()].rstrip()
    if len(text) <= max_chars:
        return text
    return _trim_to_sentences(text, max_chars, max_sentences=6)


def _is_voice_collision_complaint(user_text: str | None) -> bool:
    """Detects explicit user complaints about voice barge-in or talking over.
    In response to these complaints, defensive lectures on streaming concurrency
    are simplified to direct prose apologies."""
    if not user_text:
        return False
    lowered = user_text.lower()
    return bool(
        re.search(
            r"\b(?:talking\s+(?:over\s+me|with\s+the\s+previous\s+message)|interrupting\s+me|talking\s+at\s+the\s+same\s+time)\b",
            lowered,
        )
    )


def _apply_response_quality_guard(
    plan: AssistantTurnPlan,
    is_live: bool = False,
    evidence_sources: Any = None,
    user_text: str | None = None,
    response_mode: str | None = None,
) -> None:
    """Normalize a completed plan without changing meaning or tool requests."""
    clean_display, display_laughed = _clean_natural_speech_and_display(plan.displayText)
    clean_spoken, spoken_laughed = _clean_natural_speech_and_display(plan.spokenText)
    # She answers chemistry and calculus in LaTeX and no surface of hers can
    # typeset it, so the markup becomes readable here -- once, for the bubble,
    # the saved document, the notification, and her voice (in ASCII, because a
    # speech engine has to guess at a subscript).
    clean_display = plainify_math(clean_display)
    clean_spoken = ascii_math(plainify_math(clean_spoken))
    # Speech only — the document keeps its markdown, her voice must not read it.
    clean_spoken = _speech_safe(clean_spoken)

    plan.displayText = _remove_repeated_passages(clean_display)
    plan.spokenText = _remove_repeated_passages(clean_spoken)

    if evidence_sources:
        try:
            from hinaa_api.grounding.citations import CitationRenderer, EvidenceSource
            normalized_sources = []
            for src in evidence_sources:
                if isinstance(src, EvidenceSource):
                    normalized_sources.append(src)
                elif isinstance(src, dict):
                    normalized_sources.append(
                        EvidenceSource(
                            source_id=str(src.get("id") or src.get("source_id") or "1"),
                            title=str(src.get("title", "")),
                            url=str(src.get("url", "")),
                        )
                    )
            renderer = CitationRenderer(normalized_sources)
            rendered_display, _, _ = renderer.render(plan.displayText, append_sources=True)
            plan.displayText = rendered_display
        except Exception:
            logger.debug("Citation rendering in quality guard skipped", exc_info=True)

    if any(t.toolName in _DOCUMENT_TOOL_NAMES for t in plan.toolRequests):
        plan.displayText, _ = _strip_unverified_document_claims(plan.displayText)
        plan.spokenText, _ = _strip_unverified_document_claims(plan.spokenText)

    had_laughter = display_laughed or spoken_laughed
    if had_laughter:
        if not getattr(plan, "emotion", None) or getattr(plan.emotion, "primary", None) in {"neutral", "calm", None}:
            plan.emotion.primary = "happy"
            plan.emotion.intensity = max(getattr(plan.emotion, "intensity", 0.5), 0.75)
            plan.emotion.valence = 0.8
            plan.emotion.arousal = 0.6
        if not getattr(plan, "performance", None) or getattr(plan.performance, "facePreset", None) in {"neutral", "idle", None}:
            plan.performance.facePreset = "soft_smile"

    # Voice should complement a long display answer, not replay it verbatim.
    # Spoken text must NEVER recite long essays, outlines, bullet points, or code.
    has_pdf = any(t.toolName == "pdf_generate" for t in plan.toolRequests)
    has_image = any(t.toolName in {"image_search", "image_generate"} for t in plan.toolRequests)

    if has_pdf:
        # COMPLETION voice type: artifact announcement, not a recitation (§32).
        voice_type, voice_text = plan_voice_response(
            plan.displayText, raw_spoken := plan.spokenText, has_pdf=True
        )
        plan.spokenText = voice_text
        return
    elif has_image:
        voice_type, voice_text = plan_voice_response(
            plan.displayText, plan.spokenText, has_image=True
        )
        plan.spokenText = voice_text
        return

    raw_spoken = plan.spokenText or ""
    if is_live:
        # A paragraph break is prose, not structure. Discarding spoken text
        # just because it contained "\n" threw away everything the model
        # wrote to be said aloud; flatten it and keep the real hazards fatal.
        raw_spoken = " ".join(part.strip() for part in raw_spoken.split("\n") if part.strip())
        plan.spokenText = raw_spoken
    # Check if spoken text contains structured markdown, code, or outlines that should never be spoken aloud
    has_forbidden_speech_structure = any(
        marker in raw_spoken for marker in ("```", "\n", "•", "|", "- ", "1. ", "###", "##")
    )
    is_verbatim_echo = len(plan.displayText) > 280 and (
        _comparison_key(plan.displayText) == _comparison_key(raw_spoken)
    )

    if has_forbidden_speech_structure or is_verbatim_echo:
        voice_type, voice_text = plan_voice_response(
            plan.displayText, "", is_progress=False, live=is_live
        )
        plan.spokenText = voice_text
    elif len(plan.spokenText) > (3_000 if is_live else 1_500):
        voice_type, voice_text = plan_voice_response(
            plan.displayText, plan.spokenText, is_progress=False, live=is_live
        )
        plan.spokenText = voice_text
    elif len(plan.displayText) > (1_400 if is_live else 900):
        # Document guard (EXECUTIVE_SUMMARY): when displayText is a long
        # document/report, voice provides a smart, substantive executive summary.
        voice_type, voice_text = plan_voice_response(
            plan.displayText, plan.spokenText, is_progress=False, live=is_live
        )
        plan.spokenText = voice_text

    # Hard brevity, decided from HIS ask, not her mood: the weak brains answer
    # a casual complaint with a headed, tabled 800-word lecture (measured in
    # the live transcripts). Chat depth speaks in three sentences and shows
    # prose; deep asks keep their length. Turns that filed tools keep their
    # display as-is -- artifact cards carry their own text.
    if user_text:
        from .intelligence.answer_depth import AnswerDepth, AnswerDepthController

        depth = AnswerDepthController.infer_depth(user_text)
        is_quick = depth == AnswerDepth.QUICK
        # Spoken text is the concise summary for voice: bounded to 450 chars for quick answers, 900 chars otherwise
        plan.spokenText = _trim_to_sentences(
            plan.spokenText or "", 450 if is_quick else 900, 3 if is_quick else 6
        )
        # Full structured output (markdown headers, tables, code fences, citations) is preserved
        # canonically by default without destructive display trimming. Speech text is derived and bounded
        # separately in spokenText.


# Seconds of output silence before she acknowledges out loud. A hung primary
# pays its timeout before failover, and he otherwise stares at a frozen veil
# the whole time; six seconds is long enough that a healthy brain never
# triggers it and short enough that a hang is answered.
_SILENCE_ACK_SECONDS = 6.0

# ── Casual-chat fast path ──────────────────────────────────────────────────
# Reasoning brains (cx/gpt-5.6-sol, agent-router) spend hidden tokens before
# the first visible token, which is why social small talk feels slow. Short,
# conversational turns are routed to a fast non-reasoning model (OpenAI fast
# model while healthy, else Gemini flash) when one is configured; deep work
# keeps the reasoning brain. The heuristic biases toward "deep" — a mis-route
# here only costs latency, never answer quality. A dead fast-brain key is
# negative-cached so the turn falls through to the reasoning brain instead of
# failing (see ConversationService._fast_casual_provider).
_DEEP_TASK_HINTS = (
    "```",
    "code",
    "python",
    "typescript",
    "javascript",
    "react",
    "api",
    "sql",
    "database",
    "deploy",
    "bug",
    "error",
    "script",
    "function",
    "class",
    "write",
    "build",
    "create",
    "explain",
    "refactor",
    "fix",
    "debug",
    "test",
    "file",
    "folder",
    "project",
    "github",
    "git",
    "docker",
    "server",
    "config",
    "schema",
    "webhook",
    "branch",
    "commit",
    "pipeline",
    "agent",
    "llm",
    "model",
    "prompt",
    "how to",
    "setup",
    "install",
    "configure",
    "analyze",
    "analyse",
    "review",
    "generate",
    "implement",
    "otakuxwear",
    "business",
    "price",
    "report",
    "strategy",
)
_CASUAL_HINTS = (
    "hi",
    "hello",
    "hey",
    "yo",
    "namaste",
    "namaskar",
    "\u0928\u092e\u0938\u094d\u0924\u0947",
    "\u0928\u092e\u0938\u094d\u0915\u093e\u0930",
    "kasto",
    "\u0915\u0938\u094d\u0924\u094b",
    "k cha",
    "\u0915\u0947 \u091b",
    "ke chha",
    "mood",
    "tired",
    "\u0925\u093e\u0915\u0947",
    "happy",
    "\u0916\u0941\u0938\u0940",
    "sad",
    "\u0926\u0941\u0916",
    "miss",
    "love",
    "\u092e\u093e\u092f\u093e",
    "maya",
    "thank",
    "\u0927\u0928\u094d\u092f\u0935\u093e\u0926",
    "bro",
    "ok",
    "okay",
    "hmm",
    "cool",
    "nice",
    "wow",
    "good morning",
    "good night",
    "good evening",
    "good afternoon",
    "how are",
    "how's",
    "hw r u",
    "haha",
    "lol",
)


# Casual hints match on word boundaries so "hi" never matches "this" and
# "miss" never matches "mission". Deep hints stay substring-matched on purpose:
# a false "deep" costs only latency, never answer quality.
_CASUAL_HINT_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(re.escape(h) for h in _CASUAL_HINTS) + r")(?![a-z0-9])"
)


def _text_has_deep_hint(text: str | None) -> bool:
    lowered = (text or "").lower()
    return any(hint in lowered for hint in _DEEP_TASK_HINTS)


def is_casual_chat(
    text: str | None,
    history: tuple[tuple[str, str], ...] = (),
) -> bool:
    """True for short social turns that do not need the reasoning brain.

    Conservative by design: any deep-task hint, a long message, or recent
    history that is itself deep work keeps the reasoning brain — so the fast
    path can only make replies faster, never dumber. The history check stops
    a short continuation ("ok, do it now") from jumping to the fast model
    mid-refactor.
    """
    lowered = (text or "").strip().lower()
    if not lowered:
        return False
    if len(lowered) > 140:
        return False
    if _text_has_deep_hint(lowered):
        return False
    # A brief follow-up can continue a deep task started in recent history.
    for _, history_text in history[-2:]:
        if _text_has_deep_hint(history_text):
            return False
    if len(lowered) <= 60:
        return True
    return _CASUAL_HINT_RE.search(lowered) is not None


def _turn_has_image(resolved_media: list[Any]) -> bool:
    """Whether a picture's bytes actually reached this turn's prompt.

    Keyed on the same two facts the adapters use to decide whether to emit an
    image part (an ``image/*`` mime and non-empty bytes), so the routing
    decision here cannot drift from what the provider will really send.
    """
    return any(
        str(getattr(item, "mime_type", "")).startswith("image/")
        and getattr(item, "bytes_data", None)
        for item in resolved_media
    )


from hinaa_api.conversation.provider_router import ProviderRouter
ProviderRouter.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProviderRouter, (ProviderRouter,))


from hinaa_api.conversation.brain_selection import BrainSelection as _BrainSelection
from hinaa_api.conversation.memory_context import MemoryContext as _MemoryContext
from hinaa_api.conversation.tool_intents import ToolIntents as _ToolIntents
from hinaa_api.conversation.tool_policy import ToolPolicy as _ToolPolicy
from hinaa_api.conversation.planning import Planning as _Planning
from hinaa_api.conversation.live_planning import LivePlanning as _LivePlanning
from hinaa_api.conversation.streaming import Streaming as _Streaming
from hinaa_api.conversation.speech import Speech as _Speech

class ConversationService(_BrainSelection, _MemoryContext, _ToolIntents, _ToolPolicy, _Planning, _LivePlanning, _Streaming, _Speech):
    def __init__(
        self,
        settings: Settings,
        memory_service: MemoryService | None = None,
        task_service: Any = None,
        session_factory: Any = None,
        **kwargs: Any,
    ) -> None:
        self.settings = settings
        self.router = ProviderRouter(settings)
        self.memory = memory_service.working if hasattr(memory_service, "working") else SessionMemory(settings.session_limit, settings.session_turn_limit)
        # sessionId -> the user whose turns fill self.memory under that key.
        self._session_owners: OrderedDict[str, str] = OrderedDict()
        self.memory_service = memory_service
        self.task_service = task_service
        self._session_factory = session_factory
        self.dialogue_state_service = kwargs.get("dialogue_state_service") or (getattr(memory_service, "dialogue_state_service", None) if memory_service else None)
        if self.dialogue_state_service is None and session_factory is not None:
            from hinaa_api.dialogue_state import DialogueStateService
            self.dialogue_state_service = DialogueStateService(session_factory)

        if session_factory is not None:
            from hinaa_api.continuity import (
                ConversationBootstrapper,
                ConversationFinalizer,
                CrossSessionMemoryRetriever,
                MemoryPromotionService,
            )
            self.cross_session_retriever = CrossSessionMemoryRetriever(session_factory)
            self.promotion_service = MemoryPromotionService(session_factory)
            self.bootstrapper = ConversationBootstrapper(session_factory)
            self.finalizer = ConversationFinalizer(session_factory)
        else:
            self.cross_session_retriever = None
            self.promotion_service = None
            self.bootstrapper = None
            self.finalizer = None
        # (user_id, session_id) -> set[str] of facts already pushed to the
        # durable store, so per-turn appends never rewrite the same facts.
        # OrderedDict + cap so long-running servers cannot leak memory here
        # even though SessionMemory evicts its own sessions.
        self._persisted_facts: OrderedDict[tuple[str, str], set[str]] = OrderedDict()
        # Fast-brain key health cache: provider_id -> monotonic time until which
        # the key is treated as bad. Prevents hammering a deactivated/expired
        # key (401) on every casual turn when a working brain is available.
        self._fast_key_bad_until: dict[str, float] = {}
        # Phase B2 — hierarchical context compiler: routing + manifest ledger.
        # One canonical compiler instance; manifests are per-request artifacts.
        from .agent.compiler import ContextCompiler
        self.context_compiler = ContextCompiler(
            max_tokens=None,  # Dynamic provider-aware token budgeting (Phase 05 Singularity)
            model_context_limit=getattr(settings, "llm_context_limit", 131_072),
        )
        from .harness.compaction_worker import CompactionWorker
        self.compaction_worker = CompactionWorker(token_pressure_threshold=0.75)
        # Ring buffer of recent manifests for the developer inspector (§37).
        from collections import deque
        self._context_manifests: deque[dict[str, Any]] = deque(maxlen=50)
        # B2 summary tree (§17) — persistent episode summaries. Optional:
        # in-memory sessions (tests) run without a DB-backed episode tree.
        self.episode_summarizer = None
        if session_factory is not None:
            try:
                from .persistence.episode_service import EpisodeSummarizer
                self.episode_summarizer = EpisodeSummarizer(session_factory)
            except Exception:
                logger.debug("EpisodeSummarizer unavailable (no DB)", exc_info=True)
        self._episode_turn_counters: dict[str, int] = {}
        # RAG Knowledge Service - Enterprise hybrid retrieval & spec grounding
        try:
            from .rag import RAGKnowledgeService
            ws_root = getattr(settings, "local_workspace_dir", None) or os.getcwd()
            self.rag_service = RAGKnowledgeService(workspace_root=str(ws_root))
            self.rag_service.index_repository_memory()
        except Exception:
            self.rag_service = None
        # Tier 1-4 Advanced Hybrid Memory Store (Working, Episodic Vector, Semantic Graph, Procedural)
        try:
            from .memory.advanced import AdvancedMemoryManager
            self.advanced_memory = memory_service.advanced if hasattr(memory_service, "advanced") else AdvancedMemoryManager()
        except Exception:
            logger.debug("AdvancedMemoryManager initialization fallback", exc_info=True)
            self.advanced_memory = None
        self._deepgram_tts_provider: DeepgramTTSProvider | None = None


    _WEB_DESTINATIONS = {
        "netflix": "https://www.netflix.com",
        "youtube": "https://www.youtube.com",
        "google": "https://www.google.com",
    }


    _SESSION_OWNER_LIMIT = 50_000

    # Owner recorded for sessions used by an unidentified caller while
    # persistence is on, so a signed-in user who later names the same
    # sessionId can't read what the anonymous turns left in the RAM cache.
    _ANONYMOUS_OWNER = "\x00anonymous"


    _MEMORY_WRITE_ACTIONS = {"save", "remember", "store", "keep"}
    _MEMORY_READ_ACTIONS = {"recall", "list", "show"}
    _MEMORY_FORGET_ACTIONS = {"delete", "forget", "remove"}


from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ConversationService, (_BrainSelection, _MemoryContext, _ToolIntents, _ToolPolicy, _Planning, _LivePlanning, _Streaming, _Speech))
