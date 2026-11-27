import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import TrainingPage from "./TrainingPage";

const SUMMARY = {
  onlineTraining: false,
  online_weight_update: false,
  requires_manual_gpu_launch: true,
  candidate_counts: { pending_review: 1, approved: 3, rejected: 0, total: 4 },
  lessons_count: 1,
  recent_lessons: [
    {
      id: 1,
      topic: "coding_repair:workspace_run_command",
      failure_pattern: "Missing schema field",
      fix_pattern: "Use exported_count and verify with pytest",
      hits: 2,
      last_used_at: 1700000000,
    },
  ],
  improver: {
    total_tasks: 5,
    success_rate: 1.0,
    strategy_weights: { motion_v2: 1.12, code_repair: 1.0 },
    best_strategies: [{ strategy: "motion_v2", weight: 1.12 }],
    recent_lessons: [],
  },
  runs: [],
  verification_checks: {},
};

describe("TrainingPage", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/training/summary")) {
          return { ok: true, status: 200, json: async () => SUMMARY } as Response;
        }
        if (url.includes("/api/v1/training/candidates?")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              onlineTraining: false,
              candidates: [
                {
                  id: "cand-1",
                  conversationId: "conv-1",
                  candidateType: "sft_verified",
                  inputText: "Render neon titanium promo",
                  outputText: "Verified 1080x1920 MP4",
                  status: "pending_review",
                  qualityScore: 88,
                  createdAt: null,
                },
              ],
            }),
          } as Response;
        }
        if (url.endsWith("/api/evals/latest")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              total_cases: 15,
              passed_cases: 15,
              overall_score: 100,
              pass_rate: 100,
              category_scores: { safety_guardrails: 100 },
              duration_ms: 12,
              timestamp: "2026-11-28T00:00:00Z",
            }),
          } as Response;
        }
        if (url.endsWith("/api/v1/training/replay")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              repair_total: 2,
              repair_passed: 2,
              convergence_rate_pct: 100,
              critique_total: 2,
              critique_passed: 2,
              critique_accuracy_pct: 100,
              repair_results: [],
              critique_results: [],
            }),
          } as Response;
        }
        if (url.endsWith("/api/v1/training/grade-and-export")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              onlineTraining: false,
              online_weight_update: false,
              requires_manual_gpu_launch: true,
              traces_graded: 3,
              curriculum: { total_traces: 3, difficulty_counts: { easy: 1, medium: 2 }, domain_counts: { motion_studio: 1 } },
              manifests: {
                sft: {
                  format: "sft_chatml",
                  out_path: "/tmp/sft.jsonl",
                  exported_count: 2,
                  redacted_count: 0,
                  deduped_count: 0,
                  skipped_count: 1,
                  mean_reward: 0.9,
                  dataset_sha256: "abcdef1234567890abcdef1234567890",
                  created_at: "2026-11-28T00:00:00Z",
                },
              },
              audits: {
                sft: {
                  dataset_path: "/tmp/sft.jsonl",
                  passed: true,
                  total_examples: 2,
                  violation_count: 0,
                  violations: [],
                  domain_counts: { motion_studio: 1, coding_repair: 1 },
                  duplicate_rows: 0,
                },
              },
              recipes: { sft: { yaml_text: "online_weight_update: false\ntrainer: trl.SFTTrainer\n" } },
              recorded_runs: [],
            }),
          } as Response;
        }
        return { ok: true, status: 200, json: async () => ({ onlineTraining: false }) } as Response;
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders summary tiles, runs replay, and audits/exports SFT datasets", async () => {
    render(<TrainingPage />);

    expect(await screen.findByText("Offline Only")).toBeInTheDocument();
    expect(screen.getByText("coding_repair:workspace_run_command")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /run regression replay/i }));
    await waitFor(() => expect(screen.getByText("REPAIRS Convergence")).toBeInTheDocument());

    await userEvent.click(screen.getByRole("button", { name: /run policy audit & export/i }));
    await waitFor(() => expect(screen.getByText("Policy Passed")).toBeInTheDocument());
    expect(screen.getByText(/trainer: trl\.SFTTrainer/)).toBeInTheDocument();
  });
});
