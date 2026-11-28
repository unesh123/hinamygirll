import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  Bot,
  CheckCircle2,
  Cpu,
  Film,
  FolderOpen,
  HardDrive,
  Home,
  KeyRound,
  Lock,
  MapPin,
  Network,
  Server,
  Settings,
  ShieldAlert,
  Sparkles,
  Workflow,
} from "lucide-react";
import { getHinaToken } from "../lib/api";

export interface CockpitTelemetry {
  ok: boolean;
  system: {
    cpu_percent: number;
    memory_percent: number;
    memory_used_gb: number;
    memory_total_gb: number;
    disk_percent: number;
    disk_free_gb: number;
    network_sent_mb: number;
    network_recv_mb: number;
  };
  router: {
    mode: string;
    active_model: string;
  };
  jobs: Array<{
    job_id: string;
    tool_name: string;
    status: string;
    progress: number;
    message: string;
    output_count?: number;
    updated_at?: string;
  }>;
  pending_approvals: Array<{
    challenge_id: string;
    tool_name: string;
    description: string;
    risk_tier: number;
    status: string;
  }>;
  continuity: {
    active_repo_dir?: string;
    venv_python?: string;
    last_topic?: string;
    recent_artifacts?: Array<{
      path: string;
      kind: string;
      label: string;
      topic?: string;
      timestamp?: string;
    }>;
  };
  toolchains: Record<string, { available?: boolean; version?: string | null; recommended_mode?: string }>;
  counts: {
    trendclip_projects: number;
    scraper_projects: number;
    active_jobs: number;
    pending_approvals: number;
  };
}

interface OsWorkspaceFrameProps {
  telemetry: CockpitTelemetry | null;
  onTokenChange?: () => void;
  children: ReactNode;
}

const RAIL_LINKS = [
  { to: "/os", label: "Home", icon: Home },
  { to: "/workspace", label: "Agent Chat", icon: Sparkles },
  { to: "/trendclip", label: "TrendClip Studio", icon: Film },
  { to: "/scraper", label: "Maps Scraper", icon: MapPin },
  { to: "/goals", label: "Agents", icon: Bot },
  { to: "/studio", label: "Workflows", icon: Workflow },
  { to: "/memory", label: "Knowledge", icon: FolderOpen },
  { to: "/productivity", label: "Files", icon: Server },
  { to: "/integrations", label: "Settings", icon: Settings },
] as const;

type RightTab = "plan" | "approvals" | "files" | "health";

