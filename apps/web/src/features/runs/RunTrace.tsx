import { useEffect, useRef, useState } from "react";
import { hinaaIdentityHeaders } from "../../lib/hinaaIdentity";
import type { RunEvent } from "./types";

type Snapshot = { status: string; finalPlan?: { displayText?: string }; pending?: { approvalId?: string; tool?: string; arguments?: unknown } | null };
const terminal = new Set(["succeeded", "failed", "cancelled", "budget_exhausted"]);
const apiBase = String(import.meta.env.VITE_HINAA_API_BASE_URL || "").replace(/\/+$/, "");

export function RunTrace({ runId }: { runId: string }) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot>({ status: "connecting" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (terminal.has(snapshot.status)) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [snapshot.status]);

  useEffect(() => {
    const abort = new AbortController();
    latest.current = 0;
    setEvents([]);
    setSnapshot({ status: "connecting" });
    setError("");
    let timer: ReturnType<typeof setTimeout> | undefined;
    let generation = 0;
    let settled = false;
    const url = apiBase + "/v1/runs/" + encodeURIComponent(runId);
    async function refresh() {
      const requestNumber = ++generation;
      const response = await fetch(url + "/chat", { headers: hinaaIdentityHeaders(), signal: abort.signal });
      if (!response.ok) throw new Error("Task state could not be loaded (" + response.status + ").");
      const state = await response.json() as Snapshot;
      if (!abort.signal.aborted && requestNumber === generation) { settled = terminal.has(state.status); setSnapshot(state); }
    }
    async function connect() {
      try {
        await refresh();
        const response = await fetch(url + "/events?after=" + latest.current, { headers: hinaaIdentityHeaders(), signal: abort.signal });
        if (!response.ok || !response.body) throw new Error("Task stream unavailable (" + response.status + ").");
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        try {
          while (!abort.signal.aborted) {
            const { value, done } = await reader.read();
            buffer += decoder.decode(value, { stream: !done }).replace(/\r/g, "");
            const blocks = buffer.split("\n\n");
            buffer = blocks.pop() || "";
            for (const block of blocks) {
              const data = block.split("\n").filter(line => line.startsWith("data: ")).map(line => line.slice(6)).join("\n");
              if (!data || data === "[DONE]") continue;
              const event = JSON.parse(data) as RunEvent;
              if (event.seq <= latest.current) continue;
              latest.current = event.seq;
              setEvents(current => [...current, event].slice(-250));
              if (["run.finished", "approval.requested", "approval.resolved", "error"].includes(event.type)) await refresh();
            }
            if (done) break;
          }
        } finally { reader.releaseLock(); }
      } catch (failure) {
        if (!abort.signal.aborted) setError(failure instanceof Error ? failure.message : "Task stream disconnected.");
      } finally {
        if (!abort.signal.aborted && !settled) timer = setTimeout(() => { void connect(); }, 1500);
      }
    }
    void connect();
    return () => { abort.abort(); if (timer) clearTimeout(timer); };
  }, [runId]);

  async function act(action: "approve" | "cancel" | "resume") {
    setBusy(true); setError("");
    try {
      const response = await fetch(apiBase + "/v1/runs/" + encodeURIComponent(runId) + "/" + action, {
        method: "POST", headers: { ...hinaaIdentityHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify(action === "approve" ? { approvalId: snapshot.pending?.approvalId } : {}),
      });
      if (!response.ok) throw new Error("Task action was refused (" + response.status + ").");
      setSnapshot(current => ({ ...current, status: action === "cancel" ? "cancelled" : "running" }));
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Task action failed."); }
    finally { setBusy(false); }
  }

  const visible = events.filter(event => ["step.started", "tool.result", "budget.update", "approval.requested", "error"].includes(event.type));
  const budget = [...events].reverse().find(event => event.type === "budget.update" && typeof event.payload.stepsUsed === "number")?.payload;
  const started = events.find(event => event.type === "run.started");
  const ended = [...events].reverse().find(event => event.type === "run.finished");
  const elapsed = started ? Math.max(0, ((ended ? Date.parse(ended.ts) : now) - Date.parse(started.ts)) / 1000) : undefined;
  return (
    <section aria-label="Task execution" style={{ maxWidth: "100%", minWidth: 0, border: "1px solid var(--border-subtle, #d9e0e8)", borderRadius: 14, padding: 14, overflowWrap: "anywhere" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <strong>Task · {snapshot.status.replace(/_/g, " ")}</strong>
        {!terminal.has(snapshot.status) && <button type="button" disabled={busy} onClick={() => void act("cancel")}>Stop task</button>}
        {snapshot.status === "paused" && <button type="button" disabled={busy} onClick={() => void act("resume")}>Resume task</button>}
      </div>
      {budget && <p style={{ fontSize: 12 }}>Steps: {String(budget.stepsUsed ?? "—")} / {String(budget.maxSteps ?? "—")}{elapsed !== undefined && Number.isFinite(elapsed) ? " · " + elapsed.toFixed(1) + "s elapsed" : ""}</p>}
      {budget && typeof budget.costMicrousd === "number" && budget.costMicrousd > 0 && <p style={{ fontSize: 12 }}>{"Reserved cost: $" + (budget.costMicrousd / 1000000).toFixed(3) + " / $" + String(budget.maxCostUsd ?? "—")} · actual billing unavailable</p>}
      <ol aria-label="Tool activity" style={{ paddingLeft: 20, margin: "12px 0" }}>
        {visible.filter(event => event.type !== "budget.update").map(event => (
          <li key={event.id} style={{ marginBottom: 8 }}>
            <span>{event.payload.simulated === true ? "Simulated · " : ""}{String(event.payload.tool || event.type.replace(/\./g, " "))} · {event.type === "step.started" ? "started" : event.type === "error" ? "error" : event.type === "approval.requested" ? "approval required" : "result recorded"}</span>
            {(event.type === "tool.result" || event.type === "error") && <details><summary>{event.type === "error" ? "Diagnostic" : "Result"}</summary><pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: 240, overflow: "auto", fontSize: 12 }}>{JSON.stringify(event.payload.result ?? event.payload, null, 2)}</pre></details>}
          </li>
        ))}
      </ol>
      {snapshot.status === "waiting_approval" && snapshot.pending?.approvalId && <div role="status" style={{ borderTop: "1px solid var(--border-subtle, #d9e0e8)", paddingTop: 10 }}>
        <strong>Approve {snapshot.pending.tool}?</strong>
        <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: 180, overflow: "auto", fontSize: 12 }}>{JSON.stringify(snapshot.pending.arguments, null, 2)}</pre>
        <button type="button" disabled={busy} onClick={() => void act("approve")}>Approve action</button>
        <button type="button" disabled={busy} onClick={() => void act("cancel")}>Reject and stop</button>
      </div>}
      {snapshot.finalPlan?.displayText && <p style={{ whiteSpace: "pre-wrap" }}>{snapshot.finalPlan.displayText}</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
