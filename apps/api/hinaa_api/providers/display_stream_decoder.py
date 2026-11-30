"""Escape-safe incremental decoder for streaming JSON ``displayText`` (P0.12).

Root cause fixed here (directive §4): the old agent-router streamer ran a
regex over the *entire accumulated partial JSON buffer* on every chunk and
re-extracted ``displayText`` with order-dependent ``str.replace`` unescaping.
When an escape sequence such as ``\\n`` or ``\\"`` split across two provider
chunks, the same fragment was emitted twice (or corrupted):

    chunk 1: {"displayText":"Hello\\
    chunk 2: nworld"}
    old behavior: emit "Hello"  →  emit "Hello\\nworld"   (DUPLICATE)

This module replaces that pattern with a true incremental JSON string
decoder (directive §5 option C / §6 exactly-once emission):

- escape sequences are parsed with bounded lookahead, never a whole-buffer
  regex, so ``\\n`` / ``\\"`` / ``\\uXXXX`` (and surrogate pairs) split
  across arbitrary chunk boundaries decode exactly once;
- only NEW decoded characters past ``emitted_length`` are ever returned;
- an unescaped ``"`` terminates consumption, so trailing JSON metadata
  (``spokenText``, ``language``, …) never leaks into the text;
- recovery/re-parse of an already-decoded buffer emits nothing.

Continuation contract (directive §18): when the runtime continues a cut
response, the continuation segment RESTARTS a fresh JSON object, i.e. a
new ``{"displayText": …`` appears in the stream. :class:`DisplayTextChain`
stitches those segments exactly once via a deterministic bounded-buffer
anchor search. Mid-string prose resumes are deliberately NOT guessed at —
ambiguous fragments (metadata split mid-key) cannot be distinguished from
prose, so the scanner drops them instead of corrupting the display stream.
"""

from __future__ import annotations

import re

from .tool_call_narration import SimulatedToolCallFilter, TOOLISH_TAG_SOURCE

__all__ = [
    "DisplayTextStreamDecoder",
    "JsonDisplayTextLocator",
    "DisplayTextChain",
    "AdaptiveStreamDecoder",
    "strip_simulated_tool_calls",
    "drop_inlined_page_source",
    "PageSourceGuard",
    "decode_display_field",
    "decode_all_display_fields",
    "DISPLAY_KEY_PATTERN",
]

# Matches the displayText key up to and including the opening quote of its
# string value. Used for locating the stream start and for salvage parsing.
DISPLAY_KEY_PATTERN = re.compile(r'"displayText"\s*:\s*"')

# Longest possible prefix of a *split* key match that must be carried across
# chunks: `"displayText": "` is 16 chars; whitespace tolerance adds headroom.
_LOCATOR_CARRY_CHARS = 24

_SIMPLE_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


def _is_complete_u_escape(s: str) -> bool:
    return (
        len(s) >= 6
        and s[0] == "\\"
        and s[1] == "u"
        and all(c in "0123456789abcdefABCDEF" for c in s[2:6])
    )


