import { describe, expect, it } from "vitest";
import type { ProviderPreferences } from "../../settings/types/settings";
import type {
  ProviderHealth,
  ProviderMode,
  ProvidersState,
} from "../types/provider";
import { pickRecoveryBrain, resolveProviderSelection } from "./resolveProviderSelection";

function providersWith(
  healthByMode: Partial<Record<ProviderMode, ProviderHealth>>,
  modelsByMode: Partial<Record<ProviderMode, string[]>> = {},
): ProvidersState {
  return {
    statuses: [],
    loaded: true,
    error: null,
    providerOptions: [],
    getModelOptions: (mode) => (modelsByMode[mode] ?? []).map((id, index) => ({
      id,
      label: id,
      isDefault: index === 0,
    })),
    getDefaultModel: (mode) => modelsByMode[mode]?.[0] ?? null,
    getHealth: (mode) => healthByMode[mode] ?? "unknown",
    refresh: () => undefined,
  };
}

describe("resolveProviderSelection", () => {
  it("does not use native-audio availability as proof of a working chat brain", () => {
    const selection = resolveProviderSelection(
      { preferredMode: "auto", preferredModelByProvider: {} },
      providersWith({ "gemini-live": "healthy", openai: "untested", mock: "healthy" }),
    );
    expect(selection.activeMode).toBe("openai");
  });
  it.each(["groq", "experiential", "respan", "gmi"] as const)("automatically selects a working %s instead of offline fallback", (mode) => {
    const selection = resolveProviderSelection(
      { preferredMode: "auto", preferredModelByProvider: {} },
      providersWith({ [mode]: "healthy", local: "healthy", mock: "healthy" }, { [mode]: ["configured-model"] }),
    );
    expect(selection.activeMode).toBe(mode);
    expect(selection.activeModel).toBe("configured-model");
  });

  it("tries a degraded cloud brain before switching to deterministic local replies", () => {
    const selection = resolveProviderSelection(
      { preferredMode: "auto", preferredModelByProvider: {} },
      providersWith({ openai: "degraded", local: "healthy", mock: "healthy" }),
    );
    expect(selection.activeMode).toBe("openai");
  });

  it("lets auto skip a brain whose live calls were rejected", () => {
    const preferences: ProviderPreferences = {
      preferredMode: "auto",
      preferredModelByProvider: {},
    };

    const selection = resolveProviderSelection(
      preferences,
      providersWith(
        {
          "cx-gateway": "unavailable",
          claude: "unavailable",
          codecraft: "healthy",
          real: "healthy",
          mock: "healthy",
        },
        { codecraft: ["claude-fable-5"] },
      ),
    );

    expect(selection).toEqual({
      preferredMode: "auto",
      activeMode: "codecraft",
      activeModel: "claude-fable-5",
      providersLoaded: true,
      reason: "automatic-fallback",
    });
  });

  it("keeps an available explicit selection intact", () => {
    const preferences: ProviderPreferences = {
      preferredMode: "openai",
      preferredModelByProvider: { openai: "gpt-5-mini" },
    };

    const selection = resolveProviderSelection(
      preferences,
      providersWith({ openai: "healthy", mock: "healthy" }),
    );

    expect(selection.activeMode).toBe("openai");
    expect(selection.activeModel).toBe("gpt-5-mini");
    expect(selection.reason).toBe("explicit-user-choice");
  });

  it("uses configured Claude as the automatic fallback after CX Gateway", () => {
    const preferences: ProviderPreferences = {
      preferredMode: "auto",
      preferredModelByProvider: { claude: "claude-sonnet-4-20250514" },
    };

    const selection = resolveProviderSelection(
      preferences,
      providersWith({ "cx-gateway": "unavailable", claude: "healthy", openai: "healthy", mock: "healthy" }),
    );

    expect(selection).toEqual({
      preferredMode: "auto",
      activeMode: "claude",
      activeModel: "claude-sonnet-4-20250514",
      providersLoaded: true,
      reason: "automatic-fallback",
    });
  });

  it("ranks a proven brain above a higher-ranked brain nobody has measured", () => {
    // CX Gateway sits first in the priority list but its credential has never
    // been watched answering, so auto must use Claude — the brain that did.
    const preferences: ProviderPreferences = {
      preferredMode: "auto",
      preferredModelByProvider: {},
    };

    const selection = resolveProviderSelection(
      preferences,
      providersWith(
        { "cx-gateway": "untested", claude: "healthy", mock: "healthy" },
        { claude: ["claude-sonnet-4-6"] },
      ),
    );

    expect(selection.activeMode).toBe("claude");
    expect(selection.activeModel).toBe("claude-sonnet-4-6");
  });

  it("uses an untested real brain rather than the in-process fallback", () => {
    // After a restart nothing is measured yet. `local` and `mock` always report
    // healthy because they answer from this process, so without the untested
    // pass every fresh turn would silently go to the zero-credit stand-in.
    const preferences: ProviderPreferences = {
      preferredMode: "auto",
      preferredModelByProvider: {},
    };

    const selection = resolveProviderSelection(
      preferences,
      providersWith({ "agent-router": "untested", local: "healthy", mock: "healthy" }),
    );

    expect(selection).toEqual({
      preferredMode: "auto",
      activeMode: "agent-router",
      activeModel: null,
      providersLoaded: true,
      reason: "automatic-fallback",
    });
  });

  it("honours an explicit pick of an untested brain", () => {
    // Untested means unmeasured, not broken — sending the turn is how it gets
    // measured, so this must not be treated like a rejected credential.
    const preferences: ProviderPreferences = {
      preferredMode: "claude",
      preferredModelByProvider: { claude: "claude-sonnet-4-6" },
    };

    const selection = resolveProviderSelection(
      preferences,
      providersWith({ claude: "untested", mock: "healthy" }),
    );

    expect(selection.activeMode).toBe("claude");
    expect(selection.reason).toBe("explicit-user-choice");
  });

  it("falls back to mock when no brain reports any state at all", () => {
    const preferences: ProviderPreferences = {
      preferredMode: "auto",
      preferredModelByProvider: {},
    };

    const selection = resolveProviderSelection(preferences, providersWith({}));

    expect(selection.activeMode).toBe("mock");
  });
});

