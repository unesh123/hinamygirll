import { useCallback, useEffect, useState, type CSSProperties } from "react";
import { Panel, StatTile, Button } from "../../design-system/hud";
import { memoryRequest } from "../../features/memory/api";
import { PageFrame } from "../ui";

interface MemoryItem {
  id: string; content: string; category: string; status: string;
  confidence?: number; consentState?: string; updatedAt?: string;
}

const fieldStyle: CSSProperties = {
  display: "block", width: "100%", minWidth: 0, minHeight: 44, padding: 10,
  border: "1px solid var(--ds-border-strong, #94a3b8)", borderRadius: 8,
  background: "var(--ds-bg-raised, #fff)", color: "var(--ds-text, #152332)",
  font: "inherit", outlineOffset: 3,
};

export default function MemoryPage() {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [editId, setEditId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { const result = await memoryRequest("memories"); setItems(result.memories || []); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Memory is unavailable."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  async function save(item: MemoryItem) {
    setBusy(item.id); setError("");
    try {
      const updated = await memoryRequest("memories/" + encodeURIComponent(item.id), {
        method: "PUT", body: JSON.stringify({ content: draft }),
      });
      setItems(current => current.map(row => row.id === item.id ? updated : row));
      setEditId(null);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Save failed."); }
    finally { setBusy(null); }
  }
  async function remove(item: MemoryItem) {
    setBusy(item.id); setError("");
    try {
      await memoryRequest("memories/" + encodeURIComponent(item.id), { method: "DELETE" });
      setItems(current => current.filter(row => row.id !== item.id));
      if (editId === item.id) setEditId(null);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Delete failed."); }
    finally { setBusy(null); }
  }
  async function exportJson() {
    setBusy("export"); setError("");
    try {
      const result = await memoryRequest("export");
      const blob = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url; anchor.download = "hina-memory.json"; anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Export failed."); }
    finally { setBusy(null); }
  }
  const visible = items.filter(item => item.content.toLowerCase().includes(query.toLowerCase()));
  return <PageFrame title="Memory" subtitle="Saved facts and preferences. You control what Hina keeps.">
    <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
      <StatTile label="Saved memories" value={items.length} />
      <StatTile label="Preferences" value={items.filter(item => item.category === "preference").length} />
      <Button variant="secondary" disabled={busy !== null || loading} onClick={() => void exportJson()}>Export JSON</Button>
    </div>
    <Panel title="What Hina remembers" aria-label="Saved memories">
      <p>Saved facts help Hina respond across conversations. You can edit or remove them anytime.</p>
      <label style={{ display: "block", margin: "12px 0" }}>Search memories
        <input aria-label="Search memories" placeholder="Search saved facts and preferences" value={query} onChange={event => setQuery(event.target.value)}
          style={{ ...fieldStyle, maxWidth: 520, marginTop: 6 }} />
      </label>
      {error && <div role="alert"><p>{error}</p><Button variant="secondary" onClick={() => void load()}>Retry loading</Button></div>}
      {loading ? <p role="status">Loading your memories…</p> : visible.length === 0 && !error ? <p>No saved memories{query ? " match your search" : " yet"}.</p> :
        <ul className="shell-list">{visible.map(item => <li key={item.id} className="shell-card" style={{ display: "block", minWidth: 0, overflowWrap: "anywhere" }}>
          {editId === item.id ? <div>
            <label>Edit memory
              <textarea aria-label="Edit memory" value={draft} maxLength={500} rows={3}
                onChange={event => setDraft(event.target.value)} style={{ ...fieldStyle, margin: "8px 0", resize: "vertical" }} />
            </label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <Button disabled={busy !== null || !draft.trim()} onClick={() => void save(item)}>Save changes</Button>
              <Button variant="secondary" disabled={busy !== null} onClick={() => setEditId(null)}>Cancel</Button>
            </div>
          </div> : <p>{item.content}</p>}
          <p className="shell-card__meta">{item.category} · {item.status === "approved" ? "Saved" : "Pending review"}{typeof item.confidence === "number" ? " · " + Math.round(item.confidence * 100) + "% confidence" : ""}</p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {editId !== item.id && <Button variant="secondary" disabled={busy !== null} aria-label={"Edit " + item.content}
              onClick={() => { setEditId(item.id); setDraft(item.content); }}>Edit</Button>}
            <Button variant="secondary" disabled={busy !== null} aria-label={"Delete " + item.content}
              onClick={() => void remove(item)}>Delete</Button>
          </div>
        </li>)}</ul>}
    </Panel>
  </PageFrame>;
}