class DisplayTextStreamDecoder:
    """Incrementally decode one JSON string value, emitting each character once.

    Feed raw JSON source characters (the bytes AFTER the ``displayText``
    opening quote) through :meth:`feed`; every call returns exactly the
    newly decoded characters. Safe against:

    - escape sequences split across feeds (``\\`` at a chunk end waits for
      its continuation instead of guessing);
    - ``\\uXXXX`` escapes split across feeds;
    - UTF-16 surrogate pairs split across feeds (a lone high surrogate is
      held until its low half arrives, or downgraded to U+FFFD);
    - an unescaped ``"`` closing the string (consumption stops; later
      metadata is exposed via :attr:`tail_after_close` instead of leaking).
    """

    def __init__(self) -> None:
        self._pending = ""  # raw chars held back awaiting escape continuation
        self._held_high: int | None = None  # high surrogate awaiting its low half
        self._tail = ""  # unconsumed raw chars from the closing quote onward
        self.emitted_length = 0  # decoded characters returned so far
        self.closed = False  # closing unescaped quote seen

    @property
    def decoded_length(self) -> int:
        return self.emitted_length

    @property
    def tail_after_close(self) -> str:
        """Raw chars from the closing quote onward (valid once closed)."""
        return self._tail

    def take_tail(self) -> str:
        """Return and clear :attr:`tail_after_close` (consume-once)."""
        tail, self._tail = self._tail, ""
        return tail

    def feed(self, raw: str) -> str:
        if self.closed or not raw:
            return ""
        data = self._pending + raw
        self._pending = ""
        out: list[str] = []
        i = 0
        n = len(data)
        while i < n and not self.closed:
            ch = data[i]
            if ch != "\\":
                if ch == '"':
                    self.closed = True
                    self._tail = data[i:]
                    break
                if self._held_high is not None:
                    out.append("\ufffd")
                    self._held_high = None
                out.append(ch)
                i += 1
                continue
            # ---- Escape sequence ----
            if n - i < 2:
                self._pending = data[i:]  # partial: carry for next feed
                break
            esc = data[i + 1]
            if esc != "u":
                if self._held_high is not None:
                    out.append("\ufffd")
                    self._held_high = None
                mapped = _SIMPLE_ESCAPES.get(esc)
                out.append(mapped if mapped is not None else esc)
                i += 2
                continue
            if n - i < 6:
                self._pending = data[i:]  # partial \uXXXX: carry
                break
            try:
                code = int(data[i + 2 : i + 6], 16)
            except ValueError:
                if self._held_high is not None:
                    out.append("\ufffd")
                    self._held_high = None
                out.append(esc)  # lenient: keep the escaped char
                i += 2
                continue
            i += 6
            if 0xD800 <= code <= 0xDBFF:
                if self._held_high is not None:
                    out.append("\ufffd")  # two highs in a row: salvage first
                    self._held_high = None
                lookahead = data[i : i + 6]
                if _is_complete_u_escape(lookahead):
                    try:
                        low = int(lookahead[2:6], 16)
                    except ValueError:  # pragma: no cover — guarded
                        low = -1
                    if 0xDC00 <= low <= 0xDFFF:
                        code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                        i += 6
                        out.append(chr(code))
                    else:
                        out.append("\ufffd")
                else:
                    # High surrogate fully decoded but its pair is absent or
                    # split: hold it, carry the partial remainder.
                    self._held_high = code
                    self._pending = data[i:]
                    break
                continue
            if 0xDC00 <= code <= 0xDFFF:
                if self._held_high is not None:
                    code = 0x10000 + ((self._held_high - 0xD800) << 10) + (code - 0xDC00)
                    self._held_high = None
                else:
                    code = 0xFFFD  # lone low surrogate
                out.append(chr(code))
                continue
            if self._held_high is not None:
                out.append("\ufffd")  # held high not followed by a low
                self._held_high = None
            out.append(chr(code))
        text = "".join(out)
        self.emitted_length += len(text)
        return text

    def finish(self) -> str:
        """Flush residual partial escape / lone surrogate at end-of-stream.

        A trailing lone ``\\`` or partial ``\\u0`` means the model was cut
        mid-escape; emitting the raw chars literally is the least-lossy
        salvage and can never duplicate previously emitted text.
        """
        if self.closed:
            return ""
        out: list[str] = []
        if self._held_high is not None:
            out.append("\ufffd")
            self._held_high = None
        tail, self._pending = self._pending, ""
        if tail:
            try:
                out.append(bytes(tail, "ascii").decode("unicode_escape"))
            except Exception:
                out.append(tail)
        text = "".join(out)
        self.emitted_length += len(text)
        return text


class JsonDisplayTextLocator:
    """Find the absolute stream offset where the displayText VALUE begins.

    The key itself may split across provider chunks, so unmatched tails are
    carried in a bounded window (directive §31 fixture: the split can occur
    anywhere inside `"displayText": "`). Once found, the offset is stable
    and later feeds short-circuit.
    """

    def __init__(self) -> None:
        self._carry = ""
        self._base = 0  # absolute offset of _carry[0] in the raw stream
        self._chunk_start = 0  # absolute offset where the last fed chunk began
        self._last_window = ""  # window searched on the feed that found the key
        self._match_end_in_window = -1
        self.value_start = -1  # absolute offset just AFTER the opening quote

    @property
    def found(self) -> bool:
        return self.value_start >= 0

    @property
    def value_source_text(self) -> str:
        """Raw text from the value start onward, from the stored match window.

        Valid only on the feed that discovered the key; covers the case
        where the key/value boundary completed inside carried history
        (split key), so the value does not begin inside the fed chunk.
        """
        if self._match_end_in_window < 0:
            return ""
        return self._last_window[self._match_end_in_window :]

    def feed(self, chunk: str) -> int:
        """Return the absolute value-start offset, or -1 until found."""
        if self.found:
            return self.value_start
        chunk_start = self._base + len(self._carry)
        window = self._carry + chunk
        match = DISPLAY_KEY_PATTERN.search(window)
        if match:
            self._last_window = window
            self._match_end_in_window = match.end()
            self._chunk_start = chunk_start
            self.value_start = self._base + match.end()
            return self.value_start
        if len(window) > _LOCATOR_CARRY_CHARS:
            drop = len(window) - _LOCATOR_CARRY_CHARS
            self._carry = window[drop:]
            self._base += drop
        else:
            self._carry = window
        return -1

    def offset_in_chunk(self, chunk: str) -> int:
        """Index within the most recently fed ``chunk`` where the value starts.

        Only meaningful on the same feed that discovered the key; -1 when
        the value starts in an earlier chunk or in carried history.
        """
        if not self.found:
            return -1
        rel = self.value_start - self._chunk_start
        return rel if 0 <= rel <= len(chunk) else -1


