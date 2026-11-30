/**
 * ProviderSettings — provider and model selection.
 *
 * Displays:
 * - Provider mode select (Automatic, Custom Gateway, OpenAI, Gemini, Local, Demo)
 * - Live health status for selected provider
 * - Current active provider when Automatic is selected
 * - Model selector (preserves per-provider preference)
 * - Degraded/unavailable reason when present
 * - Manual refresh control
 *
 * Internal mode names (e.g. "real") are never shown in the UI.
 */

import {
  SettingsRow,
  SettingsSection,
  SettingsSelect,
  SettingsStatus,
} from "../components/SettingsPrimitives";
import type { ProvidersState } from "../../providers/types/provider";
import type { ModelByProvider, ProviderPreferenceMode, ProviderPreferences } from "../types/settings";
import styles from "./ProviderSettings.module.css";

interface Props {
  provider: ProviderPreferences;
  providers: ProvidersState;
  onChange: (patch: Partial<ProviderPreferences>) => void;
  /** Currently resolved provider when mode is "auto" */
  activeMode?: Exclude<ProviderPreferenceMode, "auto"> | null;
}

// User-facing labels — internal keys never shown in UI
const MODE_LABELS: Record<ProviderPreferenceMode, string> = {
  cantrustai: "CanTrustAI (DeepSeek)",
  gmi: "GMI Cloud",
  auto:   "Automatic",
  custom: "Custom Gateway",
  openai: "OpenAI",
  "openai-responses": "OpenAI Responses API",
  real:   "Gemini",
  local:  "Local",
  mock:   "Demo",
  groq:   "Groq Cloud",
  claude: "Claude",
  qwen: "Qwen",
  "agent-router": "Bynara Router (router.bynara.id)",
  "cx-gateway":   "CX Gateway (cx/gpt-5.6-sol)",
  "gemini-live":  "Gemini Live (Native Speech-to-Speech)",
  codecraft:      "CodeCraft AI (codecraftapi.com)",
  ollama:         "Ollama (Local)",
  pgsgrove:       "PGSGrove AI (api.pgsgrove.com)",
  seekai:         "SeekAI (seekai.cc)",
  tokentable:     "TokenTable (tokentable.asia)",
  xkiro:          "XKiro AI (api.xkiro.com)",
  cavoti:         "Cavoti AI (cavoti.com)",
  apmix:          "APMIX.AI (api.apmix.ai)",
  oxion:          "Oxion AI (oxionai.com)",
  respan:         "Respan AI (api.respan.ai)",
  coarena:        "Coarena AI (coarena.ai)",
  toptools:       "Top-Tools AI (top-tools-ai.com)",
  tokenrouter:    "TokenRouter (api.tokenrouter.com)",
  experiential:   "Experiential Labs (api.experientiallabs.ai)",
};

const MODE_DESCRIPTIONS: Record<ProviderPreferenceMode, string> = {
  cantrustai: "CanTrustAI — high-speed DeepSeek V4.1 Flash inference via api.cantrustai.xyz.",
  gmi: "GMI streaming inference. Requires working account quota.",
  auto:   "HINAA picks the best available provider.",
  custom: "Your private backend gateway (hcnsec.cn).",
  openai: "GPT models via OpenAI.",
  "openai-responses": "Direct OpenAI /v1/responses API (GPT-6.2 Sol, medium reasoning).",
  real:   "Google Gemini models.",
  local:  "Zero-credit on-device model. Text only.",
  mock:   "Deterministic demo. No API calls.",
  groq:   "Ultra-fast Llama models on Groq LPUs.",
  claude: "Claude via HINAA’s own Anthropic-compatible API configuration.",
  qwen: "QwenCloud text brain via HINAA’s private local backend; ElevenLabs continues to provide Hinaa’s voice.",
  "agent-router": "router.bynara.id — free models (Agnes 2.5 Flash, Nemotron 3.5 Free, Laguna) & premium models (Claude, GPT, DeepSeek).",
  "cx-gateway":   "cx/gpt-5.6-sol — your premium Cloudflare gateway.",
  "gemini-live":  "Google Gemini Live Bidi S2S (<300ms native multimodal audio).",
  codecraft:      "codecraftapi.com — 100M+ tokens, Claude Fable 5, and full unconstrained reasoning.",
  ollama:         "Fast local uncensored models (dolphin-mistral:7b, etc.) via local Ollama engine.",
  pgsgrove:       "api.pgsgrove.com — high-speed GLM-5.3 & DeepSeek V4.1 Flash.",
  seekai:         "seekai.cc — multi-model gateway (DeepSeek, Claude, Doubao).",
  tokentable:     "tokentable.asia — Claude Fable 5, GPT-6, Claude Opus 5.",
  xkiro:          "api.xkiro.com — fast free frontier models (Qwen 3.8 Max, Qwen 3.7 Flash).",
  cavoti:         "cavoti.com — frontier models (Claude Fable 5, Claude Opus 5, Claude Haiku 4.5).",
  apmix:          "api.apmix.ai — fast free DeepSeek V4 Flash & upcoming GPT-6 Luna.",
  oxion:          "oxionai.com — 33+ frontier models (Claude Fable 5.1, Grok 4.6, Opus 5.5).",
  respan:         "api.respan.ai — unified gateway & multi-model router.",
  coarena:        "coarena.ai — free frontier Claude Sonnet 5.5, Gemini 4 Argon, deep reasoning.",
  toptools:       "top-tools-ai.com — Top-Tools-Ai-Pro (1M context, vision, tool calls).",
  tokenrouter:    "api.tokenrouter.com — DeepSeek & multi-provider unified router.",
  experiential:   "api.experientiallabs.ai — frontier Claude Opus 5.5 gateway.",
};


