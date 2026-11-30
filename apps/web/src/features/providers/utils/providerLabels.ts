/**
 * Human-readable labels and descriptions for each provider mode.
 * Internal keys (e.g. "real") are never shown directly in the UI.
 */

import type { ProviderHealth, ProviderMode, ProviderOption, ProviderStatus } from "../types/provider";
import { PROVIDER_MODES } from "../types/provider";

/** Discovery IDs and request modes differ for Gemini. Unknown lanes cannot chat. */
export function providerModeFromId(id: string): ProviderMode | null {
  if (id === "gemini") return "real";
  return (PROVIDER_MODES as readonly string[]).includes(id) ? id as ProviderMode : null;
}

const PROVIDER_LABELS: Record<ProviderMode, { label: string; description: string }> = {
  cantrustai: { label: "CanTrustAI (DeepSeek)", description: "api.cantrustai.xyz — high-speed DeepSeek V4.1 Flash." },
  gmi: { label: "GMI Cloud", description: "GMI streaming inference; provider and model availability require live checks." },
  mock:   { label: "Demo",           description: "Deterministic responses. No API calls." },
  local:  { label: "Local",          description: "Zero-credit on-device model. Text only." },
  custom: { label: "Custom Gateway", description: "Your private backend gateway (hcnsec.cn)." },
  openai: { label: "OpenAI",         description: "Direct OpenAI Chat Completions API." },
  "openai-responses": { label: "OpenAI Responses", description: "Direct OpenAI /v1/responses API (GPT-6.2 Sol, medium reasoning)." },
  real:   { label: "Gemini",         description: "Google Gemini cloud cascade." },
  groq:   { label: "Groq",           description: "Fast Groq inference." },
  claude: { label: "Claude", description: "Anthropic Messages API through HINAA's local backend configuration." },
  qwen: { label: "Qwen", description: "QwenCloud models through the private local backend configuration." },
  "agent-router": { label: "Bynara Router", description: "router.bynara.id — free & premium AI models." },
  "cx-gateway":   { label: "CX Gateway",   description: "cx/gpt-5.6-sol — your private premium gateway." },
  "gemini-live":   { label: "Gemini Live",  description: "Native Speech-to-Speech (<300ms multimodal voice)." },
  codecraft:      { label: "CodeCraft AI",  description: "codecraftapi.com — 100M+ tokens, Claude Fable 5 & frontier models." },
  ollama:         { label: "Ollama (Local)", description: "Fast local uncensored models (dolphin-mistral, llama, etc.) via localhost:11434." },
  pgsgrove:       { label: "PGSGrove AI",   description: "api.pgsgrove.com — high-speed GLM-5.3 & DeepSeek V4.1 Flash." },
  seekai:         { label: "SeekAI",        description: "seekai.cc — DeepSeek & Claude multi-model gateway." },
  tokentable:     { label: "TokenTable",    description: "tokentable.asia — Claude Fable 5, GPT-6, Opus 5." },
  xkiro:          { label: "XKiro AI",      description: "api.xkiro.com — GPT-6.2/6.1/5.6, Grok 4.7, Mistral Large 4, Nemotron, Command-A & Image Gen." },
  cavoti:         { label: "Cavoti AI",     description: "cavoti.com — frontier Claude Fable 5, Opus 5, Haiku 4.5." },
  apmix:          { label: "APMIX.AI",      description: "api.apmix.ai — fast free DeepSeek V4 Flash & frontier models." },
  oxion:          { label: "Oxion AI",      description: "oxionai.com — 33+ frontier models (Claude Fable 5.1, Grok 4.6, Opus 5.5)." },
  respan:         { label: "Respan AI",     description: "api.respan.ai — unified gateway & multi-model router." },
  coarena:        { label: "Coarena AI",    description: "coarena.ai — free frontier Claude Sonnet 5.5, Gemini 4 Argon, deep reasoning." },
  toptools:       { label: "Top-Tools AI",  description: "top-tools-ai.com — Top-Tools-Ai-Pro (1M context, vision, tool calls)." },
  tokenrouter:    { label: "TokenRouter",   description: "api.tokenrouter.com — DeepSeek & multi-provider unified LLM router." },
  experiential:   { label: "Experiential Labs", description: "api.experientiallabs.ai — Claude Opus 5.5 frontier gateway." },
};


export function getProviderLabel(mode: ProviderMode): string {
  return PROVIDER_LABELS[mode]?.label ?? mode;
}

export function getProviderDescription(mode: ProviderMode): string {
  return PROVIDER_LABELS[mode]?.description ?? "";
}

/**
 * Extract model options from raw capability strings.
 * Capability format: "model:<id>" and "default-model:<id>"
 */
export function extractModelOptions(capabilities: string[]): {
  models: Array<{ id: string; isDefault: boolean }>;
  defaultId: string | null;
} {
  const models = capabilities
    .filter((c) => c.startsWith("model:") && c !== "model:*")
    .map((c) => ({ id: c.slice("model:".length), isDefault: false }));

  const defaultId =
    capabilities
      .find((c) => c.startsWith("default-model:"))
      ?.slice("default-model:".length) ?? null;

  if (defaultId) {
    const idx = models.findIndex((m) => m.id === defaultId);
    if (idx >= 0) models[idx].isDefault = true;
    else models.unshift({ id: defaultId, isDefault: true });
  }

  return { models, defaultId };
}

/**
 * Whether a health state means the brain may be chosen for a turn.
 *
 * "untested" counts: a credential nobody has watched answer is still worth one
 * real call, and hiding it would guarantee it never gets one. It is ranked
 * below proven brains by resolveProviderSelection, not treated as equal.
 */
export function isSelectableHealth(health: ProviderHealth): boolean {
  return health === "healthy" || health === "degraded" || health === "untested";
}

/**
 * Build the ProviderOption list from raw backend statuses.
 * Always includes mock and local. A listed
 * cloud brain may still be unpickable — `available` comes from its health.
 */
export function buildProviderOptions(statuses: ProviderStatus[]): ProviderOption[] {
  const byId = new Map(statuses.map((s) => [s.id, s]));

  const alwaysPresent: ProviderMode[] = ["mock", "local"];
  const cloudProviders: ProviderMode[] = PROVIDER_MODES.filter(
    (m) => !alwaysPresent.includes(m) && m !== ("auto" as any),
  );

  const options: ProviderOption[] = [];

  for (const mode of alwaysPresent) {
    const health = mode === "mock" ? "healthy" : (byId.get(mode)?.state ?? "unknown");
    options.push({
      mode,
      ...PROVIDER_LABELS[mode],
      health,
      healthReason: byId.get(mode)?.userMessage,
      available: isSelectableHealth(health),
    });
  }

  for (const mode of cloudProviders) {
    const backendId = mode === "real" ? "gemini" : mode;
    const status = byId.get(backendId);
    if (!status) continue; // not returned by backend — skip

    const health = status.state;
    const available = isSelectableHealth(health);
    options.push({
      mode,
      ...PROVIDER_LABELS[mode],
      health,
      healthReason: status.userMessage ?? undefined,
      available,
    });
  }

  return options;
}