class DisplayTextChain:
    """Full-stream display extractor: locator → decoder → restart stitching.

    Feeds RAW provider JSON chunks; returns decoded displayText characters
    exactly once. Handles the two supported stream shapes:

    1. first object streams normally (locator + decoder);
    2. a continuation RESTARTS a fresh JSON object: a new ``displayText``
       key appears in the stream (the key may itself split across chunks —
       the scanner carries a bounded buffer until the anchor matches or the
       buffer bound proves it is post-value metadata, which is dropped).

    Post-value JSON metadata (``","spokenText":…"}``, fence closes, other
    keys) never matches the restart anchor and never leaks into the display
    stream. Prose-resumed continuations are intentionally unsupported: the
    runtime's continuation prompt mandates a fresh JSON object (directive
    §18), and finalization parses the complete buffer, so live deltas only
    ever need these two shapes.
    """

    # Bound for the restart-scan buffer: a genuine continuation emits
    # `{"displayText":` within its first few characters; anything longer is
    # post-value metadata and is dropped deterministically.
    RESTART_SCAN_BUFFER_LIMIT = 256

    def __init__(self) -> None:
        self._locator = JsonDisplayTextLocator()
        self._decoder: DisplayTextStreamDecoder | None = None
        self._scan_carry = ""
        self._restart_count = 0

    @property
    def restarts(self) -> int:
        """Number of continuation-restart display values after the first."""
        return self._restart_count

    def feed(self, raw: str) -> str:
        if not raw:
            return ""
        if not self._locator.found:
            start = self._locator.feed(raw)
            if start < 0:
                return ""
            # The key may have completed inside carried history (split key),
            # so slice from the stored match window rather than the chunk.
            raw = self._locator.value_source_text
            if not raw:
                return ""
        if self._decoder is None:
            self._decoder = DisplayTextStreamDecoder()
        if not self._decoder.closed:
            out = self._decoder.feed(raw)
            if self._decoder.closed:
                tail = self._decoder.take_tail()
                if tail:
                    out += self._scan_for_restart(tail)
            return out
        return self._scan_for_restart(raw)

    def _scan_for_restart(self, raw: str) -> str:
        """Buffer-scan for a fresh-object restart anchor; drop other metadata."""
        out = ""
        pending = raw
        while pending:
            self._scan_carry += pending
            pending = ""
            match = DISPLAY_KEY_PATTERN.search(self._scan_carry)
            if match:
                rest = self._scan_carry[match.end() :]
                self._scan_carry = ""
                self._decoder = DisplayTextStreamDecoder()
                self._restart_count += 1
                out += self._decoder.feed(rest)
                if self._decoder.closed:
                    pending = self._decoder.take_tail()
                continue
            if len(self._scan_carry) > self.RESTART_SCAN_BUFFER_LIMIT:
                # No restart anchor: post-value metadata or noise. Dropped.
                self._scan_carry = ""
            break
        return out

    def finish(self) -> str:
        """Flush a pending partial escape at end-of-stream.

        Unmatched scan carry is dropped deterministically: without a restart
        anchor it can only be post-value metadata.
        """
        if self._decoder is None:
            return ""
        return self._decoder.finish()


