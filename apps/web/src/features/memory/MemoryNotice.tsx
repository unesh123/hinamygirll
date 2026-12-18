import { useEffect, useState } from "react";
import { memoryRequest, type MemoryReceipt } from "./api";

export function MemoryNotice({ receipt }: { receipt: MemoryReceipt }) {
  const [active, setActive] = useState(false);
  const [undone, setUndone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    void memoryRequest("memory-receipts/" + encodeURIComponent(receipt.eventId), { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setActive(result.active === true); })
      .catch(() => undefined);
    return () => controller.abort();
  }, [receipt.eventId]);
  async function undo() {
    setBusy(true); setError("");
    try {
      await memoryRequest("memory-receipts/" + encodeURIComponent(receipt.eventId) + "/undo", { method: "POST" });
      setActive(false); setUndone(true);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Undo failed."); }
    finally { setBusy(false); }
  }
  if (!active && !undone) return null;
  return <aside aria-label="Saved memory" style={{ marginTop: 12, padding: "10px 12px", border: "1px solid var(--border-subtle, #cbd5e1)", borderRadius: 10, overflowWrap: "anywhere", maxWidth: "100%" }}>
    {undone ? <span role="status">Memory undone.</span> : <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
      <span>Hina remembered: {receipt.content}</span>
      <button type="button" disabled={busy} onClick={() => void undo()}
        style={{ padding: "4px 8px", borderRadius: 6, background: "var(--ds-accent-soft, #e0f2fe)", color: "var(--ds-accent, #036178)", cursor: "pointer" }}>Undo</button>
    </div>}
    {error && <p role="alert">{error}</p>}
  </aside>;
}


export function MemoryUpdates({ source, initial = [] }: { source?: string | null; initial?: MemoryReceipt[] }) {
  const [receipts, setReceipts] = useState(initial);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    if (!source) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    const poll = async () => {
      try {
        const result = await memoryRequest("memory-jobs/" + encodeURIComponent(source), { signal: controller.signal });
        if (controller.signal.aborted) return;
        setReceipts(result.receipts || []);
        const stillPending = ["prepared", "running"].includes(result.status) && ++attempts < 40;
        setPending(stillPending);
        if (stillPending) {
          timer = setTimeout(() => void poll(), 750);
        }
      } catch { if (!controller.signal.aborted) setPending(false); }
    };
    void poll();
    return () => { controller.abort(); if (timer) clearTimeout(timer); };
  }, [source]);
  return <>{pending && <small role="status">Updating memory…</small>}{(source ? receipts : initial).map(receipt => <MemoryNotice key={receipt.eventId} receipt={receipt} />)}</>;
}
