import { hinaaIdentityHeaders } from "../../lib/hinaaIdentity";

export type ProviderMode =
  | "cantrustai"
  | "gmi"
  | "mock"
  | "local"
  | "groq"
  | "openai"
  | "openai-responses"
  | "custom"
  | "real"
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


export interface ProviderStatus {
  id: string;
  capabilities: string[];
  /**
   * `healthy` for a brain means a live call answered — see
   * apps/api/hinaa_api/brain_ledger.py. `untested` means the credential is
   * configured but no live call has proven it recently.
   */
  state: "healthy" | "degraded" | "unavailable" | "untested" | "disabled";
  userMessage: string;
}

export async function fetchProviderStatuses(
  signal?: AbortSignal,
): Promise<ProviderStatus[]> {
  const response = await fetch("/api/v1/providers", {
    headers: { ...hinaaIdentityHeaders() },
    signal,
  });
  if (!response.ok)
    throw new Error(`Provider status failed (${response.status})`);
  return (await response.json()) as ProviderStatus[];
}

interface TranscriptResult {
  text: string;
  language: string;
  provider: string;
  latencyMs: number;
}

export async function transcribeAudio(
  blob: Blob,
  mode: ProviderMode,
  signal: AbortSignal,
  language: string = "auto",
): Promise<TranscriptResult> {
  const form = new FormData();
  form.append("audio", blob, "microphone-turn.wav");
  form.append("language", language || "auto");
  form.append("provider_mode", mode === "mock" ? "mock" : "real");
  const response = await fetch("/api/v1/speech/transcriptions", {
    method: "POST",
    headers: { ...hinaaIdentityHeaders() },
    body: form,
    signal,
  });
  if (!response.ok) {
    const error = (await response.json().catch(() => ({}))) as {
      message?: string;
    };
    throw new Error(
      error.message ?? `Transcription failed (${response.status})`,
    );
  }
  return (await response.json()) as TranscriptResult;
}

const LOCAL_VOICE_SERVER_URL = "http://localhost:8768/voice/synthesize";

export async function synthesizeSpeech(
  text: string,
  companionId: "hinaa" | "hiro",
  mode: ProviderMode,
  signal: AbortSignal,
  language: "ne-NP" | "hi-IN" | "en-US" | "mixed" = "mixed",
  realtime = false,
  voiceEngine?: string,
): Promise<{ blob: Blob; provider: string; latencyMs: number }> {
  const isTestEnv = typeof import.meta !== "undefined" && import.meta.env?.MODE === "test";
  let localSidecarEnabled = false;
  try {
    localSidecarEnabled =
      typeof window !== "undefined" &&
      window.localStorage?.getItem("hinaa_local_voice_server") === "true";
  } catch {
    localSidecarEnabled = false;
  }
  if (!isTestEnv && localSidecarEnabled && mode !== "mock" && mode !== "local") {
    try {
      const voiceRes = await fetch(LOCAL_VOICE_SERVER_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "audio/wav, audio/mpeg, */*",
        },
        body: JSON.stringify({
          text,
          voice: voiceEngine || undefined,
          speed: 1.0,
          companion_id: companionId,
          language,
        }),
        signal,
      });
      if (voiceRes.ok) {
        const blob = await voiceRes.blob();
        if (blob.size > 44) {
          return {
            blob,
            provider: voiceRes.headers.get("X-Engine-Used") ?? voiceRes.headers.get("X-HINAA-Provider") ?? "voice-server-8768",
            latencyMs: Number(voiceRes.headers.get("X-Latency-Ms") ?? voiceRes.headers.get("X-HINAA-Latency-Ms") ?? 0),
          };
        }
      }
    } catch (err) {
      if ((err as Error)?.name === "AbortError") throw err;
    }
  }

  const response = await fetch("/api/v1/speech/synthesis", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...hinaaIdentityHeaders(),
    },
    body: JSON.stringify({
      text,
      companionId,
      providerMode: mode,
      language,
      realtime,
      voiceEngine: voiceEngine || undefined,
    }),
    signal,
  });
  if (!response.ok) {
    const error = (await response.json().catch(() => ({}))) as {
      message?: string;
    };
    throw new Error(
      error.message ?? `Voice synthesis failed (${response.status})`,
    );
  }
  return {
    blob: await response.blob(),
    provider: response.headers.get("X-HINAA-Provider") ?? mode,
    latencyMs: Number(response.headers.get("X-HINAA-Latency-Ms") ?? 0),
  };
}

/**
 * Same as synthesizeSpeech, plus vendor character timing decoded from the
 * X-HINAA-Alignment header. Alignment is [] when unavailable, so callers keep
 * the text estimate.
 */
export async function synthesizeSpeechTimed(
  text: string,
  companionId: "hinaa" | "hiro",
  mode: ProviderMode,
  signal: AbortSignal,
  language: "ne-NP" | "hi-IN" | "en-US" | "mixed" = "mixed",
  realtime = false,
  voiceEngine?: string,
): Promise<{
  blob: Blob;
  provider: string;
  latencyMs: number;
  alignment: Array<{ char: string; startMs: number; durationMs: number }>;
}> {
  const response = await fetch("/api/v1/speech/synthesis/timed", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...hinaaIdentityHeaders(),
    },
    body: JSON.stringify({
      text,
      companionId,
      providerMode: mode,
      language,
      realtime,
      voiceEngine: voiceEngine || undefined,
    }),
    signal,
  });
  if (!response.ok) {
    const error = (await response.json().catch(() => ({}))) as { message?: string };
    throw new Error(error.message ?? `Voice synthesis failed (${response.status})`);
  }
  let alignment: Array<{ char: string; startMs: number; durationMs: number }> = [];
  const raw = response.headers.get("X-HINAA-Alignment");
  if (raw) {
    try {
      const parsed = JSON.parse(atob(raw));
      if (Array.isArray(parsed)) alignment = parsed;
    } catch {
      alignment = [];
    }
  }
  return {
    blob: await response.blob(),
    provider: response.headers.get("X-HINAA-Provider") ?? mode,
    latencyMs: Number(response.headers.get("X-HINAA-Latency-Ms") ?? 0),
    alignment,
  };
}

export async function reprobeCxGateway(): Promise<{
  providerId: string;
  environment: string;
  hostname: string | null;
  configured: boolean;
  reachable: boolean;
  inference: boolean;
  quota: boolean;
  state: string;
  circuitBreakerState: string;
  model: string;
  latencyMs: number;
  userMessage: string;
  timestamp: string;
}> {
  const response = await fetch("/api/v1/providers/cx/reprobe", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...hinaaIdentityHeaders(),
    },
  });
  if (!response.ok) {
    throw new Error(`Reprobe failed (${response.status})`);
  }
  return response.json();
}