def decode_display_field(json_text: str) -> str:
    """One-shot: decode the FIRST displayText string value in ``json_text``.

    Uses the same escape-safe decoder as streaming, so completed-buffer
    parsing and streamed decoding agree byte-for-byte.
    """
    match = DISPLAY_KEY_PATTERN.search(json_text)
    if not match:
        return ""
    decoder = DisplayTextStreamDecoder()
    return decoder.feed(json_text[match.end() :])


def decode_all_display_fields(json_text: str) -> list[str]:
    """Decode EVERY displayText value in ``json_text`` in order.

    Used at finalization when a continuation restarted a fresh JSON object
    instead of continuing the first one mid-string: the segments' display
    texts are recovered independently and concatenated by the caller.
    """
    values: list[str] = []
    search_from = 0
    while True:
        match = DISPLAY_KEY_PATTERN.search(json_text, search_from)
        if not match:
            break
        decoder = DisplayTextStreamDecoder()
        values.append(decoder.feed(json_text[match.end() :]))
        # Advance past this key; a nested displayText inside the decoded
        # value is impossible in valid JSON (quotes are escaped there).
        search_from = match.end() + max(1, decoder.emitted_length)
    return values


_PROSE_THINK_OPEN_PATTERN = re.compile(
    r"(?is)^\s*(?:Here\'s a thinking process:?|Thinking Process:?|Thought Process:?|\[Thinking Process\]|\*\*Thinking Process:?\*\*)\s*"
)
_PROSE_THINK_CLOSE_PATTERN = re.compile(
    r"(?i)(?:(?<=\n\n)|(?<=\n---\n)|(?<=\n\*\*\*\n)|(?<=\n))(?=(?:Hey\b|Hi\b|Hello\b|Namaste\b|Sure\b|Certainly\b|Of course\b|Regarding\b|The\b|In\b|Based on\b|Here is\b|\*\*(?:Final )?(?:Answer|Response):?\*\*|[A-Z][a-z]+[,.]?\s+(?:I |you |we |it |is |was |has |are )))"
)


class ThinkingStreamFilter:
    """Quarantine reasoning blocks (<think>...</think>, <thought>...</thought>,
    or prose "Here's a thinking process:...") during streaming.

    Ensures that internal reasoning tokens, prompt reflections, and chain-of-thought
    are never emitted onto the live display/voice wire, while collecting them
    for structured plan metadata.
    """

    def __init__(self) -> None:
        self._in_think = False
        self._think_mode = "tag"  # "tag" or "prose"
        self._pending = ""
        self._curr_thought: list[str] = []
        self.extracted_thoughts: list[str] = []

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._pending += chunk
        out: list[str] = []
        while self._pending:
            if not self._in_think:
                m = re.search(r"<(?:think|thought)>", self._pending, re.IGNORECASE)
                if m:
                    out.append(self._pending[:m.start()])
                    self._pending = self._pending[m.end():]
                    self._in_think = True
                    self._think_mode = "tag"
                    continue
                # Check for prose thinking block at start of generation
                prose_m = _PROSE_THINK_OPEN_PATTERN.search(self._pending)
                if prose_m:
                    out.append(self._pending[:prose_m.start()])
                    self._pending = self._pending[prose_m.end():]
                    self._in_think = True
                    self._think_mode = "prose"
                    continue
                last_lt = self._pending.rfind("<")
                if last_lt != -1 and len(self._pending) - last_lt <= 10:
                    tail = self._pending[last_lt:].lower()
                    if "<think>".startswith(tail) or "<thought>".startswith(tail):
                        out.append(self._pending[:last_lt])
                        self._pending = self._pending[last_lt:]
                        break
                out.append(self._pending)
                self._pending = ""
            else:
                if self._think_mode == "tag":
                    m = re.search(r"</(?:think|thought)>", self._pending, re.IGNORECASE)
                    if m:
                        self._curr_thought.append(self._pending[:m.start()])
                        thought_body = "".join(self._curr_thought).strip()
                        if thought_body:
                            self.extracted_thoughts.append(thought_body)
                        self._curr_thought = []
                        self._in_think = False
                        self._pending = self._pending[m.end():]
                        continue
                    last_close = self._pending.rfind("</")
                    if last_close != -1 and len(self._pending) - last_close <= 11:
                        tail = self._pending[last_close:].lower()
                        if "</think>".startswith(tail) or "</thought>".startswith(tail):
                            self._curr_thought.append(self._pending[:last_close])
                            self._pending = self._pending[last_close:]
                            break
                    self._curr_thought.append(self._pending)
                    self._pending = ""
                else:
                    # Prose thinking mode: search across window including previous newline context
                    tag_m = re.search(r"</(?:think|thought)>", self._pending, re.IGNORECASE)
                    if tag_m:
                        self._curr_thought.append(self._pending[:tag_m.start()])
                        thought_body = "".join(self._curr_thought).strip()
                        if thought_body:
                            self.extracted_thoughts.append(thought_body)
                        self._curr_thought = []
                        self._in_think = False
                        self._pending = self._pending[tag_m.end():]
                        continue

                    # Check if transition occurs in self._pending, taking into account if _curr_thought had trailing newline
                    prefix = "\n\n" if (self._curr_thought and self._curr_thought[-1].endswith("\n")) else ""
                    window = prefix + self._pending
                    trans_m = _PROSE_THINK_CLOSE_PATTERN.search(window)
                    if trans_m:
                        trans_idx_in_pending = max(0, trans_m.start() - len(prefix))
                        self._curr_thought.append(self._pending[:trans_idx_in_pending])
                        thought_body = "".join(self._curr_thought).strip()
                        if thought_body:
                            self.extracted_thoughts.append(thought_body)
                        self._curr_thought = []
                        self._in_think = False
                        self._pending = self._pending[trans_idx_in_pending:]
                        continue
                    self._curr_thought.append(self._pending)
                    self._pending = ""
        return "".join(out)

    def finish(self) -> str:
        if self._in_think:
            self._curr_thought.append(self._pending)
            thought_body = "".join(self._curr_thought).strip()
            if thought_body:
                self.extracted_thoughts.append(thought_body)
            self._pending = ""
            self._in_think = False
            return ""
        # Check if pending text is itself a stray prose thinking block
        prose_m = _PROSE_THINK_OPEN_PATTERN.search(self._pending)
        if prose_m:
            thought_body = self._pending[prose_m.end():].strip()
            if thought_body:
                self.extracted_thoughts.append(thought_body)
            self._pending = ""
            return ""
        res = self._pending
        self._pending = ""
        return res


