import { parseAssistantTurnPlan } from "../../contracts/assistantTurnPlan";
import { hinaaIdentityHeaders } from "../../lib/hinaaIdentity";
import { describeCode, describeResponseFailure, describeThrownFailure, singleLine, TurnFailure } from "../../lib/turnFailure";
import type {
  AgentRuntimeEvent,
  ConversationProvider,
  ConversationProviderEvent,
  ConversationRequest,
} from "./conversationProvider";

import type { ProviderMode } from "./types/provider";

interface StreamEvent {
  type: string;
  delta?: string;
  plan?: unknown;
  code?: string;
  message?: string;
  retryable?: boolean;
  latencyMs?: number;
  event?: unknown;
  runId?: string;
  correlationId?: string;
  stepId?: string | null;
  step?: number;
  maxSteps?: number;
  durationMs?: number;
  error?: string;
  goal?: string;
  argumentsHash?: string;
  arguments_hash?: string;
  approval_id?: string;
  tool?: string;
  scope?: string;
  reason?: string;
  artifact?: Record<string, unknown>;
  query?: string;
  sourcesCount?: number;
  toolName?: string;
  toolRunId?: string;
  status?: string;
  parameters?: unknown;
  route?: string;
  confidence?: number;
  candidate_capabilities?: string[];
  canonical_name?: string;
  grounded_tool_query?: string;
  data?: Record<string, unknown>;
}

const TOP_LEVEL_AGENTIC_EVENTS = new Set([
  "agentic.started",
  "agentic.completed",
  "agent.step.started",
  "agent.steered",
  "thought.delta",
  "thought.done",
  "render.progress",
  "render_progress",
  "tool.started",
  "tool.completed",
  "tool.failed",
  "artifact.ready",
  "confirmation.required",
]);

function normalizeAgentEvent(event: StreamEvent): AgentRuntimeEvent | null {
  if (!event.type.startsWith("agent.") && !TOP_LEVEL_AGENTIC_EVENTS.has(event.type)) return null;
  const raw = event.event;
  if (raw && typeof raw === "object") {
    const candidate = raw as Record<string, unknown>;
    if (typeof candidate.event_type === "string" && typeof candidate.run_id === "string") {
      return {
        event_id: typeof candidate.event_id === "string" ? candidate.event_id : undefined,
        sequence: typeof candidate.sequence === "number" ? candidate.sequence : 0,
        event_type: candidate.event_type,
        timestamp: typeof candidate.timestamp === "string" ? candidate.timestamp : undefined,
        run_id: candidate.run_id,
        conversation_id: typeof candidate.conversation_id === "string" ? candidate.conversation_id : null,
        step_id: typeof candidate.step_id === "string" ? candidate.step_id : null,
        payload:
          candidate.payload && typeof candidate.payload === "object"
            ? (candidate.payload as Record<string, unknown>)
            : {},
      };
    }
  }
  const runId = event.runId ?? event.correlationId;
  if (typeof runId !== "string") return null;
  const payload = { ...(event as unknown as Record<string, unknown>) };
  const stepId =
    event.stepId ??
    event.approval_id ??
    (typeof event.step === "number" ? `step-${event.step}` : null);
  return {
    sequence: typeof event.step === "number" ? event.step : 0,
    event_type: event.type,
    run_id: runId,
    step_id: stepId,
    payload,
  };
}

const DEFAULT_STREAM_IDLE_TIMEOUT_MS = 185_000;

async function awaitStreamStep<T>(
  promise: Promise<T>,
  timeoutMs: number,
  signal: AbortSignal | undefined,
  onTimeout: () => void,
): Promise<T> {
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    return await promise;
  }
  let timerId: ReturnType<typeof setTimeout> | undefined;
  let onAbort: (() => void) | undefined;
  let watchdogError: unknown;
  try {
    const result = await Promise.race([
      promise,
      new Promise<never>((_, reject) => {
        timerId = setTimeout(() => {
          const err = new TurnFailure(
            "HINAA stream stalled before completing. Your prompt is preserved.",
            { code: "PROVIDER_UNAVAILABLE", retryable: true },
          );
          watchdogError = err;
          reject(err);
          try {
            onTimeout();
          } catch {
            // Best-effort cleanup of stalled stream/controller
          }
        }, timeoutMs);
        if (signal) {
          onAbort = () => {
            const abortErr =
              signal.reason instanceof DOMException && signal.reason.name === "AbortError"
                ? signal.reason
                : new DOMException("Aborted", "AbortError");
            watchdogError = abortErr;
            reject(abortErr);
            try {
              onTimeout();
            } catch {
              // Best-effort cleanup on caller abort
            }
          };
          if (signal.aborted) {
            onAbort();
          } else {
            signal.addEventListener("abort", onAbort, { once: true });
          }
        }
      }),
    ]);
    if (watchdogError) throw watchdogError;
    return result;
  } finally {
    if (timerId !== undefined) clearTimeout(timerId);
    if (signal && onAbort) signal.removeEventListener("abort", onAbort);
  }
}

