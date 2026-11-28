import { useCallback, useEffect, useState } from "react";
import { Download, FileSpreadsheet, MapPin, Play, ShieldAlert, Table } from "lucide-react";
import { getHinaToken, hinaFetch, withTokenUrl } from "../../lib/api";
import { OsWorkspaceFrame, type CockpitTelemetry } from "../OsWorkspaceFrame";
import { useApiJson } from "../useApi";

interface ScraperPlaceRow {
  title: string;
  category?: string;
  address?: string;
  phone?: string;
  website?: string;
  rating?: number | null;
  review_count?: number | null;
}

interface ScraperProjectSummary {
  project: string;
  count: number;
  has_csv: boolean;
  has_jsonl: boolean;
  preview: ScraperPlaceRow[];
}

export default function MapsScraperPage() {
  const telemetryRes = useApiJson<CockpitTelemetry>("/api/v1/cockpit/telemetry");
  const [queriesText, setQueriesText] = useState("Coffee shops in Kathmandu\nSaaS agencies in Austin TX");
  const [projectName, setProjectName] = useState("local_business_leads");
  const [maxResults, setMaxResults] = useState(25);
  const [extractEmails, setExtractEmails] = useState(false);
  const [preferDocker, setPreferDocker] = useState(false);
  const [geo, setGeo] = useState("");
  const [rawJsonl, setRawJsonl] = useState("");
  const [projects, setProjects] = useState<ScraperProjectSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    if (!getHinaToken()) return;
    try {
      const res = await hinaFetch("/v1/scraper/projects");
      if (res.ok) {
        const data = await res.json();
        setProjects(Array.isArray(data.projects) ? data.projects : []);
      }
    } catch {
      // ignore offline
    }
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  const handleRunScrape = async () => {
    if (!getHinaToken()) {
      setErrorMsg("Connect your local HINA Bridge Token first to start scraper jobs.");
      return;
    }
    const queries = queriesText.split(/\r?\n/).map((q) => q.trim()).filter(Boolean);
    if (queries.length === 0) {
      setErrorMsg("Enter at least one search query.");
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await hinaFetch("/v1/scraper/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          queries,
          project_name: projectName,
          max_results: maxResults,
          extract_emails: extractEmails,
          prefer_docker: preferDocker,
          geo: geo.trim() || null,
          async_job: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Scrape job failed");
      setStatusMsg(`Job ${data.job_id} started cleanly. Outputs will export to data/scraper/${data.project}/leads.csv`);
      telemetryRes.reload();
      void loadProjects();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to start scrape");
    } finally {
      setBusy(false);
    }
  };

  const handleImportExport = async () => {
    if (!getHinaToken()) {
      setErrorMsg("Connect your local HINA Bridge Token first.");
      return;
    }
    if (!rawJsonl.trim()) {
      setErrorMsg("Paste gosom JSONL lines first to normalize & export.");
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await hinaFetch("/v1/scraper/import-export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_name: projectName, query: queriesText.split(/\r?\n/)[0] || projectName, raw_jsonl: rawJsonl }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Import failed");
      setStatusMsg(`Deduplicated & exported ${data.count} leads cleanly to CSV, JSONL, and SQLite.`);
      setRawJsonl("");
      void loadProjects();
      telemetryRes.reload();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Import failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <OsWorkspaceFrame telemetry={telemetryRes.data} onTokenChange={() => { telemetryRes.reload(); void loadProjects(); }}>
      <div className="hina-os-studio">
        <header className="hina-os-studio__header">
          <div>
            <span className="hina-os-kicker">Managed Extraction / gosom Google Maps Scraper</span>
            <h1 className="hina-os-title">Structured Google Maps Lead Engine</h1>
            <p className="hina-os-subtitle">
              Runs gosom/google-maps-scraper (Go binary, Docker, or Playwright structured fallback),
              deduplicates by Place ID, indexes in SQLite, and exports clean CSV/JSONL. Stops automatically on bot gates.
            </p>
          </div>
          <div className="hina-os-notice" style={{ maxWidth: 320 }}>
            <ShieldAlert size={15} aria-hidden="true" />
            <span>Respects rate limits and halts immediately if CAPTCHA or anti-bot checks appear.</span>
          </div>
        </header>

        {errorMsg && <div className="hina-os-alert" role="alert">{errorMsg}</div>}
        {statusMsg && <div className="hina-os-success" role="status">{statusMsg}</div>}

        <div className="hina-os-studio__grid">
          <section className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>1. Scrape Configuration</h2>
              <MapPin size={15} aria-hidden="true" />
            </header>
            <div className="hina-os-form-grid">
              <label className="hina-os-field">
                <span>Queries (one per line)</span>
                <textarea
                  rows={3}
                  value={queriesText}
                  onChange={(e) => setQueriesText(e.target.value)}
                  className="shell-input prod-textarea"
                  aria-label="Google Maps Queries"
                />
              </label>
              <div className="hina-os-form-row">
                <label className="hina-os-field">
                  <span>Project Slug</span>
                  <input type="text" value={projectName} onChange={(e) => setProjectName(e.target.value)} className="shell-input" />
                </label>
                <label className="hina-os-field">
                  <span>Max Leads</span>
                  <input type="number" min={1} max={200} value={maxResults} onChange={(e) => setMaxResults(Number(e.target.value) || 25)} className="shell-input" />
                </label>
                <label className="hina-os-field">
                  <span>Geo Center (optional lat,lon)</span>
                  <input type="text" value={geo} onChange={(e) => setGeo(e.target.value)} placeholder="27.7172,85.3240" className="shell-input" />
                </label>
              </div>
              <div className="hina-os-form-row">
                <label className="hina-os-check">
                  <input type="checkbox" checked={extractEmails} onChange={(e) => setExtractEmails(e.target.checked)} />
                  <span>Extract public emails (-email)</span>
                </label>
                <label className="hina-os-check">
                  <input type="checkbox" checked={preferDocker} onChange={(e) => setPreferDocker(e.target.checked)} />
                  <span>Prefer gosom Docker image</span>
                </label>
              </div>
              <button type="button" className="hina-os-primary-btn" disabled={busy} onClick={handleRunScrape}>
                <Play size={14} aria-hidden="true" /> {busy ? "Starting..." : "Launch Maps Scrape Job"}
              </button>
            </div>
          </section>

          <section className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>2. Normalize &amp; Export Raw gosom JSONL</h2>
              <FileSpreadsheet size={15} aria-hidden="true" />
            </header>
            <div className="hina-os-form-grid">
              <textarea
                rows={5}
                value={rawJsonl}
                onChange={(e) => setRawJsonl(e.target.value)}
                placeholder='{"place_id":"ChIJ...","title":"Acme Cafe","phone":"+1...","review_rating":4.8}'
                className="shell-input prod-textarea"
                aria-label="Raw gosom JSONL input"
              />
              <button type="button" className="hina-os-dark-btn" disabled={busy} onClick={handleImportExport}>
                Deduplicate &amp; Export CSV / JSONL
              </button>
            </div>
          </section>
        </div>

        <section className="hina-os-card">
          <header className="hina-os-card__head">
            <h2>3. Exported Lead Datasets ({projects.length})</h2>
            <Table size={15} aria-hidden="true" />
          </header>
          {projects.length === 0 ? (
            <p className="hina-os-muted">No scraped lead datasets saved in this workspace yet.</p>
          ) : (
            <div className="hina-os-projects-list">
              {projects.map((p) => (
                <div key={p.project} className="hina-os-mini-card">
                  <div className="hina-os-mini-card__row">
                    <strong>{p.project} ({p.count} leads)</strong>
                    <div className="hina-os-chip-row">
                      {p.has_csv && (
                        <a
                          href={withTokenUrl(`/v1/scraper/projects/${encodeURIComponent(p.project)}/download/leads.csv`)}
                          download="leads.csv"
                          className="hina-os-chip"
                        >
                          <Download size={12} aria-hidden="true" /> leads.csv
                        </a>
                      )}
                      {p.has_jsonl && (
                        <a
                          href={withTokenUrl(`/v1/scraper/projects/${encodeURIComponent(p.project)}/download/leads.jsonl`)}
                          download="leads.jsonl"
                          className="hina-os-chip"
                        >
                          <Download size={12} aria-hidden="true" /> leads.jsonl
                        </a>
                      )}
                    </div>
                  </div>
                  {p.preview.length > 0 && (
                    <div style={{ overflowX: "auto" }}>
                      <table className="prod-table">
                        <thead>
                          <tr>
                            <th>Business</th>
                            <th>Category</th>
                            <th>Rating</th>
                            <th>Phone</th>
                            <th>Address</th>
                          </tr>
                        </thead>
                        <tbody>
                          {p.preview.map((row, idx) => (
                            <tr key={`${p.project}-${idx}`}>
                              <td>{row.title}</td>
                              <td>{row.category || "-"}</td>
                              <td>{row.rating ?? "-"}</td>
                              <td>{row.phone || "-"}</td>
                              <td>{row.address || "-"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </OsWorkspaceFrame>
  );
}