class AdaptiveStreamDecoder:
    """Incrementally decodes either JSON displayText or raw prose streams escape-safely.

    Feeds chunks from any provider; dynamically detects if the payload begins with JSON
    or markdown/prose. If JSON, extracts and escape-safely decodes only displayText.
    If prose, streams deltas directly. All internal thinking blocks (<think>, <thought>)
    are strictly quarantined and never emitted as display or speech deltas.
    """

    def __init__(self) -> None:
        self._thinking = ThinkingStreamFilter()
        self._mode: str | None = None  # None: undetermined, "json", "prose"
        self._prefix_buffer = ""
        self._chain = DisplayTextChain()
        self._narration = SimulatedToolCallFilter()

    @property
    def thinking(self) -> str | None:
        """Extracted reasoning blocks captured during the stream."""
        return "\n\n".join(self._thinking.extracted_thoughts).strip() or None

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        clean = self._thinking.feed(chunk)
        if not clean:
            return ""
        return self._feed_clean(clean)

    def _feed_clean(self, clean: str) -> str:
        if self._mode == "prose":
            return self._narration.feed(clean)
        if self._mode == "json":
            return self._chain.feed(clean)

        self._prefix_buffer += clean
        stripped = self._prefix_buffer.lstrip()
        if not stripped:
            return ""

        if stripped.startswith(("{", "```json", "```")):
            self._mode = "json"
            return self._chain.feed(self._prefix_buffer)
        else:
            self._mode = "prose"
            out = self._prefix_buffer
            self._prefix_buffer = ""
            return self._narration.feed(out)

    def finish(self) -> str:
        tail = self._thinking.finish()
        emitted_tail = self._feed_clean(tail) if tail else ""
        if self._mode == "json":
            return emitted_tail + self._chain.finish()
        if self._mode is None and self._prefix_buffer:
            out = self._prefix_buffer
            self._prefix_buffer = ""
            return emitted_tail + self._narration.feed(out) + self._narration.finish()
        if self._mode == "prose":
            return emitted_tail + self._narration.finish()
        return emitted_tail


