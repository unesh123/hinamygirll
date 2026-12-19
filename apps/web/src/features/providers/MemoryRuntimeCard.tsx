import type { MemoryRuntime } from "./hooks/useCapabilities";
export function MemoryRuntimeCard({ runtime }: { runtime?: MemoryRuntime }) {
  return <section aria-label="Memory runtime" className="memory-runtime-card" style={{
    padding: 16, border: "1px solid var(--ds-border-strong, #94a3b8)", borderRadius: 12,
    color: "var(--ds-text, #152332)", background: "var(--ds-bg-raised, #fff)", overflowWrap: "anywhere",
  }}>
    <strong>Memory runtime · {runtime?.status || "unknown"}</strong>
    <p role={runtime?.degraded ? "alert" : "status"}>{runtime?.message || "Waiting for the backend to report its actual memory provider."}</p>
    <div>Embeddings: {runtime?.activeProvider || "not verified"}</div>
    {runtime?.activeModel && <small>{runtime.activeModel}</small>}
    <div>Model fact extraction: {runtime ? runtime.extractionEnabled ? "On" : "Off" : "Unknown"}</div>
    {runtime?.degraded && <p>Hash fallback is active. Related ideas without shared words may not be recalled.</p>}
  </section>;
}
