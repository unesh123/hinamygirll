import { useCallback, useEffect, useState } from "react";
import { Download, Film, RefreshCw, Scissors, Search, ShieldCheck, Video } from "lucide-react";
import { getHinaToken, hinaFetch, withTokenUrl } from "../../lib/api";
import { OsWorkspaceFrame, type CockpitTelemetry } from "../OsWorkspaceFrame";
import { useApiJson } from "../useApi";

interface StoryCandidate {
  video_id: string;
  title: string;
  url: string;
  channel: string;
  view_count: number | null;
  duration_seconds: number | null;
  observable_score: number;
  score_breakdown?: Record<string, unknown>;
}

interface ClipManifestEntry {
  index: number;
  filename: string;
  duration_s?: number;
  width?: number;
  height?: number;
  title?: string;
}

interface TrendclipProject {
  project: string;
  query?: string;
  clip_count: number;
  clips: ClipManifestEntry[];
}

export default function TrendClipPage() {
  const telemetryRes = useApiJson<CockpitTelemetry>("/api/v1/cockpit/telemetry");
  const [query, setQuery] = useState("GTA 6");
  const [chromeCookies, setChromeCookies] = useState(false);
  const [stories, setStories] = useState<StoryCandidate[]>([]);
  const [selectedUrl, setSelectedUrl] = useState("");
  const [localPath, setLocalPath] = useState("");
  const [outputFolder, setOutputFolder] = useState("GTA6_Best_Moments_Clips");
  const [clipCount, setClipCount] = useState(12);
  const [clipDuration, setClipDuration] = useState(20);
  const [aspectRatio, setAspectRatio] = useState<"16:9" | "9:16">("16:9");
  const [burnCaptions, setBurnCaptions] = useState(false);
  const [projects, setProjects] = useState<TrendclipProject[]>([]);
  const [activeClipUrl, setActiveClipUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [bridgeLocked, setBridgeLocked] = useState(() => !getHinaToken());

  const loadProjects = useCallback(async () => {
    const token = getHinaToken();
    setBridgeLocked(!token);
    if (!token) return;
    try {
      const res = await hinaFetch("/v1/trendclip/projects");
      if (res.status === 401) {
        setBridgeLocked(true);
        return;
      }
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

  const handleDiscover = async () => {
    if (!getHinaToken()) {
      setErrorMsg("Connect your local HINA Bridge Token in the top bar first to run YouTube discovery.");
      return;
    }
    setBusy("discover");
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await hinaFetch("/v1/trendclip/discover", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, max_results: 8, use_chrome_cookies: chromeCookies }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Discovery failed");
      setStories(Array.isArray(data.stories) ? data.stories : []);
      if (data.stories?.[0]?.url) setSelectedUrl(data.stories[0].url);
      setStatusMsg(`Discovered ${data.count ?? 0} observable YouTube matches for "${query}".`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Discovery error");
    } finally {
      setBusy(null);
    }
  };

  const handleRunBatch = async () => {
    if (!getHinaToken()) {
      setErrorMsg("Connect your local HINA Bridge Token in the top bar before launching FFmpeg jobs.");
      return;
    }
    setBusy("slice");
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const endpoint = localPath.trim() ? "/v1/trendclip/batch-slice" : "/v1/trendclip/pipeline";
      const payload = localPath.trim()
        ? {
            source_path: localPath.trim(),
            project_name: outputFolder,
            query,
            output_dir: outputFolder,
            clip_count: clipCount,
            clip_duration_s: clipDuration,
            aspect_ratio: aspectRatio,
            burn_captions: burnCaptions,
            async_job: true,
          }
        : {
            query,
            url: selectedUrl.trim() || null,
            project_name: outputFolder,
            output_folder: outputFolder,
            clip_count: clipCount,
            clip_duration_s: clipDuration,
            aspect_ratio: aspectRatio,
            burn_captions: burnCaptions,
            use_chrome_cookies: chromeCookies,
            async_job: true,
          };

      const res = await hinaFetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Clip batch failed");
      setStatusMsg(`Job ${data.job_id} started! Rendering ${clipCount} clips (${aspectRatio}) into ${outputFolder}.`);
      telemetryRes.reload();
      void loadProjects();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Slice error");
    } finally {
      setBusy(null);
    }
  };

  return (
    <OsWorkspaceFrame
      telemetry={telemetryRes.data}
      onTokenChange={() => {
        telemetryRes.reload();
        void loadProjects();
      }}
    >
      <div className="hina-os-studio">
        <header className="hina-os-studio__header">
          <div>
            <span className="hina-os-kicker">Creator Studio / TrendClip</span>
            <h1 className="hina-os-title">Turn trending videos into review-ready shorts</h1>
            <p className="hina-os-subtitle">
              Discover observable YouTube stories, score explainable highlights, batch-slice in 1080p 16:9 or 9:16
              vertical Shorts, normalize loudness, and export verified manifests.
            </p>
          </div>
          <label className="hina-os-cookie-box">
            <input
              type="checkbox"
              checked={chromeCookies}
              onChange={(e) => setChromeCookies(e.target.checked)}
            />
            <div>
              <strong>Chrome YouTube session</strong>
              <p>Cookie values are read ephemerally by yt-dlp in memory only and are never saved or logged.</p>
            </div>
          </label>
        </header>

        {bridgeLocked && (
          <div className="hina-os-notice" role="status">
            <ShieldCheck size={15} aria-hidden="true" />
            <span>
              Bridge token not detected in browser session. Click <strong>Connect Bridge Token</strong> above with
              your local token to trigger YouTube downloads and FFmpeg jobs.
            </span>
          </div>
        )}

        {errorMsg && (
          <div className="hina-os-alert" role="alert">
            {errorMsg}
          </div>
        )}
        {statusMsg && (
          <div className="hina-os-success" role="status">
            {statusMsg}
          </div>
        )}

        <div className="hina-os-studio__grid">
          <section className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>1. Choose Source &amp; Discover</h2>
              <Search size={15} aria-hidden="true" />
            </header>
            <div className="hina-os-form-row">
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Topic query (e.g. GTA 6, Gojo best moments)"
                className="shell-input hina-os-grow"
                aria-label="TrendClip search query"
              />
              <button
                type="button"
                className="hina-os-primary-btn"
                disabled={busy !== null}
                onClick={handleDiscover}
              >
                <RefreshCw size={14} aria-hidden="true" /> {busy === "discover" ? "Searching..." : "Refresh Stories"}
              </button>
            </div>
            <div className="hina-os-chip-row">
              {["GTA 6", "Gojo best moments", "Cyberpunk Edgerunners"].map((preset) => (
                <button key={preset} type="button" className="hina-os-chip" onClick={() => setQuery(preset)}>
                  {preset}
                </button>
              ))}
            </div>
            {stories.length > 0 && (
              <ul className="hina-os-story-list">
                {stories.map((st) => (
                  <li key={st.video_id}>
                    <button
                      type="button"
                      className={`hina-os-story-btn${selectedUrl === st.url ? " is-selected" : ""}`}
                      onClick={() => setSelectedUrl(st.url)}
                    >
                      <strong>{st.title}</strong>
                      <span>
                        {st.channel} · {st.view_count !== null ? `${st.view_count.toLocaleString()} views` : "Views N/A"} · Score {st.observable_score}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="hina-os-card">
            <header className="hina-os-card__head">
              <h2>2. Reframe, Caption &amp; Batch Slice</h2>
              <Scissors size={15} aria-hidden="true" />
            </header>
            <div className="hina-os-form-grid">
              <label className="hina-os-field">
                <span>Selected YouTube URL (or leave blank to auto-pick top story)</span>
                <input
                  type="url"
                  value={selectedUrl}
                  onChange={(e) => setSelectedUrl(e.target.value)}
                  placeholder="https://www.youtube.com/watch?v=..."
                  className="shell-input"
                />
              </label>
              <label className="hina-os-field">
                <span>Or Local Source MP4 (relative to workspace root)</span>
                <input
                  type="text"
                  value={localPath}
                  onChange={(e) => setLocalPath(e.target.value)}
                  placeholder="e.g. gta6_best_moments/gta6_source.mp4"
                  className="shell-input"
                />
              </label>
              <label className="hina-os-field">
                <span>Output Folder</span>
                <input
                  type="text"
                  value={outputFolder}
                  onChange={(e) => setOutputFolder(e.target.value)}
                  className="shell-input"
                />
              </label>
              <div className="hina-os-form-row">
                <label className="hina-os-field">
                  <span>Clip Count</span>
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={clipCount}
                    onChange={(e) => setClipCount(Number(e.target.value) || 12)}
                    className="shell-input"
                  />
                </label>
                <label className="hina-os-field">
                  <span>Duration (s)</span>
                  <input
                    type="number"
                    min={5}
                    max={60}
                    value={clipDuration}
                    onChange={(e) => setClipDuration(Number(e.target.value) || 20)}
                    className="shell-input"
                  />
                </label>
                <label className="hina-os-field">
                  <span>Aspect Ratio</span>
                  <select
                    value={aspectRatio}
                    onChange={(e) => setAspectRatio(e.target.value as "16:9" | "9:16")}
                    className="shell-input"
                  >
                    <option value="16:9">16:9 Universal 1080p</option>
                    <option value="9:16">9:16 Vertical Shorts</option>
                  </select>
                </label>
              </div>
              <label className="hina-os-check">
                <input
                  type="checkbox"
                  checked={burnCaptions}
                  onChange={(e) => setBurnCaptions(e.target.checked)}
                />
                <span>Burn styled transcript captions + apply -14 LUFS loudness normalization</span>
              </label>
              <button
                type="button"
                className="hina-os-primary-btn"
                disabled={busy !== null}
                onClick={handleRunBatch}
              >
                <Film size={14} aria-hidden="true" /> {busy === "slice" ? "Launching..." : "Generate Clip Pack"}
              </button>
            </div>
          </section>
        </div>

        <section className="hina-os-card">
          <header className="hina-os-card__head">
            <h2>3. Exported Clip Libraries ({projects.length})</h2>
            <Video size={15} aria-hidden="true" />
          </header>
          {activeClipUrl && (
            <div className="hina-os-video-preview">
              <video src={activeClipUrl} controls playsInline className="hina-os-video-el" />
            </div>
          )}
          {projects.length === 0 ? (
            <p className="hina-os-muted">No TrendClip projects found in this workspace yet.</p>
          ) : (
            <div className="hina-os-projects-list">
              {projects.map((proj) => (
                <div key={proj.project} className="hina-os-mini-card">
                  <div className="hina-os-mini-card__row">
                    <strong>{proj.project}</strong>
                    <span>{proj.clip_count} clips</span>
                  </div>
                  <div className="hina-os-chip-row">
                    {proj.clips.slice(0, 8).map((c) => {
                      const url = withTokenUrl(`/v1/trendclip/projects/${encodeURIComponent(proj.project)}/clip/${encodeURIComponent(c.filename)}`);
                      return (
                        <div key={c.filename} className="hina-os-clip-pill">
                          <button type="button" onClick={() => setActiveClipUrl(url)}>
                            ▶ {c.filename}
                          </button>
                          <a href={url} download={c.filename} aria-label={`Download ${c.filename}`}>
                            <Download size={12} aria-hidden="true" />
                          </a>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </OsWorkspaceFrame>
  );
}