# Markup a model writes when it pretends to call a tool in prose. The real call
# goes through the tool pipeline, so anything of this shape in the answer is
# noise that duplicates the card the user is already shown.
_SIMULATED_TOOL_CALL_PATTERN = re.compile(
    r"<\s*(?:" + TOOLISH_TAG_SOURCE + r")[^>]*>.*?<\s*/\s*[A-Za-z][\w:.-]*\s*>",
    re.DOTALL | re.IGNORECASE,
)
_STRAY_TOOL_TAG_PATTERN = re.compile(
    r"<\s*/?\s*(?:" + TOOLISH_TAG_SOURCE + r")[^>]*>?",
    re.IGNORECASE,
)
# The same invented call in ChatML delimiters. Measured on a live PDF turn: a
# gateway model wrote `<|tool_call_section_begin|><|tool_call|>` plus 6,840
# words of document body and no closer, because the pipeline — not the model —
# makes the real call. Everything from such a marker to its end (or the end of
# the answer) is an argument payload the reader never asked for.
_SPECIAL_TOKEN_CALL_PATTERN = re.compile(
    r"<\|[^|<>]*(?:tool|function)[^|<>]*\|>[\s\S]*?"
    r"(?:<\|[^|<>]*(?:end|finish|complete)[^|<>]*\|>|\Z)",
    re.IGNORECASE,
)
# A close with no opening pair. TOOLISH_TAG_SOURCE demands a qualifier
# (`tool_call`), so the bare `</tool>` that a gateway model tacks onto the end
# of an image answer matches nothing here. Measured live on `make me a picture
# of a red fox in the rain`, whose bubble ended `... right now. 🦊🌧️ </tool>`.
# Only closing tags are matched: an opening `<tool>` can be real markup he asked
# about, while a close that opens nothing is never prose.
_DANGLING_CALL_CLOSE_PATTERN = re.compile(
    r"<\s*/\s*(?:antml[_.:-])?(?:tool|function|invoke|invocation|argument|parameter|call)\w*\b[^<>]*>",
    re.IGNORECASE,
)
# The same call fenced as though it were an example. Measured live on
# `generate mikasa images`, whose bubble ended
# ```tool_call:freepik_image_generate``` — a fence, so the rule below that keeps
# code samples survived it. Only a fence whose entire body names an invocation
# goes; an answer that discusses this markup inside a fenced example keeps it.
_FENCED_CALL_PATTERN = re.compile(
    r"[ \t]*`{3,}(?:[^\S\n]*[A-Za-z0-9_-]*)?[ \t]*\r?\n?[ \t]*"
    r"(?:(?:TOOL_REQUEST|tool_call|function_call|antml[_.:-]?(?:tool|function|invoke))[\w:.\-]*|(?:tool|function)[:=]\s*[A-Za-z0-9_.\-]+|\{\s*[\"'](?:tool|name|function)[\"']\s*:\s*[\"'][^\"']+[\"'])[\s\S]*?"
    r"[ \t]*(?:\r?\n[ \t]*)?`{3,}[ \t]*\r?\n?",
    re.IGNORECASE,
)
# The same fence with no closer, because the stream stopped inside it. Anchored
# to the end of the answer: a fence that opens with a tool request and carries on.
_UNCLOSED_FENCED_CALL_PATTERN = re.compile(
    r"[ \t]*`{3,}(?:[^\S\n]*[A-Za-z0-9_-]*)?[ \t]*\r?\n?[ \t]*"
    r"(?:(?:TOOL_REQUEST|tool_call|function_call|antml[_.:-]?(?:tool|function|invoke))[\w:.\-]*|(?:tool|function)[:=]\s*[A-Za-z0-9_.\-]+|\{\s*[\"'](?:tool|name|function)[\"']\s*:\s*[\"'][^\"']+[\"'])[\s\S]*"
    r"[ \t]*\Z",
    re.IGNORECASE,
)


_INLINE_TOOL_TAG_PATTERN = re.compile(
    r"<\s*tool\b[^>]*>[^<\n]*(?:<\s*/\s*tool\s*>)?",
    re.IGNORECASE,
)


def drop_echoed_call_arguments(text: str) -> str:
    """Remove a fenced block that repeats the arguments of a call this turn filed.

    Called only once the gate has confirmed a call exists: a block of call
    arguments is machinery when there is a call to be machinery about, and on
    its own it is just the code he asked for.
    """

    def _drop(match: re.Match[str]) -> str:
        body = match.group("body")
        if re.search(
            r"[\"'](?:prompt|negative_prompt|aspect_ratio|tool_call_id|toolName|tool_name)[\"']\s*:",
            body,
        ):
            return ""
        return match.group(0)

    cleaned = re.sub(r"[ \t]*`{3,}[^\S\n]*(?P<body>[\s\S]*?)(?:`{3,}|$)", _drop, text)
    cleaned = _INLINE_TOOL_TAG_PATTERN.sub("", cleaned).strip()
    return cleaned