export function ProviderSettings({ provider, providers, onChange, activeMode }: Props) {
  const { providerOptions, getModelOptions, loaded } = providers;
  const elevenLabs = providers.statuses.find((status) => status.id === "elevenlabs");
  const cloudVoiceReady = !providers.error && (elevenLabs?.state === "healthy" || elevenLabs?.state === "degraded");

  // Build mode select options
  const modeOptions = [
    { value: "auto", label: "Automatic", disabled: false },
    ...providerOptions.map((opt) => ({
      value: opt.mode,
      label: opt.label + (!opt.available ? " — Unavailable" : ""),
      disabled: !opt.available,
    })),
  ];
  if (!modeOptions.some((option) => option.value === provider.preferredMode)) {
    modeOptions.push({ value: provider.preferredMode, label: `${MODE_LABELS[provider.preferredMode]} — Unavailable`, disabled: true });
  }

  // Health of the selected mode (or resolved active mode for auto)
  const displayMode = provider.preferredMode === "auto"
    ? (activeMode ?? null)
    : provider.preferredMode;

  const currentHealth = displayMode
    ? providers.getHealth(displayMode as Parameters<typeof providers.getHealth>[0])
    : loaded ? "unknown" : "checking";
  const healthReason = displayMode
    ? providers.statuses.find((status) => status.id === (displayMode === "real" ? "gemini" : displayMode))?.userMessage
    : undefined;

  // Model options for the current concrete mode
  const modelOptions = displayMode ? getModelOptions(displayMode as Parameters<typeof providers.getModelOptions>[0]) : [];
  const hasModels = modelOptions.length > 0;

  // Current saved model for this provider (null = automatic)
  const currentModel =
    displayMode && provider.preferredMode !== "auto"
      ? (provider.preferredModelByProvider[provider.preferredMode] ?? "")
      : "";

  // Description for selected mode
  const description = MODE_DESCRIPTIONS[provider.preferredMode];

  const handleModeChange = (mode: string) => {
    onChange({ preferredMode: mode as ProviderPreferenceMode });
    // Do NOT reset model preferences for other providers
  };

  const handleModelChange = (model: string) => {
    if (provider.preferredMode === "auto") return;
    const newModelByProvider: ModelByProvider = {
      ...provider.preferredModelByProvider,
      [provider.preferredMode]: model || null,
    };
    onChange({ preferredModelByProvider: newModelByProvider });
  };

  // Validate stored model still exists in available options
  const isModelValid =
    !currentModel || modelOptions.length === 0 ||
    modelOptions.some((m) => m.id === currentModel);

  const modelSelectValue = isModelValid ? currentModel : "";

  return (
    <SettingsSection label="AI Provider" divider>
      <SettingsRow
        label="Provider"
        description={description}
        htmlFor="settings-provider-mode"
      >
        <SettingsSelect
          id="settings-provider-mode"
          value={provider.preferredMode}
          options={!loaded ? [{ value: provider.preferredMode, label: "Checking…" }] : modeOptions}
          onChange={handleModeChange}
          disabled={!loaded}
          aria-label="AI provider"
        />
      </SettingsRow>

      <SettingsRow
        label="Voice replies"
        description={
          cloudVoiceReady
            ? "ElevenLabs is available for Hinaa’s cloud voice."
            : "Hinaa uses your device voice when cloud voice is unavailable. Configure ElevenLabs on your local backend to enable cloud voice."
        }
      >
        <span className={styles.activeLabel} aria-live="polite">
          {cloudVoiceReady ? "ElevenLabs voice ready" : "Device voice fallback"}
        </span>
      </SettingsRow>

      {/* Health status row */}
      <div className={styles.statusRow}>
        <SettingsStatus health={currentHealth} />
        {healthReason && <p className={styles.warningNote}>{healthReason}</p>}
        <button type="button" className={styles.refreshButton} onClick={providers.refresh}>
          Refresh provider status
        </button>

        {provider.preferredMode === "auto" && activeMode && (
          <span className={styles.activeLabel}>
            Using {MODE_LABELS[activeMode]}
          </span>
        )}

        {providers.error && (
          <p className={styles.errorNote} role="alert">
            {providers.error}
          </p>
        )}

        {displayMode && !isModelValid && (
          <p className={styles.warningNote}>
            Previously selected model is no longer available. Using automatic.
          </p>
        )}
      </div>

      {/* Model selector — only for concrete provider with models */}
      {hasModels && provider.preferredMode !== "auto" && (
        <SettingsRow
          label="Model"
          description="Specific model, or Automatic."
          htmlFor="settings-model"
        >
          <SettingsSelect
            id="settings-model"
            value={modelSelectValue}
            options={[
              { value: "", label: "Automatic" },
              ...modelOptions.map((m) => ({
                value: m.id,
                label: m.label + (m.isDefault ? " (Default)" : ""),
              })),
            ]}
            onChange={handleModelChange}
            aria-label="AI model"
          />
        </SettingsRow>
      )}

    </SettingsSection>
  );
}
