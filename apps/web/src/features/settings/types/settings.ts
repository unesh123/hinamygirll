/**
 * HinaaSettings — typed, versioned settings model.
 *
 * Rules:
 * - Increment SETTINGS_VERSION when adding breaking changes
 * - Use parseStoredSettings → migrateSettings → validateSettings → mergeWithDefaults pipeline
 * - Never store provider-health state
 * - Never store active fallback provider
 * - Never store credentials
 * - Only add settings for behaviour that genuinely exists today
 *
 * Version 4 — fluent Hindi (Devanagari) and English are the only active HINAA
 * language routes. Older experimental Nepali selections migrate to auto Hindi/English.
 *
 * Version 6 — automation autonomy. HINAA may execute her proposed tool actions
 * without a per-action approval click. The toggle stays user-visible and
 * reversible so consent remains an explicit, revocable choice.
 *
 * Version 7 — pinned the CX Gateway (it held the deployment's keys at the time).
 *
 * Version 9 — un-pins again. A stored preference is not a fact about the
 * deployment: whichever gateway has credentials changes with the backend's
 * .env.local, so routing defers to measured health instead of a hardcoded pin.
 */

export const SETTINGS_VERSION = 9 as const;
export const SETTINGS_KEY = "hinaa_settings_v1" as const;

export type ThemePreference = "system" | "light" | "dark";
export type MotionPreference = "system" | "full" | "reduced";

/**
 * Avatar rendering style.
 * - "auto": try the VRM 3D model, fall back to the procedural 2D avatar.
 * - "vrm": always use the 3D model (falls back if no model is available).
 * - "procedural": always use the procedural 2D avatar.
 */
export type AvatarStylePreference = "auto" | "vrm" | "procedural";

export interface AppearanceSettings {
  theme: ThemePreference;
  /** "system" = respect prefers-reduced-motion OS setting. */
  motion: MotionPreference;
  avatarVisible: boolean;
  avatarStyle: AvatarStylePreference;
}

/** Provider modes supported by the backend. */
export type ProviderPreferenceMode =
  | "cantrustai"
  | "gmi"
  | "auto"
  | "custom"
  | "openai"
  | "openai-responses"
  | "real"
  | "local"
  | "mock"
  | "groq"
  | "claude"
  | "qwen"
  | "agent-router"
  | "cx-gateway"
  | "gemini-live"
  | "codecraft"
  | "ollama"
  | "pgsgrove"
  | "seekai"
  | "tokentable"
  | "xkiro"
  | "cavoti"
  | "apmix"
  | "oxion"
  | "respan"
  | "coarena"
  | "toptools"
  | "tokenrouter"
  | "experiential";

/** Saved model selection per provider. Null = automatic. */
export type ModelByProvider = Partial<
  Record<Exclude<ProviderPreferenceMode, "auto">, string | null>
>;

export interface ProviderPreferences {
  /** User's preferred provider — "auto" defers to routing policy. */
  preferredMode: ProviderPreferenceMode;
  /** Model preference scoped per provider — not reset when switching providers. */
  preferredModelByProvider: ModelByProvider;
}

export type ActiveLanguagePolicy = "auto" | "auto-hi-en" | "ne-NP" | "ne-en" | "hi-IN" | "hi-en" | "en-US";

export interface LanguageSettings {
  /** HINAA responds in automatic Hindi-English, fixed Devanagari Hindi, or fixed English. */
  activePolicy: ActiveLanguagePolicy;
}

export interface AutomationSettings {
  /**
   * When true, HINAA runs her proposed tool actions immediately instead of
   * waiting for a per-action approval click. Turning this off restores the
   * explicit "Allow once / Decline" gate for every proposed action.
   */
  autoRunTools: boolean;
}

export interface HinaaSettings {
  _version: typeof SETTINGS_VERSION;
  appearance: AppearanceSettings;
  provider: ProviderPreferences;
  language: LanguageSettings;
  automation: AutomationSettings;
}

// ── Defaults ──────────────────────────────────────────────────────────────────

export const DEFAULT_SETTINGS: HinaaSettings = {
  _version: SETTINGS_VERSION,
  appearance: {
    theme: "system",
    motion: "system",
    avatarVisible: true,
    avatarStyle: "auto",
  },
  provider: {
    preferredMode: "auto",
    preferredModelByProvider: {
      xkiro: "openai/gpt-6.2-sol",
      "cx-gateway": "cx/gpt-5.6-sol",
      ollama: "dolphin-mistral:7b",
      coarena: "deepseek-v4-1-flash-1017",
      toptools: "Top-Tools-Ai-Pro",
      tokenrouter: "deepseek/deepseek-chat",
    },
  },
  language: {
    activePolicy: "auto",
  },
  automation: {
    autoRunTools: true,
  },
};
