import { useState, useEffect, useMemo, useRef } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Loader2, CheckCircle2, XCircle, StopCircle, Sparkles, Wrench, Globe, Film } from "lucide-react";
import { ActivityFeedV2 } from "./ActivityFeedV2";

export interface ActivityStep {
  id: string;
  toolName?: string;
  title: string;
  status: "pending" | "running" | "completed" | "failed" | "cancelled";
  message?: string;
  stepNumber?: number;
  totalSteps?: number;
}

export interface RenderProgressInfo {
  shot: string;
  pct: number;
  thumb?: string;
  toolName?: string;
}

export interface AgentActivityCardProps {
  isActive: boolean;
  steps: ActivityStep[];
  runId?: string;
  currentAction?: string;
  renderProgress?: RenderProgressInfo | null;
  onCancel?: () => void;
  onResume?: () => void;
  onConfirm?: () => void;
  onReject?: () => void;
  onRecover?: () => void;
}

export function AgentActivityCard({
  isActive,
  steps,
  runId,
  currentAction = "Thinking & Planning...",
  renderProgress = null,
  onCancel,
  onResume,
  onConfirm,
  onReject,
  onRecover,
}: AgentActivityCardProps) {
  const [elapsedMs, setElapsedMs] = useState(0);
  const startedAtRef = useRef<number | null>(null);

  // Wall clock, not tick accumulation: browsers throttle timers in hidden tabs,
  // so a counted interval under-reports the very runs worth measuring.
  useEffect(() => {
    if (!isActive) {
      if (startedAtRef.current !== null) {
        setElapsedMs(Math.max(0, Date.now() - startedAtRef.current));
        startedAtRef.current = null;
      }
      return;
    }
    startedAtRef.current = Date.now();
    setElapsedMs(0);
    const interval = setInterval(() => {
      setElapsedMs(Math.max(0, Date.now() - (startedAtRef.current ?? Date.now())));
    }, 100);
    return () => clearInterval(interval);
  }, [isActive, runId]);

  // Keep the pre-flight state honest: until the server emits steps we show an
  // indeterminate stage instead of inventing completed work or fake percentages.
  const effectiveSteps: ActivityStep[] = useMemo(() => {
    if (steps.length > 0) return steps;
    if (!isActive) return [];
    return [
      {
        id: "awaiting-live-progress",
        title: "Waiting for live execution updates",
        status: "running",
        message: "The runner has started; progress will appear as each tool reports",
        stepNumber: 1,
        totalSteps: 1,
      },
    ];
  }, [steps, isActive]);

  // If inactive and no steps, do not render
  if (!isActive && steps.length === 0) return null;

  const currentStep = effectiveSteps[effectiveSteps.length - 1];
  const hasFailed = effectiveSteps.some((step) => step.status === "failed");
  const hasPendingApproval = effectiveSteps.some((step) => step.status === "pending");
  const hasCancelled = effectiveSteps.some((step) => step.status === "cancelled");
  const stepNumber = currentStep?.stepNumber || effectiveSteps.length || 1;
  const totalSteps = currentStep?.totalSteps || Math.max(stepNumber, 2);

  const completedCount = effectiveSteps.filter((s) => s.status === "completed").length;
  const progressPercent = Math.min(
    100,
    Math.max(
      8,
      effectiveSteps.length > 0
        ? Math.round((completedCount / effectiveSteps.length) * 100) + (isActive ? 15 : 0)
        : 25
    )
  );

  return (
    <motion.div
      data-testid="agent-activity-card"
      className="hina-glass hina-gradient-border"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      style={{
        position: "relative",
        overflow: "hidden",
        background: "var(--bg-glass, rgba(14, 17, 26, 0.82))",
        border: "1px solid var(--border-subtle, rgba(184, 242, 255, 0.22))",
        borderRadius: 16,
        padding: "11px 14px",
        marginBottom: 12,
        boxShadow: isActive
          ? "0 12px 32px -8px rgba(139, 123, 255, 0.22)"
          : "0 4px 16px -4px rgba(0, 0, 0, 0.1)",
        transition: "box-shadow 0.3s cubic-bezier(0.16, 1, 0.3, 1)",
      }}
    >
      {/* Dynamic top progress glow bar */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          height: 3,
          width: isActive ? `${progressPercent}%` : "100%",
          background: isActive
            ? "linear-gradient(90deg, #6366f1, #a855f7, #ec4899)"
            : "linear-gradient(90deg, #10b981, #059669)",
          transition: "width 0.4s ease",
          boxShadow: isActive ? "0 0 8px rgba(168, 85, 247, 0.6)" : "none",
        }}
      />

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              width: 24,
              height: 24,
              borderRadius: "50%",
              background: isActive
                ? "linear-gradient(135deg, rgba(99, 102, 241, 0.2), rgba(236, 72, 153, 0.2))"
                : "rgba(16, 185, 129, 0.15)",
              color: isActive ? "#6366f1" : "#10b981",
              boxShadow: isActive ? "0 0 10px rgba(99, 102, 241, 0.3)" : "none",
            }}
          >
            {isActive ? (
              <Loader2 size={13} className="animate-spin" style={{ animationDuration: "0.9s" }} />
            ) : (
              <CheckCircle2 size={14} />
            )}
          </span>
          <div>
            <div
              style={{
                fontSize: 12,
                fontWeight: 700,
                letterSpacing: "-0.01em",
                color: "var(--text-primary, #0f172a)",
                display: "flex",
                alignItems: "center",
                gap: 6,
              }}
            >
        <span>{isActive ? "HINAA Active Execution" : hasFailed ? "Execution Failed" : hasCancelled ? "Execution Stopped" : "Execution Completed"}</span>
              {isActive && (
                <span
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 4,
                    fontSize: 9,
                    fontWeight: 700,
                    textTransform: "uppercase",
                    letterSpacing: "0.05em",
                    padding: "1px 7px",
                    borderRadius: 10,
                    background: "rgba(184, 242, 255, 0.14)",
                    color: "var(--accent-primary, #7c6bc4)",
                  }}
                >
                  <Sparkles size={9} />
                  <span className="thinking-shimmer-text">Live</span>
                </span>
              )}
            </div>
            <div style={{ fontSize: 10, fontWeight: 500, color: "var(--text-muted, #64748b)" }}>
              Step {stepNumber} of {totalSteps} • {(elapsedMs / 1000).toFixed(1)}s elapsed
            </div>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
        {hasPendingApproval && onConfirm && (
          <button
            type="button"
            data-testid="confirm-activity-btn"
            onClick={onConfirm}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              background: "rgba(16, 185, 129, 0.1)",
              border: "1px solid rgba(16, 185, 129, 0.3)",
              borderRadius: 6,
              padding: "4px 9px",
              fontSize: 11,
              fontWeight: 600,
              color: "#059669",
              cursor: "pointer",
            }}
          >
            Approve
          </button>
        )}
        {hasPendingApproval && onReject && (
          <button
            type="button"
            data-testid="reject-activity-btn"
            onClick={onReject}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              background: "rgba(239, 68, 68, 0.08)",
              border: "1px solid rgba(239, 68, 68, 0.25)",
              borderRadius: 6,
              padding: "4px 9px",
              fontSize: 11,
              fontWeight: 600,
              color: "#dc2626",
              cursor: "pointer",
            }}
          >
            Reject
          </button>
        )}
        {!isActive && hasFailed && onRecover && (
          <button
            type="button"
            data-testid="recover-activity-btn"
            onClick={onRecover}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              background: "rgba(245, 158, 11, 0.1)",
              border: "1px solid rgba(245, 158, 11, 0.28)",
              borderRadius: 6,
              padding: "4px 9px",
              fontSize: 11,
              fontWeight: 600,
              color: "#b45309",
              cursor: "pointer",
            }}
          >
            Recover
          </button>
        )}
        {isActive && onCancel && (
          <button
            type="button"
            data-testid="cancel-activity-btn"
            onClick={onCancel}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              background: "rgba(239, 68, 68, 0.08)",
              border: "1px solid rgba(239, 68, 68, 0.25)",
              borderRadius: 6,
              padding: "4px 9px",
              fontSize: 11,
              fontWeight: 600,
              color: "#dc2626",
              cursor: "pointer",
              transition: "all 0.15s ease",
            }}
          >
            <StopCircle size={12} />
            <span>Cancel</span>
          </button>
        )}
        </div>
      </div>

      {/* Step items with status icons and clean styling. The list is the live
       * region, not the header: the header carries an elapsed timer that ticks
       * every 100ms, so announcing it would drown out the step changes. */}
      <div
        data-tool-activity="true"
        role="status"
        aria-live="polite"
        style={{ marginTop: 6 }}
      >
        {steps.length > 1 ? (
          <ActivityFeedV2 steps={steps} orientation="stacked" />
        ) : (
        <AnimatePresence initial={false}>
        <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
        {effectiveSteps.map((st) => {
          const isDone = st.status === "completed";
          const isFail = st.status === "failed";
          const isCancelled = st.status === "cancelled";
          const isPending = st.status === "pending";
          const isRunning = st.status === "running";
          return (
            <motion.div
              key={st.id}
              data-testid={`activity-step-${st.id}`}
              layout
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.22 }}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                fontSize: 11.5,
                padding: "4px 6px",
                borderRadius: 8,
                background: isRunning ? "rgba(139, 123, 255, 0.08)" : "transparent",
                color: isDone
                  ? "var(--status-ok, #10b981)"
                  : isFail
                    ? "var(--status-err, #ef4444)"
                    : isCancelled
                      ? "var(--text-muted, #64748b)"
                      : "var(--text-primary, inherit)",
              }}
            >
              {isDone ? (
                <CheckCircle2 size={13} style={{ color: "var(--status-ok, #10b981)", flexShrink: 0 }} />
              ) : isFail ? (
                <XCircle size={13} style={{ color: "var(--status-err, #ef4444)", flexShrink: 0 }} />
              ) : isCancelled ? (
                <StopCircle size={13} style={{ color: "var(--text-muted, #64748b)", flexShrink: 0 }} />
              ) : isPending ? (
                <Wrench size={13} style={{ color: "var(--accent-secondary, #a855f7)", flexShrink: 0 }} />
              ) : st.id.includes("search") || st.title.toLowerCase().includes("search") ? (
                <Globe
                  size={13}
                  className="animate-spin"
                  style={{ color: "#38bdf8", flexShrink: 0, animationDuration: "2.5s" }}
                />
              ) : (
                <span className="relative flex h-2.5 w-2.5 flex-shrink-0" aria-hidden="true">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full opacity-65" style={{ background: "var(--accent-primary, #6366f1)" }} />
                  <span className="relative inline-flex rounded-full h-2.5 w-2.5" style={{ background: "var(--accent-ice, #6366f1)" }} />
                </span>
              )}
              <span style={{ fontWeight: isDone ? 600 : 700 }}>{st.title}</span>
              {st.message && (
                <span
                  style={{
                    color: isDone ? "var(--status-ok, #10b981)" : isFail ? "var(--status-err, #ef4444)" : "var(--text-muted, #64748b)",
                    fontSize: 10.5,
                    fontWeight: 500,
                    marginLeft: "auto",
                    maxWidth: "46%",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  — {st.message}
                </span>
              )}
            </motion.div>
          );
        })}
        </div>
        </AnimatePresence>
        )}
      </div>

      {renderProgress && (
        <motion.div
          data-testid="render-progress-card"
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          style={{
            marginTop: 8,
            borderRadius: 10,
            overflow: "hidden",
            border: "1px solid var(--border-subtle, rgba(184, 242, 255, 0.16))",
            background: "rgba(184, 242, 255, 0.04)",
          }}
        >
          {renderProgress.thumb && (
            <img
              src={renderProgress.thumb}
              alt={renderProgress.shot}
              style={{ width: "100%", maxHeight: 140, objectFit: "cover", opacity: 0.88, display: "block" }}
            />
          )}
          <div style={{ padding: "7px 10px", display: "flex", alignItems: "center", gap: 10, fontSize: 11.5 }}>
            <Film size={13} style={{ color: "var(--accent-primary, #8b7bff)", flexShrink: 0 }} />
            <span style={{ fontWeight: 600, color: "var(--text-primary, inherit)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              Rendering {renderProgress.shot}
            </span>
            <div style={{ flex: 1, height: 5, borderRadius: 999, background: "rgba(148, 163, 184, 0.18)", overflow: "hidden" }}>
              <div
                style={{
                  height: "100%",
                  width: `${Math.round(Math.max(0, Math.min(1, renderProgress.pct)) * 100)}%`,
                  background: "linear-gradient(90deg, var(--accent-ice, #b8f2ff), var(--accent-secondary, #8b7bff))",
                  transition: "width 0.3s ease-out",
                }}
              />
            </div>
            <span style={{ fontVariantNumeric: "tabular-nums", fontWeight: 700, color: "var(--text-muted, #94a3b8)" }}>
              {Math.round(Math.max(0, Math.min(1, renderProgress.pct)) * 100)}%
            </span>
          </div>
        </motion.div>
      )}
    </motion.div>
  );
}
