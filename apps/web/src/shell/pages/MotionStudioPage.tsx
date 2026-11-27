import { useState } from "react";
import { AlertTriangle, CheckCircle2, Film, Play, Sparkles, Wrench } from "lucide-react";
import { Badge, Button, Panel, StatTile } from "../../design-system/hud";
import {
  planMotionBrief,
  renderMotionComposition,
  validateMotionComposition,
  type AspectRatioKey,
  type MotionPlanResponse,
  type MotionRenderResponse,
  type MotionStudioCapabilities,
  type MotionValidateResponse,
  type MotionVaultResponse,
} from "../../lib/motionStudio";
import { useReducedMotionPreference } from "../../shared/useReducedMotion";
import { PageFrame, ResourceState } from "../ui";
import { useApiJson } from "../useApi";
import styles from "./MotionStudioPage.module.css";

const DEFAULT_BRIEF =
  "Scene 1: SORA DROP; Scene 2: KATANA PRECISION; Scene 3: LOCAL STUDIO 6s";

export default function MotionStudioPage() {
  const reducedMotion = useReducedMotionPreference();
  const caps = useApiJson<MotionStudioCapabilities>("/api/v1/motion-studio/capabilities");
  const vault = useApiJson<MotionVaultResponse>("/api/v1/motion-studio/vault");

  const [title, setTitle] = useState("SORA Motion Reel");
  const [brief, setBrief] = useState(DEFAULT_BRIEF);
  const [aspect, setAspect] = useState<AspectRatioKey>("9:16");
  const [palette, setPalette] = useState("obsidian");
  const [audioPreset, setAudioPreset] = useState("kinetic_pulse");
  const [normalizeAudio, setNormalizeAudio] = useState(true);
  const [previewMode, setPreviewMode] = useState(true);
  const [compositionText, setCompositionText] = useState("");
  const [planResult, setPlanResult] = useState<MotionPlanResponse | null>(null);
  const [validationResult, setValidationResult] = useState<MotionValidateResponse | null>(null);
  const [renderResult, setRenderResult] = useState<MotionRenderResponse | null>(null);
  const [busyAction, setBusyAction] = useState<"plan" | "validate" | "render" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const dims = caps.data?.aspects?.[aspect] ?? { width: 1080, height: 1920 };

  async function handlePlan() {
    setBusyAction("plan");
    setActionError(null);
    try {
      const res = await planMotionBrief({ brief, aspect, palette, fps: 30 });
      setPlanResult(res);
      setCompositionText(JSON.stringify(res.composition, null, 2));
      setValidationResult({
        valid: true,
        repaired: false,
        warnings: res.warnings,
        composition: res.composition,
      });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to plan scenes.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleValidate(autoRepair: boolean) {
    setBusyAction("validate");
    setActionError(null);
    try {
      const parsed = JSON.parse(compositionText || "{}") as Record<string, unknown>;
      const res = await validateMotionComposition({
        composition_json: parsed,
        width: dims.width,
        height: dims.height,
        auto_repair: autoRepair,
      });
      setValidationResult(res);
      if (res.composition && res.repaired) {
        setCompositionText(JSON.stringify(res.composition, null, 2));
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Invalid JSON composition.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRender() {
    setBusyAction("render");
    setActionError(null);
    try {
      let parsedComp: Record<string, unknown> | undefined;
      if (compositionText.trim()) {
        parsedComp = JSON.parse(compositionText) as Record<string, unknown>;
      }
      const res = await renderMotionComposition({
        title,
        composition_json: parsedComp,
        creative_brief: parsedComp ? undefined : brief,
        aspect,
        palette,
        fps: 30,
        preview: previewMode,
        audio_preset: audioPreset,
        normalize_audio: normalizeAudio,
      });
      setRenderResult(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Render failed.");
    } finally {
      setBusyAction(null);
    }
  }

  const receipt = renderResult?.receipt ?? null;

  return (
    <PageFrame
      title="Motion Studio"
      subtitle="Deterministic local Chromium + FFmpeg composition studio with verified loudnorm & ffprobe receipts."
    >
      <ResourceState status={caps.status} error={caps.error} noun="motion studio capabilities" onRetry={caps.reload}>
        {caps.data && (
          <>
            <div className="shell-stats">
              <StatTile label="Schema cap (v2)" value={`${caps.data.limits.v2_max_duration_s}s`} />
              <StatTile label="Easings" value={caps.data.easings.length} />
              <StatTile label="Text motions" value={caps.data.motions.length} />
              <StatTile label="Palettes" value={caps.data.palettes.length} />
              <StatTile
                label="Vault roots"
                value={vault.data ? vault.data.roots_configured.length : 0}
              />
            </div>

            {actionError && (
              <div className="shell-state" data-kind="error" role="alert">
                <AlertTriangle size={16} aria-hidden="true" />
                <span>{actionError}</span>
              </div>
            )}

            <div className={styles.layout}>
              <Panel
                title="1. Creative Brief & Timeline Compiler"
                actions={
                  <Badge tone="accent">
                    {dims.width}×{dims.height}
                  </Badge>
                }
              >
                <div className={styles.stack}>
                  <label className={styles.field}>
                    <span className={styles.label}>Render title</span>
                    <input
                      className="shell-input"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="SORA Launch Reel"
                    />
                  </label>

                  <label className={styles.field}>
                    <span className={styles.label}>Scene brief (optional duration hint e.g. 6s, 12s)</span>
                    <textarea
                      className={styles.textarea}
                      rows={3}
                      value={brief}
                      onChange={(e) => setBrief(e.target.value)}
                    />
                  </label>

                  <div className={styles.controlsRow}>
                    <label className={styles.field}>
                      <span className={styles.label}>Aspect ratio</span>
                      <select
                        className="shell-input"
                        value={aspect}
                        onChange={(e) => setAspect(e.target.value as AspectRatioKey)}
                      >
                        <option value="9:16">9:16 Vertical (1080×1920)</option>
                        <option value="16:9">16:9 Widescreen (1920×1080)</option>
                        <option value="1:1">1:1 Square (1080×1080)</option>
                      </select>
                    </label>

                    <label className={styles.field}>
                      <span className={styles.label}>Palette</span>
                      <select
                        className="shell-input"
                        value={palette}
                        onChange={(e) => setPalette(e.target.value)}
                      >
                        {caps.data.palettes.map((p) => (
                          <option key={p.name} value={p.name}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className={styles.field}>
                      <span className={styles.label}>Audio synthesizer</span>
                      <select
                        className="shell-input"
                        value={audioPreset}
                        onChange={(e) => setAudioPreset(e.target.value)}
                      >
                        <option value="kinetic_pulse">kinetic_pulse (120 BPM)</option>
                        <option value="cyber_bass">cyber_bass (128 BPM)</option>
                        <option value="minimal_clean">minimal_clean (90 BPM)</option>
                        <option value="none">none (silent stream)</option>
                      </select>
                    </label>
                  </div>

                  <div className={styles.checksRow}>
                    <label className={styles.checkLabel}>
                      <input
                        type="checkbox"
                        checked={previewMode}
                        onChange={(e) => setPreviewMode(e.target.checked)}
                      />
                      Fast 480p preview encode
                    </label>
                    <label className={styles.checkLabel}>
                      <input
                        type="checkbox"
                        checked={normalizeAudio}
                        onChange={(e) => setNormalizeAudio(e.target.checked)}
                      />
                      Normalize audio (-14 LUFS)
                    </label>
                  </div>

                  <div className={styles.actionsRow}>
                    <Button variant="secondary" disabled={busyAction !== null} onClick={handlePlan}>
                      <Sparkles size={14} aria-hidden="true" />
                      {busyAction === "plan" ? "Planning…" : "Plan v2 Scenes"}
                    </Button>
                    <Button variant="primary" disabled={busyAction !== null} onClick={handleRender}>
                      <Film size={14} aria-hidden="true" />
                      {busyAction === "render" ? "Rendering MP4…" : "Render MP4"}
                    </Button>
                  </div>
                </div>
              </Panel>

              <Panel
                title="2. Scene Graph JSON & Safe-Zone Linter"
                actions={
                  validationResult && (
                    <Badge tone={validationResult.valid ? "success" : "danger"}>
                      {validationResult.valid ? "Schema Valid" : "Needs Fix"}
                    </Badge>
                  )
                }
              >
                <div className={styles.stack}>
                  <textarea
                    aria-label="MotionComposition JSON"
                    className={`${styles.textarea} ${styles.codeArea}`}
                    rows={10}
                    value={compositionText}
                    onChange={(e) => setCompositionText(e.target.value)}
                    placeholder='Click "Plan v2 Scenes" or paste a MotionComposition v1/v2 JSON spec…'
                  />

                  <div className={styles.actionsRow}>
                    <Button
                      variant="secondary"
                      disabled={busyAction !== null || !compositionText.trim()}
                      onClick={() => handleValidate(false)}
                    >
                      Validate Schema
                    </Button>
                    <Button
                      variant="ghost"
                      disabled={busyAction !== null || !compositionText.trim()}
                      onClick={() => handleValidate(true)}
                    >
                      <Wrench size={14} aria-hidden="true" />
                      Auto-Repair
                    </Button>
                  </div>

                  {validationResult?.warnings && validationResult.warnings.length > 0 && (
                    <ul className="shell-list" aria-label="Safe zone warnings">
                      {validationResult.warnings.map((w) => (
                        <li key={w} className="shell-card">
                          <span className="shell-card__meta">{w}</span>
                        </li>
                      ))}
                    </ul>
                  )}

                  {validationResult && !validationResult.valid && validationResult.errors && (
                    <ul className="shell-list" aria-label="Validation errors">
                      {validationResult.errors.map((err, i) => (
                        <li key={i} className="shell-card">
                          <span className="shell-card__meta">{String(err.msg || "Validation error")}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </Panel>
            </div>

            <div className={styles.layout}>
              <Panel
                title="3. Live HTML5 Canvas Preview"
                actions={
                  planResult && (
                    <Badge tone="neutral">
                      {reducedMotion ? "Reduced motion" : "Interactive"}
                    </Badge>
                  )
                }
              >
                {planResult ? (
                  <div className={styles.previewWrap}>
                    <iframe
                      title="HINA Motion Studio Preview"
                      sandbox="allow-scripts"
                      srcDoc={planResult.preview_html}
                      className={styles.previewFrame}
                    />
                    <p className="shell-card__meta">
                      <Play size={12} aria-hidden="true" /> Palette: {planResult.meta.palette} · Seed:{" "}
                      {planResult.meta.atmosphere_seed}
                    </p>
                  </div>
                ) : (
                  <p className="shell-state" data-kind="empty">
                    Plan a composition to inspect its frame-clocked HTML5 Canvas preview here.
                  </p>
                )}
              </Panel>

              <Panel
                title="4. Verified FFprobe Render Receipt"
                actions={
                  receipt && (
                    <Badge tone={receipt.ffprobe_verified ? "success" : "warning"}>
                      <CheckCircle2 size={12} aria-hidden="true" />{" "}
                      {receipt.ffprobe_verified ? "ffprobe verified" : "pending verify"}
                    </Badge>
                  )
                }
              >
                {renderResult && receipt ? (
                  <div className={styles.stack}>
                    <p className={styles.summaryText}>{renderResult.summary}</p>
                    <video
                      controls
                      preload="metadata"
                      src={renderResult.download_url}
                      className={styles.videoPlayer}
                    />
                    <div className={styles.receiptGrid}>
                      <div>
                        <span className={styles.label}>Resolution</span>
                        <div>
                          {receipt.width}×{receipt.height} @ {receipt.fps} fps
                        </div>
                      </div>
                      <div>
                        <span className={styles.label}>Size</span>
                        <div>{receipt.size_bytes.toLocaleString()} bytes</div>
                      </div>
                      <div>
                        <span className={styles.label}>Audio</span>
                        <div>
                          {receipt.audio?.codec
                            ? `${receipt.audio.codec.toUpperCase()} ${receipt.audio.channels}ch${
                                receipt.audio.loudness
                                  ? ` (${receipt.audio.loudness.integrated_lufs} LUFS)`
                                  : ""
                              }`
                            : "None"}
                        </div>
                      </div>
                      <div>
                        <span className={styles.label}>SHA-256</span>
                        <div className={styles.mono}>{receipt.sha256.slice(0, 16)}…</div>
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="shell-state" data-kind="empty">
                    No MP4 rendered yet in this session. Render receipts appear only after FFmpeg & ffprobe pass.
                  </p>
                )}
              </Panel>
            </div>

            <Panel title="Local Stock Vault (Opt-In Only)">
              <ResourceState status={vault.status} error={vault.error} noun="stock vault" onRetry={vault.reload}>
                {vault.data && (
                  <div className={styles.stack}>
                    <p className="shell-card__meta">
                      {vault.data.roots_configured.length === 0
                        ? vault.data.note
                        : `Configured roots: ${vault.data.roots_configured.join(", ")} (${vault.data.indexed_count} assets)`}
                    </p>
                    {vault.data.assets.length > 0 && (
                      <ul className="shell-grid">
                        {vault.data.assets.map((a) => (
                          <li key={a.asset_id} className="shell-card">
                            <strong>{a.filename}</strong>
                            <span className="shell-card__meta">
                              {a.media_type} · {a.orientation} · {Math.round(a.size_bytes / 1024)} KB
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </ResourceState>
            </Panel>
          </>
        )}
      </ResourceState>
    </PageFrame>
  );
}
