import React, { useEffect, useState, useRef } from "react";
import {
  Play,
  Square,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Film,
  Terminal,
  FileVideo,
  Download,
  ExternalLink,
  RotateCcw,
} from "lucide-react";
import { hinaEventSource, hinaFetch, withTokenUrl } from "@/lib/api";
import { JarvisReelPlayerCard, type JarvisReelData } from "./JarvisReelPlayerCard";

export interface HinaJobProgressCardProps {
  jobId: string;
  toolName?: string;
  initialMessage?: string;
  initialProgress?: number;
  initialStatus?: string;
  initialOutputs?: string[];
  parameters?: Record<string, any>;
  onCompleted?: (result: any) => void;
  onCancelled?: () => void;
}

export const HinaJobProgressCard: React.FC<HinaJobProgressCardProps> = ({
  jobId,
  toolName = "Background Task",
  initialMessage = "Running task in background...",
  initialProgress = 0,
  initialStatus = "running",
  initialOutputs = [],
  parameters = {},
  onCompleted,
  onCancelled,
}) => {
  const [currentJobId, setCurrentJobId] = useState<string>(jobId);
  const [progress, setProgress] = useState<number>(initialProgress);
  const [message, setMessage] = useState<string>(initialMessage);
  const [status, setStatus] = useState<string>(initialStatus);
  const [outputPaths, setOutputPaths] = useState<string[]>(initialOutputs);
  const [error, setError] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState<number>(0);
  const [cancelling, setCancelling] = useState<boolean>(false);
  const [retrying, setRetrying] = useState<boolean>(false);
  const [completedData, setCompletedData] = useState<any>(null);

  const startRef = useRef<number>(Date.now());
  const timerRef = useRef<number | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);

  // Elapsed time ticker
  useEffect(() => {
    if (status === "running" || status === "queued") {
      timerRef.current = window.setInterval(() => {
        setElapsedSec(Math.floor((Date.now() - startRef.current) / 1000));
      }, 1000);
    } else if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [status]);

  // Connect to SSE event stream
  useEffect(() => {
    let isMounted = true;
    const sseUrl = `/v1/jobs/${encodeURIComponent(currentJobId)}/events`;

    try {
      const es = hinaEventSource(sseUrl);
      eventSourceRef.current = es;

      es.addEventListener("job.progress", (evt: MessageEvent) => {
        if (!isMounted) return;
        try {
          const data = JSON.parse(evt.data);
          if (typeof data.percent === "number") setProgress(data.percent);
          if (data.message) setMessage(data.message);
          if (data.status) setStatus(data.status);
          if (data.output_paths && Array.isArray(data.output_paths)) {
            setOutputPaths(data.output_paths);
          }
        } catch {}
      });

      es.addEventListener("job.completed", (evt: MessageEvent) => {
        if (!isMounted) return;
        try {
          const data = JSON.parse(evt.data);
          setProgress(100);
          setStatus(data.status || "succeeded");
          setMessage(data.message || "Completed successfully");
          const finalOutputs = (data.output_paths && Array.isArray(data.output_paths)) ? data.output_paths : outputPaths;
          if (data.output_paths && Array.isArray(data.output_paths)) {
            setOutputPaths(data.output_paths);
          }
          if (data.error) setError(data.error);
          setCompletedData(data);
          if (onCompleted) onCompleted(data);

          // Dispatch event so chat receives "Your reel is ready" even if navigated away
          if (typeof window !== "undefined" && (data.status === "succeeded" || !data.status)) {
            window.dispatchEvent(new CustomEvent("hina:job-completed", {
              detail: {
                ...data,
                job_id: currentJobId,
                output_paths: finalOutputs,
                parameters,
                tool_name: toolName,
              },
            }));
          }
        } catch {}
        es.close();
      });

      es.onerror = async () => {
        if (!isMounted) return;
        // Fallback: poll job status via HTTP
        try {
          const res = await hinaFetch(`/v1/jobs/${encodeURIComponent(currentJobId)}`);
          if (res.ok) {
            const data = await res.json();
            if (isMounted) {
              setProgress(data.progress ?? 0);
              setMessage(data.message ?? "");
              setStatus(data.status ?? "running");
              if (data.output_paths) setOutputPaths(data.output_paths);
              if (data.error) setError(data.error);
              if (data.status === "succeeded" || data.status === "failed" || data.status === "interrupted" || data.status === "cancelled" || data.status === "timed_out") {
                es.close();
                if (data.status === "succeeded") {
                  if (onCompleted) onCompleted(data);
                  if (typeof window !== "undefined") {
                    window.dispatchEvent(new CustomEvent("hina:job-completed", {
                      detail: {
                        ...data,
                        job_id: currentJobId,
                        output_paths: data.output_paths || outputPaths,
                        parameters,
                        tool_name: toolName,
                      },
                    }));
                  }
                }
              }
            }
          }
        } catch {}
      };
    } catch (err) {
      console.warn("Failed to initiate EventSource for job:", err);
    }

    return () => {
      isMounted = false;
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
    };
  }, [currentJobId]);

  const handleCancel = async () => {
    setCancelling(true);
    try {
      const res = await hinaFetch(`/v1/jobs/${encodeURIComponent(currentJobId)}/cancel`, {
        method: "POST",
      });
      if (res.ok) {
        setStatus("cancelled");
        setMessage("Job cancelled by user");
        if (onCancelled) onCancelled();
      }
    } catch (err) {
      console.error("Cancel failed:", err);
    } finally {
      setCancelling(false);
    }
  };

  const handleRetry = async () => {
    setRetrying(true);
    try {
      const res = await hinaFetch(`/v1/jobs/${encodeURIComponent(currentJobId)}/retry`, {
        method: "POST",
      });
      if (res.ok) {
        const newJob = await res.json();
        setCurrentJobId(newJob.job_id);
        setStatus("running");
        setProgress(0);
        setError(null);
        setMessage("Job restarted");
        setElapsedSec(0);
        startRef.current = Date.now();
      } else {
        const errData = await res.json().catch(() => ({}));
        setError(errData.detail || "Retry failed");
      }
    } catch (err) {
      console.error("Retry failed:", err);
      setError("Retry request failed");
    } finally {
      setRetrying(false);
    }
  };

  // Helper to ensure valid URL for reel files
  const toReelUrl = (p?: string) => {
    if (!p) return undefined;
    if (p.startsWith("http") || p.startsWith("/v1/reels/")) return p;
    const filename = p.replace(/\\/g, "/").split("/").pop();
    return filename ? `/v1/reels/${filename}` : undefined;
  };

  // Check if job completed and created an MP4 reel
  const mp4Output = outputPaths.find((p) => p.endsWith(".mp4"));
  const htmlOutput = outputPaths.find((p) => p.endsWith(".html"));

  if (status === "succeeded" && (mp4Output || toolName.includes("reel"))) {
    const reelData: JarvisReelData = {
      title: parameters?.topic || parameters?.title || "Kinetic Typography Reel",
      preset: parameters?.preset || "claude-keynote",
      duration: parameters?.duration || 14,
      mp4_url: toReelUrl(mp4Output),
      html_url: toReelUrl(htmlOutput),
    };
    return <JarvisReelPlayerCard reel={reelData} />;
  }

  const isTerminal = status === "succeeded" || status === "failed" || status === "cancelled" || status === "timed_out" || status === "interrupted";

  return (
    <div className="w-full my-3 rounded-xl border border-slate-700/60 bg-slate-900/90 backdrop-blur-md p-4 text-slate-200 shadow-xl overflow-hidden font-mono text-xs">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 pb-3 border-b border-slate-800">
        <div className="flex items-center gap-2 flex-wrap">
          {status === "running" ? (
            <Loader2 className="w-4 h-4 text-cyan-400 animate-spin" />
          ) : status === "succeeded" ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          ) : status === "timed_out" ? (
            <Clock className="w-4 h-4 text-amber-400" />
          ) : status === "interrupted" ? (
            <AlertTriangle className="w-4 h-4 text-amber-400" />
          ) : (
            <AlertTriangle className="w-4 h-4 text-rose-400" />
          )}
          <span className="font-semibold text-sm tracking-wide text-white uppercase">
            {toolName}
          </span>
          <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700">
            {currentJobId}
          </span>
          {status === "interrupted" && (
            <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-950/80 text-amber-300 border border-amber-800/80">
              INTERRUPTED
            </span>
          )}
        </div>

        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1 text-slate-400 text-xs">
            <Clock className="w-3.5 h-3.5" />
            <span>{elapsedSec}s</span>
          </div>

          {!isTerminal && (
            <button
              onClick={handleCancel}
              disabled={cancelling}
              className="flex items-center gap-1 px-2.5 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 border border-rose-500/40 transition-colors text-xs font-sans disabled:opacity-50"
            >
              <Square className="w-3 h-3 fill-current" />
              <span>{cancelling ? "Stopping..." : "Cancel"}</span>
            </button>
          )}

          {isTerminal && (status === "interrupted" || status === "failed" || status === "timed_out") && (
            <button
              onClick={handleRetry}
              disabled={retrying}
              className="flex items-center gap-1 px-2.5 py-1 rounded bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/40 transition-colors text-xs font-sans disabled:opacity-50 cursor-pointer"
            >
              <RotateCcw className={`w-3 h-3 ${retrying ? "animate-spin" : ""}`} />
              <span>{retrying ? "Retrying..." : "Retry"}</span>
            </button>
          )}
        </div>
      </div>

      {/* Progress Bar */}
      <div className="mt-3">
        <div className="flex justify-between items-center text-xs mb-1.5 text-slate-400">
          <span className="truncate pr-2">{message}</span>
          <span className="font-bold text-cyan-400 font-sans">{progress}%</span>
        </div>
        <div className="w-full h-2 rounded-full bg-slate-800/80 overflow-hidden border border-slate-700/50">
          <div
            className={`h-full transition-all duration-300 ease-out rounded-full ${
              status === "failed" || status === "cancelled"
                ? "bg-rose-500"
                : status === "timed_out" || status === "interrupted"
                ? "bg-amber-500"
                : status === "succeeded"
                ? "bg-emerald-500"
                : "bg-gradient-to-r from-cyan-500 via-blue-500 to-indigo-500"
            }`}
            style={{ width: `${progress}%` }}
          />
        </div>
      </div>

      {/* Error or Verified Outputs */}
      {error && (
        <div className="mt-3 p-2.5 rounded bg-rose-950/40 border border-rose-800/50 text-rose-300 text-xs break-words">
          <div className="font-semibold text-rose-200 mb-0.5">Execution Error:</div>
          <div>{error}</div>
        </div>
      )}

      {status === "succeeded" && outputPaths.length > 0 && !mp4Output && (
        <div className="mt-3 p-2.5 rounded bg-emerald-950/30 border border-emerald-800/40 text-emerald-300">
          <div className="font-semibold text-emerald-200 mb-1 flex items-center gap-1.5">
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>Artifacts Produced:</span>
          </div>
          <ul className="space-y-1 pl-4 list-disc text-xs">
            {outputPaths.map((p, idx) => (
              <li key={idx} className="break-all">
                <a
                  href={withTokenUrl(p.startsWith("http") ? p : `/${p.replace(/\\/g, "/")}`)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="underline hover:text-emerald-100 flex items-center gap-1"
                >
                  <span>{p}</span>
                  <ExternalLink className="w-3 h-3 inline" />
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
