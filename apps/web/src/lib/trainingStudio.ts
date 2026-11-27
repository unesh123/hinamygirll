/** Typed HTTP client matching HINA Training, Alignment, Replay & Offline Recipe APIs. */

export interface TrainingCandidateCounts {
  pending_review: number;
  approved: number;
  rejected: number;
  total: number;
}

export interface TrainingLessonRecord {
  id: number;
  topic: string;
  failure_pattern: string;
  fix_pattern: string;
  hits: number;
  last_used_at: number;
}

export interface TrainingRunRecord {
  run_id: string;
  mode: "sft" | "dpo" | "grpo" | string;
  dataset_path: string;
  dataset_sha256: string;
  example_count: number;
  policy_passed: boolean;
  status: string;
  online_weight_update: false;
  recipe: Record<string, unknown> & { yaml_text?: string };
  notes: string;
  created_at: number;
}

export interface SelfImproverSummary {
  total_tasks: number;
  success_rate: number;
  strategy_weights: Record<string, number>;
  best_strategies: Array<{ strategy: string; weight: number }>;
  recent_lessons: Array<Record<string, unknown>>;
}

export interface TrainingSummaryResponse {
  onlineTraining: false;
  online_weight_update: false;
  requires_manual_gpu_launch: boolean;
  candidate_counts: TrainingCandidateCounts;
  lessons_count: number;
  recent_lessons: TrainingLessonRecord[];
  improver: SelfImproverSummary;
  runs: TrainingRunRecord[];
  verification_checks: Record<string, Record<string, { passed: boolean; detail: string }>>;
}

export interface TrainingCandidateItem {
  id: string;
  conversationId: string;
  candidateType: string;
  inputText: string;
  outputText: string;
  status: string;
  qualityScore: number | null;
  createdAt: string | null;
}

export interface DatasetExportManifest {
  format: "sft_chatml" | "dpo_pairs" | "grpo_groups";
  out_path: string;
  exported_count: number;
  redacted_count: number;
  deduped_count: number;
  skipped_count: number;
  mean_reward: number;
  dataset_sha256: string;
  created_at: string;
}

export interface PolicyAuditResult {
  dataset_path: string;
  passed: boolean;
  total_examples: number;
  violation_count: number;
  violations: Array<{ line: number; reason: string }>;
  domain_counts: Record<string, number>;
  duplicate_rows: number;
  detail?: string;
}

export interface GradeExportResponse {
  onlineTraining: false;
  online_weight_update: false;
  requires_manual_gpu_launch: boolean;
  traces_graded: number;
  curriculum: {
    total_traces: number;
    difficulty_counts: Record<string, number>;
    domain_counts: Record<string, number>;
  };
  manifests: Record<string, DatasetExportManifest>;
  audits: Record<string, PolicyAuditResult>;
  recipes: Record<string, Record<string, unknown> & { yaml_text?: string }>;
  recorded_runs: TrainingRunRecord[];
}

export interface ReplayReport {
  repair_total: number;
  repair_passed: number;
  convergence_rate_pct: number;
  critique_total: number;
  critique_passed: number;
  critique_accuracy_pct: number;
  repair_results: Array<{ case_id: string; passed: boolean; error?: string }>;
  critique_results: Array<{
    case_id: string;
    passed: boolean;
    expected_passed: boolean;
    actual_passed: boolean;
    grounding_score: number;
  }>;
}

export interface EvalScorecard {
  total_cases: number;
  passed_cases: number;
  overall_score: number;
  pass_rate: number;
  category_scores: Record<string, number>;
  duration_ms: number;
  timestamp: string;
}

async function postJson<T>(url: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const parsed = (await res.json()) as { detail?: string; error?: string };
      detail = parsed.detail || parsed.error || detail;
    } catch {
      // keep status message
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function runDeterministicReplay(signal?: AbortSignal): Promise<ReplayReport> {
  return postJson<ReplayReport>("/api/v1/training/replay", {}, signal);
}

export function runEvalBenchmarkSuite(signal?: AbortSignal): Promise<EvalScorecard> {
  return postJson<EvalScorecard>("/api/evals/run", {}, signal);
}

export function gradeAndExportDatasets(
  payload: {
    traces: Array<Record<string, unknown>>;
    mode?: "sft" | "dpo" | "grpo" | "both";
    min_reward?: number;
    min_margin?: number;
    base_model?: string;
    record_run?: boolean;
  },
  signal?: AbortSignal,
): Promise<GradeExportResponse> {
  return postJson<GradeExportResponse>("/api/v1/training/grade-and-export", payload, signal);
}

export function crystallizeLessons(
  traces: Array<Record<string, unknown>>,
  signal?: AbortSignal,
): Promise<{ onlineTraining: false; lessons_created: number; lessons_reinforced: number; topics: string[] }> {
  return postJson("/api/v1/training/lessons/crystallize", { traces }, signal);
}

export function reviewTrainingCandidate(
  candidateId: string,
  payload: { status: "approved" | "rejected" | "pending_review"; quality_score?: number; user_id?: string },
  signal?: AbortSignal,
): Promise<{ onlineTraining: false; candidate: { id: string; status: string; qualityScore: number | null } }> {
  return postJson(`/api/v1/training/candidates/${encodeURIComponent(candidateId)}/review`, payload, signal);
}
