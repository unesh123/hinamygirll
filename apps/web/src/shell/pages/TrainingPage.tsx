import { useState } from "react";
import { AlertTriangle, CheckCircle2, Database, Play, ShieldCheck, Sparkles } from "lucide-react";
import { Badge, Button, Panel, StatTile } from "../../design-system/hud";
import {
  crystallizeLessons,
  gradeAndExportDatasets,
  reviewTrainingCandidate,
  runDeterministicReplay,
  runEvalBenchmarkSuite,
  type EvalScorecard,
  type GradeExportResponse,
  type ReplayReport,
  type TrainingCandidateItem,
  type TrainingSummaryResponse,
} from "../../lib/trainingStudio";
import { PageFrame, ResourceState } from "../ui";
import { useApiJson } from "../useApi";
import styles from "./TrainingPage.module.css";

const DEFAULT_TRACES_SAMPLE = JSON.stringify(
  [
    {
      goal: "Render dark obsidian kinetic promo reel",
      status: "completed",
      verified: true,
      summary: "Validated MotionComposition v2, beat-synced audio (-14.0 LUFS), and verified H264 MP4.",
      steps: [
        { tool: "motion_studio_plan", arguments: { aspect: "9:16" }, status: "completed", verified: true },
        { tool: "motion_studio_render", arguments: { preview: true }, status: "completed", verified: true },
      ],
    },
    {
      goal: "Fix FastAPI dataset exporter schema check",
      status: "completed",
      verified: true,
      summary: "Aligned DatasetExportManifest fields and verified passing pytest assertions.",
      steps: [
        {
          tool: "workspace_run_command",
          arguments: { command: "pytest -q" },
          status: "failed",
          error: "AttributeError on DatasetExportManifest field",
        },
        {
          tool: "workspace_edit_file",
          arguments: { Path: "training_router.py" },
          status: "completed",
          verified: true,
        },
      ],
    },
    {
      goal: "Fix FastAPI dataset exporter schema check",
      status: "failed",
      verified: false,
      summary: "Claimed test pass without running pytest.",
      steps: [{ tool: "workspace_run_command", arguments: {}, status: "failed", error: "pytest failed" }],
    },
  ],
  null,
  2,
);

