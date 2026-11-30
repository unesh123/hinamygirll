import { useState, useEffect, useCallback, useRef } from "react";

export interface DiscoveredModel {
  id: string;
  name: string;
  provider: string;
  tier: "frontier" | "fast" | "deep" | "max" | string;
  configured: boolean;
  description: string;
}

export interface DiscoveredProvider {
  id: string;
  name: string;
  configured: boolean;
  defaultModel: string;
  allowedModels: string[];
  protocol: string;
  /** "fallback" for gateways that take a turn only after every brain fails. */
  role?: "fallback" | "decision";
  /** Models the gateway reported on its live /v1/models answer, if it was probed. */
  servingModels?: number;
  /**
   * What the last live call proved, derived from the brain ledger. `configured`
   * only answers "does a credential exist?"; this answers "will it answer me?".
   */
  health?: "healthy" | "degraded" | "unavailable" | "untested";
  healthMessage?: string;
}

export interface RuntimeCapabilities {
  runtime: {
    version: string;
    environment: string;
    backendConnected: boolean;
    activeMode: string;
    persistenceEnabled: boolean;
    authMode: string;
    ownerName: string;
    privateDataOpen: boolean;
  };
  modes: {
    auto: boolean;
    fast: boolean;
    deep: boolean;
    max: boolean;
    goal: boolean;
  };
  providers: DiscoveredProvider[];
  models: DiscoveredModel[];
  features: {
    webSearch: boolean;
    artifacts: boolean;
    goals: boolean;
    agentRuntime: boolean;
    memory: boolean;
    speech: boolean;
    knowledgeBase?: boolean;
    htmlAnime?: boolean;
    artemisMobile?: boolean;
  };
  integrations: {
    github: {
      configured: boolean;
      defaultRepo: string | null;
      served: boolean;
    };
  };
}

const DEFAULT_CAPABILITIES: RuntimeCapabilities = {
  runtime: {
    version: "1.0.0",
    environment: "unknown",
    backendConnected: false,
    activeMode: "unknown",
    persistenceEnabled: false,
    authMode: "unknown",
    ownerName: "",
    privateDataOpen: false,
  },
  modes: {
    auto: true,
    fast: false,
    deep: false,
    max: false,
    goal: false,
  },
  providers: [],
  models: [],
  features: {
    webSearch: false,
    artifacts: false,
    goals: false,
    agentRuntime: false,
    memory: false,
    speech: false,
    knowledgeBase: false,
    htmlAnime: true,
    artemisMobile: true,
  },
  integrations: {
    github: { configured: false, defaultRepo: null, served: false },
  },
};

function normalizeCapabilities(raw: unknown): RuntimeCapabilities {
  if (!raw || typeof raw !== "object") return DEFAULT_CAPABILITIES;
  const payload = raw as Partial<RuntimeCapabilities>;
  return {
    runtime: {
      ...DEFAULT_CAPABILITIES.runtime,
      ...(typeof payload.runtime === "object" && payload.runtime !== null ? payload.runtime : {}),
      backendConnected: true,
    },
    modes: {
      ...DEFAULT_CAPABILITIES.modes,
      ...(typeof payload.modes === "object" && payload.modes !== null ? payload.modes : {}),
    },
    providers: Array.isArray(payload.providers) ? payload.providers : [],
    models: Array.isArray(payload.models) ? payload.models : [],
    features: {
      ...DEFAULT_CAPABILITIES.features,
      ...(typeof payload.features === "object" && payload.features !== null ? payload.features : {}),
    },
    integrations: {
      github: {
        ...DEFAULT_CAPABILITIES.integrations.github,
        ...(payload.integrations?.github ?? {}),
      },
    },
  };
}

let _sharedCache: { data: RuntimeCapabilities; fetchedAt: number } | null = null;
let _sharedInFlight: Promise<RuntimeCapabilities> | null = null;
const SHARED_CAP_TTL_MS = 12_000;