export class BackendConversationProvider implements ConversationProvider {
  private readonly fallbackSessionId = globalThis.crypto.randomUUID();
  readonly id: string;
  readonly mode: ProviderMode;
  private readonly streamIdleTimeoutMs: number;

  constructor(mode: ProviderMode, options?: { streamIdleTimeoutMs?: number }) {
    this.mode = mode;
    this.id = `hinaa-api-${mode}`;
    this.streamIdleTimeoutMs = options?.streamIdleTimeoutMs ?? DEFAULT_STREAM_IDLE_TIMEOUT_MS;
  }

  async *streamTurn(
    request: ConversationRequest,
  ): AsyncGenerator<ConversationProviderEvent> {
    const convId = request.conversationId ?? request.sessionId ?? this.fallbackSessionId;
    const payload: Record<string, any> = {
      sessionId: convId,
      conversationId: convId,
      text: request.text,
      companionId: request.companionId,
      language: request.language,
      providerMode: this.mode,
    };
    if (request.responseMode) {
      payload.responseMode = request.responseMode;
    }
    if (request.persona_mode) {
      payload.persona_mode = request.persona_mode;
    }
    if (typeof request.agenticMode === "boolean") {
      payload.agenticMode = request.agenticMode;
    }
    if (typeof request.allowFallback === "boolean") {
      payload.allowFallback = request.allowFallback;
    }
    if (request.activeAgentRunId) {
      payload.activeAgentRunId = request.activeAgentRunId;
    }
    if (request.history) {
      payload.history = request.history;
    }
    if (request.imageUrl) {
      payload.imageUrl = request.imageUrl;
    }
    if (request.attachment_ids && request.attachment_ids.length > 0) {
      payload.attachment_ids = request.attachment_ids;
    }
    if (request.attachments && request.attachments.length > 0) {
      payload.attachments = request.attachments;
    }
    if (request.reference_images && request.reference_images.length > 0) {
      payload.reference_images = request.reference_images;
    }
    if (request.imageEngine) {
      payload.imageEngine = request.imageEngine;
    }
    if (request.voiceEngine) {
      payload.voiceEngine = request.voiceEngine;
    }
    if (
      this.mode !== "mock" && this.mode !== "local" &&
      request.brainModel
    ) {
      payload.brainModel = request.brainModel;
    }
    const apiBase = import.meta.env.VITE_HINAA_API_BASE_URL
      ? String(import.meta.env.VITE_HINAA_API_BASE_URL).replace(/\/+$/, "")
      : "";
    const streamUrl = `${apiBase}/api/v1/conversations/turns:stream`;

    const streamAbort = new AbortController();
    const forwardAbort = () => streamAbort.abort(request.signal?.reason);
    if (request.signal) {
      if (request.signal.aborted) {
        streamAbort.abort(request.signal.reason);
      } else {
        request.signal.addEventListener("abort", forwardAbort, { once: true });
      }
    }

    try {
      let response: Response;
      try {
        response = await awaitStreamStep(
          fetch(streamUrl, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "bypass-tunnel-reminder": "true",
              ...hinaaIdentityHeaders(),
            },
            body: JSON.stringify(payload),
            signal: streamAbort.signal,
          }),
          this.streamIdleTimeoutMs,
          request.signal,
          () => streamAbort.abort(),
        );
      } catch (netErr: any) {
        if (request.signal?.aborted) throw netErr;
        if (netErr instanceof TurnFailure) throw netErr;
        throw new TurnFailure(
          describeThrownFailure(netErr, "HINAA's API never answered"),
        );
      }

