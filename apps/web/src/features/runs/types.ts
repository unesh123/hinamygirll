export type RunStatus = "queued" | "running" | "waiting_approval" | "paused" | "succeeded" | "failed" | "cancelled" | "budget_exhausted";
export interface Budget { maxSteps: number; maxWallMs: number; maxCostUsd: number; maxParallel: number; maxDepth: number; }
export interface RunEvent {
  id: string; runId: string; parentRunId?: string | null; seq: number; ts: string;
  type: "run.started" | "plan.created" | "step.started" | "step.finished" | "tool.call" | "tool.result"
    | "agent.spawned" | "agent.finished" | "approval.requested" | "approval.resolved" | "artifact.created"
    | "memory.created" | "verify.passed" | "verify.failed" | "text.delta" | "budget.update" | "run.finished" | "error";
  role?: string | null; model?: string | null; batchId?: string | null;
  payload: Record<string, unknown>;
  usage?: { inputTokens?: number; cachedInputTokens?: number; outputTokens?: number; costUsd?: number | null; latencyMs?: number };
  previousHash?: string; hash?: string;
}
