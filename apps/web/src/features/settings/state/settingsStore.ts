/**
 * settingsStore — localStorage persistence with 4-step validation pipeline.
 *
 * Pipeline: parseStoredSettings → migrateSettings → validateSettings → mergeWithDefaults
 *
 * Rules:
 * - Parse errors on a single field do not discard the whole object
 * - Unknown keys are ignored (forward compatibility)
 * - Old versions are migrated
 * - Version from the future uses defaults for unknown keys
 * - Never store health state, active fallback, or credentials
 * - Handles unavailable localStorage (quota exceeded, private mode restrictions)
 * - Does not write on every render — caller must explicitly call saveSettings
 */

import { PROVIDER_MODES } from "../../providers/types/provider";
import {
  DEFAULT_SETTINGS,
  SETTINGS_KEY,
  SETTINGS_VERSION,
  type ActiveLanguagePolicy,
  type AppearanceSettings,
  type AvatarStylePreference,
  type HinaaSettings,
  type ModelByProvider,
  type MotionPreference,
  type ProviderPreferenceMode,
  type ProviderPreferences,
  type ThemePreference,
} from "../types/settings";

// ── Guard helpers ─────────────────────────────────────────────────────────────

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function safeString<T extends string>(
  v: unknown,
  allowed: readonly T[],
  fallback: T,
): T {
  return allowed.includes(v as T) ? (v as T) : fallback;
}

function safeBoolean(v: unknown, fallback: boolean): boolean {
  return typeof v === "boolean" ? v : fallback;
}

// ── Step 1: parseStoredSettings ───────────────────────────────────────────────
// Extract raw JSON from localStorage. Returns null on any error.