# A page the builder writes is delivered as a document artifact; the same
# markup printed into the bubble is machinery, not an answer. Deliberately
# requires a page-opening token so ordinary prose, inline tags, and a fenced
# example he asked for are never touched.
_PAGE_SOURCE_PATTERN = re.compile(
    r"""
    (?:^[ \t]*`{3,}[ \t]*(?:html?|xml|svg)[ \t]*\n)?      # optional opening fence
    [ \t]*(?:<!doctype[ \t]+html|<html\b)[\s\S]*?</html\s*>
    (?:[ \t]*\n?[ \t]*`{3,})?                             # optional closing fence
    |
    (?:^[ \t]*`{3,}[ \t]*(?:html?|xml|svg)[ \t]*\n)?
    [ \t]*(?:<!doctype[ \t]+html|<html\b)[\s\S]*$         # unclosed: the rest is the page
    """,
    re.IGNORECASE | re.MULTILINE | re.VERBOSE,
)


# The token that opens a whole document. Deliberately narrower than any tag:
# inline markup is part of an answer, a page is the answer being retyped.
_PAGE_OPEN_PATTERN = re.compile(r"(?i)<!doctype\s+html|<html\b")

# Code tokens that open raw Python ReportLab, PPTX, or document scripts.
# When a real document artifact is being rendered, typed-out script is machinery.
_DOCUMENT_CODE_OPEN_PATTERN = re.compile(
    r"""(?i)(?:from\s+reportlab|import\s+reportlab|SimpleDocTemplate|getSampleStyleSheet|story\s*=\s*\[|PageBreak\(\)|Spacer\(|from\s+pptx|import\s+pptx|Presentation\(|```(?:python|reportlab|latex)|\{\s*["'](?:name|tool|toolName|tool_name|function)["']\s*:\s*["'][a-zA-Z0-9_-]+["'])"""
)


class PageSourceGuard:
    """Streaming twin of :func:`drop_inlined_page_source`.

    Forwards prose untouched and goes silent for good the moment the answer
    starts typing an HTML document or raw document-compilation scripts (when
    a document tool is active).
    """

    _HOLD_CHARS = 16

    def __init__(self, *, stop_on_document_code: bool = False) -> None:
        self._pending = ""
        self.closed = False
        self.stop_on_document_code = stop_on_document_code

    def feed(self, delta: str) -> str:
        if self.closed:
            return ""
        self._pending += delta
        # Search, not match: a provider that answers in whole paragraphs ships the
        # prose and the page in one delta, and the page must not ride through on
        # the coattails of a sentence that came before it.
        opening = _PAGE_OPEN_PATTERN.search(self._pending)
        if not opening and self.stop_on_document_code:
            opening = _DOCUMENT_CODE_OPEN_PATTERN.search(self._pending)
        if opening:
            head = self._pending[: opening.start()]
            self.closed = True
            self._pending = ""
            return head
        split = len(self._pending)
        for edge in range(len(self._pending) - 1, max(len(self._pending) - self._HOLD_CHARS, -1), -1):
            if self._pending[edge] in ("<", "`"):
                split = edge
                break
        head, self._pending = self._pending[:split], self._pending[split:]
        return head

    def flush(self) -> str:
        """Give back a trailing ``<`` fragment that never grew into a page.

        The hold is a guess about the next delta, not a judgement about the text
        already sent, so the stream must not end on it.
        """
        pending, self._pending = self._pending, ""
        return "" if self.closed else pending


def drop_inlined_page_source(text: str) -> str:
    """Remove an HTML document a brain printed as its answer.

    Called only once ``design_website`` is known to be running this turn. Until
    then a page is plausibly what he asked to see; after it, the real page is on
    its way to him as a file, and the source text has nothing left to say.
    """
    if "<" not in text:
        return text
    stripped = _PAGE_SOURCE_PATTERN.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", stripped).strip()


def drop_inlined_document_code(text: str) -> str:
    """Remove raw Python ReportLab, PPTX, or script code a brain printed as its answer."""
    stripped = re.sub(
        r"(?i)(?:```(?:python|reportlab)?\s*)?(?:from\s+reportlab|import\s+reportlab|from\s+pptx|import\s+pptx)[\s\S]*?(?:```|$)",
        "",
        text,
    )
    return re.sub(r"\n{3,}", "\n\n", stripped).strip()


