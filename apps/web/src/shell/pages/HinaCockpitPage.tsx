import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowUpRight, CheckCircle2, Film, FolderKanban, MapPin, ShieldCheck, Sparkles, Terminal } from "lucide-react";
import { OsWorkspaceFrame, type CockpitTelemetry } from "../OsWorkspaceFrame";
import { useApiJson } from "../useApi";

export default function HinaCockpitPage() {
  const navigate = useNavigate();
  const telemetryRes = useApiJson<CockpitTelemetry>("/api/v1/cockpit/telemetry");
  const t = telemetryRes.data;
  const [promptText, setPromptText] = useState("");

  const jobs = t?.jobs ?? [];
  const runningJobs = jobs.filter((j) => j.status === "running" || j.status === "queued");
  const completedJobs = jobs.filter((j) => j.status === "succeeded");
  const artifacts = t?.continuity?.recent_artifacts ?? [];
  const approvals = t?.pending_approvals ?? [];

  const handleLaunchIntent = () => {
    const q = promptText.trim().toLowerCase();
    if (q.includes("clip") || q.includes("video") || q.includes("gta") || q.includes("youtube")) {
      navigate("/trendclip");
      return;
    }
    if (q.includes("map") || q.includes("scrape") || q.includes("lead")) {
      navigate("/scraper");
      return;
    }
    navigate("/workspace");
  };

  return (
    <OsWorkspaceFrame telemetry={t} onTokenChange={telemetryRes.reload}>
      <div className="hina-os-home">
        <section className="hina-os-hero">
          <div className="hina-os-hero__copy">
            <span className="hina-os-kicker">Hina OS</span>
            <h1 className="hina-os-title">
              Ready when you are.
              <br />
              <span>What would you like to build today?</span>
            </h1>
            <p className="hina-os-subtitle">
              Clone and bootstrap repositories, clip trending YouTube footage, scrape Google Maps leads,
              and inspect every execution gate from one verified workspace.
            </p>
            <div className="hina-os-chip-row">
              <button type="button" className="hina-os-chip" onClick={() => navigate("/trendclip")}>
                <Film size={14} aria-hidden="true" /> Clip Trending Videos
              </button>
              <button type="button" className="hina-os-chip" onClick={() => navigate("/scraper")}>
                <MapPin size={14} aria-hidden="true" /> Run Google Maps Scraper
              </button>
              <button type="button" className="hina-os-chip" onClick={() => navigate("/workspace")}>
                <Terminal size={14} aria-hidden="true" /> Open Coding Agent
              </button>
              <button type="button" className="hina-os-chip" onClick={() => navigate("/studio")}>
                <Sparkles size={14} aria-hidden="true" /> Motion Studio
              </button>
            </div>
          </div>

          <div className="hina-os-orb-wrap" aria-label="Agent Core Status">
            <div className="hina-os-orb" data-active={runningJobs.length > 0 ? "true" : "false"} />
            <div className="hina-os-orb-status">
              <strong>{runningJobs.length > 0 ? "Executing..." : "Standing By"}</strong>
              <span>Planning · Researching · Verifying</span>
            </div>
          </div>
        </section>

        <section className="hina-os-composer" aria-label="Quick Task Launcher">
          <textarea
            value={promptText}
            onChange={(e) => setPromptText(e.target.value)}
            placeholder="Describe a repository to bootstrap, a YouTube topic to clip (e.g. GTA 6), or businesses to scrape on Google Maps..."
            rows={2}
            className="hina-os-composer__input"
          />
          <div className="hina-os-composer__bar">
            <div className="hina-os-composer__tags">
              <span>TrendClip Engine</span>
              <span>Maps Scraper</span>
              <span>Async DevOps</span>
            </div>
            <button type="button" className="hina-os-primary-btn" onClick={handleLaunchIntent}>
              Launch Task <ArrowUpRight size={14} aria-hidden="true" />
            </button>
          </div>
        </section>

        <section className="hina-os-cards-grid" aria-label="Workspace telemetry cards">
          <article className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>Live Execution</h2>
              <span className="hina-os-badge status-running">
                {runningJobs.length > 0 ? `${runningJobs.length} Running` : "Idle"}
              </span>
            </header>
            {runningJobs.length > 0 ? (
              <ul className="hina-os-card__list">
                {runningJobs.slice(0, 3).map((j) => (
                  <li key={j.job_id}>
                    <div>
                      <strong>{j.tool_name}</strong>
                      <p>{j.message}</p>
                    </div>
                    <span>{j.progress}%</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="hina-os-muted">
                No background task currently running. Start a TrendClip batch slice, scraper run, or repo bootstrap above.
              </p>
            )}
          </article>

          <article className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>Generated Artifacts</h2>
              <span className="hina-os-badge">{artifacts.length}</span>
            </header>
            <div className="hina-os-stat-row">
              <div>
                <FolderKanban size={15} aria-hidden="true" />
                <span>{t?.counts?.trendclip_projects ?? 0} TrendClip sets</span>
              </div>
              <div>
                <MapPin size={15} aria-hidden="true" />
                <span>{t?.counts?.scraper_projects ?? 0} Lead exports</span>
              </div>
            </div>
            {artifacts.slice(0, 3).map((a) => (
              <div key={a.path} className="hina-os-artifact-row">
                <strong>{a.label}</strong>
                <span>{a.kind}</span>
              </div>
            ))}
          </article>

          <article className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>Approval Gate</h2>
              <ShieldCheck size={16} aria-hidden="true" />
            </header>
            {approvals.length > 0 ? (
              <>
                <p className="hina-os-card__text">{approvals[0].description}</p>
                <button type="button" className="hina-os-dark-btn" onClick={() => navigate("/security")}>
                  Review &amp; Approve
                </button>
              </>
            ) : (
              <>
                <p className="hina-os-muted">
                  Zero pending human-approval gates. Security perimeter and sandboxing rules active.
                </p>
                <button type="button" className="hina-os-outline-btn" onClick={() => navigate("/security")}>
                  Inspect Security Policy
                </button>
              </>
            )}
          </article>

          <article className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>Completed</h2>
              <CheckCircle2 size={16} color="#10b981" aria-hidden="true" />
            </header>
            {completedJobs.length > 0 ? (
              <ul className="hina-os-card__list">
                {completedJobs.slice(0, 3).map((j) => (
                  <li key={j.job_id}>
                    <div>
                      <strong>{j.tool_name}</strong>
                      <p>{j.message}</p>
                    </div>
                    <span>100%</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="hina-os-muted">
                Completed renders, clip packs, and verified builds appear here with disk checksums.
              </p>
            )}
          </article>
        </section>
      </div>
    </OsWorkspaceFrame>
  );
}