export default function TrainingPage() {
  const summary = useApiJson<TrainingSummaryResponse>("/api/v1/training/summary");
  const candidates = useApiJson<{ onlineTraining: false; candidates: TrainingCandidateItem[] }>(
    "/api/v1/training/candidates?status=pending_review&limit=20",
  );
  const evalLatest = useApiJson<EvalScorecard>("/api/evals/latest");

  const [tracesJson, setTracesJson] = useState(DEFAULT_TRACES_SAMPLE);
  const [exportMode, setExportMode] = useState<"both" | "sft" | "dpo" | "grpo">("both");
  const [baseModel, setBaseModel] = useState("Qwen/Qwen2.5-7B-Instruct");
  const [minReward, setMinReward] = useState("0.60");
  const [replayReport, setReplayReport] = useState<ReplayReport | null>(null);
  const [exportResult, setExportResult] = useState<GradeExportResponse | null>(null);
  const [crystallizeInfo, setCrystallizeInfo] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<
    "replay" | "eval" | "export" | "crystallize" | "review" | null
  >(null);
  const [actionError, setActionError] = useState<string | null>(null);

  function parseTraces(): Array<Record<string, unknown>> {
    const parsed = JSON.parse(tracesJson || "[]") as unknown;
    if (!Array.isArray(parsed) || parsed.length === 0) {
      throw new Error("Provide a non-empty JSON array of execution traces.");
    }
    return parsed as Array<Record<string, unknown>>;
  }

  async function handleRunReplay() {
    setBusyAction("replay");
    setActionError(null);
    try {
      const rep = await runDeterministicReplay();
      setReplayReport(rep);
      summary.reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to run regression replay.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunEvals() {
    setBusyAction("eval");
    setActionError(null);
    try {
      await runEvalBenchmarkSuite();
      evalLatest.reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to run eval benchmark suite.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleExportAndAudit() {
    setBusyAction("export");
    setActionError(null);
    try {
      const traces = parseTraces();
      const res = await gradeAndExportDatasets({
        traces,
        mode: exportMode,
        min_reward: Number(minReward) || 0.6,
        base_model: baseModel,
        record_run: true,
      });
      setExportResult(res);
      summary.reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to grade and export datasets.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCrystallize() {
    setBusyAction("crystallize");
    setActionError(null);
    try {
      const traces = parseTraces();
      const res = await crystallizeLessons(traces);
      setCrystallizeInfo(
        `Lessons created: ${res.lessons_created}, reinforced: ${res.lessons_reinforced} (${
          res.topics.join(", ") || "none"
        })`,
      );
      summary.reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to crystallize lessons.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCandidateReview(id: string, status: "approved" | "rejected") {
    setBusyAction("review");
    setActionError(null);
    try {
      await reviewTrainingCandidate(id, {
        status,
        quality_score: status === "approved" ? 92 : 20,
      });
      candidates.reload();
      summary.reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to update candidate review.");
    } finally {
      setBusyAction(null);
    }
  }

  const activeRecipeYaml =
    exportResult?.recipes?.sft?.yaml_text ??
    exportResult?.recipes?.dpo?.yaml_text ??
    exportResult?.recipes?.grpo?.yaml_text ??
    summary.data?.runs?.[0]?.recipe?.yaml_text ??
    null;

  return (
    <PageFrame
      title="Training Observatory"
      subtitle="Verified trajectory grading, secret-scrubbed SFT/DPO/GRPO dataset staging, replay verification, and offline LoRA recipes. Live online weight updates remain disabled."
    >
      <ResourceState status={summary.status} error={summary.error} noun="training telemetry" onRetry={summary.reload}>
        {summary.data && (
          <>
            <div className="shell-stats">
              <StatTile
                label="Online Weights"
                value={summary.data.online_weight_update ? "Enabled" : "Offline Only"}
              />
              <StatTile label="Pending Review" value={summary.data.candidate_counts.pending_review} />
              <StatTile label="Approved Rows" value={summary.data.candidate_counts.approved} />
              <StatTile label="Crystallized Lessons" value={summary.data.lessons_count} />
              <StatTile label="Staged Runs" value={summary.data.runs.length} />
              <StatTile
                label="Eval Pass Rate"
                value={evalLatest.data ? `${evalLatest.data.pass_rate}%` : "—"}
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
                title="1. Replay & Evals"
                actions={<Badge tone="accent">Replay Gate</Badge>}
              >
                <div className={styles.stack}>
                  <p className={styles.mutedText}>
                    Verifies deterministic REPAIRS convergence on malformed MotionComposition specs and
                    SelfCritique grounding rejection against fabricated LUFS telemetry.
                  </p>
                  <div className={styles.actionsRow}>
                    <Button
                      variant="primary"
                      onClick={handleRunReplay}
                      disabled={busyAction !== null}
                    >
                      <Play size={14} /> Run Regression Replay
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={handleRunEvals}
                      disabled={busyAction !== null}
                    >
                      <ShieldCheck size={14} /> Run Eval Benchmark Suite
                    </Button>
                  </div>

                  {replayReport && (
                    <div className={styles.metricGrid}>
                      <div>
                        <strong>REPAIRS Convergence</strong>
                        <div>
                          {replayReport.repair_passed}/{replayReport.repair_total} (
                          {replayReport.convergence_rate_pct}%)
                        </div>
                      </div>
                      <div>
                        <strong>SelfCritique Accuracy</strong>
                        <div>
                          {replayReport.critique_passed}/{replayReport.critique_total} (
                          {replayReport.critique_accuracy_pct}%)
                        </div>
                      </div>
                    </div>
                  )}

                  {evalLatest.data && (
                    <div className={styles.metricGrid}>
                      <div>
                        <strong>Eval Cases</strong>
                        <div>
                          {evalLatest.data.passed_cases}/{evalLatest.data.total_cases} (
                          {evalLatest.data.pass_rate}%)
                        </div>
                      </div>
                      <div>
                        <strong>Categories Covered</strong>
                        <div>{Object.keys(evalLatest.data.category_scores).length} domains</div>
                      </div>
                    </div>
                  )}
                </div>
              </Panel>

              <Panel
                title="2. Policy Gate & TRL Export"
                actions={<Badge tone="accent">Offline GPU</Badge>}
              >
                <div className={styles.stack}>
                  <label className={styles.field}>
                    <span className={styles.label}>Execution traces (JSON array — secrets redacted on export)</span>
                    <textarea
                      className={styles.textarea}
                      rows={6}
                      value={tracesJson}
                      onChange={(e) => setTracesJson(e.target.value)}
                    />
                  </label>

                  <div className={styles.controlsRow}>
                    <label className={styles.field}>
                      <span className={styles.label}>Export Format</span>
                      <select
                        className="shell-input"
                        value={exportMode}
                        onChange={(e) =>
                          setExportMode(e.target.value as "both" | "sft" | "dpo" | "grpo")
                        }
                      >
                        <option value="both">SFT ChatML + DPO Pairs</option>
                        <option value="sft">SFT ChatML Only</option>
                        <option value="dpo">DPO Preference Only</option>
                        <option value="grpo">GRPO Group Rewards</option>
                      </select>
                    </label>

                    <label className={styles.field}>
                      <span className={styles.label}>Base Model</span>
                      <select
                        className="shell-input"
                        value={baseModel}
                        onChange={(e) => setBaseModel(e.target.value)}
                      >
                        <option value="Qwen/Qwen2.5-7B-Instruct">Qwen2.5-7B-Instruct</option>
                        <option value="meta-llama/Llama-3.1-8B-Instruct">Llama-3.1-8B-Instruct</option>
                        <option value="mistralai/Mistral-7B-Instruct-v0.3">Mistral-7B-v0.3</option>
                      </select>
                    </label>

                    <label className={styles.field}>
                      <span className={styles.label}>Min Reward Floor</span>
                      <input
                        className="shell-input"
                        value={minReward}
                        onChange={(e) => setMinReward(e.target.value)}
                      />
                    </label>
                  </div>

                  <div className={styles.actionsRow}>
                    <Button
                      variant="primary"
                      onClick={handleExportAndAudit}
                      disabled={busyAction !== null}
                    >
                      <Database size={14} /> Run Policy Audit & Export SFT/DPO
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={handleCrystallize}
                      disabled={busyAction !== null}
                    >
                      <Sparkles size={14} /> Crystallize Lessons
                    </Button>
                  </div>

                  {crystallizeInfo && (
                    <div className="shell-state" data-kind="ok">
                      <CheckCircle2 size={16} aria-hidden="true" />
                      <span>{crystallizeInfo}</span>
                    </div>
                  )}

                  {exportResult && (
                    <div className={styles.list}>
                      {Object.entries(exportResult.manifests).map(([kind, man]) => {
                        const audit = exportResult.audits[kind];
                        return (
                          <div key={kind} className={styles.card}>
                            <div className={styles.cardHeader}>
                              <strong>{kind.toUpperCase()} ({man.format})</strong>
                              <Badge tone={audit?.passed ? "success" : "warning"}>
                                {audit?.passed ? "Policy Passed" : "Policy Blocked"}
                              </Badge>
                            </div>
                            <div className={styles.mutedText}>
                              Exported: {man.exported_count} • Redacted: {man.redacted_count} • Mean
                              reward: {man.mean_reward}
                            </div>
                            <div className={`${styles.mutedText} ${styles.mono}`}>
                              SHA-256: {man.dataset_sha256.slice(0, 24)}…
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </Panel>
            </div>

            <div className={styles.layout}>
              <Panel title="3. Strategy Weights & Compounding Lessons">
                <div className={styles.stack}>
                  <div className={styles.weightsWrap}>
                    {Object.entries(summary.data.improver.strategy_weights).map(([k, w]) => (
                      <Badge key={k} tone="neutral">
                        {k}: {w}
                      </Badge>
                    ))}
                  </div>
                  <div className={styles.list}>
                    {summary.data.recent_lessons.length === 0 ? (
                      <p className={styles.mutedText}>
                        No crystallized lessons stored yet. Click &ldquo;Crystallize Lessons&rdquo; to
                        distill verified failure-to-fix repairs.
                      </p>
                    ) : (
                      summary.data.recent_lessons.slice(0, 6).map((l) => (
                        <div key={l.id} className={styles.card}>
                          <div className={styles.cardHeader}>
                            <strong>{l.topic}</strong>
                            <Badge tone="accent">Hits: {l.hits}</Badge>
                          </div>
                          <div className={styles.mutedText}>Failure: {l.failure_pattern}</div>
                          <div className={styles.mutedText}>Fix: {l.fix_pattern}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </Panel>

              <Panel title="4. Staged Offline Training Registry & Review Queue">
                <div className={styles.stack}>
                  {activeRecipeYaml && (
                    <pre className={styles.codeBlock}>{activeRecipeYaml}</pre>
                  )}

                  {summary.data.runs.length > 0 && (
                    <div className={styles.list}>
                      {summary.data.runs.slice(0, 5).map((run) => (
                        <div key={run.run_id} className={styles.card}>
                          <div className={styles.cardHeader}>
                            <strong className={styles.mono}>{run.run_id}</strong>
                            <Badge tone={run.policy_passed ? "success" : "warning"}>{run.status}</Badge>
                          </div>
                          <div className={styles.mutedText}>
                            {run.mode.toUpperCase()} • {run.example_count} rows • online_weight_update:{" "}
                            {String(run.online_weight_update)}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {candidates.data && candidates.data.candidates.length > 0 ? (
                    <div className={styles.list}>
                      {candidates.data.candidates.slice(0, 5).map((c) => (
                        <div key={c.id} className={styles.card}>
                          <div className={styles.cardHeader}>
                            <strong>{c.candidateType}</strong>
                            <Badge tone="neutral">{c.status}</Badge>
                          </div>
                          <div className={styles.mutedText}>{c.inputText.slice(0, 140)}</div>
                          <div className={styles.actionsRow}>
                            <Button
                              variant="primary"
                              onClick={() => handleCandidateReview(c.id, "approved")}
                              disabled={busyAction !== null}
                            >
                              Approve
                            </Button>
                            <Button
                              variant="secondary"
                              onClick={() => handleCandidateReview(c.id, "rejected")}
                              disabled={busyAction !== null}
                            >
                              Reject
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className={styles.mutedText}>
                      No pending human-review training candidates queued in persistence right now.
                    </p>
                  )}
                </div>
              </Panel>
            </div>
          </>
        )}
      </ResourceState>
    </PageFrame>
  );
}