def strip_simulated_tool_calls(text: str) -> str:
    """Remove tool-call markup and unescaped machine traces a model wrote into its answer.

    Runs over the assembled answer, not a stream delta: an unbalanced tag
    fragment cannot be told apart from real text until the text is complete.
    Code fences are left alone — when the user asks for an example of this
    markup, the markup is the answer — except for a fence whose entire content
    is the call itself, which is not an example of anything.
    """
    if not text:
        return ""
    # 0. Strip fenced code blocks representing tool requests, tool calls, or web searches
    text = re.sub(
        r"[ \t]*`{3,}[^\S\n]*(?:TOOL_REQUEST|tool_call|web_search|json|xml)?[ \t]*\r?\n[ \t]*"
        r"(?:TOOL_REQUEST|tool_call|web_search|search|\{\s*[\"'](?:tool|name|function)[\"']\s*:\s*[\"'][^\"']+[\"'])[\s\S]*?"
        r"(?:`{3,}|$)",
        "",
        text,
        flags=re.IGNORECASE,
    )

    text = _UNCLOSED_FENCED_CALL_PATTERN.sub(
        "", _FENCED_CALL_PATTERN.sub("", text)
    )

    # 1. Strip raw TOOL_REQUEST blocks and balanced/unbalanced JSON arguments
    while True:
        m = re.search(r"(?i)\bTOOL_REQUEST\b", text)
        if not m:
            break
        start = m.start()
        # Include any leading fence backticks on the same line or immediately preceding
        fence_start = text.rfind("```", max(0, start - 10), start)
        if fence_start != -1:
            start = fence_start
        brace_idx = text.find("{", m.end())
        newline_idx = text.find("\n", m.end())
        if brace_idx != -1 and (newline_idx == -1 or brace_idx < newline_idx + 10):
            depth = 0
            end_pos = -1
            for i in range(brace_idx, len(text)):
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                    if depth == 0:
                        end_pos = i + 1
                        break
            if end_pos != -1:
                trailing_fence = text.find("```", end_pos)
                if trailing_fence != -1 and trailing_fence <= end_pos + 10:
                    end_pos = trailing_fence + 3
                text = text[:start] + text[end_pos:].lstrip()
                continue
        end_line = text.find("\n", m.end())
        if end_line != -1:
            text = text[:start] + text[end_line + 1:]
        else:
            text = text[:start]

    # 2. Strip standalone JSON tool calls like {"tool": "web_search", "args": {...}}
    text = re.sub(
        r'(?is)\{\s*"(?:tool|name|function)"\s*:\s*"[^"]+"\s*,\s*"(?:args|parameters|arguments)"\s*:\s*\{[^{}]*\}\s*\}\s*',
        "",
        text,
    )

    # 3. Strip tool tags (web_search, search, etc.)
    if "<" in text:
        parts = text.split("```")
        scrubbed = [
            part
            if index % 2
            else re.sub(
                r"<\s*/?(?:web_search|search|web_research|google_search)[^>]*>.*?(?:<\s*/\s*(?:web_search|search|web_research|google_search)\s*>|$)",
                "",
                _STRAY_TOOL_TAG_PATTERN.sub(
                    "",
                    _DANGLING_CALL_CLOSE_PATTERN.sub(
                        "",
                        _SIMULATED_TOOL_CALL_PATTERN.sub(
                            "", _SPECIAL_TOKEN_CALL_PATTERN.sub("", part)
                        ),
                    ),
                ),
                flags=re.DOTALL | re.IGNORECASE,
            )
            for index, part in enumerate(parts)
        ]
        text = "```".join(scrubbed)

    # 4. Scrub trailing leaked JSON tool fragments (e.g. topic ... 2025"})
    text = re.sub(r'(?:^|\n)[^"{\n]*["\']\s*\}\s*$', '', text)

    # 5. Clean stray TOOL_REQUEST lines
    text = re.sub(r'(?i)\bTOOL_REQUEST\b[^\n]*\n?', '', text)

    # 6. Clean any orphaned empty code blocks resulting from stripping
    text = re.sub(r"[ \t]*`{3,}[^\S\n]*\r?\n?[ \t]*`{3,}", "", text)

    return text.strip()
