from __future__ import annotations
import re
from typing import Any

from ..config import Settings
from ..models import TurnRequest
from .assembly import assemble_prompt
from .models import InteractionMode, PersonalitySettings, PromptInput, PromptPackage


def casual_turn(request: TurnRequest) -> bool:
    """Conservative standalone social turns only. Never reclassify a task."""
    return (
        request.providerMode == "xkiro" and request.agenticMode is False
        and request.responseMode == "conversation" and request.companionId == "hinaa"
        and request.persona_mode in (None, "companion")
        and not request.activeAgentRunId and not request.thinkingBudget
        and not request.reasoningEffort and not request.visibleActions
        and not (request.attachments or request.attachment_ids or request.imageUrl or request.reference_images)
        and len(request.text) <= 120 and bool(re.fullmatch(
            r"(?:what(?:'s| is) up|what (?:are )?you doing(?: right now)?|how (?:are|r) (?:you|u)"
            r"|are you (?:there|awake)|thanks?|thank you|good (?:morning|night)"
            r"|real{2,4}y|kya (?:kr|kar) (?:rhi|rahi) ho|hina[a]? yrr"
            r"|k cha|k gardai chau|kaise ho|के छ|क्या कर रही हो)[\s?!.।]*",
            request.text.strip(), re.IGNORECASE,
        ))
    )


def personality_from_settings(settings: Settings, request: TurnRequest) -> PersonalitySettings:
    base = {
        "affection": settings.personality_affection,
        "sass": settings.personality_sass,
        "energy": settings.personality_energy,
        "humor": settings.personality_humor,
        "proactivity": settings.personality_proactivity,
    }
    if request.personality is not None:
        override = request.personality.model_dump(exclude_none=True)
        base.update(override)
    return PersonalitySettings.clamp_raw(base)


def build_turn_prompt(
    *,
    request: TurnRequest,
    history: tuple[tuple[str, str], ...],
    settings: Settings,
    interaction_mode: InteractionMode,
    session_memories: tuple[str, ...] = (),
    approved_memory_blocks: tuple[str, ...] = (),
    attachments: tuple[Any, ...] = (),
    dialogue_state_block: str = "",
    live_search_block: str = "",
    rag_context_block: str = "",
    history_preselected: bool = False,
    durable_memory: bool = True,
    allowed_tools: tuple[str, ...] | None = None,
    skill_doctrine_block: str = "",
    runtime_skill_block: str = "",
) -> PromptPackage:
    inp = PromptInput(
        compact_social=interaction_mode == "realtime" and casual_turn(request) and allowed_tools == ()
        and not (attachments or live_search_block or rag_context_block or skill_doctrine_block),
        companion_id=request.companionId,
        interaction_mode=interaction_mode,
        user_text=request.text,
        response_mode=request.responseMode,
        recent_turns=history,
        personality=personality_from_settings(settings, request),
        language=request.language,
        max_history_turns=settings.session_turn_limit * 2,
        max_history_chars=settings.session_history_char_limit,
        session_memories=session_memories,
        approved_memory_blocks=approved_memory_blocks,
        durable_memory=durable_memory,
        visible_actions=request.visibleActions,
        attachments=attachments,
        dialogue_state_block=dialogue_state_block,
        live_search_block=live_search_block,
        rag_context_block=rag_context_block,
        history_preselected=history_preselected,
        allowed_tools=allowed_tools,
        skill_doctrine_block=skill_doctrine_block,
        runtime_skill_block=runtime_skill_block,
        persona_mode=request.persona_mode,
    )
    return assemble_prompt(inp)