      const contentType = response.headers.get("content-type");
      // A 200 whose body is HTML is an edge error page: the tunnel or a proxy
      // answered, not HINAA, and only the content type proves it.
      if (!response.ok || !response.body || (contentType ?? "").toLowerCase().includes("text/html")) {
        const errText = response.body ? await response.text().catch(() => "") : "";
        throw new TurnFailure(
          describeResponseFailure({
            status: response.status,
            body: errText,
            contentType,
          }),
          { status: response.status },
        );
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let lastSeenSequence = -1;
      try {
        while (true) {
          const { done, value } = await awaitStreamStep(
            reader.read(),
            this.streamIdleTimeoutMs,
            request.signal,
            () => {
              void reader.cancel().catch(() => undefined);
              streamAbort.abort();
            },
          );
          buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.trim()) continue;
          let event: StreamEvent;
          try {
            event = JSON.parse(line) as StreamEvent;
          } catch {
            // The stream is NDJSON by contract, so anything else was written by
            // something between here and HINAA. Report the layer, not the bytes.
            throw new TurnFailure(
              describeResponseFailure({
                status: response.status,
                body: line,
                contentType,
              }),
              { status: response.status },
            );
          }
          const agentEvent = normalizeAgentEvent(event);
          if (agentEvent) yield { type: "agent.event", event: agentEvent };
          if (event.type === "agentic.background") {
            const rawEv = event as unknown as Record<string, unknown>;
            const bgRunId = String(event.runId ?? event.correlationId ?? "");
            if (bgRunId) {
              yield {
                type: "agentic.background",
                runId: bgRunId,
                goal: String(event.goal ?? ""),
                streamUrl: String(rawEv.streamUrl ?? `/api/v1/agent/agentic-runs/${bgRunId}/stream`),
                steerUrl: String(rawEv.steerUrl ?? `/api/v1/agent/agentic-runs/${bgRunId}/steer`),
              };
            }
          }
          if (event.type === "thinking") yield { type: "thinking" };
          if (event.type === "search.started")
            yield { type: "search.started", query: event.query || "" };
          if (event.type === "search.completed")
            yield { type: "search.completed", query: event.query || "", sourcesCount: event.sourcesCount };
          if (event.type === "route.decided") {
            const data = (event.data || event) as Record<string, any>;
            yield {
              type: "astra.route",
              route: String(data.route || "CHAT"),
              confidence: Number(data.confidence ?? 1.0),
              goal: String(data.goal || ""),
              candidates: Array.isArray(data.candidate_capabilities) ? data.candidate_capabilities : [],
            };
          }
          if (event.type === "entity.resolved") {
            const data = (event.data || event) as Record<string, any>;
            yield {
              type: "astra.entity",
              canonicalName: String(data.canonical_name || ""),
              groundedQuery: String(data.grounded_tool_query || ""),
            };
          }
          if (event.type.startsWith("tool.")) {
            const status: "started" | "progress" | "completed" | "failed" =
              event.type === "tool.started"
                ? "started"
                : event.type === "tool.progress"
                ? "progress"
                : event.type === "tool.completed"
                ? "completed"
                : "failed";
            const data = (event.data || event) as Record<string, any>;
            yield {
              type: "astra.tool",
              status,
              toolName: String(data.toolName || ""),
              toolRunId: String(data.toolRunId || ""),
              message: typeof data.message === "string" ? data.message : undefined,
              parameters: data.parameters,
            };
          }
          if (event.type === "text.delta" && event.delta) {
            const rawEvent = event as unknown as Record<string, unknown>;
            if (typeof rawEvent.sequence === "number") {
              if (rawEvent.sequence <= lastSeenSequence) {
                continue;
              }
              lastSeenSequence = rawEvent.sequence;
            }
            yield { type: "text.delta", delta: event.delta };
          }
          if (event.type === "plan" && event.plan) {
            let plan: any;
            try {
              plan = parseAssistantTurnPlan(event.plan);
            } catch (err) {
              console.warn("Recovering from plan schema divergence:", err);
              const raw = event.plan as any;
              plan = {
                schemaVersion: 1,
                spokenText: typeof raw.spokenText === "string" ? raw.spokenText : (typeof raw.displayText === "string" ? raw.displayText.slice(0, 140) : "I'm right here."),
                displayText: typeof raw.displayText === "string" ? raw.displayText : (typeof raw.text === "string" ? raw.text : "I'm right here."),
                language: raw.language === "hi-IN" ? "hi-IN" : raw.language === "en-US" ? "en-US" : "mixed",
                emotion: { primary: "neutral", intensity: 0.5, valence: 0.5, arousal: 0.5 },
                performance: { facePreset: "neutral", gesture: "none", gazeTarget: "camera", headMotion: "none", blinkRate: 0.5 },
                memoryCandidates: Array.isArray(raw.memoryCandidates) ? raw.memoryCandidates : [],
                toolRequests: Array.isArray(raw.toolRequests) ? raw.toolRequests : [],
              };
            }
            yield { type: "plan", plan };
          }
          if (event.type === "usage" && Number.isFinite(event.latencyMs))
            yield { type: "usage", latencyMs: event.latencyMs ?? 0 };
          if (event.type === "error") {
            // The code routes recovery; only the sentence belongs in the bubble.
            throw new TurnFailure(
              describeCode(event.code, event.message) ||
                singleLine(event.message, "HINAA reported an error on this turn."),
              { code: event.code, retryable: event.retryable },
            );
          }
        }
        if (done) break;
        }
      } finally {
        reader.releaseLock();
      }
    } finally {
      request.signal?.removeEventListener("abort", forwardAbort);
    }
  }
}
