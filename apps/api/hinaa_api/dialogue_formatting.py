"""Moved definitions; public import paths are preserved by hinaa_api.dialogue_state."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.dialogue_state")

def build_semantic_turn_frame(
    text: str,
    state: '_legacy.ConversationTurnState | None' = None,
    *,
    request: _legacy.Any | None = None,
) -> _legacy.TurnSemanticFrame:
    """Constructs a TurnSemanticFrame from text and durable state, verifying
    referent resolution before any research is triggered."""
    lowered = text.lower().strip()
    act = _legacy.DialogueActResolver.resolve(text, state) if state else _legacy.DialogueAct.REQUEST

    # 1. Detect explicit subjects, locations, and events
    explicit_subs: list[str] = []
    locations: list[str] = []
    events: list[str] = []
    temp_intent = None

    try:
        from hinaa_api.media.search_intelligence import (
            canonical_entity_from_text,
            _KNOWN_LOCATIONS_RE,
            _CURRENT_EVENT_MARKERS_RE,
            _TEMPORAL_ANCHOR_RE,
        )
        prof = canonical_entity_from_text(text)
        if prof:
            explicit_subs.append(prof.canonical_name)

        loc_m = _KNOWN_LOCATIONS_RE.search(lowered)
        if loc_m:
            locations.append(loc_m.group(0).title())

        evt_m = _CURRENT_EVENT_MARKERS_RE.search(lowered)
        if evt_m:
            events.append(evt_m.group(0).title())

        temp_m = _TEMPORAL_ANCHOR_RE.search(lowered)
        if temp_m:
            temp_intent = temp_m.group(0)
    except Exception:
        pass

    # 2. Check referent resolution for deictic/pronoun references
    referenced_subs: list[str] = []
    referent_resolved = True
    clarification_prompt = None

    pronoun_match = _legacy.re.search(r"\b(her|him|she|he|them|they|it)\b", lowered)
    has_explicit_anchor = bool(explicit_subs or locations or events)

    if pronoun_match and not has_explicit_anchor:
        resolved_antecedent = None
        if state:
            if state.active_topic and not any(g in state.active_topic.lower() for g in ("general", "none", "chat")):
                resolved_antecedent = state.active_topic
            elif state.active_entities:
                resolved_antecedent = state.active_entities[0].get("name") or state.active_entities[0].get("canonical_name")
            elif getattr(state, "selected_asset", None):
                resolved_antecedent = state.selected_asset.get("title") or state.selected_asset.get("name")

        if resolved_antecedent:
            referenced_subs.append(resolved_antecedent)
            referent_resolved = True
        else:
            referent_resolved = False
            pronoun = pronoun_match.group(1).lower()
            if pronoun in ("her", "she"):
                clarification_prompt = "Who would you like to know more about? Could you specify who you're referring to?"
            elif pronoun in ("him", "he"):
                clarification_prompt = "Who would you like to know more about? Could you specify who you're referring to?"
            elif pronoun in ("them", "they"):
                clarification_prompt = "Could you clarify who or what you're referring to?"
            else:
                clarification_prompt = "Could you specify what subject you'd like more details on?"

    # 3. Depth & Research need
    depth = "standard"
    try:
        from hinaa_api.intelligence.answer_depth import AnswerDepthController
        d_enum = AnswerDepthController.infer_depth(text, active_goal=state.active_goal if state else None)
        depth = d_enum.value.lower()
    except Exception:
        pass

    research_need = "none"
    if referent_resolved:
        try:
            from hinaa_api.intelligence.research_detector import ResearchNeedDetector
            needs_res, _ = ResearchNeedDetector.needs_research(text)
            if needs_res:
                research_need = "light" if depth in ("quick", "standard") else "deep"
        except Exception:
            pass

    goal_str = state.active_goal.goal if (state and state.active_goal) else None

    return _legacy.TurnSemanticFrame(
        dialogue_act=act,
        explicit_subjects=tuple(explicit_subs),
        referenced_subjects=tuple(referenced_subs),
        locations=tuple(locations),
        events=tuple(events),
        temporal_intent=temp_intent,
        active_thread=None,
        goal=goal_str,
        desired_action=None,
        depth=depth,
        research_need=research_need,
        referent_resolved=referent_resolved,
        clarification_prompt=clarification_prompt,
    )


def build_dialogue_state_block(state: _legacy.ConversationTurnState) -> str:
    """Return a prompt string summarising live dialogue state.

    Injected as the first (highest priority) context block so the LLM always
    knows what is active, what is pending, and what failed last.
    """
    if not state.has_active_context():
        return ""

    parts: list[str] = ["LIVE DIALOGUE STATE (authoritative — do not contradict):"]

    if state.active_goal:
        ag = state.active_goal
        parts.append(f"- 🎯 ACTIVE GOAL: {ag.goal}")
        if ag.hard_constraints:
            parts.append("- ⛔ HARD CONSTRAINTS (MANDATORY — NEVER VIOLATE):")
            for hc in ag.hard_constraints:
                parts.append(f"  * {hc}")
        if ag.acceptance_criteria:
            parts.append("- 📋 ACCEPTANCE CRITERIA:")
            for ac in ag.acceptance_criteria:
                parts.append(f"  * {ac}")

    if state.active_topic:
        parts.append(f"- Active topic: {state.active_topic}")
    if state.active_intent:
        parts.append(f"- Active intent: {state.active_intent}")

    # Truth Grounding: Action History & Generated Assets
    if state.last_assistant_action:
        laa = state.last_assistant_action
        parts.append(
            f"- ⚡ RECENT ACTION: You executed {laa.get('action', 'tool')} for "
            f"subject={laa.get('subject') or laa.get('character')!r} "
            f"(prompt={laa.get('prompt')!r}). This was successfully completed. NEVER deny generating it."
        )

    if state.last_generated_asset_ids:
        parts.append(
            f"- 🖼 GENERATED ASSETS: Asset ID(s) {state.last_generated_asset_ids} exist in this conversation. "
            "If user asks 'what is this image' or 'tell me about this character', refer to this generated asset."
        )

    if state.selected_asset:
        sel = state.selected_asset
        parts.append(
            f"- ✅ SELECTED IMAGE ASSET: asset_id={sel.get('asset_id') or sel.get('selected_asset_id')!r}, "
            f"result_set_id={sel.get('result_set_id') or sel.get('selected_result_set_id')!r}, "
            f"ordinal_index={sel.get('ordinal_index') or sel.get('selected_asset_index')!r}, "
            f"subject={sel.get('canonical_subject')!r}. "
            "For 'this one', 'same one', 'use this', and similar references, use this exact asset unless the user selects another."
        )

    if state.tool_result_sets:
        # Grounding from recent tool / web search / research executions
        for tr in state.tool_result_sets[-3:]:
            tool_name = tr.get("tool", "tool")
            query = tr.get("query", "")
            items = tr.get("items") or []
            ans = tr.get("answer")
            ordered_asset_ids = tr.get("ordered_asset_ids") or []
            if items or ans:
                parts.append(
                    f"- 🔍 RETRIEVED WEB/SEARCH INFORMATION from {tool_name} (query: {query!r}):"
                )
                if ans:
                    parts.append(f"  Summary answer: {ans}")
                for idx, itm in enumerate(items[:6], 1):
                    title = itm.get("title") or "Source"
                    snippet = itm.get("snippet") or ""
                    url = itm.get("url") or ""
                    line = f"  [{idx}] {title}: {snippet}"
                    if url:
                        line += f" ({url})"
                    parts.append(line)
                parts.append(
                    "  CRITICAL CONTINUITY MANDATE: When the user asks for 'details', 'tell me about it', "
                    "'give me all details', or a description, DO NOT ASK 'details about what?'. "
                    "You ALREADY have the retrieved facts right here! Synthesize and describe the information above immediately!"
                )
            elif ordered_asset_ids:
                rs_id = tr.get("result_set_id") or tr.get("resultSetId")
                subject = tr.get("canonical_subject") or tr.get("canonicalSubject")
                parts.append(f"- 🖼 RETRIEVED ASSETS result_set={rs_id!r} subject={subject!r} query={query!r}: {ordered_asset_ids}")

    if state.slots:
        slot_strs = []
        for name, slot in state.slots.items():
            slot_strs.append(f"{name}={slot.value!r} (type={slot.slot_type.value}, confidence={slot.confidence:.2f})")
        parts.append("- Known slots: " + "; ".join(slot_strs))

    if state.pending_question:
        pq = state.pending_question
        parts.append(f"- ⚠ PENDING QUESTION (you asked this, awaiting user answer): {pq.get('text', '')!r}")

    if state.pending_confirmation:
        pc = state.pending_confirmation
        parts.append(f"- ⚠ PENDING CONFIRMATION (awaiting yes/no from user): {pc.get('text', '')!r}")

    if state.pending_action:
        pa = state.pending_action
        parts.append(f"- ⚠ PENDING ACTION (deferred, execute now if applicable): {pa.get('action', '')!r} params={pa.get('params', {})}")

    if state.last_tool_state:
        lts = state.last_tool_state
        parts.append(
            f"- Last tool attempt: tool={lts.get('tool')!r}, error={lts.get('error')!r} — "
            "topic/intent/slots are PRESERVED despite this failure."
        )

    if state.active_entities:
        ent_strs = [f"{e.get('name')} ({e.get('type')})" for e in state.active_entities[:5]]
        parts.append("- Active entities: " + ", ".join(ent_strs))

    if state.last_dialogue_act:
        parts.append(f"- Last user dialogue act: {state.last_dialogue_act.value}")

    parts.append(f"- Turn count: {state.turn_count}")

    return "\n".join(parts)
