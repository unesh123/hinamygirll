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
