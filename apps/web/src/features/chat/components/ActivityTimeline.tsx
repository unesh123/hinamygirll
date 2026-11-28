import React, { useState, useEffect, useRef } from "react";
import {
  Terminal,
  FileCode,
  FileText,
  FilePenLine,
  Folder,
  Search,
  Monitor,
  Globe,
  Film,
  CheckCircle2,
  AlertCircle,
  Clock,
  ChevronDown,
  ChevronRight,
  Copy,
  Check,
  ExternalLink,
  Loader2,
  Wrench,
  Maximize2,
  Minimize2,
  ShieldAlert,
} from "lucide-react";
import { HopliteToolReceiptCard } from "./HopliteToolReceiptCard";

export interface TimelineApprovalRequest {
  challengeId: string;
  toolName: string;
  parameters: Record<string, any>;
  riskLevel: "DANGEROUS" | "CONFIRM" | "SAFE" | "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  explanation: string;
  countdownSeconds?: number;
  untrustedContentWarning?: boolean;
  expiresAt?: number;
}

export interface TimelineStep {
  id: string;
  toolName: string;
  title?: string;
  verb?: string;
  target?: string;
  meta?: string;
  thought?: string;
  model?: string;
  status: "pending" | "running" | "completed" | "failed" | "cancelled" | "waiting_approval";
  parameters?: Record<string, any>;
  result?: any;
  error?: string;
  durationMs?: number;
  startTime?: number;
  endTime?: number;
  approvalRequest?: TimelineApprovalRequest;
}

export interface ActivityTimelineProps {
  steps: TimelineStep[];
  isLive?: boolean;
  onCancel?: () => void;
  onResolveApproval?: (challengeId: string, approved: boolean, reason?: string) => Promise<void> | void;
  title?: string;
  defaultExpanded?: boolean;
  className?: string;
}