function parseStoredSettings(): Record<string, unknown> | null {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    return isObject(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

// ── Step 2: migrateSettings ───────────────────────────────────────────────────
// Transform old schema versions to the current shape.

function migrateSettings(raw: Record<string, unknown>): Record<string, unknown> {
  const version = raw._version;

  if (version === SETTINGS_VERSION) {
    return raw; // current version, no migration needed
  }

  if (typeof version !== "number" || version > SETTINGS_VERSION) {
    // Future or unknown version — return as-is and let validateSettings fill gaps
    return raw;
  }

  const migrated = { ...raw };
  if (version < 2) {
    const provider = isObject(raw.provider) ? { ...raw.provider } : {};
    // Claude is the default brain for fresh and previously automatic installs:
    // it runs on a stable gateway (api.mwapi.dev) and is verified working. An
    // explicit provider choice remains untouched here, and runtime routing
    // still falls back safely when a provider is not configured.
    if (provider.preferredMode === undefined || provider.preferredMode === "auto") {
      provider.preferredMode = "claude";
    }
    migrated.provider = provider;
  }
  if (version < 3) {
    migrated.language = { activePolicy: "auto-hi-en" };
  }
  if (version < 4) {
    migrated.language = { activePolicy: "auto-hi-en" };
  }
  if (version < 5) {
    // The CX Gateway ran on an ephemeral Cloudflare quick tunnel that is no
    // longer reachable, so a persisted "cx-gateway" choice can never complete a
    // turn. Move only those users to Claude (a live, verified brain); every
    // other explicit provider choice is preserved.
    const provider = isObject(migrated.provider) ? { ...migrated.provider } : {};
    if (provider.preferredMode === "cx-gateway") {
      provider.preferredMode = "claude";
    }
    migrated.provider = provider;
  }
  if (version < 6) {
    // Autonomy default: HINAA executes her proposed actions without a per-action
    // approval click. This is a user-visible, reversible toggle in Settings.
    migrated.automation = {
      autoRunTools: isObject(migrated.automation)
        ? safeBoolean(migrated.automation.autoRunTools, true)
        : true,
    };
  }
  if (version < 7) {
    // CX Gateway (cx/gpt-5.6-sol) is the primary live brain. Migrate stale
    // or rate-limited Claude/auto selections to CX Gateway while preserving
    // explicit local/mock selections.
    const provider = isObject(migrated.provider) ? { ...migrated.provider } : {};
    if (
      provider.preferredMode === undefined ||
      provider.preferredMode === "auto" ||
      provider.preferredMode === "claude"
    ) {
      provider.preferredMode = "cx-gateway";
    }
    const models = isObject(provider.preferredModelByProvider) ? { ...provider.preferredModelByProvider } : {};
    models["cx-gateway"] = "cx/gpt-5.6-sol";
    provider.preferredModelByProvider = models;
    migrated.provider = provider;
  }
  if (version < 9) {
    // Version 7 pinned installs to the CX Gateway, which only answers while the
    // backend holds its credentials. "auto" already prefers cx-gateway whenever
    // the health probe reports it healthy, so nothing is lost when the keys are
    // absent and no turn can be sent to a brain that isn't configured.
    const provider = isObject(migrated.provider) ? { ...migrated.provider } : {};
    if (provider.preferredMode === "cx-gateway") {
      provider.preferredMode = "auto";
    }
    migrated.provider = provider;
  }
  migrated._version = SETTINGS_VERSION;
  return migrated;
}

// ── Step 3: validateSettings ──────────────────────────────────────────────────
// Validate each field individually. Malformed field → use default for that field.
// Valid fields from a partially broken object are preserved.

function validateAppearance(raw: unknown): AppearanceSettings {
  const d = DEFAULT_SETTINGS.appearance;
  const obj = isObject(raw) ? raw : {};

  return {
    theme: safeString<ThemePreference>(obj.theme, ["system", "light", "dark"], d.theme),
    motion: safeString<MotionPreference>(obj.motion, ["system", "full", "reduced"], d.motion),
    avatarVisible: safeBoolean(obj.avatarVisible, d.avatarVisible),
    avatarStyle: safeString<AvatarStylePreference>(
      obj.avatarStyle,
      ["auto", "vrm", "procedural"],
      d.avatarStyle,
    ),
  };
}

function validateModelByProvider(raw: unknown): ModelByProvider {
  if (!isObject(raw)) return {};
  const allowed = PROVIDER_MODES;
  const result: ModelByProvider = {};
  for (const key of allowed) {
    const v = raw[key];
    if (typeof v === "string" || v === null) {
      if (key === "xkiro" && typeof v === "string" && (v.includes("qwen") || v.includes("minimax") || v.includes("codestral") || v.includes("luna"))) {
        result[key] = "openai/gpt-6.2-sol";
      } else {
        result[key] = v;
      }
    }
    // else: malformed entry — skip it (leaves key absent, treated as null at read time)
  }
  return result;
}

function validateProvider(raw: unknown): ProviderPreferences {
  const d = DEFAULT_SETTINGS.provider;
  const obj = isObject(raw) ? raw : {};

  return {
    preferredMode: safeString<ProviderPreferenceMode>(
      obj.preferredMode,
      ["auto", ...PROVIDER_MODES],
      d.preferredMode,
    ),
    preferredModelByProvider: validateModelByProvider(obj.preferredModelByProvider),
  };
}

function validateLanguage(raw: unknown): HinaaSettings["language"] {
  const obj = isObject(raw) ? raw : {};
  return {
    activePolicy: safeString<ActiveLanguagePolicy>(
      obj.activePolicy,
      ["auto", "auto-hi-en", "ne-NP", "ne-en", "hi-IN", "hi-en", "en-US"],
      DEFAULT_SETTINGS.language.activePolicy,
    ),
  };
}

function validateAutomation(raw: unknown): HinaaSettings["automation"] {
  const obj = isObject(raw) ? raw : {};
  return {
    autoRunTools: safeBoolean(
      obj.autoRunTools,
      DEFAULT_SETTINGS.automation.autoRunTools,
    ),
  };
}

function validateSettings(raw: Record<string, unknown>): HinaaSettings {
  return {
    _version: SETTINGS_VERSION,
    appearance: validateAppearance(raw.appearance),
    provider: validateProvider(raw.provider),
    language: validateLanguage(raw.language),
    automation: validateAutomation(raw.automation),
  };
}

// ── Step 4: mergeWithDefaults ─────────────────────────────────────────────────
// Fills any missing top-level sections with defaults.
// (validateSettings already fills missing fields, so this is a safety net.)

function mergeWithDefaults(validated: HinaaSettings): HinaaSettings {
  return {
    ...DEFAULT_SETTINGS,
    ...validated,
    appearance: { ...DEFAULT_SETTINGS.appearance, ...validated.appearance },
    provider: { ...DEFAULT_SETTINGS.provider, ...validated.provider },
    language: { ...DEFAULT_SETTINGS.language, ...validated.language },
    automation: { ...DEFAULT_SETTINGS.automation, ...validated.automation },
  };
}

// ── Public API ────────────────────────────────────────────────────────────────

/** Load, migrate, validate, and merge settings from localStorage. */
export function loadSettings(): HinaaSettings {
  const raw = parseStoredSettings();
  if (!raw) return { ...DEFAULT_SETTINGS };

  const migrated = migrateSettings(raw);
  const validated = validateSettings(migrated);
  return mergeWithDefaults(validated);
}

/** Persist settings to localStorage. Silently handles storage errors. */
export function saveSettings(settings: HinaaSettings): void {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch (err) {
    // Quota exceeded or private mode restriction — app continues normally
    console.warn("[settings] localStorage unavailable:", err);
  }
}