export function OsWorkspaceFrame({ telemetry, onTokenChange, children }: OsWorkspaceFrameProps) {
  const [rightTab, setRightTab] = useState<RightTab>("health");
  const [tokenInput, setTokenInput] = useState("");
  const [showTokenBox, setShowTokenBox] = useState(false);
  const [hasToken, setHasToken] = useState(() => Boolean(getHinaToken()));

  const saveBridgeToken = () => {
    const trimmed = tokenInput.trim();
    if (!trimmed) return;
    try {
      window.localStorage.setItem("hinaa_auth_token", trimmed);
      window.__HINA_TOKEN__ = trimmed;
      setHasToken(true);
      setTokenInput("");
      setShowTokenBox(false);
      onTokenChange?.();
    } catch {
      // ignore storage errors
    }
  };

  const clearBridgeToken = () => {
    try {
      window.localStorage.removeItem("hinaa_auth_token");
      delete window.__HINA_TOKEN__;
      setHasToken(false);
      onTokenChange?.();
    } catch {
      // ignore
    }
  };

  const sys = telemetry?.system;
  const jobs = telemetry?.jobs ?? [];
  const approvals = telemetry?.pending_approvals ?? [];
  const artifacts = telemetry?.continuity?.recent_artifacts ?? [];
  const toolchains = telemetry?.toolchains ?? {};

  return (
    <div className="hina-os-shell">
      <aside className="hina-os-rail" aria-label="Hina OS navigation">
        <div className="hina-os-rail__brand">
          <span className="hina-os-mini-orb" aria-hidden="true" />
          <span>Hina OS</span>
        </div>

        <nav className="hina-os-rail__nav">
          {RAIL_LINKS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) => `hina-os-rail__item${isActive ? " is-active" : ""}`}
            >
              <Icon size={15} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="hina-os-rail__recent">
          <div className="hina-os-rail__section">Recent</div>
          {artifacts.length > 0 ? (
            artifacts.slice(0, 4).map((art) => (
              <div key={art.path} className="hina-os-rail__recent-item" title={art.path}>
                <FolderOpen size={13} aria-hidden="true" />
                <span>{art.label || art.path.split(/[\\/]/).pop()}</span>
              </div>
            ))
          ) : (
            <div className="hina-os-rail__recent-empty">
              {telemetry?.continuity?.last_topic || "Workspace idle"}
            </div>
          )}
        </div>

        <div className="hina-os-rail__footer">
          <span className="hina-os-mini-orb" aria-hidden="true" />
          <div>
            <div className="hina-os-rail__footer-title">Hina OS</div>
            <div className="hina-os-rail__footer-sub">Your AI operating system for real work.</div>
          </div>
        </div>
      </aside>

      <div className="hina-os-main">
        <div className="hina-os-topbar">
          <div className="hina-os-pill">
            <Lock size={13} aria-hidden="true" />
            <span>Private workspace · Data stays local</span>
          </div>
          <div className="hina-os-topbar__meta">
            <span className="hina-os-pill">
              Model: <strong>{telemetry?.router?.active_model || "auto"}</strong>
            </span>
            <span className="hina-os-pill">
              Router: <strong>{telemetry?.router?.mode || "Smart"}</strong>
            </span>
            <button
              type="button"
              className="hina-os-token-btn"
              onClick={() => (hasToken ? clearBridgeToken() : setShowTokenBox((v) => !v))}
            >
              <KeyRound size={13} aria-hidden="true" />
              <span>{hasToken ? "Bridge Connected" : "Connect Bridge Token"}</span>
            </button>
          </div>
        </div>

        {showTokenBox && (
          <div className="hina-os-token-bar">
            <input
              type="password"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Paste X-HINA-Token from local runtime (.hina/bridge_token)..."
              aria-label="Local HINA Bridge Token"
              className="shell-input hina-os-token-input"
            />
            <button type="button" className="hina-os-primary-btn" onClick={saveBridgeToken}>
              Unlock Local Actions
            </button>
          </div>
        )}

        <div className="hina-os-body">{children}</div>
      </div>

      <aside className="hina-os-inspector" aria-label="System inspector">
        <div className="hina-os-inspector__tabs" role="tablist" aria-label="Hina OS Inspector">
          {(
            [
              { id: "plan", label: "Plan" },
              { id: "approvals", label: `Approvals${approvals.length ? ` (${approvals.length})` : ""}` },
              { id: "files", label: `Files${artifacts.length ? ` (${artifacts.length})` : ""}` },
              { id: "health", label: "Health" },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={rightTab === t.id}
              className={`hina-os-inspector__tab${rightTab === t.id ? " is-active" : ""}`}
              onClick={() => setRightTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="hina-os-inspector__content">
          {rightTab === "plan" && (
            <div className="hina-os-panel-stack">
              <h2 className="hina-os-inspector__heading">Execution Queue</h2>
              {jobs.length === 0 ? (
                <p className="hina-os-muted">No background jobs active yet.</p>
              ) : (
                jobs.slice(0, 6).map((job) => (
                  <div key={job.job_id} className="hina-os-mini-card">
                    <div className="hina-os-mini-card__row">
                      <strong>{job.tool_name}</strong>
                      <span className={`hina-os-badge status-${job.status}`}>{job.status}</span>
                    </div>
                    <div className="hina-os-muted">{job.message}</div>
                    <div className="hina-os-meter">
                      <span style={{ width: `${Math.min(100, Math.max(0, job.progress))}%` }} />
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {rightTab === "approvals" && (
            <div className="hina-os-panel-stack">
              <h2 className="hina-os-inspector__heading">Approval Gate</h2>
              {approvals.length === 0 ? (
                <div className="hina-os-mini-card">
                  <div className="hina-os-mini-card__row">
                    <span>Policy Enforcement</span>
                    <span className="hina-os-badge status-succeeded">Armed</span>
                  </div>
                  <p className="hina-os-muted">
                    No destructive actions waiting in queue. Tier 3/4 operations pause here for human confirmation.
                  </p>
                </div>
              ) : (
                approvals.map((appr) => (
                  <div key={appr.challenge_id} className="hina-os-mini-card">
                    <div className="hina-os-mini-card__row">
                      <strong>{appr.tool_name}</strong>
                      <span className="hina-os-badge status-running">Tier {appr.risk_tier}</span>
                    </div>
                    <p className="hina-os-muted">{appr.description}</p>
                  </div>
                ))
              )}
            </div>
          )}

          {rightTab === "files" && (
            <div className="hina-os-panel-stack">
              <h2 className="hina-os-inspector__heading">Workspace Continuity</h2>
              <div className="hina-os-mini-card">
                <div className="hina-os-mini-card__row">
                  <span>Active Repo</span>
                </div>
                <code className="hina-os-code">{telemetry?.continuity?.active_repo_dir || "Workspace root"}</code>
                {telemetry?.continuity?.venv_python && (
                  <>
                    <div className="hina-os-mini-card__row" style={{ marginTop: 8 }}>
                      <span>Virtual Env</span>
                    </div>
                    <code className="hina-os-code">{telemetry.continuity.venv_python}</code>
                  </>
                )}
              </div>
              <h2 className="hina-os-inspector__heading">Recent Artifacts</h2>
              {artifacts.length === 0 ? (
                <p className="hina-os-muted">No recorded artifacts yet.</p>
              ) : (
                artifacts.slice(0, 8).map((art) => (
                  <div key={art.path} className="hina-os-mini-card">
                    <div className="hina-os-mini-card__row">
                      <strong>{art.label}</strong>
                      <span className="hina-os-badge">{art.kind}</span>
                    </div>
                    <div className="hina-os-muted" style={{ wordBreak: "break-all" }}>
                      {art.path}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {rightTab === "health" && (
            <div className="hina-os-panel-stack">
              <h2 className="hina-os-inspector__heading">System Health</h2>
              {sys ? (
                <div className="hina-os-mini-card">
                  <div className="hina-os-health-row">
                    <span><Cpu size={13} aria-hidden="true" /> CPU</span>
                    <strong>{sys.cpu_percent}%</strong>
                  </div>
                  <div className="hina-os-meter"><span style={{ width: `${Math.min(100, sys.cpu_percent)}%` }} /></div>

                  <div className="hina-os-health-row">
                    <span><Activity size={13} aria-hidden="true" /> Memory</span>
                    <strong>{sys.memory_percent}% ({sys.memory_used_gb}/{sys.memory_total_gb} GB)</strong>
                  </div>
                  <div className="hina-os-meter"><span style={{ width: `${Math.min(100, sys.memory_percent)}%` }} /></div>

                  <div className="hina-os-health-row">
                    <span><Network size={13} aria-hidden="true" /> Network I/O</span>
                    <strong>↑{sys.network_sent_mb} / ↓{sys.network_recv_mb} MB</strong>
                  </div>

                  <div className="hina-os-health-row">
                    <span><HardDrive size={13} aria-hidden="true" /> Storage</span>
                    <strong>{sys.disk_percent}% ({sys.disk_free_gb} GB free)</strong>
                  </div>
                  <div className="hina-os-meter"><span style={{ width: `${Math.min(100, sys.disk_percent)}%` }} /></div>
                </div>
              ) : (
                <p className="hina-os-muted">Loading telemetry...</p>
              )}

              <h2 className="hina-os-inspector__heading">Local Toolchains</h2>
              <div className="hina-os-mini-card">
                {Object.keys(toolchains).length === 0 ? (
                  <p className="hina-os-muted">Run DevOps Doctor to cache local binary versions.</p>
                ) : (
                  Object.entries(toolchains).map(([name, info]) => (
                    <div key={name} className="hina-os-health-row">
                      <span>{name}</span>
                      <span className={info?.available ? "hina-os-ok" : "hina-os-warn"}>
                        {info?.available ? (
                          <><CheckCircle2 size={12} aria-hidden="true" /> {info.version || "Ready"}</>
                        ) : (
                          <><ShieldAlert size={12} aria-hidden="true" /> Unavailable</>
                        )}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