describe("pickRecoveryBrain", () => {
  it("names the gateway that answered its last live call", () => {
    const brain = pickRecoveryBrain(
      providersWith(
        { "cx-gateway": "unavailable", real: "healthy", mock: "healthy" },
        { real: ["gemini-2.5-flash"], mock: ["mock-llm-v3"] },
      ),
    );

    expect(brain).toEqual({ mode: "real", model: "gemini-2.5-flash" });
  });

  it("refuses to offer the in-process brains that report healthy without a call", () => {
    const brain = pickRecoveryBrain(
      providersWith(
        { mock: "healthy", local: "healthy", claude: "unavailable" },
        { mock: ["mock-llm-v3"], local: ["local-zero-credit-llm-v1"] },
      ),
    );

    expect(brain).toBeNull();
  });

  it("offers nothing while every real brain is unproven", () => {
    // Configured is not working: a badge built from credentials alone used to
    // render "Switch to Gemini" here, pointing at a gateway that never answered.
    const brain = pickRecoveryBrain(
      providersWith({ claude: "untested", codecraft: "unavailable", "agent-router": "unknown" }),
      { claude: ["claude-sonnet-4-6"] },
    );

    expect(brain).toBeNull();
  });

  it("selects the brain itself when its catalog has no default to name", () => {
    const brain = pickRecoveryBrain(providersWith({ "cx-gateway": "healthy" }));

    expect(brain).toEqual({ mode: "cx-gateway", model: null });
  });

  it("stays silent until health has loaded from the backend", () => {
    const providers = {
      ...providersWith({ real: "healthy" }, { real: ["gemini-2.5-flash"] }),
      loaded: false,
    };

    expect(pickRecoveryBrain(providers)).toBeNull();
  });
});

describe("explicit choice preservation", () => {
  it.each(["unavailable", "disabled", "healthy", "untested"] as const)(
    "keeps a saved xKiro model when health is %s and the catalog omits it",
    (health) => {
      const selection = resolveProviderSelection(
        { preferredMode: "xkiro", preferredModelByProvider: { xkiro: "unknown/saved-model" } },
        providersWith({ xkiro: health, claude: "healthy", mock: "healthy" }, { xkiro: ["approved"], claude: ["other-model"] }),
      );
      expect(selection).toMatchObject({
        activeMode: "xkiro", activeModel: "unknown/saved-model", reason: "explicit-user-choice",
      });
    },
  );

  it("keeps the selected provider when no model was saved", () => {
    const selection = resolveProviderSelection(
      { preferredMode: "claude", preferredModelByProvider: {} },
      providersWith({ claude: "unavailable", mock: "healthy" }, { claude: ["configured-default"] }),
    );
    expect(selection).toMatchObject({
      activeMode: "claude", activeModel: "configured-default", reason: "explicit-user-choice",
    });
  });
});
