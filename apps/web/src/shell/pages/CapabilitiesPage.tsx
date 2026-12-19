import { useState } from "react";
import { useCapabilities } from "../../features/providers/hooks/useCapabilities";
import { MemoryRuntimeCard } from "../../features/providers/MemoryRuntimeCard";
import "./CapabilitiesPage.css";
const classifications = ["all", "real", "stub", "broken", "risky"] as const;
export default function CapabilitiesPage() {
  const { capabilities, loading, error, refetch } = useCapabilities();
  const [filter, setFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const audit = capabilities.toolAudit;
  const tools = (audit?.tools || []).filter(tool =>
    (filter === "all" || tool.classification === filter) &&
    (tool.name + " " + tool.displayName).toLowerCase().includes(query.toLowerCase()));
  return <main className="capabilities-page">
    <header><div><p className="capabilities-eyebrow">HINA / RUNTIME EVIDENCE</p>
      <h1>What Hina can do</h1><p>Verified receipts, clear limits, and the brain actually answering.</p></div>
      <button onClick={() => void refetch()} disabled={loading}>Refresh status</button></header>
    {loading && <p role="status">Loading capability evidence…</p>}
    {error && <p role="alert">Backend status unavailable: {error}</p>}
    <div className="capabilities-summary">
      {(["real", "stub", "broken", "risky"] as const).map(value => <button key={value} aria-pressed={filter === value}
        onClick={() => setFilter(filter === value ? "all" : value)}>
        <strong>{audit ? audit.counts[value] || 0 : "—"}</strong>
        <span>{value === "real" ? "Local contract passed" : value === "broken" ? "Failed / unavailable" : value === "stub" ? "Simulation observed" : "Guarded / risky"}</span>
      </button>)}
    </div>
    <div className="capabilities-runtime">
      <MemoryRuntimeCard runtime={capabilities.memoryRuntime}/>
      <section><h2>Brains & services</h2>
        <p>Configured keys do not prove a provider works. Health comes from actual calls.</p>
        {capabilities.providers.filter(provider => provider.configured).map(provider =>
          <p key={provider.id}><strong>{provider.name}</strong> · {provider.health || "untested"}
            {provider.healthMessage && <small>{provider.healthMessage}</small>}</p>)}
        {!capabilities.providers.some(provider => provider.configured) && <p>No configured real brain reported.</p>}
        <p>Cloud voice: {capabilities.features.speech ? "configured; live quality unverified" : "not configured"}</p>
      </section>
    </div>
    <section className="capabilities-evidence"><h2>Tool evidence {audit && <small>· {audit.total} registered</small>}</h2>
      <p>{audit?.scope || "No audit received. Tools are not assumed to work."}</p>
      {audit?.generatedAt && <p>Audit recorded {new Date(audit.generatedAt).toLocaleString()}</p>}
      <p>“Real” means a successful bounded local contract check. It does not certify live accounts, music quality, or every task. Guarded tools were tested only for refusal or approval.</p>
      <div className="capabilities-filters">
        <label>Find a tool<input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search tools…"/></label>
        <label>Result<select value={filter} onChange={event => setFilter(event.target.value)}>
          {classifications.map(value => <option key={value}>{value}</option>)}
        </select></label>
      </div>
      {!loading && audit && !tools.length && <p>No tools match this filter.</p>}
      <div className="capabilities-tools">{tools.map(tool => <article key={tool.name}>
        <div><h3>{tool.displayName || tool.name}</h3><code>{tool.name}</code></div>
        <span className="capability-result" data-result={tool.classification}>{tool.classification}</span>
        <p>{tool.reason}</p>
        <small>{tool.enabled ? "Enabled by configuration" : "Disabled"}{tool.ownerOnly ? " · Owner opt-in only" : ""}{tool.approvalRequired ? " · Approval required" : ""}</small>
        {!tool.probeCurrent && <p role="alert">Evidence missing or out of date. Re-audit this tool.</p>}
        {tool.evidence && <details><summary>View probe receipt</summary><pre>{tool.evidence.error || tool.evidence.receipt || "No receipt recorded."}</pre></details>}
      </article>)}</div>
    </section>
  </main>;
}