export const ActivityTimeline: React.FC<ActivityTimelineProps> = ({
  steps,
  isLive = false,
  onCancel,
  onResolveApproval,
  title,
  defaultExpanded,
  className = "",
}) => {
  // If isLive is true, default to expanded so live updates are visible;
  // if finished, default to collapsed unless specified.
  const [isTimelineOpen, setIsTimelineOpen] = useState<boolean>(() => {
    if (defaultExpanded !== undefined) return defaultExpanded;
    return isLive;
  });

  const [expandedStepIds, setExpandedStepIds] = useState<Record<string, boolean>>({});
  const [showFullReceipts, setShowFullReceipts] = useState<boolean>(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [snippetOpenIds, setSnippetOpenIds] = useState<Record<string, boolean>>({});

  // Elapsed ticker for live execution
  const [elapsedSec, setElapsedSec] = useState<number>(0);
  const startRef = useRef<number>(Date.now());

  useEffect(() => {
    if (isLive) {
      const timer = setInterval(() => {
        setElapsedSec(Math.max(1, Math.floor((Date.now() - startRef.current) / 1000)));
      }, 1000);
      return () => clearInterval(timer);
    }
  }, [isLive]);

  if (!steps || steps.length === 0) return null;

  const toggleStep = (id: string) => {
    setExpandedStepIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const toggleSnippet = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setSnippetOpenIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleCopy = (id: string, text: string, e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  // Header Title matching Antigravity activity stream
  const runningStep = steps.find((s) => s.status === "running");
  const failedCount = steps.filter((s) => s.status === "failed").length;
  const completedCount = steps.filter((s) => s.status === "completed").length;
  const totalDurationMs = steps.reduce((acc, s) => acc + (s.durationMs || 0), 0);
  const workedForSec = Math.max(1, Math.round(totalDurationMs / 1000));

  const headerText =
    title ||
    (isLive
      ? runningStep?.title || "Thinking"
      : failedCount > 0
      ? "Execution Failed"
      : `Worked for ${workedForSec}s`);

  return (
    <div
      data-testid="activity-timeline"
      data-activity-timeline
      className={`w-full rounded-xl border border-slate-800/80 bg-slate-950/60 backdrop-blur-md overflow-hidden text-xs font-mono transition-all duration-200 ${className}`}
    >
      <div data-tool-activity role="status" aria-live="polite" aria-label={headerText} className="sr-only" />
      {/* Header Bar */}
      <div
        onClick={() => setIsTimelineOpen(!isTimelineOpen)}
        className="flex items-center justify-between px-3 py-2 cursor-pointer hover:bg-slate-900/60 select-none border-b border-slate-800/50"
      >
        <div className="flex items-center gap-1.5 truncate">
          <span className="font-sans font-medium text-slate-200 text-[13px] tracking-tight truncate">
            {headerText}
          </span>
          <button
            aria-label="Toggle Activity Details"
            className="text-slate-400 hover:text-slate-200 transition-colors p-0.5"
          >
            {isTimelineOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          </button>
          {isLive && (
            <div className="relative flex items-center justify-center w-2.5 h-2.5 ml-1">
              <span className="absolute inline-flex h-full w-full rounded-full bg-cyan-400 opacity-75 animate-ping" />
              <span className="relative inline-flex rounded-full h-1.5 w-1.5 bg-cyan-500" />
            </div>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {isLive && onCancel && (
            <button
              onClick={(e) => {
                e.stopPropagation();
                onCancel();
              }}
              className="px-2 py-0.5 rounded text-[11px] font-sans font-medium bg-rose-500/10 text-rose-400 border border-rose-500/20 hover:bg-rose-500/20 transition-colors"
            >
              Cancel
            </button>
          )}
          {!isLive && completedCount > 0 && (
            <span className="text-[11px] text-slate-500 font-sans">
              {completedCount} {completedCount === 1 ? "step" : "steps"}
            </span>
          )}
        </div>
      </div>


      {/* Collapsible Timeline Content */}
      {isTimelineOpen && (
        <div className="p-2 space-y-1 divide-y divide-slate-800/40">
          {steps.map((step, idx) => {
            const isExpanded = Boolean(expandedStepIds[step.id]);
            const isSnippetOpen = Boolean(snippetOpenIds[step.id]);
            const parsed = parseStepData(step);

            return (
              <div
                key={step.id || `step-${idx}`}
                data-testid={`activity-step-${step.id}`}
                className="pt-1.5 first:pt-0"
              >
                {/* Short model reasoning summary between steps */}
                {step.thought && (
                  <div className="px-2 py-1 text-[11px] font-sans italic text-slate-400/90 flex items-center gap-1.5">
                    <span className="text-cyan-400/70">↳</span>
                    <span>{step.thought}</span>
                  </div>
                )}

                {/* Single Compact Step Line */}
                <div
                  onClick={() => toggleStep(step.id)}
                  className={`group flex items-center justify-between px-2.5 py-1.5 rounded-lg cursor-pointer transition-colors ${
                    step.status === "running"
                      ? "bg-cyan-950/20 text-cyan-200 border border-cyan-500/30 shadow-sm"
                      : step.status === "failed"
                      ? "bg-rose-950/20 text-rose-300 border border-rose-500/20"
                      : "hover:bg-slate-900/60 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <div className="flex items-center gap-2 truncate min-w-0">
                    {/* Tool Icon */}
                    <div className="shrink-0">{getToolIcon(step.toolName, step.status)}</div>

                    {/* Compact Title / Verb + Target + Meta */}
                    <div className="truncate text-xs flex items-center gap-1.5">
                      <span className="font-semibold text-slate-200">{parsed.verb}</span>
                      <span className="text-cyan-300/90 font-mono truncate">{parsed.target}</span>
                      {parsed.meta && (
                        <span className="text-slate-500 text-[11px] truncate shrink-0">{parsed.meta}</span>
                      )}
                    </div>
                  </div>

                  {/* Status / Chevron indicator */}
                  <div className="flex items-center gap-1.5 shrink-0 ml-2">
                    {step.model && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-slate-900/90 text-slate-400 border border-slate-700/60 shrink-0">
                        {step.model}
                      </span>
                    )}
                    {step.status === "running" ? (
                      <span className="inline-flex items-center gap-1 text-[11px] text-cyan-400 font-sans">
                        <Loader2 size={12} className="animate-spin" />
                        <span>running</span>
                      </span>
                    ) : step.status === "waiting_approval" ? (
                      <span className="inline-flex items-center gap-1 text-[11px] text-rose-400 font-sans font-semibold animate-pulse">
                        <ShieldAlert size={12} />
                        <span>approval needed</span>
                      </span>
                    ) : step.status === "failed" ? (
                      <span className="text-[11px] text-rose-400 font-sans">failed</span>
                    ) : (
                      step.durationMs && (
                        <span className="text-[11px] text-slate-500 font-mono">{step.durationMs}ms</span>
                      )
                    )}

                    <span className="text-slate-500 group-hover:text-slate-300 transition-colors">
                      {isExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                    </span>
                  </div>
                </div>

                {/* Inline Approval Challenge Card */}
                {(step.status === "waiting_approval" || step.approvalRequest) && (
                  <div className="mt-1 px-1">
                    <InlineApprovalCard
                      request={
                        step.approvalRequest || {
                          challengeId: step.id,
                          toolName: step.toolName,
                          parameters: step.parameters || {},
                          riskLevel: "DANGEROUS",
                          explanation: `Tool '${step.toolName}' is dangerous and requires explicit authorization.`,
                          countdownSeconds: 300,
                          untrustedContentWarning: false,
                        }
                      }
                      onResolve={onResolveApproval}
                    />
                  </div>
                )}

                {/* Inline Drawer Expansion */}
                {isExpanded && (
                  <div className="mt-1.5 mb-1 px-1">
                    {renderInlineDrawer({
                      step,
                      parsed,
                      isSnippetOpen,
                      toggleSnippet: (e) => toggleSnippet(step.id, e),
                      handleCopy: (text, e) => handleCopy(step.id, text, e),
                      isCopied: copiedId === step.id,
                    })}
                  </div>
                )}
              </div>
            );
          })}

          {/* Optional Toggle for Legacy Full Hoplite Receipts */}
          <div className="pt-2 px-2 flex justify-end">
            <button
              onClick={() => setShowFullReceipts(!showFullReceipts)}
              className="text-[11px] text-slate-500 hover:text-cyan-400 transition-colors flex items-center gap-1"
            >
              {showFullReceipts ? "Hide full receipt cards" : "Show full receipt cards (Details)"}
            </button>
          </div>

          {showFullReceipts && (
            <div className="mt-3 space-y-3 pt-2 border-t border-slate-800">
              {steps.map((step, idx) => (
                <HopliteToolReceiptCard
                  key={`raw-${step.id || idx}`}
                  toolName={step.toolName}
                  result={step.result || { ...step.parameters, status: step.status }}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

// ── TOOL ICON RESOLVER ─────────────────────────────────────────────────────────

function getToolIcon(toolName: string, status: string) {
  if (status === "running") {
    return <Loader2 size={13} className="text-cyan-400 animate-spin" />;
  }
  switch (toolName) {
    case "terminal_execute":
    case "terminal_hands":
      return <Terminal size={13} className="text-cyan-400" />;
    case "read_file":
      return <FileCode size={13} className="text-purple-400" />;
    case "write_file":
      return <FileText size={13} className="text-emerald-400" />;
    case "edit_file":
      return <FilePenLine size={13} className="text-amber-400" />;
    case "list_directory":
      return <Folder size={13} className="text-blue-400" />;
    case "search_codebase":
      return <Search size={13} className="text-teal-400" />;
    case "desktop_action":
    case "computer_operator":
      return <Monitor size={13} className="text-indigo-400" />;
    case "browser_action":
      return <Globe size={13} className="text-sky-400" />;
    case "create_web_project":
    case "design_website":
      return <Globe size={13} className="text-cyan-400" />;
    case "start_preview":
      return <ExternalLink size={13} className="text-emerald-400" />;
    case "screenshot_preview":
      return <Monitor size={13} className="text-violet-400" />;
    case "create_kinetic_reel":
      return <Film size={13} className="text-pink-400" />;
    case "task_complete":
      return <CheckCircle2 size={13} className="text-emerald-400" />;
    default:
      return <Wrench size={13} className="text-slate-400" />;
  }
}

// ── STEP DATA NORMALIZER ──────────────────────────────────────────────────────

interface ParsedStepData {
  verb: string;
  target: string;
  meta: string;
  command?: string;
  output?: string;
  filePath?: string;
  targetCode?: string;
  replacementCode?: string;
  lines?: string;
  matches?: Array<{ file: string; line: number; match?: string }>;
  entries?: Array<{ name: string; is_dir?: boolean; size?: number }>;
  exitCode?: number;
  durationMs?: number;
  error?: string;
}

function parseStepData(step: TimelineStep): ParsedStepData {
  const params = step.parameters || {};
  const res = step.result?.data !== undefined ? step.result.data : step.result || {};
  const tool = step.toolName;

  // Use pre-formatted activity metadata if present
  const act = res?._activity || {};
  let verb = step.verb || act.verb || "Ran";
  let target = step.target || act.target || "";
  let meta = step.meta || act.meta || "";

  if (step.title && (!step.target && !act.target)) {
    const parts = step.title.split(" ");
    if (["Analyzed", "Read", "Ran", "Edited", "Wrote", "Created", "Searched", "Explored"].includes(parts[0])) {
      verb = parts[0];
      target = parts.slice(1).join(" ");
    } else {
      target = step.title;
    }
  }

  if (tool === "terminal_execute" || tool === "terminal_hands") {
    const cmd = String(params.command || res.command || "");
    verb = "Ran";
    if (!target) {
      if (cmd.includes("Select-Object Name") || cmd.includes("Get-ChildItem")) {
        target = "list chat components";
      } else if (cmd.includes("pytest")) {
        target = "pytest on test suite";
      } else if (cmd.includes("git status")) {
        target = "git status";
      } else {
        target = cmd.length > 40 ? `${cmd.substring(0, 37)}...` : cmd || "terminal command";
      }
    }
    const exitCode = typeof res.exit_code === "number" ? res.exit_code : 0;
    if (!meta) meta = `exit ${exitCode}`;
    return {
      verb,
      target,
      meta,
      command: cmd,
      output: res.stdout || res.output || res.stderr || "",
      exitCode,
      durationMs: res.duration_ms || step.durationMs,
      error: res.error,
    };
  }

  if (tool === "read_file") {
    const rawFp = String(params.file_path || params.path || res.file_path || "");
    const fileName = rawFp.replace(/\\/g, "/").split("/").pop() || rawFp;
    const offset = params.offset_line || params.start_line || 1;
    const count = params.line_count || res.line_count || 10;
    if (!verb || verb === "Ran") {
      verb = Number(count) > 40 ? "Analyzed" : "Read";
    }
    if (!target && fileName) {
      target = `${fileName} #L${offset}–${Number(offset) + Number(count) - 1}`;
    }
    if (!meta && res.total_lines) {
      meta = `· ${res.total_lines} lines`;
    }
    return {
      verb,
      target: target || step.title || "file",
      meta,
      filePath: rawFp,
      lines: `${offset}–${Number(offset) + Number(count) - 1}`,
      output: res.content || "",
    };
  }


  if (tool === "write_file") {
    const rawFp = String(params.file_path || params.path || res.file_path || "");
    const fileName = rawFp.replace(/\\/g, "/").split("/").pop() || rawFp;
    verb = res.created ? "Created" : "Wrote";
    if (!step.target && !act.target) target = fileName;
    const lines = res.lines_written || (params.content ? String(params.content).split("\n").length : 0);
    if (!meta) meta = `· ${lines} lines`;
    return {
      verb,
      target,
      meta,
      filePath: rawFp,
      output: params.content || "",
    };
  }

  if (tool === "edit_file") {
    const rawFp = String(params.file_path || params.path || res.file_path || "");
    const fileName = rawFp.replace(/\\/g, "/").split("/").pop() || rawFp;
    verb = "Edited";
    if (!step.target && !act.target) target = fileName;
    const tLines = params.target ? String(params.target).split("\n").length : 0;
    const rLines = params.replacement ? String(params.replacement).split("\n").length : 0;
    if (!meta) meta = `+${rLines} −${tLines}`;
    return {
      verb,
      target,
      meta,
      filePath: rawFp,
      targetCode: params.target || "",
      replacementCode: params.replacement || "",
    };
  }

  if (tool === "search_codebase") {
    verb = "Searched";
    const q = String(params.query || "");
    if (!step.target && !act.target) target = `'${q}'`;
    if (!meta && res.count !== undefined) meta = `· ${res.count} matches`;
    return {
      verb,
      target,
      meta,
      matches: res.matches || [],
    };
  }

  if (tool === "list_directory") {
    verb = "Explored";
    const dp = String(params.dir_path || ".").replace(/\\/g, "/");
    const dirName = dp.split("/").pop() || dp;
    if (!step.target && !act.target) target = dirName;
    if (!meta && res.count !== undefined) meta = `· ${res.count} items`;
    return {
      verb,
      target,
      meta,
      entries: res.entries || [],
    };
  }

  if (tool === "create_web_project" || tool === "design_website") {
    verb = "Created";
    const name = String(params.name || res.project_name || "web project");
    if (!step.target && !act.target) target = `web project '${name}'`;
    if (!meta) meta = `template: ${params.template || "landing-page"}`;
    return { verb, target, meta, output: res.summary || `Scaffolded project at ${res.project_dir || name}` };
  }

  if (tool === "start_preview") {
    verb = "Started";
    const port = res.port || params.port || "preview";
    if (!step.target && !act.target) target = `live preview on port ${port}`;
    if (!meta && res.url) meta = res.url;
    return { verb, target, meta, output: res.url ? `Serving at ${res.url}` : "" };
  }

  if (tool === "screenshot_preview") {
    verb = "Captured";
    const name = String(params.name || "preview");
    if (!step.target && !act.target) target = `screenshot of '${name}'`;
    if (!meta && res.screenshot_path) meta = String(res.screenshot_path).split(/[\\/]/).pop() || "";
    return { verb, target, meta, output: res.screenshot_path || "" };
  }

  if (tool === "create_kinetic_reel") {
    verb = "Rendering";
    const topic = String(params.topic || "kinetic reel");
    if (!step.target && !act.target) target = topic;
    if (!meta) meta = `· ${params.duration || 14}s`;
    return {
      verb,
      target,
      meta,
      output: res.summary || res.message || "",
    };
  }

  return { verb, target, meta, output: JSON.stringify(res, null, 2) };
}

// ── INLINE DRAWER COMPONENT ───────────────────────────────────────────────────

interface InlineDrawerProps {
  step: TimelineStep;
  parsed: ParsedStepData;
  isSnippetOpen: boolean;
  toggleSnippet: (e: React.MouseEvent) => void;
  handleCopy: (text: string, e: React.MouseEvent) => void;
  isCopied: boolean;
}

function renderInlineDrawer({
  step,
  parsed,
  isSnippetOpen,
  toggleSnippet,
  handleCopy,
  isCopied,
}: InlineDrawerProps) {
  const tool = step.toolName;

  // 1. Terminal Execution Box (Monospace, dark background, prompt line, copy button)
  if (tool === "terminal_execute" || tool === "terminal_hands") {
    return (
      <div className="rounded-lg bg-black/90 border border-slate-800 p-3 font-mono text-xs text-slate-300 shadow-inner">
        <div className="flex items-center justify-between text-slate-400 pb-2 mb-2 border-b border-slate-800/80">
          <span className="text-cyan-400 font-semibold truncate mr-2">
            ...\APPS\HINAMYGIRL $ <span className="text-slate-100">{parsed.command}</span>
          </span>
          <button
            onClick={(e) => handleCopy(parsed.output || parsed.command || "", e)}
            className="flex items-center gap-1 text-[11px] hover:text-white px-2 py-0.5 rounded bg-slate-800 border border-slate-700 transition-colors shrink-0"
          >
            {isCopied ? <Check size={11} className="text-emerald-400" /> : <Copy size={11} />}
            <span>{isCopied ? "Copied" : "Copy"}</span>
          </button>
        </div>
        <pre className="overflow-x-auto max-h-[260px] whitespace-pre-wrap select-text text-slate-300 font-mono text-[11px] leading-relaxed">
          {parsed.output || "(Command produced no output)"}
        </pre>
        <div className="flex items-center gap-3 pt-2 mt-2 border-t border-slate-800/80 text-[11px] text-slate-500">
          <span className={parsed.exitCode === 0 ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
            exit {parsed.exitCode ?? 0}
          </span>
          {parsed.durationMs && <span>{parsed.durationMs}ms</span>}
        </div>
      </div>
    );
  }

  // 2. Edit Diff Box
  if (tool === "edit_file") {
    return (
      <div className="rounded-lg bg-black/90 border border-slate-800 p-3 font-mono text-xs shadow-inner">
        <div className="text-slate-400 pb-1.5 mb-2 border-b border-slate-800 text-[11px] flex justify-between">
          <span>
            Patch applied to <span className="text-cyan-400">{parsed.filePath}</span>
          </span>
        </div>
        <div className="space-y-1 font-mono text-[11px]">
          {parsed.targetCode?.split("\n").map((line, i) => (
            <div key={`del-${i}`} className="text-rose-300 bg-rose-950/40 px-2 py-0.5 rounded border-l-2 border-rose-500">
              - {line}
            </div>
          ))}
          {parsed.replacementCode?.split("\n").map((line, i) => (
            <div key={`add-${i}`} className="text-emerald-300 bg-emerald-950/40 px-2 py-0.5 rounded border-l-2 border-emerald-500">
              + {line}
            </div>
          ))}
        </div>
      </div>
    );
  }

  // 3. Read File Box
  if (tool === "read_file") {
    return (
      <div className="rounded-lg bg-black/90 border border-slate-800 p-3 font-mono text-xs text-slate-300 shadow-inner">
        <div className="flex items-center justify-between pb-2 mb-2 border-b border-slate-800 text-[11px] text-slate-400">
          <span>
            {parsed.filePath} · Lines {parsed.lines}
          </span>
          <button
            onClick={toggleSnippet}
            className="text-cyan-400 hover:text-cyan-300 underline font-sans text-xs"
          >
            {isSnippetOpen ? "Hide lines" : "View lines"}
          </button>
        </div>
        {isSnippetOpen && (
          <pre className="overflow-x-auto max-h-[220px] whitespace-pre-wrap select-text text-slate-300 font-mono text-[11px] leading-relaxed">
            {parsed.output || "(Empty file)"}
          </pre>
        )}
      </div>
    );
  }

  // 4. Code Search Box
  if (tool === "search_codebase" && parsed.matches && parsed.matches.length > 0) {
    return (
      <div className="rounded-lg bg-black/90 border border-slate-800 p-3 font-mono text-xs text-slate-300 shadow-inner">
        <div className="text-slate-400 pb-1.5 mb-2 border-b border-slate-800 text-[11px]">
          Search results for <span className="text-cyan-400">{parsed.target}</span>
        </div>
        <div className="space-y-1.5 max-h-[220px] overflow-y-auto">
          {parsed.matches.map((m, i) => (
            <div key={i} className="text-[11px] flex items-start gap-2 bg-slate-900/50 p-1.5 rounded border border-slate-800/60">
              <span className="text-purple-400 font-semibold shrink-0">
                {m.file}:{m.line}
              </span>
              {m.match && <span className="text-slate-300 truncate">{m.match}</span>}
            </div>
          ))}
        </div>
      </div>
    );
  }

  // Default output view
  return (
    <div className="rounded-lg bg-black/80 border border-slate-800 p-3 font-mono text-xs text-slate-300">
      <pre className="overflow-x-auto max-h-[200px] whitespace-pre-wrap select-text text-[11px]">
        {parsed.output || JSON.stringify(step.result || step.parameters || {}, null, 2)}
      </pre>
    </div>
  );
}

// ── INLINE APPROVAL CARD ───────────────────────────────────────────────────────

export interface InlineApprovalCardProps {
  request: TimelineApprovalRequest;
  onResolve?: (challengeId: string, approved: boolean, reason?: string) => Promise<void> | void;
}

export const InlineApprovalCard: React.FC<InlineApprovalCardProps> = ({ request, onResolve }) => {
  const [timeLeft, setTimeLeft] = useState<number>(request.countdownSeconds ?? 300);
  const [isResolving, setIsResolving] = useState<boolean>(false);

  useEffect(() => {
    if (timeLeft <= 0) {
      if (!isResolving && onResolve) {
        setIsResolving(true);
        onResolve(request.challengeId, false, "Auto-denied on timeout expiration");
      }
      return;
    }
    const timer = setInterval(() => {
      setTimeLeft((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [timeLeft, isResolving, onResolve, request.challengeId]);

  const isDangerous = request.riskLevel === "DANGEROUS" || request.riskLevel === "CRITICAL";

  return (
    <div
      data-testid="inline-approval-card"
      className={`my-2 p-3 rounded-lg border text-xs font-mono transition-all ${
        isDangerous
          ? "border-rose-500/50 bg-rose-950/20 text-rose-200"
          : "border-amber-500/50 bg-amber-950/20 text-amber-200"
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-2 border-b border-rose-500/20">
        <div className="flex items-center gap-1.5 font-sans font-semibold tracking-wide uppercase text-[11px]">
          <ShieldAlert size={14} className={isDangerous ? "text-rose-400" : "text-amber-400"} />
          <span>HUMAN APPROVAL REQUIRED</span>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
              isDangerous ? "bg-rose-500/30 text-rose-300" : "bg-amber-500/30 text-amber-300"
            }`}
          >
            {request.riskLevel}
          </span>
          <span className="text-[11px] text-slate-400 flex items-center gap-1">
            <Clock size={11} /> {timeLeft}s
          </span>
        </div>
      </div>

      {/* Untrusted Content Warning Banner */}
      {request.untrustedContentWarning && (
        <div className="mb-2 p-2 rounded bg-rose-500/20 border border-rose-500/40 text-rose-300 text-[11px] font-sans flex items-start gap-1.5">
          <AlertCircle size={14} className="shrink-0 mt-0.5" />
          <span>
            <strong>UNTRUSTED CONTENT WARNING:</strong> External web content observed in conversation. Inspect parameters carefully before approving.
          </span>
        </div>
      )}

      {/* Explanation & Parameters */}
      <div className="text-slate-300 font-sans text-xs mb-2 leading-relaxed">
        {request.explanation || `Tool execution for '${request.toolName}' requires authorization.`}
      </div>

      {request.parameters?.command && (
        <div className="p-2 mb-3 rounded bg-black/80 border border-slate-800 text-slate-200 font-mono text-[11px] overflow-x-auto">
          <span className="text-cyan-400">$\ </span>
          <span>{request.parameters.command}</span>
        </div>
      )}

      {/* Action Buttons */}
      <div className="flex items-center justify-end gap-2 pt-1 font-sans">
        <button
          type="button"
          data-testid="approval-deny-btn"
          disabled={isResolving}
          onClick={() => {
            setIsResolving(true);
            onResolve?.(request.challengeId, false, "User rejected action");
          }}
          className="px-3 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 text-xs font-medium transition-colors"
        >
          Deny
        </button>
        <button
          type="button"
          data-testid="approval-approve-btn"
          disabled={isResolving}
          onClick={() => {
            setIsResolving(true);
            onResolve?.(request.challengeId, true, "User approved via ActivityTimeline");
          }}
          className="px-3 py-1 rounded bg-rose-600 hover:bg-rose-500 text-white font-medium text-xs shadow transition-colors"
        >
          Approve & Run
        </button>
      </div>
    </div>
  );
};

// ── AVATAR STATUS BUBBLE HELPER ───────────────────────────────────────────────

export interface AvatarStatusBubbleProps {
  currentAction?: string;
  isLive?: boolean;
}

export const AvatarStatusBubble: React.FC<AvatarStatusBubbleProps> = ({
  currentAction,
  isLive = false,
}) => {
  if (!isLive || !currentAction) return null;

  return (
    <div className="flex items-center gap-2 px-2.5 py-1 rounded-full bg-slate-900/90 backdrop-blur-md border border-cyan-500/40 text-cyan-300 text-[11px] font-mono shadow-lg animate-pulse">
      <span className="relative flex h-2 w-2">
        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-cyan-400 opacity-75" />
        <span className="relative inline-flex rounded-full h-2 w-2 bg-cyan-500" />
      </span>
      <span className="truncate max-w-[200px]">{currentAction}</span>
    </div>
  );
};