export function useCapabilities() {
  const isTestEnv = typeof import.meta !== "undefined" && import.meta.env?.MODE === "test";
  const freshCached = !isTestEnv && _sharedCache && Date.now() - _sharedCache.fetchedAt < SHARED_CAP_TTL_MS ? _sharedCache.data : null;
  const [capabilities, setCapabilities] = useState<RuntimeCapabilities>(() => freshCached ?? DEFAULT_CAPABILITIES);
  const [loading, setLoading] = useState(() => !freshCached);
  const [error, setError] = useState<string | null>(null);
  const isFetchingRef = useRef(false);
  const backoffRef = useRef(1500);

  const fetchCapabilities = useCallback(async (force = false) => {
    if (!isTestEnv && !force && _sharedCache && Date.now() - _sharedCache.fetchedAt < SHARED_CAP_TTL_MS) {
      setCapabilities(_sharedCache.data);
      setError(null);
      setLoading(false);
      return;
    }
    if (isFetchingRef.current) return;
    isFetchingRef.current = true;
    try {
      const executeFetch = async (): Promise<RuntimeCapabilities> => {
        const apiBase = import.meta.env.VITE_HINAA_API_BASE_URL
          ? String(import.meta.env.VITE_HINAA_API_BASE_URL).replace(/\/+$/, "")
          : "";

        const rawCandidates = isTestEnv
          ? [
              apiBase ? `${apiBase}/api/capabilities` : "",
              "/api/capabilities",
              "/capabilities",
              "/api/v1/capabilities",
              "http://127.0.0.1:8000/api/capabilities",
            ]
          : [
              apiBase ? `${apiBase}/api/capabilities` : "",
              "/api/capabilities",
              "http://127.0.0.1:8000/api/capabilities",
            ];
        const candidateUrls = Array.from(new Set(rawCandidates.filter(Boolean)));

        let data: any = null;
        let lastErr: Error | null = null;

        for (const targetUrl of candidateUrls) {
          try {
            const res = await fetch(targetUrl, {
              signal: AbortSignal.timeout(8000),
              headers: {
                "bypass-tunnel-reminder": "true",
              },
            });
            if (res.ok) {
              data = await res.json();
              break;
            } else {
              lastErr = new Error(`Failed to load capabilities (${res.status})`);
            }
          } catch (fetchErr: any) {
            lastErr = fetchErr instanceof Error ? fetchErr : new Error(String(fetchErr));
          }
        }

        if (!data) {
          throw lastErr || new Error("Failed to load capabilities from all candidates");
        }
        return normalizeCapabilities(data);
      };

      const normalized = isTestEnv
        ? await executeFetch()
        : await (_sharedInFlight ??= executeFetch().finally(() => {
            _sharedInFlight = null;
          }));

      if (!isTestEnv) {
        _sharedCache = { data: normalized, fetchedAt: Date.now() };
      }
      setCapabilities(normalized);
      setError(null);
      backoffRef.current = 1500;
    } catch (err: any) {
      console.warn("Capability discovery fallback to cached defaults:", err?.message || err);
      setCapabilities((previous) => ({
        ...previous,
        runtime: { ...previous.runtime, backendConnected: false },
      }));
      setError(err?.message || "Failed to discover capabilities");
      backoffRef.current = Math.min(backoffRef.current * 1.5, 12000);
    } finally {
      setLoading(false);
      isFetchingRef.current = false;
    }
  }, [isTestEnv]);

  // Initial fetch and self-healing polling loop
  useEffect(() => {
    void fetchCapabilities();

    // Auto-retry with backoff if backend is disconnected, or poll periodically (45s) when healthy
    let timer: ReturnType<typeof setTimeout>;
    const scheduleNext = () => {
      const intervalMs = capabilities.runtime.backendConnected ? 45000 : backoffRef.current;
      timer = setTimeout(() => {
        void fetchCapabilities(true).finally(scheduleNext);
      }, intervalMs);
    };
    scheduleNext();

    const handleFocusOrOnline = () => {
      void fetchCapabilities(true);
    };

    window.addEventListener("focus", handleFocusOrOnline);
    window.addEventListener("online", handleFocusOrOnline);

    return () => {
      clearTimeout(timer);
      window.removeEventListener("focus", handleFocusOrOnline);
      window.removeEventListener("online", handleFocusOrOnline);
    };
  }, [fetchCapabilities, capabilities.runtime.backendConnected]);

  return {
    capabilities,
    models: capabilities.models,
    providers: capabilities.providers,
    runtime: capabilities.runtime,
    loading,
    error,
    refetch: () => fetchCapabilities(true),
  };
}
