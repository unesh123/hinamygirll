/**
 * Provider types — shared across features.
 *
 * These mirror the backend /v1/providers response shape.
 * Keep in sync with apps/api/hinaa_api/main.py ProviderStatus model.
 */

/**
 * Health state reported by the backend for each provider.
 * For a brain, "healthy" requires a live call that answered. A configured
 * credential nobody has watched answer yet is "untested".
 */
export type ProviderHealth = "healthy" | "degraded" | "unavailable" | "untested" | "disabled" | "checking" | "unknown";

/** Normalized provider status (adapted from audio/api ProviderStatus). */
export interface ProviderStatus {
  id: string;
  state: ProviderHealth;
  /** Capability strings e.g. "model:gpt-4o", "default-model:gpt-4o", "stt", "tts" */
  capabilities: string[];
  /** Optional human-readable notice from backend. */
  userMessage?: string;
}

/**
 * Provider modes understood by the backend /v1/chat endpoint.
 * Internal keys — never shown directly in UI (use providerLabels.ts).
 */
export const PROVIDER_MODES = ["cantrustai", "gmi", "mock", "local", "custom", "openai", "openai-responses", "real", "groq", "claude", "qwen", "agent-router", "cx-gateway", "gemini-live", "codecraft", "ollama", "pgsgrove", "seekai", "tokentable", "xkiro", "cavoti", "apmix", "oxion", "respan", "coarena", "toptools", "tokenrouter", "experiential"] as const;
export type ProviderMode = (typeof PROVIDER_MODES)[number];

/** A model option derived from provider capabilities. */
export interface ModelOption {
  id: string;
  label: string;
  isDefault: boolean;
}

/** A selectable provider option derived from backend statuses. */
export interface ProviderOption {
  /** Internal key sent to backend. */
  mode: ProviderMode;
  /** User-facing label. */
  label: string;
  /** Short description shown in settings. */
  description: string;
  health: ProviderHealth;
  /** Human-readable reason for degraded/unavailable state. */
  healthReason?: string;
  /** Whether this option can be selected. */
  available: boolean;
}

/** Result shape returned by useProviders hook. */
export interface ProvidersState {
  statuses: ProviderStatus[];
  loaded: boolean;
  error: string | null;
  providerOptions: ProviderOption[];
  getModelOptions: (mode: ProviderMode) => ModelOption[];
  getDefaultModel: (mode: ProviderMode) => string | null;
  getHealth: (mode: ProviderMode) => ProviderHealth;
  refresh: () => void;
  reprobeCx?: () => Promise<void>;
}
