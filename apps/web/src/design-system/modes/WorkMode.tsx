import React, { useCallback, useEffect, useRef, useState, useMemo, memo } from "react";
import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import {
  ThumbsUp,
  RefreshCw,
  Copy,
  Check,
  Search,
  Wand2,
  Brain,
  ListChecks,
  AudioLines,
  Mic,
  Paperclip,
  Send,
  Square,
  Sparkles,
  Globe,
  FileText,
  Image,
  Bot,
  Slash,
  AtSign,
  ArrowDown,
  Target,
  X,
  FileDown,
  Presentation,
  Loader2,
  Eye,
  Footprints,
  Volume2,
  Pencil,
  ShieldAlert,
  ChevronDown,
  ChevronUp,
  Cpu,
  Film,
  MapPin,
  ShieldCheck,
} from "lucide-react";
import { useLiveVision } from "../../features/vision/useLiveVision";
import { downloadMarkdownPdf, downloadMarkdownPptx } from "../../features/documents/exportPdf";
import { useAutoScroll } from "../../features/chat/hooks/useAutoScroll";
import type { CompanionId, CompanionState, TranscriptMessage } from "../../features/companion/types";
import type { ProviderHealth } from "../../features/providers/types/provider";
import type { RecoveryBrain } from "../../features/providers/utils/resolveProviderSelection";
import type { PowerUp, PowerUpId } from "../chat/ChatComposer";
import { ATTACHMENT_ROLES, ComposerV6, type ActionMode, type AttachmentRole, type IntelligenceLevel, type ContextChip } from "../chat/ComposerV6";
import { ApprovalCard, type ApprovalRiskLevel } from "../components/approval/ApprovalCard";
import { CodingTaskCard } from "../components/task/CodingTaskCard";
import { ArtifactCardV6 } from "../components/artifact/ArtifactCardV6";
import { ResponseEnvelopeRenderer } from "../components/response/ResponseEnvelopeRenderer";
import { CompanionDock, type DockMode } from "./CompanionDock";
import { PowerUpMentions, type ContextItem, type CommandItem } from "../../components/ui/PowerUpMentions";
import { SourceCard, type SourceItem } from "../../components/ui/SourceCard";
import { HinaBrainThinking } from "../../components/ui/HinaBrainThinking";
import { SteepAnalyticsBar } from "../../features/telemetry/SteepAnalyticsBar";
import { extractBrainThought } from "../../lib/brainThoughtExtractor";
import type { AssistantTurnPlan } from "../../contracts/assistantTurnPlan";
import { BrainOrchestrationPanel, useBrainState, ExecutionReceiptDrawer } from "../../features/brain";
import { useCapabilities, type DiscoveredModel } from "../../features/providers/hooks/useCapabilities";
import {
  useActionEngine,
  HinaSurface,
  ComposerSuggestionStrip,
  ReminderCard,
  ImageJobCard,
  SplitCard,
  matchLocalActionIntent,
  type HinaActionDraft,
} from "../../features/actions";


/** Isolated memo wrapper so brain panel re-renders don't cascade into the message list. */
function _stripInjectedGoalContext(raw: string | undefined | null): string {
  return String(raw || "")
    .replace(/\n*\[(?:Prior conversation context|ATTACHED REFERENCE FILES|ATTACHED VISUAL REFERENCES)[\s\S]*$/i, "")
    .trim();
}

const _HinaOsCommandStrip = memo(function HinaOsCommandStrip({
  isDark,
  isMobile,
}: {
  isDark: boolean;
  isMobile: boolean;
}) {
  const [telemetry, setTelemetry] = useState<{
    cpuPct?: number;
    activeJobs?: number;
    ownerAutoApprove?: boolean;
  } | null>(null);

  useEffect(() => {
    let mounted = true;
    const load = () => {
      fetch("/api/v1/cockpit/telemetry")
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (!mounted || !d?.ok) return;
          setTelemetry({
            cpuPct: typeof d.system?.cpu_percent === "number" ? d.system.cpu_percent : undefined,
            activeJobs: typeof d.counts?.active_jobs === "number" ? d.counts.active_jobs : undefined,
            ownerAutoApprove: Boolean(d.owner_auto_approve),
          });
        })
        .catch(() => {});
    };
    load();
    const timer = window.setInterval(load, 15000);
    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, []);

  const links = [
    { href: "/os", label: "Hina OS", icon: Cpu },
    { href: "/trendclip", label: "TrendClip", icon: Film },
    { href: "/scraper", label: "Maps Scraper", icon: MapPin },
    { href: "/integrations", label: telemetry?.ownerAutoApprove ? "Auto-Approve ON" : "Tools Policy", icon: ShieldCheck },
  ];

  return (
    <div
      data-testid="hina-os-live-strip"
      style={{
        flexShrink: 0,
        margin: isMobile ? "6px 10px 0" : "8px clamp(20px, 4vw, 56px) 0",
        padding: isMobile ? "6px 10px" : "6px 12px",
        borderRadius: 10,
        border: isDark ? "1px solid rgba(148, 163, 184, 0.16)" : "1px solid rgba(15, 23, 42, 0.08)",
        background: isDark ? "rgba(15, 23, 42, 0.62)" : "rgba(255, 255, 255, 0.88)",
        backdropFilter: "blur(10px)",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 8,
        flexWrap: "wrap",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
        <span
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 5,
            fontSize: 11,
            fontWeight: 700,
            color: isDark ? "#e2e8f0" : "#0f172a",
          }}
        >
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: "50%",
              background: telemetry?.ownerAutoApprove ? "#10b981" : "#38bdf8",
              boxShadow: telemetry?.ownerAutoApprove ? "0 0 8px rgba(16,185,129,0.65)" : "0 0 8px rgba(56,189,248,0.5)",
            }}
          />
          <span>Hina OS</span>
        </span>
        {!isMobile && telemetry && (
          <span style={{ fontSize: 11, color: isDark ? "#94a3b8" : "#64748b", whiteSpace: "nowrap" }}>
            {telemetry.cpuPct !== undefined ? `CPU ${Math.round(telemetry.cpuPct)}%` : "Ready"}
            {telemetry.activeJobs ? ` · ${telemetry.activeJobs} active job(s)` : ""}
            {telemetry.ownerAutoApprove ? " · Unattended Owner Mode" : ""}
          </span>
        )}
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
        {links.map((item) => {
          const Icon = item.icon;
          const isPolicyOn = item.href === "/integrations" && telemetry?.ownerAutoApprove;
          return (
            <a
              key={item.href}
              href={item.href}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 4,
                padding: isMobile ? "3px 7px" : "3px 9px",
                borderRadius: 999,
                fontSize: 11,
                fontWeight: 650,
                textDecoration: "none",
                border: isPolicyOn
                  ? "1px solid rgba(16, 185, 129, 0.35)"
                  : isDark
                    ? "1px solid rgba(255,255,255,0.12)"
                    : "1px solid #e2e8f0",
                background: isPolicyOn
                  ? isDark
                    ? "rgba(16, 185, 129, 0.14)"
                    : "#ecfdf5"
                  : isDark
                    ? "rgba(255,255,255,0.05)"
                    : "#f8fafc",
                color: isPolicyOn ? (isDark ? "#6ee7b7" : "#047857") : isDark ? "#cbd5e1" : "#334155",
              }}
            >
              <Icon size={11} />
              <span>{item.label}</span>
            </a>
          );
        })}
      </div>
    </div>
  );
});

const _BrainOrchestrationInline = memo(function BrainOrchestrationInline({
  agentSteps,
  isThinking,
  isSearching,
  searchQuery,
  currentAgentRunId,
  streamingText,
}: {
  agentSteps: Array<{ id: string; label: string; detail?: string; status: "pending" | "active" | "done" | "error" | "cancelled" }>;
  isThinking: boolean;
  isSearching: boolean;
  searchQuery: string;
  currentAgentRunId?: string;
  streamingText: string;
}) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const brainState = useBrainState({ agentSteps, isThinking, isSearching, searchQuery, currentAgentRunId, streamingText });
  if (brainState.status === "idle") return null;
  return (
    <div
      style={{
        width: "100%",
        maxWidth: 768,
        margin: "8px 0 14px 0",
        alignSelf: "flex-start",
      }}
    >
      <BrainOrchestrationPanel
        brainState={brainState}
        compact={Boolean(streamingText)}
        onOpenReceipts={() => setDrawerOpen(true)}
      />
      <ExecutionReceiptDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        turnId={currentAgentRunId}
      />
    </div>
  );
});

/* Local command registry fallback - used when /api/v1/commands is unavailable.
 * Rows listed in LOCAL_COMMAND_ACTIONS below are opened in this tab. */
const DEFAULT_COMMANDS: CommandItem[] = [
  { name: "goal", aliases: ["task", "objective"], label: "Goal Mode", description: "Autonomous multi-step goal execution with verification", descriptionShort: "Autonomous goal runner", icon: Target, color: "#e06c75", group: "agent", inputSchema: {}, capability: "agent-mode", riskLevel: "low-mutation", approvalPolicy: "automatic", availability: "configured", executionLocation: "api", examples: ["/goal build a modern hero section"] },
  { name: "agent", aliases: ["exa", "research-agent"], label: "Exa Agent", description: "Autonomous high-compute research, candidate analysis & structured synthesis", descriptionShort: "Autonomous Exa Agent", icon: Bot, color: "#6366f1", group: "agent", inputSchema: {}, capability: "agent-mode", riskLevel: "read", approvalPolicy: "automatic", availability: "configured", executionLocation: "api", examples: ["/agent analyze competitor landscape in fintech"] },
  { name: "deepresearch", aliases: ["investigate", "study"], label: "Deep Research", description: "Multi-source deep investigative research & evidence synthesis", descriptionShort: "Deep research matrix", icon: Globe, color: "#10b981", group: "research", inputSchema: {}, capability: "search-web", riskLevel: "read", approvalPolicy: "automatic", availability: "configured", executionLocation: "api", examples: ["/deepresearch latest breakthroughs in multimodal LLMs"] },
  { name: "code", aliases: ["fix", "develop"], label: "Autonomous Coding", description: "Self-repairing code generation, AST patch, and test validation", descriptionShort: "Code repair loop", icon: Sparkles, color: "#06b6d4", group: "agent", inputSchema: {}, capability: "agent-mode", riskLevel: "low-mutation", approvalPolicy: "automatic", availability: "configured", executionLocation: "api", examples: ["/code fix token streaming edge case in services.py"] },
  { name: "search", aliases: ["web", "research"], label: "Web Search", description: "Research a question with attributed sources", descriptionShort: "Research with sources", icon: Search, color: "#4FB989", group: "research", inputSchema: {}, capability: "search-web", riskLevel: "read", approvalPolicy: "automatic", availability: "configured", executionLocation: "api", examples: ["/search best coffee in Kathmandu"] },
  { name: "image", aliases: ["draw", "generate"], label: "Generate Image", description: "Open Image Studio to create an image locally", descriptionShort: "Create an image", icon: Sparkles, color: "#F36F9C", group: "creative", inputSchema: {}, capability: "generate-image", riskLevel: "read", approvalPolicy: "automatic", availability: "configured", executionLocation: "browser", examples: ["/image a sakura sunset"] },
  { name: "humanize", aliases: ["rewrite", "tone"], label: "Humanizer", description: "Open Humanizer Studio to rewrite text naturally", descriptionShort: "Rewrite text naturally", icon: Wand2, color: "#5B9DCF", group: "writing", inputSchema: {}, capability: "open-humanizer", riskLevel: "read", approvalPolicy: "automatic", availability: "configured", executionLocation: "browser", examples: ["/humanize"] },
  { name: "memory", aliases: ["remember"], label: "Memory", description: "Open your saved memories", descriptionShort: "Open memories", icon: Brain, color: "#B8A7F2", group: "personal", inputSchema: {}, capability: "remember-this", riskLevel: "read", approvalPolicy: "automatic", availability: "configured", executionLocation: "api", examples: ["/memory"] },
  { name: "walk", aliases: ["roam", "gait", "locomotion"], label: "Walk / Roam", description: "Toggle Hina's procedural walking locomotion and full-body roaming", descriptionShort: "Toggle walk roaming", icon: Footprints, color: "#ec4899", group: "companion", inputSchema: {}, capability: "walk-roam", riskLevel: "read", approvalPolicy: "automatic", availability: "configured", executionLocation: "browser", examples: ["/walk"] },
];

/* Palette rows whose handler is a surface in this browser tab. Selecting one
 * opens it through onCommand; the rest keep their /token for the composer. */
const LOCAL_COMMAND_ACTIONS: Record<string, string> = {
  memory: "remember-this",
  settings: "open-settings",
  avatar: "open-avatar-lab",
  walk: "toggle-walk-mode",
};

import { GenericResultRenderer } from "../../features/chat/components/GenericResultRenderer";
import { ResponseRenderer } from "../../components/ui/ResponseRenderer";
import { AgentActivityCard, type ActivityStep } from "../../features/chat/components/AgentActivityCard";
import { ActivityFeedV2 } from "../../features/chat/components/ActivityFeedV2";
import { LoopAgentRunPanel } from "../../features/chat/components/LoopAgentRunPanel";
import { SearchingLoader, WebSearchLoader } from "../../components/ui/SearchingLoader";
import { AvatarModelPicker } from "../../features/avatar/AvatarModelPicker";
import { AVATAR_REGISTRY, DEFAULT_AVATAR_FILE } from "../../features/avatar/avatarRegistry";
import { LazyAvatarPresence as AvatarPresence } from "../../features/avatar/LazyAvatarPresence";
import { ModelControlBar } from "../layout/ModelControlBar";
import type { PresenceMode } from "../../components/ui/AvatarPresence";
import type { ExecutiveMode } from "../layout/TopBarV6";
import { AdobeMotionTimeline } from "./AdobeMotionTimeline";
import { playStreamChunkSound } from "../../lib/uiSound";
import { PersonaModeSelector, type PersonaMode } from "../../features/persona";

function getProviderDisplayName(mode?: string): string {
  if (!mode) return "Provider";
  switch (mode) {
    case "cx-gateway": return "CX Gateway";
    case "anthropic-direct": return "Claude Direct";
    case "groq": return "Groq";
    case "real": return "Gemini";
    case "custom": return "Custom Gateway";
    case "agent-router": return "Bynara Router";
    case "codecraft": return "CodeCraft AI";
    case "pgsgrove": return "PGSGrove AI";
    case "seekai": return "SeekAI";
    case "tokentable": return "TokenTable";
    case "xkiro": return "XKiro AI";
    case "cavoti": return "Cavoti AI";
    case "apmix": return "APMIX.AI";
    case "oxion": return "Oxion AI";
    case "coarena": return "Coarena AI";
    case "cantrustai":
    case "cantrust": return "CanTrustAI (DeepSeek)";
    case "toptools": return "Top-Tools AI";
    case "tokenrouter": return "TokenRouter";
    default:
      return mode.charAt(0).toUpperCase() + mode.slice(1);
  }
}

interface WorkModeProps {
  companionId?: CompanionId;
  companionState: CompanionState;
  plan?: AssistantTurnPlan;
  messages: TranscriptMessage[];
  streamingText: string;
  partialTranscript: string;
  isThinking: boolean;
  isSearching?: boolean;
  searchQuery?: string;
  input: string;
  onInputChange: (value: string) => void;
  onSend: (customText?: string, attachmentRole?: AttachmentRole, agenticMode?: boolean, extraMedia?: any[]) => void;
  onAddMessage?: (message: TranscriptMessage) => void;
  onStop: () => void;
  disabled: boolean;
  isVoiceActive: boolean;
  onStartVoice: () => void;
  onStopVoice: () => void;
  voiceFeedback: { kind: string; label: string; detail?: string };
  powerUps: PowerUp[];
  onPowerUpToggle: (id: PowerUpId) => void;
  onCommand?: (action: string) => void;
  personaMode?: PersonaMode;
  onPersonaModeChange?: (mode: PersonaMode) => void;
  onResolveTool: (messageId: string, request: any, approved: boolean) => Promise<void>;
  autoRunTools: boolean;
  agentSteps: Array<{
    id: string;
    label: string;
    detail?: string;
    status: "pending" | "active" | "done" | "error" | "cancelled";
  }>;
  currentAgentRunId?: string;
  currentAgentConfirmationStepId?: string;
  backgroundBuild?: {
    runId: string;
    goal: string;
    status: string;
    phase?: string;
    headline?: string;
    elapsedMs?: number;
    step?: number;
    previewUrls?: string[];
    filesChanged?: string[];
    summary?: string;
  } | null;
  pendingApproval?: { stepId: string; actionName: string; command?: string; detail?: string } | null;
  approvalPending?: boolean;
  approvalError?: string | null;
  onCancelBackgroundBuild?: () => void;
  onCancelAgentRun?: () => void;
  onResumeAgentRun?: () => void;
  onConfirmAgentStep?: (approved: boolean) => void;
  onRecoverAgentRun?: () => void;
  onWelcomeAction: (action: string) => void;
  attachedImage: string | null;
  onImageAttach: (image: string | null) => void;
  // Walking locomotion mode
  isWalking?: boolean;
  onToggleWalk?: () => void;
  // Companion & Avatar Props
  avatarModel?: string;
  avatarMode?: PresenceMode;
  onChangeAvatarMode?: (mode: PresenceMode) => void;
  avatarPresentation?: any;
  onOpenAvatarLab?: () => void;
  onSelectModel?: (modelUrl: string) => void;
  availableModels?: any;
  companionName?: string;
  jawEnergy?: number | React.MutableRefObject<number>;
  speakingRef?: React.MutableRefObject<boolean>;
  visemeEvents?: React.MutableRefObject<any[]>;
  audioStartTimeRef?: React.MutableRefObject<number>;
  speechBridge?: React.MutableRefObject<any>;
  // Provider micro-status & fallback props
  activeProviderMode?: string;
  activeProviderModel?: string | null;
  providerHealth?: ProviderHealth;
  providerLatencyMs?: number | null;
  /** Brain a recovery button may offer: the strongest one whose last live call answered. */
  brainRecovery?: RecoveryBrain | null;
  onSelectProvider?: (mode: string, modelId?: string) => void;
  onRetry?: () => void;
  /** Re-answer the latest user message from the transcript before it. */
  onRegenerate?: () => void;
  /** Replace a user message with new text and answer again from there. */
  onEditMessage?: (messageId: string, text: string) => void;
  onOpenLibrary?: () => void;
  onOpenImages?: () => void;
  providerOptions?: any[];
  getModelOptions?: (mode: any) => Array<{ id: string; label: string; isDefault: boolean }>;
  imageEngine?: string;
  onSelectImageEngine?: (engine: string) => void;
  voiceEngine?: string;
  onSelectVoiceEngine?: (engine: string) => void;
  onOpenSettings?: () => void;
  conversationId?: string;
  onOpenTerminal?: (initialCommand?: string) => void;
  onOpenVault?: () => void;
  isDark?: boolean;
  executiveMode?: ExecutiveMode;
  onExecutiveModeChange?: (mode: ExecutiveMode) => void;
}

export function WorkMode({
  companionId = "hinaa",
  companionState,
  plan,
  messages,
  streamingText,
  partialTranscript,
  isThinking,
  isSearching = false,
  searchQuery,
  isDark = false,
  input,
  onInputChange,
  onSend,
  onAddMessage,
  onStop,
  disabled,
  isVoiceActive,
  onStartVoice,
  onStopVoice,
  onOpenTerminal,
  onOpenVault,
  onResolveTool,
  agentSteps,
  currentAgentRunId,
  currentAgentConfirmationStepId,
  backgroundBuild = null,
  pendingApproval = null,
  approvalPending = false,
  approvalError = null,
  onCancelBackgroundBuild,
  onCancelAgentRun,
  onResumeAgentRun,
  onConfirmAgentStep,
  onRecoverAgentRun,
  onWelcomeAction,
  powerUps,
  onPowerUpToggle,
  onCommand,
  personaMode = "companion",
  onPersonaModeChange,
  attachedImage,
  onImageAttach,
  isWalking: isWalkingProp,
  onToggleWalk,
  avatarModel = DEFAULT_AVATAR_FILE,
  avatarMode = "portrait",
  onChangeAvatarMode,
  avatarPresentation,
  onOpenAvatarLab,
  onSelectModel,
  companionName = "HINAA",
  jawEnergy,
  speakingRef,
  visemeEvents,
  audioStartTimeRef,
  speechBridge,
  activeProviderMode,
  activeProviderModel,
  providerHealth = "unknown",
  providerLatencyMs,
  brainRecovery,
  onSelectProvider,
  onRetry,
  onRegenerate,
  onEditMessage,
  providerOptions,
  getModelOptions,
  imageEngine,
  onSelectImageEngine,
  voiceEngine,
  onSelectVoiceEngine,
  onOpenSettings,
  conversationId,
  executiveMode,
  onExecutiveModeChange,
}: WorkModeProps) {
  const { scrollRef, endRef, showJump, scrollToBottom } = useAutoScroll([messages, streamingText, partialTranscript]);
  const [visibleWindowCount, setVisibleWindowCount] = useState(80);
  const [upperBuildExpanded, setUpperBuildExpanded] = useState(false);
  const [dismissedBuildRunId, setDismissedBuildRunId] = useState<string | null>(null);
  const [activeLoopTaskId, setActiveLoopTaskId] = useState<string | null>(null);

  const launchLoopTask = useCallback(async (goalText: string) => {
    const clean = goalText.trim();
    if (!clean) return;
    try {
      const res = await fetch("/api/loop/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          goal_title: clean,
          verification_command: ["true"],
          max_turns: 8,
        }),
      });
      if (res.ok) {
        const payload = (await res.json()) as { task_id?: string };
        if (payload.task_id) setActiveLoopTaskId(payload.task_id);
      }
    } catch {
      // Non-fatal if loop harness isn't reachable
    }
  }, []);
  const deduplicatedMessages = useMemo(() => {
    const seen = new Set<string>();
    const deduped: TranscriptMessage[] = [];
    for (let i = 0; i < messages.length; i++) {
      const msg = messages[i];
      if (seen.has(msg.id)) continue;
      seen.add(msg.id);
      if (
        msg.role === "assistant" &&
        deduped.length > 0 &&
        deduped[deduped.length - 1].role === "assistant" &&
        deduped[deduped.length - 1].text.trim() === msg.text.trim()
      ) {
        continue;
      }
      deduped.push(msg);
    }
    return deduped;
  }, [messages]);

  const lastAssistantId = useMemo(() => {
    const last = deduplicatedMessages[deduplicatedMessages.length - 1];
    const hasUserTurn = deduplicatedMessages.some((m) => m.role === "user");
    return last?.role === "assistant" && hasUserTurn ? last.id : undefined;
  }, [deduplicatedMessages]);
  const canRegenerate = Boolean(onRegenerate) && !isThinking && !streamingText;
  // WorkMessage's memo ignores callback identity, so hand it ref-backed stable callbacks.
  const regenerateRef = useRef(onRegenerate);
  regenerateRef.current = onRegenerate;
  const editRef = useRef(onEditMessage);
  editRef.current = onEditMessage;
  const stableRegenerate = useCallback(() => regenerateRef.current?.(), []);
  const stableEdit = useCallback((messageId: string, text: string) => editRef.current?.(messageId, text), []);
  // Real capability discovery: providers + models actually configured on the
  // backend. The composer's model menu renders from this, so the user always
  // sees exactly what the runtime can answer with (never a fabricated list).
  const discoveredCapabilities = useCapabilities();
  const discoveredModels = discoveredCapabilities.models;
  const discoveredProviders = discoveredCapabilities.providers;
  const backendConnected = discoveredCapabilities.runtime.backendConnected;
  const [showMentions, setShowMentions] = useState(false);
  const [mentionFilter, setMentionFilter] = useState("");
  const [mentionCursorPos, setMentionCursorPos] = useState(0);
  const [trigger, setTrigger] = useState<"@" | "/">("@");
  const [commands, setCommands] = useState<CommandItem[]>([]);
  const [dockMode, setDockMode] = useState<DockMode>(() => {
    try {
      const saved = localStorage.getItem("hinaa_companion_dock_mode");
      if (saved && ["right", "left", "floating", "compact", "hidden"].includes(saved)) {
        return saved as DockMode;
      }
    } catch {}
    return "right";
  });

  const handleDockModeChange = (mode: DockMode) => {
    setDockMode(mode);
    try {
      localStorage.setItem("hinaa_companion_dock_mode", mode);
    } catch {}
  };

  const [internalWalking, setInternalWalking] = useState<boolean>(() => {
    try {
      return localStorage.getItem("hinaa_walk_mode") === "true";
    } catch {
      return false;
    }
  });
  const isWalking = isWalkingProp !== undefined ? isWalkingProp : internalWalking;

  const handleToggleWalk = useCallback(() => {
    onToggleWalk?.();
    setInternalWalking((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("hinaa_walk_mode", String(next));
      } catch {}
      return next;
    });
  }, [onToggleWalk]);

  useEffect(() => {
    const handleToggleWalkEvent = () => handleToggleWalk();
    window.addEventListener("hinaa:toggle-walk-mode", handleToggleWalkEvent);
    return () => window.removeEventListener("hinaa:toggle-walk-mode", handleToggleWalkEvent);
  }, [handleToggleWalk]);

  // Generative streaming text audio feedback (sci-fi teletype chatter)
  const prevStreamingTextLenRef = useRef(0);
  useEffect(() => {
    const isActivelyStreaming = (companionState === "speaking" || companionState === "thinking") && Boolean(streamingText);
    if (isActivelyStreaming && streamingText.length > prevStreamingTextLenRef.current) {
      playStreamChunkSound();
    }
    prevStreamingTextLenRef.current = isActivelyStreaming ? streamingText.length : 0;
  }, [streamingText, companionState]);

  const [showModelPicker, setShowModelPicker] = useState<boolean>(false);
  const modelPickerTriggerRef = useRef<HTMLButtonElement>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);
  const liveVision = useLiveVision(conversationId);

  const handleImageFile = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = () => {
        if (typeof reader.result === "string") {
          onImageAttach(reader.result);
        }
      };
      reader.readAsDataURL(file);
    }
    e.target.value = "";
  }, [onImageAttach]);

  const handlePaste = useCallback((e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (items) {
      for (let i = 0; i < items.length; i++) {
        if (items[i].type.startsWith("image/")) {
          const file = items[i].getAsFile();
          if (file) {
            const reader = new FileReader();
            reader.onload = () => {
              if (typeof reader.result === "string") {
                onImageAttach(reader.result);
              }
            };
            reader.readAsDataURL(file);
            e.preventDefault();
            break;
          }
        }
      }
    }
  }, [onImageAttach]);

  const [isMobile, setIsMobile] = useState<boolean>(() => {
    if (typeof window !== "undefined") {
      return window.innerWidth <= 768;
    }
    return false;
  });
  const [mobileTab, setMobileTab] = useState<"chat" | "avatar">("chat");

  useEffect(() => {
    const handleResize = () => {
      setIsMobile(window.innerWidth <= 768);
    };
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  const [internalImageEngine, setInternalImageEngine] = useState<string>(() => {
    try {
      const prefs = localStorage.getItem("hinaa-model-prefs");
      return prefs ? JSON.parse(prefs).imageEngine || "auto" : "auto";
    } catch { return "auto"; }
  });
  const [internalVoiceEngine, setInternalVoiceEngine] = useState<string>(() => {
    try {
      const prefs = localStorage.getItem("hinaa-model-prefs");
      return prefs ? JSON.parse(prefs).voiceEngine || "auto" : "auto";
    } catch { return "auto"; }
  });

  const [goalModeEnabled, setGoalModeEnabled] = useState<boolean>(() => {
    try {
      return localStorage.getItem("hinaa_goal_mode") === "true";
    } catch {
      return false;
    }
  });
  const toggleGoalMode = useCallback(() => {
    setGoalModeEnabled((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("hinaa_goal_mode", String(next));
      } catch {}
      return next;
    });
  }, []);

  const [contextChips, setContextChips] = useState<ContextChip[]>(() => {
    try {
      const saved = localStorage.getItem("hinaa_context_chips");
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed) && parsed.length > 0) {
          // Filter out legacy fake default chips
          const filtered = parsed.filter((c: any) => c.id !== "p1" && c.id !== "r1" && c.id !== "i1");
          return filtered;
        }
      }
    } catch {}
    return [];
  });

  const handleRemoveChip = useCallback((id: string) => {
    setContextChips((prev) => {
      const next = prev.filter((c) => c.id !== id);
      try {
        localStorage.setItem("hinaa_context_chips", JSON.stringify(next));
      } catch {}
      return next;
    });
  }, []);

  const [actionMode, setActionMode] = useState<ActionMode>("chat");
  const [intelligenceLevel, setIntelligenceLevel] = useState<IntelligenceLevel>("auto");

  useEffect(() => {
    if (!executiveMode) return;
    if (executiveMode === "deep-reasoning") {
      setIntelligenceLevel("deep");
      setActionMode("chat");
    } else if (executiveMode === "research") {
      setActionMode("research");
      setIntelligenceLevel("deep");
    } else if (executiveMode === "report") {
      setActionMode("chat");
      setIntelligenceLevel("deep");
    } else if (executiveMode === "chat") {
      setActionMode("chat");
      setIntelligenceLevel("auto");
    }
  }, [executiveMode]);
  const [localTopic, setLocalTopic] = useState<string | null>(null);

  const activeTopic = localTopic !== null ? (localTopic || null) : (searchQuery || (plan as any)?.topic || null);

  // HINA Action Engine & Motion System ("The Walk" + Non-blocking Suggestion Strip)
  const {
    suggestion,
    activeDraft,
    committedActions,
    adoptSuggestion,
    dismissSuggestion,
    commitAction,
    dismissDraft,
    removeCommittedAction,
    updateCommittedAction,
  } = useActionEngine(input, () => onInputChange(""));

  const handleCommitAction = useCallback(
    (draft: HinaActionDraft) => {
      commitAction(draft);
      const data = draft.fields?.data as any;
      let text = `Action committed: ${data?.title || draft.intent}`;

      if (draft.intent === "reminder.create") {
        text = `Reminder scheduled: ${data?.title || "Reminder"} · ${data?.when || ""}`;
      } else if (draft.intent === "pdf.doc") {
        text = `Generating PDF document: "${data?.title || "Document"}"`;
        // Trigger actual PDF generation command through chat so backend compiles it
        if (data?.title) {
          onSend(`/pdf ${data.title}`);
        }
      } else if (draft.intent === "image.job") {
        text = `Generating artwork for "${data?.prompt || "image"}"`;
        if (data?.prompt) {
          onSend(`/image ${data.prompt}`);
        }
      } else if (draft.intent === "timer.start") {
        text = `Timer started: ${data?.label || "Timer"} · ${Math.round((data?.durationSeconds || 0) / 60)}:00`;
      } else if (draft.intent === "split") {
        text = `Bill split: ${data?.currency || "₹"}${data?.totalAmount || 0} ÷ ${data?.peopleCount || 1} = ${data?.currency || "₹"}${data?.perPerson || 0} each`;
      } else if (draft.intent === "checklist.create") {
        text = `Checklist created: ${data?.title || "Checklist"} (${data?.items?.length || 0} items)`;
      } else if (draft.intent === "event.create") {
        text = `Event scheduled: ${data?.title || "Event"} · ${data?.dateStr || ""}, ${data?.timeStr || ""}`;
      }

      if (onAddMessage) {
        onAddMessage({
          id: `action-${draft.intent}-${Date.now()}`,
          role: "assistant",
          text,
          createdAt: new Date().toISOString(),
          actionDraft: {
            ...draft,
            status: "success",
          },
        });
      }
    },
    [commitAction, onAddMessage, onSend]
  );

  const handleComposerSend = useCallback(
    (options?: {
      mode?: ActionMode;
      intelligence?: IntelligenceLevel;
      attachmentRole?: AttachmentRole;
      isGoalMode?: boolean;
      text?: string;
      attachedMedia?: any[];
    }) => {
      // Flow B: Enter ALWAYS sends normal chat text! Never block or hijack user input!
      let text = (options?.text ?? input).trim();
      const extraMedia = options?.attachedMedia;
      if (!text && !attachedImage && !(extraMedia && extraMedia.length > 0)) return;

      if (text === "/walk" || text === "/roam") {
        window.dispatchEvent(new CustomEvent("hinaa:toggle-walk-mode"));
        onInputChange("");
        return;
      }

      if (/^\/loop\s+\S/i.test(text)) {
        const goalTxt = text.replace(/^\/loop\s+/i, "").trim();
        void launchLoopTask(goalTxt);
        onInputChange("");
        return;
      }

      // Auto-attach Live Eyes screen frame if active and no manual picture attached
      if (liveVision.isActive && !attachedImage) {
        const frame = liveVision.grabFrame() || liveVision.latestFrame;
        if (frame) {
          onImageAttach(frame);
        }
      }

      // Clear any pending suggestion strip or draft so conversation proceeds cleanly
      if (suggestion) {
        dismissSuggestion();
      }
      if (activeDraft) {
        dismissDraft();
      }

      const mode = options?.mode;
      const isGoal = options?.isGoalMode ?? goalModeEnabled;

      // Cleanse accidental /image prefix if followed by normal conversational input or negation
      if (/^\/image\s+/i.test(text)) {
        const withoutTag = text.replace(/^\/image\s+/i, "").trim();
        const isConversational =
          !withoutTag ||
          /^(?:hey|hi|hello|no\b|don'?t|dont|stop|cancel|why|what|who|how|can you|babe|meri\s+jaan|sun|suno|kya|kaise|main|namaste|hina|tell|explain)\b/i.test(withoutTag) ||
          /\b(?:no\s+images?|don'?t\s+need|dont\s+need|not\s+need|stop\s+generating|why\s+are\s+you|tag|getting\s+that\s+tag)\b/i.test(withoutTag);
        if (isConversational) {
          text = withoutTag;
        }
      }

      if ((isGoal || mode === "goal") && !text.startsWith("/goal")) {
        text = `/goal ${text}`;
      } else if (mode === "research" && !text.startsWith("/search") && !text.startsWith("/research")) {
        text = `/search ${text}`;
      } else if (mode === "code" && !text.startsWith("/code")) {
        text = `/code ${text}`;
      }

      const explicitAgentic = mode === "code" || isGoal || mode === "goal";
      if (explicitAgentic) {
        if (extraMedia && extraMedia.length > 0) {
          onSend(text, options?.attachmentRole, true, extraMedia);
        } else {
          onSend(text, options?.attachmentRole, true);
        }
      } else if (extraMedia && extraMedia.length > 0) {
        onSend(text, options?.attachmentRole, undefined, extraMedia);
      } else {
        onSend(text, options?.attachmentRole);
      }

      // Reset one-shot action mode back to normal chat so it never sticks to subsequent turns
      if (actionMode !== "chat" && !isGoal) {
        setActionMode("chat");
      }

      // Requirements 1 & 2: Object stays IN THE THREAD
      const detected = matchLocalActionIntent(text);
      if (detected && onAddMessage) {
        const data = detected.fields?.data as any;
        if (detected.intent === "reminder.create") {
          onAddMessage({
            id: `action-reminder-${Date.now()}`,
            role: "assistant",
            text: `Reminder scheduled: ${data?.title || "Reminder"} · ${data?.when || ""}`,
            createdAt: new Date().toISOString(),
            actionDraft: {
              ...detected,
              status: "success",
            },
          });
        }
      }
    },
    [input, attachedImage, goalModeEnabled, onSend, suggestion, activeDraft, dismissSuggestion, dismissDraft, onAddMessage]
  );

  const currentAvatarDef = AVATAR_REGISTRY.find((a) => a.fileUrl === avatarModel);
  const currentModelName = currentAvatarDef?.name || "Hinaa (Original)";

  const toolActivitySteps: ActivityStep[] = useMemo(() => {
    // Only inspect the assistant message of the current active turn to avoid leaking previous turns' completed tools
    const lastMessage = messages.length > 0 ? messages[messages.length - 1] : null;
    const activity =
      lastMessage && lastMessage.role === "assistant" ? lastMessage.toolActivity || [] : [];

    const toStep = (act: (typeof activity)[number], index: number): ActivityStep => ({
      id: act.id,
      toolName: act.id,
      title: act.label || `Running ${act.id}`,
      status:
        act.status === "complete" || act.status === "completed"
          ? ("completed" as const)
          : act.status === "error" || act.status === "failed"
            ? ("failed" as const)
            : act.status === "cancelled"
              ? ("cancelled" as const)
              : act.status === "pending"
                ? ("pending" as const)
                : ("running" as const),
      stepNumber: index + 1,
      totalSteps: activity.length,
    });

    // The turn stream closes long before the action it proposed finishes: a
    // PDF keeps being built against /tools/execute for tens of seconds while
    // `isThinking` is already false. Gating these rows on the turn made a
    // genuinely running tool invisible. Pending proposals are excluded — they
    // have their own ApprovalCard, and "Active Execution" would over-claim an
    // action that has not been allowed yet.
    if (!isThinking) {
      return activity.filter((act) => act.status === "running").map(toStep);
    }
    return activity.map(toStep);
  }, [isThinking, messages]);

  const convertedActivitySteps: ActivityStep[] = useMemo(() => {
    if (toolActivitySteps.length > 0) return toolActivitySteps;

    if (agentSteps.length > 0) {
      return agentSteps.map((step, index, arr) => ({
        id: step.id,
        title: step.label,
        status: step.status === "done"
          ? ("completed" as const)
          : step.status === "error"
            ? ("failed" as const)
            : step.status === "cancelled"
              ? ("cancelled" as const)
              : step.status === "pending"
                ? ("pending" as const)
                : ("running" as const),
        message: step.detail,
        stepNumber: index + 1,
        totalSteps: arr.length,
      }));
    }

    return [];
  }, [toolActivitySteps, agentSteps]);

  const isBgRunning = Boolean(backgroundBuild && (backgroundBuild.status === "running" || backgroundBuild.status === "awaiting_approval"));
  const isAgentActive = isBgRunning || ((Boolean(currentAgentRunId) || agentSteps.length > 0) && agentSteps.some((s) => s.status === "active" || s.status === "pending"));
  const isToolActive = toolActivitySteps.some((s) => s.status === "running");
  const isExecutionLive = isAgentActive || isToolActive;

  // What a recovery button may promise. `null` means no gateway answered its
  // last live call, and the honest UI then says so rather than naming a model.
  const recoveryLabel = brainRecovery ? getProviderDisplayName(brainRecovery.mode) : null;

  const [commandRegistryLoaded, setCommandRegistryLoaded] = useState(false);
  const showWelcome =
    messages.length <= 1 &&
    !streamingText &&
    !partialTranscript &&
    companionState === "idle" &&
    !isVoiceActive;

  // Fetch command registry on mount
  useEffect(() => {
    async function fetchCommands() {
      try {
        const res = await fetch("/api/v1/commands");
        const data = await res.json();
        const raw: any[] = data.commands || [];
        const fetched: CommandItem[] = raw.map((cmd) => ({
          name: cmd.name || "",
          aliases: cmd.aliases || [],
          label: cmd.label || (cmd.name ? cmd.name.charAt(0).toUpperCase() + cmd.name.slice(1) : "Command"),
          description: cmd.description || "",
          descriptionShort: cmd.descriptionShort || cmd.description || "",
          icon: cmd.name === "search" || cmd.name === "web" ? Search : (cmd.name === "memory" ? Brain : Sparkles),
          color: cmd.color || (cmd.name === "search" ? "#0891b2" : "#F36F9C"),
          group: cmd.group || "Commands",
          inputSchema: cmd.inputSchema || {},
          capability: cmd.capability || "",
          riskLevel: cmd.riskLevel || "read",
          approvalPolicy: cmd.approvalPolicy || "automatic",
          availability: cmd.availability || "available",
          executionLocation: cmd.executionLocation || "api",
          examples: cmd.examples || [],
        }));
        setCommands(fetched.length > 0 ? fetched : DEFAULT_COMMANDS);
        setCommandRegistryLoaded(true);
      } catch (e) {
        console.warn("Failed to load command registry, using local commands:", e);
        setCommands(DEFAULT_COMMANDS);
        setCommandRegistryLoaded(true);
      }
    }
    fetchCommands();
  }, []);

  // Build context items from available data
  const availableContexts = useMemo((): ContextItem[] => {
    const items: ContextItem[] = [
      { id: "project", kind: "project", label: "Current Project", description: "Reference the active project", icon: AtSign, color: "#7c3aed", sourceId: "current", access: "read" },
      { id: "conversation", kind: "conversation", label: "This Conversation", description: "Reference recent messages", icon: AtSign, color: "#14b8a6", sourceId: "current", access: "read" },
      { id: "memory", kind: "memory", label: "Saved Memories", description: "Reference your saved memories", icon: AtSign, color: "#ec4899", sourceId: "memories", access: "read" },
    ];
    // Add project files if available
    if (messages.some(m => m.text?.includes(".py") || m.text?.includes(".ts"))) {
      items.push({ id: "files", kind: "file", label: "Project Files", description: "Reference project files", icon: AtSign, color: "#0891b2", sourceId: "files", access: "read" });
    }
    return items;
  }, [messages]);

  // contexts are driven by the useMemo above; no separate state copy needed

  const replacePaletteToken = useCallback(
    (replacement: string) => {
      const tokenEnd = mentionCursorPos + 1 + mentionFilter.length;
      onInputChange(`${input.slice(0, mentionCursorPos)}${replacement}${input.slice(tokenEnd)}`);
      setShowMentions(false);
      setMentionFilter("");
    },
    [input, mentionCursorPos, mentionFilter, onInputChange],
  );

  const handleContextSelect = useCallback(
    (context: ContextItem) => {
      replacePaletteToken(`@${context.kind}:${context.sourceId} `);
    },
    [replacePaletteToken],
  );

  const handleCommandSelect = useCallback(
    (command: CommandItem) => {
      const action = LOCAL_COMMAND_ACTIONS[command.name];
      if (action === "toggle-walk-mode") {
        replacePaletteToken("");
        window.dispatchEvent(new CustomEvent("hinaa:toggle-walk-mode"));
        return;
      }
      if (action) {
        replacePaletteToken("");
        onCommand?.(action);
        return;
      }
      replacePaletteToken(`/${command.name} `);
    },
    [replacePaletteToken, onCommand],
  );

  // Find tool approval requests
  const toolApprovals: Array<{
    messageId: string;
    request: any;
    status: string;
  }> = [];
  for (const msg of messages) {
    if (msg.toolActivity) {
      for (const activity of msg.toolActivity) {
        if (activity.status === "pending") {
          const plan = msg.plan;
          const toolReq = plan?.toolRequests?.find(
            (t: any) => t.toolName === activity.id
          );
          if (toolReq) {
            toolApprovals.push({
              messageId: msg.id,
              request: {
                id: activity.id,
                toolName: toolReq.toolName,
                action: (toolReq as any).description || toolReq.toolName,
                description: `Proposed: ${toolReq.toolName}`,
                parameters: toolReq.parameters,
                riskLevel: "local" as const,
                requiresApproval: true,
              },
              status: activity.status,
            });
          }
        }
      }
    }
  }

  const renderCompanionPanel = () => {
    if (dockMode === "hidden") return null;
    return (
      <CompanionDock
        dockMode={dockMode}
        onChangeDockMode={handleDockModeChange}
        companionId={companionId}
        companionState={companionState}
        plan={plan}
        avatarModel={avatarModel}
        avatarMode={avatarMode}
        onChangeAvatarMode={onChangeAvatarMode}
        avatarPresentation={avatarPresentation}
        companionName={companionName}
        jawEnergy={jawEnergy}
        speakingRef={speakingRef}
        visemeEvents={visemeEvents}
        audioStartTimeRef={audioStartTimeRef}
        speechBridge={speechBridge}
        onSelectModel={onSelectModel}
        onOpenAvatarLab={onOpenAvatarLab}
        isVoiceActive={isVoiceActive}
        onToggleVoice={isVoiceActive ? onStopVoice : onStartVoice}
        streamingText={streamingText}
        partialTranscript={partialTranscript}
        lastAssistantText={
          plan?.spokenText ||
          plan?.displayText ||
          (() => {
            const raw = messages.filter((m) => m.role === "assistant").slice(-1)[0]?.text;
            if (!raw) return "";
            try {
              const parsed = JSON.parse(raw);
              return parsed.spokenText || parsed.displayText || raw;
            } catch {
              return raw;
            }
          })()
        }
        isDark={isDark}
        isWalking={isWalking}
        onToggleWalk={handleToggleWalk}
      />
    );
  };

  return (
    <div
      data-testid="work-mode"
      className="hinaa-work-surface"
      style={{
        display: "flex",
        flexDirection: "column",
        height: "100%",
        minHeight: 0,
        overflow: "hidden",
        background: "var(--bg-canvas)",
      }}
    >
      {/* ── Mobile View Switcher: [💬 Chat] [🌸 3D Avatar] ── */}
      {isMobile && avatarModel && (
        <div
          data-testid="mobile-mode-switcher"
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "6px 12px",
            background: isDark ? "rgba(11, 13, 20, 0.95)" : "var(--bg-surface)",
            borderBottom: isDark ? "1px solid rgba(255, 255, 255, 0.06)" : "1px solid var(--border-subtle)",
            flexShrink: 0,
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              background: "var(--bg-surface-raised, rgba(0,0,0,0.05))",
              padding: "2px",
              borderRadius: "20px",
              border: "1px solid var(--border-subtle)",
            }}
          >
            <button
              type="button"
              data-testid="mobile-tab-chat"
              onClick={() => setMobileTab("chat")}
              style={{
                padding: "3px 12px",
                borderRadius: "16px",
                border: "none",
                background: mobileTab === "chat" ? "var(--accent)" : "transparent",
                color: mobileTab === "chat" ? "#ffffff" : "var(--text-secondary)",
                fontSize: "0.74rem",
                fontWeight: 600,
                cursor: "pointer",
                transition: "all 150ms ease",
              }}
            >
              💬 Chat
            </button>
            <button
              type="button"
              data-testid="mobile-tab-avatar"
              onClick={() => setMobileTab("avatar")}
              style={{
                padding: "3px 12px",
                borderRadius: "16px",
                border: "none",
                background: mobileTab === "avatar" ? "var(--accent)" : "transparent",
                color: mobileTab === "avatar" ? "#ffffff" : "var(--text-secondary)",
                fontSize: "0.74rem",
                fontWeight: 600,
                cursor: "pointer",
                transition: "all 150ms ease",
              }}
            >
              🌸 3D Avatar
            </button>
          </div>
        </div>
      )}

      {/* ── Adobe 3D Motion Timeline & Telemetry Scrubber (Desktop Only) ── */}
      {!isMobile && (
        <AdobeMotionTimeline
          isDark={isDark}
          activeModel={activeProviderModel || activeProviderMode || "qwen3.8-max"}
          latencyMs={plan?.latencyMs ?? undefined}
          tokensUsed={messages.reduce((acc, m) => acc + Math.round((m.content?.length || 0) / 4), 1420)}
          totalTokens={128000}
          isWalking={isWalking}
          onToggleWalk={handleToggleWalk}
          onOpenTerminal={() => onOpenTerminal?.()}
          isVoiceActive={isVoiceActive}
          companionState={companionState}
          messageCount={messages.length}
          showCompanionButton={Boolean(avatarModel) && dockMode === "hidden"}
          onShowCompanion={() => handleDockModeChange("right")}
        />
      )}

      {/* ── Voice Active Banner ───────────────────────── */}
      {isVoiceActive && (
        <div
          role="status"
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "8px 16px",
            background: "var(--accent-pale, rgba(235, 111, 146, 0.12))",
            borderBottom: "1px solid var(--border-subtle)",
            flexShrink: 0,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "var(--text-xs)", color: "var(--text-primary)" }}>
            <AudioLines size={16} color="var(--accent)" />
            <span>HINAA Live Voice is active — speaking & listening</span>
          </div>
          <button
            type="button"
            aria-label="Done"
            onClick={onStopVoice}
            style={{
              padding: "4px 14px",
              borderRadius: 999,
              background: "var(--accent)",
              color: "#ffffff",
              border: "none",
              cursor: "pointer",
              fontWeight: 700,
              fontSize: "var(--text-xs)",
            }}
          >
            Done
          </button>
        </div>
      )}

      {/* ── Main Area ───────────────────────────────── */}
      {isMobile && mobileTab === "avatar" && avatarModel ? (
        <div
          data-testid="mobile-avatar-screen"
          style={{
            flex: 1,
            display: "flex",
            flexDirection: "column",
            position: "relative",
            width: "100%",
            height: "100%",
            overflow: "hidden",
            background: "var(--bg-canvas)",
          }}
        >
          {/* Top Floating Bar: Avatar Picker & Model Name */}
          <div
            style={{
              position: "absolute",
              top: 12,
              left: 12,
              right: 12,
              zIndex: 30,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "6px 12px",
              borderRadius: 24,
              background: "var(--bg-surface-raised, rgba(255, 255, 255, 0.9))",
              backdropFilter: "blur(12px)",
              boxShadow: "0 4px 20px rgba(0,0,0,0.1)",
              border: "1px solid var(--border-subtle)",
            }}
          >
            <div style={{ position: "relative" }}>
              <button
                ref={modelPickerTriggerRef}
                type="button"
                aria-label="Switch Avatar Model"
                onClick={() => setShowModelPicker((prev) => !prev)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "4px 10px",
                  borderRadius: "16px",
                  border: "1px solid var(--border-default)",
                  background: "var(--bg-surface)",
                  color: "var(--text-primary)",
                  fontSize: "var(--text-xs)",
                  fontWeight: 650,
                  cursor: "pointer",
                  maxWidth: "100%",
                  minWidth: 0,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                <Sparkles size={13} color="var(--accent)" style={{ flexShrink: 0 }} />
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 }}>{currentModelName}</span>
              </button>
              <AvatarModelPicker
                isOpen={showModelPicker}
                onClose={() => setShowModelPicker(false)}
                triggerRef={modelPickerTriggerRef}
                currentModel={avatarModel}
                onSelectModel={(url) => {
                  onSelectModel?.(url);
                  setShowModelPicker(false);
                }}
                onOpenAvatarLab={onOpenAvatarLab}
              />
            </div>

            <button
              type="button"
              data-testid="mobile-back-to-chat"
              onClick={() => setMobileTab("chat")}
              style={{
                padding: "4px 12px",
                borderRadius: "16px",
                border: "none",
                background: "var(--accent-pale)",
                color: "var(--accent)",
                fontSize: "var(--text-xs)",
                fontWeight: 650,
                cursor: "pointer",
              }}
            >
              Open Chat 💬
            </button>
          </div>

          {/* Dedicated Full Portrait 3D VRM Canvas */}
          <div style={{ flex: 1, position: "relative", width: "100%", height: "100%" }}>
            <AvatarPresence
              mode={avatarMode === "hidden" ? "portrait" : avatarMode}
              state={companionState}
              liveStatus={{ active: isVoiceActive, paused: false, detail: isVoiceActive ? "listening" : "", status: companionState === "speaking" ? "idle" : "listening", microphoneLevel: 0 }}
              jawEnergy={typeof jawEnergy === "object" ? jawEnergy : undefined}
              speakingRef={speakingRef}
              visemeEvents={visemeEvents}
              audioStartTimeRef={audioStartTimeRef}
              modelUrl={avatarModel}
              presentation={avatarPresentation}
              onModeChange={onChangeAvatarMode}
              expressionText={companionState === "speaking" ? (streamingText || (messages.filter((m) => m.role === "assistant").slice(-1)[0]?.text) || plan?.displayText) : undefined}
              isWalking={isWalking}
              onToggleWalk={handleToggleWalk}
              plan={plan}
            />

          </div>

          {/* Bottom Floating Card: Live Speech Subtitle & Push to Talk */}
          <div
            style={{
              position: "absolute",
              bottom: 16,
              left: 16,
              right: 16,
              zIndex: 30,
              display: "flex",
              flexDirection: "column",
              gap: 10,
            }}
          >
            {(streamingText || partialTranscript || (messages.length > 0 && messages[messages.length - 1].role === "assistant")) && (
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                style={{
                  padding: "12px 16px",
                  borderRadius: "18px",
                  background: "var(--bg-surface-raised, rgba(255, 255, 255, 0.9))",
                  backdropFilter: "blur(16px)",
                  boxShadow: "0 8px 30px rgba(0,0,0,0.15)",
                  border: "1px solid var(--border-subtle)",
                  fontSize: "0.85rem",
                  lineHeight: 1.4,
                  color: "var(--text-primary)",
                  maxHeight: 120,
                  overflowY: "auto",
                  minWidth: 0,
                  wordBreak: "break-word",
                  overflowWrap: "break-word",
                }}
              >
                <div style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--accent)", marginBottom: 4 }}>
                  {companionName}
                </div>
                <div style={{ wordBreak: "break-word", overflowWrap: "break-word", minWidth: 0 }}>{streamingText || partialTranscript || (messages.filter((m) => m.role === "assistant").slice(-1)[0]?.text) || ""}</div>
              </motion.div>
            )}

            <div style={{ display: "flex", justifyContent: "center", alignItems: "center", gap: 12 }}>
              <button
                type="button"
                onClick={isVoiceActive ? onStopVoice : onStartVoice}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 8,
                  padding: "10px 24px",
                  borderRadius: "30px",
                  background: isVoiceActive ? "var(--danger, #ef4444)" : "var(--accent)",
                  color: "#ffffff",
                  border: "none",
                  boxShadow: "0 4px 16px rgba(0,0,0,0.2)",
                  fontWeight: 700,
                  fontSize: "0.85rem",
                  cursor: "pointer",
                }}
              >
                {isVoiceActive ? <Square size={16} fill="#fff" /> : <Mic size={16} />}
                <span>{isVoiceActive ? "Stop Voice" : "Talk Live"}</span>
              </button>
            </div>
          </div>
        </div>
      ) : (
        <>
          <div style={{ flex: 1, minHeight: 0, display: "flex", overflow: "hidden", position: "relative", zIndex: 1 }}>
        <div style={{ flex: 1, minWidth: 0, minHeight: 0, display: "flex", flexDirection: "column", overflow: "hidden" }}>
          <_HinaOsCommandStrip isDark={isDark} isMobile={isMobile} />
          {(() => {
            const showDock =
              Boolean(pendingApproval) ||
              Boolean(approvalError) ||
              (Boolean(backgroundBuild) &&
                (backgroundBuild!.status === "running" ||
                  backgroundBuild!.status === "awaiting_approval" ||
                  dismissedBuildRunId !== backgroundBuild!.runId)) ||
              (isExecutionLive && convertedActivitySteps.length > 0);
            if (!showDock) return null;
            const isRunning =
              backgroundBuild?.status === "running" ||
              backgroundBuild?.status === "awaiting_approval" ||
              isExecutionLive;
            const statusBadge = pendingApproval
              ? "APPROVAL NEEDED"
              : backgroundBuild?.status === "running"
                ? "BUILDING LIVE"
                : backgroundBuild?.status === "completed"
                  ? "BUILT"
                  : backgroundBuild?.status === "cancelled"
                    ? "CANCELLED"
                    : backgroundBuild?.status === "failed"
                      ? "STOPPED"
                      : "ACTIVE";
            const activeLiveStep =
              convertedActivitySteps.find((s) => s.status === "running" || s.status === "pending") ??
              convertedActivitySteps[convertedActivitySteps.length - 1];
            const doneCount = convertedActivitySteps.filter((s) => s.status === "completed").length;
            return (
              <div
                data-testid="upper-build-hud"
                style={{
                  flexShrink: 0,
                  margin: isMobile ? "8px 10px 0" : "10px clamp(20px, 4vw, 56px) 0",
                  padding: "10px 14px",
                  borderRadius: 12,
                  border: pendingApproval
                    ? isDark
                      ? "1px solid rgba(245, 158, 11, 0.55)"
                      : "1px solid #d97706"
                    : isDark
                      ? "1px solid rgba(56, 189, 248, 0.28)"
                      : "1px solid rgba(15, 23, 42, 0.12)",
                  background: pendingApproval
                    ? isDark
                      ? "rgba(245, 158, 11, 0.12)"
                      : "rgba(254, 243, 199, 0.92)"
                    : isDark
                      ? "rgba(15, 23, 42, 0.88)"
                      : "rgba(248, 250, 252, 0.96)",
                  boxShadow: isDark ? "0 8px 24px rgba(0,0,0,0.28)" : "0 6px 20px rgba(15,23,42,0.06)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                  zIndex: 5,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0, flex: 1 }}>
                    {isRunning ? (
                      <Loader2 size={14} className="animate-spin" color={isDark ? "#38bdf8" : "#0284c7"} />
                    ) : (
                      <Sparkles size={14} color={isDark ? "#a78bfa" : "#7c3aed"} />
                    )}
                    <span
                      style={{
                        fontSize: 10,
                        fontWeight: 800,
                        letterSpacing: "0.04em",
                        padding: "2px 7px",
                        borderRadius: 999,
                        background: pendingApproval
                          ? isDark
                            ? "rgba(245,158,11,0.22)"
                            : "#fde68a"
                          : isDark
                            ? "rgba(56,189,248,0.16)"
                            : "#e0f2fe",
                        color: pendingApproval
                          ? isDark
                            ? "#fbbf24"
                            : "#92400e"
                          : isDark
                            ? "#7dd3fc"
                            : "#0369a1",
                        flexShrink: 0,
                      }}
                    >
                      {statusBadge}
                    </span>
                    <span
                      style={{
                        fontSize: 12,
                        fontWeight: 650,
                        color: isDark ? "#f8fafc" : "#0f172a",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                      title={backgroundBuild?.headline || _stripInjectedGoalContext(backgroundBuild?.goal) || activeLiveStep?.title || "Builder Brain"}
                    >
                      {backgroundBuild?.headline || _stripInjectedGoalContext(backgroundBuild?.goal) || activeLiveStep?.title || "Background Builder Brain"}
                    </span>
                    {backgroundBuild?.filesChanged && backgroundBuild.filesChanged.length > 0 && (
                      <span
                        data-testid="upper-build-files-badge"
                        style={{
                          fontSize: 10.5,
                          fontWeight: 650,
                          padding: "2px 6px",
                          borderRadius: 6,
                          background: isDark ? "rgba(16,185,129,0.16)" : "#dcfce7",
                          color: isDark ? "#6ee7b7" : "#166534",
                          flexShrink: 0,
                        }}
                      >
                        {`${backgroundBuild.filesChanged.length} file${backgroundBuild.filesChanged.length === 1 ? "" : "s"}`}
                      </span>
                    )}
                    {backgroundBuild?.previewUrls && backgroundBuild.previewUrls.length > 0 && (
                      <a
                        href={backgroundBuild.previewUrls[backgroundBuild.previewUrls.length - 1]}
                        target="_blank"
                        rel="noopener noreferrer"
                        data-testid="upper-build-preview-link"
                        style={{
                          fontSize: 10.5,
                          fontWeight: 700,
                          padding: "2px 8px",
                          borderRadius: 6,
                          background: isDark ? "rgba(139,92,246,0.22)" : "#ede9fe",
                          color: isDark ? "#ddd6fe" : "#5b21b6",
                          textDecoration: "none",
                          flexShrink: 0,
                        }}
                      >
                        Open Preview ↗
                      </a>
                    )}
                    {convertedActivitySteps.length > 0 && (
                      <span style={{ fontSize: 11, color: isDark ? "#94a3b8" : "#475569", flexShrink: 0 }}>
                        {activeLiveStep
                          ? `· ${activeLiveStep.title} (${doneCount}/${convertedActivitySteps.length})`
                          : `· ${doneCount}/${convertedActivitySteps.length} steps`}
                      </span>
                    )}
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                    {convertedActivitySteps.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setUpperBuildExpanded((v) => !v)}
                        aria-label={upperBuildExpanded ? "Collapse build steps" : "Expand build steps"}
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 4,
                          padding: "4px 8px",
                          borderRadius: 6,
                          fontSize: 11,
                          fontWeight: 600,
                          border: isDark ? "1px solid rgba(255,255,255,0.16)" : "1px solid #cbd5e1",
                          background: isDark ? "rgba(255,255,255,0.06)" : "#ffffff",
                          color: isDark ? "#e2e8f0" : "#0f172a",
                          cursor: "pointer",
                        }}
                      >
                        {upperBuildExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                        <span>{`Steps (${convertedActivitySteps.length})`}</span>
                      </button>
                    )}
                    {isRunning && (onCancelBackgroundBuild || onCancelAgentRun) && (
                      <button
                        type="button"
                        onClick={() => (onCancelBackgroundBuild ? onCancelBackgroundBuild() : onCancelAgentRun?.())}
                        style={{
                          padding: "4px 9px",
                          borderRadius: 6,
                          fontSize: 11,
                          fontWeight: 650,
                          border: isDark ? "1px solid rgba(248,113,113,0.4)" : "1px solid #fca5a5",
                          background: isDark ? "rgba(239,68,68,0.14)" : "#fef2f2",
                          color: isDark ? "#fca5a5" : "#b91c1c",
                          cursor: "pointer",
                        }}
                      >
                        Stop build
                      </button>
                    )}
                    {!isRunning && backgroundBuild?.runId && (
                      <button
                        type="button"
                        aria-label="Dismiss build dock"
                        onClick={() => setDismissedBuildRunId(backgroundBuild.runId)}
                        style={{
                          padding: 4,
                          borderRadius: 6,
                          border: "none",
                          background: "transparent",
                          color: isDark ? "#94a3b8" : "#64748b",
                          cursor: "pointer",
                        }}
                      >
                        <X size={13} />
                      </button>
                    )}
                  </div>
                </div>
                {(pendingApproval || approvalError) && (
                  <div
                    data-testid="upper-approval-bar"
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 10,
                      flexWrap: "wrap",
                      paddingTop: 6,
                      borderTop: isDark ? "1px solid rgba(245,158,11,0.25)" : "1px solid rgba(217,119,6,0.25)",
                    }}
                  >
                    <div style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0, flex: 1 }}>
                      {pendingApproval && (
                        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                          <ShieldAlert size={14} color={isDark ? "#fbbf24" : "#b45309"} />
                          <span style={{ fontSize: 11, fontWeight: 700, color: isDark ? "#fbbf24" : "#92400e" }}>
                            Requires Approval:
                          </span>
                          <code style={{ fontSize: 11, fontWeight: 600, color: isDark ? "#f8fafc" : "#0f172a", wordBreak: "break-word" }}>
                            {pendingApproval.command || pendingApproval.actionName}
                          </code>
                        </div>
                      )}
                      {pendingApproval?.detail && (
                        <span style={{ fontSize: 10.5, color: isDark ? "#cbd5e1" : "#334155" }}>
                          {pendingApproval.detail}
                        </span>
                      )}
                      {approvalError && (
                        <span role="alert" style={{ fontSize: 11, fontWeight: 600, color: isDark ? "#fca5a5" : "#b91c1c" }}>
                          {approvalError}
                        </span>
                      )}
                    </div>
                    {pendingApproval && (
                      <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                        <button
                          type="button"
                          disabled={approvalPending}
                          onClick={() => onConfirmAgentStep?.(false)}
                          style={{
                            padding: "5px 10px",
                            borderRadius: 6,
                            fontSize: 11,
                            fontWeight: 600,
                            border: isDark ? "1px solid rgba(255,255,255,0.2)" : "1px solid #cbd5e1",
                            background: isDark ? "rgba(255,255,255,0.1)" : "#ffffff",
                            color: isDark ? "#f8fafc" : "#0f172a",
                            cursor: approvalPending ? "not-allowed" : "pointer",
                            opacity: approvalPending ? 0.6 : 1,
                          }}
                        >
                          Deny
                        </button>
                        <button
                          type="button"
                          disabled={approvalPending}
                          onClick={() => onConfirmAgentStep?.(true)}
                          style={{
                            padding: "5px 12px",
                            borderRadius: 6,
                            fontSize: 11,
                            fontWeight: 700,
                            border: "none",
                            background: isDark ? "#f8fafc" : "#0f172a",
                            color: isDark ? "#0f172a" : "#ffffff",
                            cursor: approvalPending ? "not-allowed" : "pointer",
                            opacity: approvalPending ? 0.7 : 1,
                          }}
                        >
                          {approvalPending ? "Allowing..." : "Allow"}
                        </button>
                      </div>
                    )}
                  </div>
                )}
                {upperBuildExpanded && convertedActivitySteps.length > 0 && (
                  <div
                    style={{
                      maxHeight: 240,
                      overflowY: "auto",
                      paddingTop: 6,
                      borderTop: isDark ? "1px solid rgba(255,255,255,0.08)" : "1px solid rgba(15,23,42,0.08)",
                    }}
                  >
                    <ActivityFeedV2
                      steps={convertedActivitySteps}
                      orientation={isMobile ? "stacked" : "auto"}
                    />
                  </div>
                )}
              </div>
            );
          })()}
        {/* Transcript column — full screen width with generous responsive padding */}
        <div
          ref={scrollRef}
          className="hinaa-work-transcript"
          style={{
            flex: 1,
            minHeight: 0,
            overflowY: "auto",
            overflowX: "hidden",
            overscrollBehaviorY: "contain",
            WebkitOverflowScrolling: "touch",
            scrollBehavior: "auto",
            overflowAnchor: "auto",
            contain: "content",
            transform: "translateZ(0)",
            willChange: "scroll-position",
            padding: isMobile ? "8px 10px 14px" : "var(--space-4) clamp(20px, 4vw, 56px) var(--space-2)",
            display: "flex",
            flexDirection: "column",
            maxWidth: "100%",
            width: "100%",
            margin: "0",
          }}
        >
          {/* Executive Mode HUD Banner */}
          {executiveMode && executiveMode !== "chat" && (
            <div
              data-testid="executive-mode-hud"
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "6px 12px",
                marginBottom: "var(--space-2)",
                borderRadius: "var(--radius-md, 8px)",
                background: isDark
                  ? executiveMode === "deep-reasoning"
                    ? "rgba(168, 85, 247, 0.10)"
                    : executiveMode === "research"
                    ? "rgba(16, 185, 129, 0.10)"
                    : "rgba(59, 130, 246, 0.10)"
                  : executiveMode === "deep-reasoning"
                  ? "#faf5ff"
                  : executiveMode === "research"
                  ? "#f0fdf4"
                  : "#eff6ff",
                border: `1px solid ${
                  executiveMode === "deep-reasoning"
                    ? "rgba(168, 85, 247, 0.25)"
                    : executiveMode === "research"
                    ? "rgba(16, 185, 129, 0.25)"
                    : "rgba(59, 130, 246, 0.25)"
                }`,
                color: isDark ? "#f3f4f6" : "#1f2937",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <span style={{ fontSize: "1rem" }}>
                  {executiveMode === "deep-reasoning" ? "🧠" : executiveMode === "research" ? "🔬" : "📊"}
                </span>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span style={{ fontSize: "0.78rem", fontWeight: 700, color: executiveMode === "deep-reasoning" ? "#a855f7" : executiveMode === "research" ? "#10b981" : "#3b82f6" }}>
                    {executiveMode === "deep-reasoning"
                      ? "Deep Reasoning Matrix Active"
                      : executiveMode === "research"
                      ? "Autonomous Deep Research Active"
                      : "Executive Report & Synthesis Active"}
                  </span>
                  <span style={{ fontSize: "0.72rem", color: isDark ? "#94a3b8" : "#64748b" }}>
                    · {executiveMode === "deep-reasoning"
                      ? "Multi-step chain-of-thought & formal logic"
                      : executiveMode === "research"
                      ? "Multi-source deep search & synthesis"
                      : "Document layout & synthesis"}
                  </span>
                </div>
              </div>
              {onExecutiveModeChange && (
                <button
                  type="button"
                  onClick={() => onExecutiveModeChange("chat")}
                  title="Return to standard chat mode"
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 4,
                    background: isDark ? "rgba(255, 255, 255, 0.08)" : "#ffffff",
                    border: isDark ? "1px solid rgba(255, 255, 255, 0.12)" : "1px solid #cbd5e1",
                    borderRadius: "6px",
                    padding: "3px 8px",
                    fontSize: "0.72rem",
                    fontWeight: 650,
                    color: "inherit",
                    cursor: "pointer",
                    whiteSpace: "nowrap",
                  }}
                >
                  <span>Return to Chat</span>
                  <X size={11} />
                </button>
              )}
            </div>
          )}

          {/* Rate limit recovery card if message contains rate limit error */}
          {messages.some((m) => m.role === "assistant" && /rate\s*limit/i.test(m.text || "")) && (
            <div
              data-testid="rate-limit-recovery-card"
              style={{
                padding: "var(--space-3) var(--space-4)",
                background: "rgba(239, 68, 68, 0.08)",
                border: "1px solid rgba(239, 68, 68, 0.25)",
                borderRadius: "var(--radius-md, 10px)",
                marginBottom: "var(--space-3)",
                display: "flex",
                flexDirection: "column",
                gap: "var(--space-2)",
              }}
            >
              <div style={{ fontSize: "var(--text-sm)", fontWeight: 700, color: "var(--danger, #ef4444)" }}>
                Brain Model Rate Limit / Cooldown Active
              </div>
              <div style={{ fontSize: "var(--text-xs)", color: "var(--text-secondary)" }}>
                {recoveryLabel
                  ? `The selected brain model is temporarily rate limited. Wait a moment, or switch to ${recoveryLabel} — the last brain to answer a live call.`
                  : "The selected brain model is temporarily rate limited, and no other brain has answered a live call yet. Retry is the only honest option."}
              </div>
              <div style={{ display: "flex", gap: "var(--space-2)", marginTop: "var(--space-1)" }}>
                {brainRecovery && (
                  <button
                    type="button"
                    data-testid="brain-recovery-switch"
                    onClick={() =>
                      onSelectProvider?.(brainRecovery.mode, brainRecovery.model ?? undefined)
                    }
                    style={{
                      padding: "6px 14px",
                      borderRadius: "var(--radius-sm, 6px)",
                      background: "var(--accent)",
                      color: "#ffffff",
                      border: "none",
                      fontWeight: 600,
                      fontSize: "var(--text-xs)",
                      cursor: "pointer",
                    }}
                  >
                    Switch to {recoveryLabel}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onRetry?.()}
                  style={{
                    padding: "6px 14px",
                    borderRadius: "var(--radius-sm, 6px)",
                    background: "var(--bg-surface-raised)",
                    color: "var(--text-primary)",
                    border: "1px solid var(--border-default)",
                    fontWeight: 600,
                    fontSize: "var(--text-xs)",
                    cursor: "pointer",
                  }}
                >
                  Retry Prompt
                </button>
              </div>
            </div>
          )}

          {/* Welcome */}
          {showWelcome && <WorkWelcome isDark={isDark} onAction={onWelcomeAction} />}

          {/* Virtual scroll windowing when conversation exceeds 100 messages */}
          {!showWelcome && deduplicatedMessages.length > 100 && deduplicatedMessages.length > visibleWindowCount && (
            <div style={{ display: "flex", justifyContent: "center", marginBottom: 12 }}>
              <button
                type="button"
                onClick={() => setVisibleWindowCount((n) => n + 80)}
                style={{
                  padding: "6px 14px",
                  borderRadius: 999,
                  border: "1px solid var(--border-default)",
                  background: "var(--bg-surface-raised)",
                  color: "var(--text-secondary)",
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Show earlier messages ({deduplicatedMessages.length - visibleWindowCount} hidden)
              </button>
            </div>
          )}

          {/* Messages (Deduplicated, windowed above 100 items & memoized) */}
          {!showWelcome &&
            (deduplicatedMessages.length > 100
              ? deduplicatedMessages.slice(-visibleWindowCount)
              : deduplicatedMessages
            ).map((msg) => (
              <WorkMessage
                key={msg.id}
                message={msg}
                isDark={isDark}
                onRegenerate={canRegenerate && msg.id === lastAssistantId ? stableRegenerate : undefined}
                onEdit={onEditMessage && msg.role === "user" ? stableEdit : undefined}
              />
            ))}

          {partialTranscript && (
            <div role="status" aria-label="Your live transcript" style={{ alignSelf: "flex-end", marginLeft: "auto", maxWidth: "85%", padding: "12px 16px", borderRadius: 16, background: "var(--bg-surface-raised)", border: "1px solid var(--border-subtle)", color: "var(--text-primary)", overflowWrap: "anywhere" }}>
              <div style={{ fontSize: 11, color: "var(--text-secondary)", marginBottom: 4 }}>You · transcribing</div>
              <div style={{ whiteSpace: "pre-wrap" }}>{partialTranscript}</div>
            </div>
          )}

          {/* Live Autonomous Engineering Loop Feed (Phase 2-5 SSE Harness) */}
          {activeLoopTaskId && (
            <div style={{ marginBottom: 10 }}>
              <LoopAgentRunPanel
                taskId={activeLoopTaskId}
                onFinished={() => {}}
              />
            </div>
          )}

          {/* Execution progress — only shown when execution is actually live with real steps */}
          {!backgroundBuild && isExecutionLive && convertedActivitySteps.length > 0 && (
            <AgentActivityCard
              isActive={isExecutionLive}
              runId={currentAgentRunId}
              steps={convertedActivitySteps}
              onCancel={() => {
                onCancelAgentRun?.();
                onStop?.();
              }}
              onResume={currentAgentRunId ? onResumeAgentRun : undefined}
              onConfirm={currentAgentRunId && currentAgentConfirmationStepId ? () => onConfirmAgentStep?.(true) : undefined}
              onReject={currentAgentRunId && currentAgentConfirmationStepId ? () => onConfirmAgentStep?.(false) : undefined}
              onRecover={currentAgentRunId ? onRecoverAgentRun : undefined}
            />
          )}

          {/* Persona Mode Selector */}
          {onPersonaModeChange && (
            <div style={{ display: "flex", justifyContent: "flex-end", padding: "0 0 4px 0" }}>
              <PersonaModeSelector value={personaMode} onChange={onPersonaModeChange} compact />
            </div>
          )}

          {/* Hina Brain Orchestration Panel — shown for search/brain orchestration without stacking on AgentActivityCard */}
          {!backgroundBuild && !(isExecutionLive && convertedActivitySteps.length > 0) && (isSearching || isAgentActive || agentSteps.length > 0 || Boolean(currentAgentRunId)) && (
            <_BrainOrchestrationInline
              agentSteps={agentSteps}
              isThinking={isThinking}
              isSearching={isSearching}
              searchQuery={searchQuery || ""}
              currentAgentRunId={currentAgentRunId}
              streamingText={streamingText}
            />
          )}

          {/* Single active in-progress response bubble: thinking, searching, or streaming */}
          {(() => {
            const hasActiveTurn = isThinking || isSearching || Boolean(streamingText);
            if (!hasActiveTurn) return null;
            const lastMsg = messages[messages.length - 1];
            if (
              lastMsg &&
              lastMsg.role === "assistant" &&
              streamingText &&
              (lastMsg.text.trim() === streamingText.trim() ||
                lastMsg.text.trim().startsWith(streamingText.trim()))
            ) {
              return null;
            }
            return (
              <WorkMessage
                message={
                  {
                    id: "streaming",
                    role: "assistant",
                    text: streamingText || "",
                    createdAt: new Date().toISOString(),
                  } as TranscriptMessage
                }
                isStreaming={Boolean(streamingText)}
                isThinkingLive={isThinking && !streamingText}
                isSearchingLive={isSearching}
                searchQueryLive={searchQuery}
                isDark={isDark}
              />
            );
          })()}

          {/* Tool approvals */}
          {toolApprovals.map((ta) => (
            <div key={`${ta.messageId}-${ta.request.id}`} data-testid="tool-approval" style={{ marginBottom: "var(--space-3)" }}>
              <ApprovalCard
                id={ta.request.id}
                action={ta.request.toolName}
                target={ta.request.parameters ? JSON.stringify(ta.request.parameters).slice(0, 80) : undefined}
                riskLevel={(ta.request.riskLevel as ApprovalRiskLevel) || "medium"}
                reason={ta.request.description}
                onApprove={() => onResolveTool(ta.messageId, ta.request, true)}
                onReject={() => onResolveTool(ta.messageId, ta.request, false)}
              />
            </div>
          ))}

          {/* Spacer for composer - 96px ensures input toolbar never overlaps last message bubble */}
          <div style={{ height: "96px", flexShrink: 0 }} />
          <div ref={endRef} />
        </div>
        </div>

        {/* Floating jump-to-bottom button when user scrolled up */}
        {showJump && (
          <button
            type="button"
            data-testid="jump-to-bottom-button"
            onClick={() => scrollToBottom(true)}
            style={{
              position: "absolute",
              bottom: 16,
              right: isMobile ? 16 : 340,
              zIndex: 35,
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "6px 14px",
              borderRadius: 24,
              background: isDark ? "rgba(30, 41, 59, 0.92)" : "rgba(255, 255, 255, 0.92)",
              backdropFilter: "blur(12px)",
              WebkitBackdropFilter: "blur(12px)",
              color: isDark ? "#ffffff" : "#0f172a",
              border: isDark ? "1px solid rgba(255, 255, 255, 0.18)" : "1px solid rgba(0, 0, 0, 0.1)",
              boxShadow: isDark ? "0 8px 24px rgba(0,0,0,0.4)" : "0 8px 24px rgba(0,0,0,0.12)",
              fontSize: "0.78rem",
              fontWeight: 650,
              cursor: "pointer",
              transition: "transform 0.15s ease, box-shadow 0.15s ease",
            }}
          >
            <ArrowDown size={14} />
            <span>Latest messages</span>
          </button>
        )}

        {/* Desktop Companion Panel */}
        {!isMobile && avatarModel && dockMode !== "hidden" && renderCompanionPanel()}
      </div>

      {/* ── Composer (attached to bottom) ─────────── */}
      <div
        data-testid="work-composer"
        className="hinaa-work-composer"
        style={{
          padding: isMobile ? "8px 10px calc(8px + env(safe-area-inset-bottom, 0px))" : "var(--space-2) clamp(20px, 4vw, 56px) var(--space-3)",
          maxWidth: "100%",
          width: "100%",
          margin: "0",
          flexShrink: 0,
          borderTop: "1px solid var(--border-subtle)",
          background: "var(--bg-surface)",
        }}
      >
        {/* Provider recovery prompt / micro-status line */}
        {!isMobile && Boolean(activeProviderMode) && (
          <div
            data-testid="provider-micro-status"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "4px 8px 6px",
              fontSize: "0.72rem",
              color: "var(--text-tertiary)",
            }}
          >
            <div
              role="button"
              tabIndex={0}
              onClick={() => onOpenSettings?.()}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") onOpenSettings?.(); }}
              title="Click to switch brain models or configure provider settings"
              style={{
                display: "flex",
                alignItems: "center",
                gap: 6,
                cursor: onOpenSettings ? "pointer" : "default",
                padding: "2px 6px",
                borderRadius: 4,
                transition: "background 0.15s ease",
              }}
              onMouseEnter={(e) => {
                if (onOpenSettings) (e.currentTarget as HTMLElement).style.background = "var(--bg-surface-hover, rgba(255,255,255,0.06))";
              }}
              onMouseLeave={(e) => {
                (e.currentTarget as HTMLElement).style.background = "transparent";
              }}
            >
              <span
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: "50%",
                  background:
                    providerHealth === "unavailable" ? "var(--danger, #ef4444)"
                    : providerHealth === "healthy" ? "var(--success, #10b981)"
                    : "var(--text-tertiary, #64748b)",
                }}
              />
              <span style={{ fontWeight: 650, color: "var(--text-secondary)" }}>
                {getProviderDisplayName(activeProviderMode)}
              </span>
              {activeProviderModel && (
                <span
                  style={{
                    padding: "1px 6px",
                    borderRadius: 4,
                    background: "var(--bg-surface-raised)",
                    border: "1px solid var(--border-subtle)",
                    fontFamily: "monospace",
                    fontSize: "0.68rem",
                  }}
                >
                  {activeProviderModel}
                </span>
              )}
              <span>·</span>
              <span>
                {providerHealth === "unavailable"
                  ? "Offline"
                  : providerHealth === "degraded"
                    ? "Standby"
                    : providerHealth === "healthy"
                      ? `Ready${providerLatencyMs ? ` · ${providerLatencyMs}ms` : ""}`
                      : providerHealth === "checking"
                        ? "Checking…"
                        : "Not tested yet"}
              </span>
            </div>

            {providerHealth === "unavailable" && brainRecovery && (
              <button
                type="button"
                data-testid="micro-status-recovery"
                onClick={() =>
                  onSelectProvider?.(brainRecovery.mode, brainRecovery.model ?? undefined)
                }
                style={{
                  padding: "2px 8px",
                  borderRadius: 4,
                  background: "var(--accent)",
                  color: "#ffffff",
                  border: "none",
                  fontSize: "0.7rem",
                  fontWeight: 650,
                  cursor: "pointer",
                }}
              >
                Switch to {recoveryLabel}
              </button>
            )}
          </div>
        )}

        {/* @-mention dropdown / command palette */}
        {showMentions && (
          <div style={{ position: "relative", marginBottom: "var(--space-1)" }}>
            <PowerUpMentions
              visible={true}
              filter={mentionFilter}
              onSelectContext={handleContextSelect}
              onSelectCommand={handleCommandSelect}
              onClose={() => { setShowMentions(false); setMentionFilter(""); }}
              trigger={trigger}
              contexts={availableContexts}
              commands={commands}
            />
          </div>
        )}

        {/* Goal Mode Status Banner */}
        {goalModeEnabled && (
          <div
            data-testid="goal-mode-banner"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "6px 12px",
              marginBottom: 8,
              background: "rgba(220, 95, 139, 0.08)",
              border: "1px solid rgba(220, 95, 139, 0.25)",
              borderRadius: 8,
              fontSize: 12,
              color: "var(--accent-primary, #dc5f8b)",
              fontWeight: 500,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <Target size={14} />
              <span><strong>Goal Mode Active:</strong> Autonomous plan breakdown, verification criteria, and milestone execution enabled.</span>
            </div>
            <button
              onClick={toggleGoalMode}
              style={{ background: "none", border: "none", cursor: "pointer", color: "inherit", padding: 2 }}
              title="Exit Goal Mode"
            >
              <X size={13} />
            </button>
          </div>
        )}

        {/* P0 Suggestion Layer: Non-blocking subtle hint while typing */}
        {suggestion && !activeDraft && (
          <div style={{ display: "flex", justifyContent: "center", width: "100%" }}>
            <ComposerSuggestionStrip
              suggestion={suggestion}
              compact={isMobile}
              onAdopt={adoptSuggestion}
              onDismiss={dismissSuggestion}
            />
          </div>
        )}

        {/* The Walk: Live Morphing Action Surface (Only when adopted via Tab or Click) */}
        {activeDraft && (
          <div style={{ marginBottom: 10, display: "flex", justifyContent: "center", width: "100%" }}>
            <HinaSurface
              draft={activeDraft}
              compact={isMobile}
              onCommit={(draft) => handleCommitAction(draft)}
              onDismiss={dismissDraft}
            />
          </div>
        )}

        {/* Live Eyes Floating Indicator Bar */}
        {liveVision.isActive && (
          <div
            data-testid="live-eyes-indicator"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "6px 14px",
              margin: "0 16px 8px",
              background: "rgba(16, 185, 129, 0.12)",
              border: "1px solid rgba(16, 185, 129, 0.35)",
              borderRadius: 12,
              fontSize: 12,
              color: "#10b981",
              boxShadow: "0 4px 12px rgba(16, 185, 129, 0.1)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: "50%",
                  background: "#10b981",
                  boxShadow: "0 0 8px #10b981",
                }}
              />
              <span style={{ fontWeight: 650, letterSpacing: "0.02em" }}>
                LIVE EYES: {liveVision.mode === "screen" ? "Watching Screen" : "Camera Active"}
              </span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <button
                type="button"
                onClick={() => {
                  void liveVision.observeScreen("Look at my screen and give me sharp observations and feedback.");
                }}
                disabled={liveVision.isObserving}
                style={{
                  padding: "3px 10px",
                  borderRadius: 6,
                  background: "#10b981",
                  color: "#ffffff",
                  border: "none",
                  fontSize: 11,
                  fontWeight: 650,
                  cursor: "pointer",
                }}
              >
                {liveVision.isObserving ? "Analyzing..." : "Ask Hina About Screen"}
              </button>
              <button
                type="button"
                onClick={liveVision.stopCapture}
                title="Stop Live Eyes"
                style={{
                  background: "transparent",
                  border: "none",
                  color: "inherit",
                  cursor: "pointer",
                  fontSize: 15,
                  fontWeight: 700,
                  lineHeight: 1,
                  padding: "2px 4px",
                }}
              >
                ×
              </button>
            </div>
          </div>
        )}

        {/* Frontier V6 Composer */}
        <ComposerV6
          isDark={isDark}
          compact={isMobile}
          value={input}
          onTabAdopt={() => {
            if (suggestion) {
              adoptSuggestion();
              return true;
            }
            return false;
          }}
          onEscDismiss={() => {
            if (suggestion) dismissSuggestion();
            if (activeDraft) dismissDraft();
          }}
          onChange={(val) => {
            onInputChange(val);
            const cursorPos = val.length;
            const beforeCursor = val.slice(0, cursorPos);
            const mentionMatch = beforeCursor.match(/@(\S*)$/);
            const commandMatch = /^\/(\S*)$/.test(beforeCursor.trim()) || /\s\/(\S*)$/.test(beforeCursor)
              ? beforeCursor.match(/\/(\S*)$/)
              : null;
            if (mentionMatch) {
              setTrigger("@");
              setShowMentions(true);
              setMentionFilter(mentionMatch[1]);
              setMentionCursorPos(cursorPos - mentionMatch[1].length - 1);
            } else if (commandMatch) {
              setTrigger("/");
              setShowMentions(true);
              setMentionFilter(commandMatch[1]);
              setMentionCursorPos(cursorPos - commandMatch[1].length - 1);
            } else {
              setShowMentions(false);
              setMentionFilter("");
            }
          }}
          onSend={handleComposerSend}
          onStop={onStop}
          isGenerating={isThinking || companionState === "thinking" || companionState === "speaking"}
          disabled={disabled}
          isVoiceActive={isVoiceActive}
          onVoiceToggle={isVoiceActive ? onStopVoice : onStartVoice}
          isLiveVisionActive={liveVision.isActive}
          onToggleLiveVision={liveVision.isActive ? liveVision.stopCapture : liveVision.startScreenShare}
          contextChips={contextChips}
          onRemoveChip={handleRemoveChip}
          activeTopic={activeTopic}
          onClearTopic={() => setLocalTopic("")}
          onOpenModelSelector={onOpenSettings}
          discoveredModels={discoveredModels}
          discoveredProviders={discoveredProviders}
          selectedModelId={activeProviderMode === "auto" ? null : (activeProviderModel ?? null)}
          selectedProviderId={activeProviderMode ?? null}
          isAutoRouter={activeProviderMode === "auto" || !activeProviderModel}
          backendConnected={backendConnected}
          onSelectAuto={() => onSelectProvider?.("auto")}
          onSelectModel={(model: DiscoveredModel) => onSelectProvider?.(model.provider, model.id)}
          intelligenceLevel={intelligenceLevel}
          onChangeIntelligence={setIntelligenceLevel}
          actionMode={actionMode}
          onChangeActionMode={setActionMode}
          isGoalMode={goalModeEnabled}
          onToggleGoalMode={toggleGoalMode}
          attachedImage={attachedImage}
          onImageAttach={onImageAttach}
          onSelectArtifact={(command) => {
            if (command === "/image") {
              onInputChange("Generate a beautiful illustration of ");
            } else {
              onInputChange(`${command} `);
            }
          }}
        />
      </div>
        </>
      )}
    </div>
  );
}

/* ── Message Component ───────────────────────────────────── */
export const WorkMessage = React.memo(function WorkMessage({
  message,
  isStreaming,
  isThinkingLive,
  isSearchingLive,
  searchQueryLive,
  isDark = false,
  onRegenerate,
  onEdit,
}: {
  message: TranscriptMessage;
  isStreaming?: boolean;
  isThinkingLive?: boolean;
  isSearchingLive?: boolean;
  searchQueryLive?: string;
  isDark?: boolean;
  onRegenerate?: () => void;
  onEdit?: (messageId: string, text: string) => void;
}) {
  const isUser = message.role === "user";
  const attachmentRole = ATTACHMENT_ROLES.find(
    (item) => item.role === message.attachments?.[0]?.role,
  );
  const [copied, setCopied] = useState(false);
  const [liked, setLiked] = useState(false);
  const [editDraft, setEditDraft] = useState<string | null>(null);
  const submitEdit = () => {
    const next = editDraft?.trim();
    if (!next || !onEdit) return;
    setEditDraft(null);
    if (next !== message.text.trim()) onEdit(message.id, next);
  };
  const [exportingPdf, setExportingPdf] = useState(false);
  const [exportingPptx, setExportingPptx] = useState(false);

  const plan = message.plan;
  const answeredBy = plan?.resolvedModel || plan?.resolvedProvider || null;
  const requestedBrain = plan?.requestedModel || plan?.requestedProvider || null;
  const answeredByLabel = answeredBy
    ? `${answeredBy}${plan?.latencyMs ? ` · ${Math.round(plan.latencyMs / 100) / 10}s` : ""}`
    : null;

  // Automatically extract internal reasoning / thinking process, clean response text, and sources
  const { thought, cleanText, sources: extractedSources } = useMemo(() => {
    if (isUser) return { thought: "", cleanText: message.text, sources: [] };
    return extractBrainThought(message.text, plan?.thinking);
  }, [isUser, message.text, plan?.thinking]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(isUser ? message.text : (cleanText || message.text));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {}
  };

  const handleExportPdf = async () => {
    try {
      setExportingPdf(true);
      const textToExport = cleanText || message.text;
      const titleMatch = textToExport.match(/^#{1,3}\s+(.+)$/m);
      const title = titleMatch ? titleMatch[1].trim() : "HINAA Report";
      await downloadMarkdownPdf(title, textToExport);
    } catch (err) {
      console.error("Failed to export PDF:", err);
    } finally {
      setExportingPdf(false);
    }
  };

  const handleExportPptx = async () => {
    try {
      setExportingPptx(true);
      const textToExport = cleanText || message.text;
      const titleMatch = textToExport.match(/^#{1,3}\s+(.+)$/m);
      const title = titleMatch ? titleMatch[1].trim() : "HINAA Keynote";
      await downloadMarkdownPptx(title, textToExport);
    } catch (err) {
      console.error("Failed to export PowerPoint presentation:", err);
    } finally {
      setExportingPptx(false);
    }
  };

  // Extract grounded sources from web_search tool results or parsed from markdown citations
  const brainSources = useMemo(() => {
    if (isUser) return [];
    const webSearchTool = message.toolResults?.find((tr) => tr.toolName === "web_search");
    const rawSources = webSearchTool?.result?.sources || webSearchTool?.result?.data?.sources;
    if (Array.isArray(rawSources) && rawSources.length > 0) {
      return rawSources.map((s: any, idx: number) => ({
        id: s.id || `S${idx + 1}`,
        title: s.title || "Web Source",
        url: s.url,
        domain: s.domain,
        snippet: s.snippet,
      }));
    }
    return extractedSources || [];
  }, [isUser, message.toolResults, extractedSources]);

  // Render external tool results using GenericResultRenderer (excluding web_search, which is inside Hina's brain)
  const renderToolResults = () => {
    if (!message.toolResults || message.toolResults.length === 0) return null;
    const externalTools = message.toolResults.filter((tr) => {
      if (tr.toolName === "web_search") return false;
      // Image jobs are rendered cleanly by ImageJobCard below
      if (
        tr.toolName === "image_generate" ||
        tr.toolName === "magnific_image_generate" ||
        tr.toolName === "freepik_image_generate" ||
        tr.toolName === "comfy_ui"
      ) {
        return false;
      }
      return true;
    });
    if (externalTools.length === 0) return null;
    return (
      <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 8, width: "100%" }}>
        {externalTools.map((tr, idx) => (
          <GenericResultRenderer key={`${tr.toolName}-${idx}`} toolName={tr.toolName} result={tr.result} />
        ))}
      </div>
    );
  };

  // Render interactive action objects (Reminder, Image Job, Split) directly in the thread
  const renderActionObject = () => {
    let draft = message.actionDraft;
    if (!draft) {
      const imageResult = message.toolResults?.find(
        (tr) =>
          tr.toolName === "image_generate" ||
          tr.toolName === "magnific_image_generate" ||
          tr.toolName === "freepik_image_generate"
      );
      if (imageResult) {
        const res = imageResult.result;
        const resUrl = res?.images?.[0] || res?.resultUrl || res?.thumbnailUrl || "";
        draft = {
          intent: "image.job",
          status: "success",
          fields: {
            data: {
              prompt: res?.prompt || "",
              stage: res?.status === "failed" || res?.status === "error" ? "failed" : resUrl ? "saved" : "generating",
              note: res?.error || res?.message,
              isSearchFallback: false,
              thumbnailUrl: resUrl,
              resultUrl: resUrl,
              images: res?.images || (resUrl ? [resUrl] : []),
              model: res?.renderer || res?.provider || "Image provider",
            },
          },
        } as any;
      }
    }
    if (!draft) return null;
    return (
      <div style={{ marginTop: 8, paddingLeft: isUser ? 0 : 34, width: "100%", maxWidth: 540 }}>
        {draft.intent === "reminder.create" && (
          <ReminderCard
            data={draft.fields?.data as any}
            compact={false}
          />
        )}
        {draft.intent === "image.job" && (() => {
          const rawData = (draft.fields?.data || draft.fields || {}) as any;
          const imageToolResult = message.toolResults?.find(
            (tr) =>
              tr.toolName === "image_generate" ||
              tr.toolName === "magnific_image_generate" ||
              tr.toolName === "freepik_image_generate"
          )?.result;
          const mergedData =
            imageToolResult
              ? {
                  ...rawData,
                  stage: imageToolResult.status === "failed" || imageToolResult.status === "error" ? "failed" : imageToolResult.images?.length ? "saved" : "generating",
                  note: imageToolResult.error || imageToolResult.message || rawData.note,
                  images: imageToolResult.images || rawData.images,
                  resultUrl: imageToolResult.images?.[0] || rawData.resultUrl,
                  thumbnailUrl: imageToolResult.images?.[0] || rawData.thumbnailUrl,
                  slots: imageToolResult.slots || rawData.slots,
                  model: imageToolResult.renderer || imageToolResult.provider || rawData.model,
                }
              : rawData;
          const linkedData = !imageToolResult && message.id.startsWith("action-image-")
            ? { ...mergedData, stage: "failed" as const, note: "This earlier request has no linked renderer job. Submit a new request after connecting an image provider." }
            : mergedData;
          return <ImageJobCard data={linkedData} compact={false} />;
        })()}
        {draft.intent === "split" && (
          <SplitCard
            data={draft.fields?.data as any}
            compact={false}
          />
        )}
      </div>
    );
  };

  return (
    <div
      style={{
        marginBottom: 16,
        display: "flex",
        flexDirection: "column",
        alignItems: isUser ? "flex-end" : "flex-start",
        width: "100%",
        maxWidth: 768,
        margin: isUser ? "12px 0 12px auto" : "12px 0",
        contentVisibility: "auto",
        containIntrinsicSize: "0 80px",
      }}
    >
      {/* Assistant Header Line */}
      {!isUser && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            width: "100%",
            marginBottom: 8,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div
              style={{
                width: 26,
                height: 26,
                borderRadius: 8,
                background: isDark ? "#f5f5f5" : "#1a232b",
                color: isDark ? "#1b1b1b" : "#ffffff",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Sparkles size={13} />
            </div>
            <span style={{ fontWeight: 700, fontSize: 13, letterSpacing: "0.04em", color: isDark ? "#ffffff" : "#1e293b" }}>
              HINA
            </span>
            {message.createdAt && (
              <span style={{ fontSize: 11, color: isDark ? "#426188" : "#94a3b8" }}>
                {new Date(message.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
              </span>
            )}
            {answeredByLabel && (
              <span
                style={{ fontSize: 10, color: plan?.fallback ? "#b45309" : (isDark ? "#426188" : "#94a3b8"), fontWeight: plan?.fallback ? 600 : 400 }}
                title={plan?.fallback ? plan.fallbackReason ?? undefined : undefined}
              >
                {answeredByLabel}
              </span>
            )}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {(cleanText || message.text).length > 80 && (
              <button
                type="button"
                onClick={handleExportPdf}
                disabled={exportingPdf}
                title="Download formatted PDF report (< 1s)"
                data-testid="message-export-pdf-btn"
                style={{
                  background: "none",
                  border: "none",
                  color: exportingPdf ? "var(--accent, #6366f1)" : (isDark ? "rgba(255, 255, 255, 0.6)" : "#94a3b8"),
                  cursor: exportingPdf ? "wait" : "pointer",
                  padding: 4,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 3,
                  fontSize: 11,
                  fontWeight: 650,
                  transition: "color 0.15s ease",
                }}
              >
                {exportingPdf ? <Loader2 size={12} className="animate-spin" /> : <FileDown size={12} />}
                <span>PDF</span>
              </button>
            )}
            {(cleanText || message.text).length > 80 && (
              <button
                type="button"
                onClick={handleExportPptx}
                disabled={exportingPptx}
                title="Download 16:9 PowerPoint presentation deck (< 1s)"
                data-testid="message-export-pptx-btn"
                style={{
                  background: "none",
                  border: "none",
                  color: exportingPptx ? "var(--accent, #6366f1)" : (isDark ? "rgba(255, 255, 255, 0.6)" : "#94a3b8"),
                  cursor: exportingPptx ? "wait" : "pointer",
                  padding: 4,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 3,
                  fontSize: 11,
                  fontWeight: 650,
                  transition: "color 0.15s ease",
                }}
              >
                {exportingPptx ? <Loader2 size={12} className="animate-spin" /> : <Presentation size={12} />}
                <span>Slides</span>
              </button>
            )}
            <button
              type="button"
              onPointerDown={() => {
                if (typeof window !== "undefined" && typeof (window as any).__hinaaUnlockAudio === "function") {
                  try { (window as any).__hinaaUnlockAudio(); } catch {}
                }
              }}
              onClick={() => {
                if (typeof window !== "undefined") {
                  if (typeof (window as any).__hinaaUnlockAudio === "function") {
                    try { (window as any).__hinaaUnlockAudio(); } catch {}
                  }
                  window.dispatchEvent(
                    new CustomEvent("hinaa:speak-text", {
                      detail: { text: cleanText || message.text },
                    }),
                  );
                }
              }}
              title="Listen to Hina speak this message"
              style={{
                background: "none",
                border: "none",
                color: isDark ? "rgba(255, 255, 255, 0.6)" : "#94a3b8",
                cursor: "pointer",
                padding: 4,
                display: "inline-flex",
                alignItems: "center",
                gap: 3,
                fontSize: 11,
                fontWeight: 600,
              }}
            >
              <Volume2 size={13} />
              <span>Voice</span>
            </button>
            <button
              type="button"
              onClick={handleCopy}
              title="Copy message"
              style={{ background: "none", border: "none", color: isDark ? "rgba(255, 255, 255, 0.6)" : "#94a3b8", cursor: "pointer", padding: 4 }}
            >
              {copied ? <Check size={14} color="#10b981" /> : <Copy size={14} />}
            </button>
          </div>
        </div>
      )}

      {plan?.fallback && !isUser && (
        <div
          style={{
            fontSize: 11,
            lineHeight: 1.4,
            color: isDark ? "rgba(255, 255, 255, 0.65)" : "#64748b",
            background: isDark ? "rgba(255, 255, 255, 0.05)" : "rgba(0, 0, 0, 0.04)",
            border: isDark ? "1px solid rgba(255, 255, 255, 0.1)" : "1px solid rgba(0, 0, 0, 0.08)",
            borderRadius: 12,
            padding: "3px 10px",
            marginBottom: 6,
            marginLeft: 34,
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
          }}
        >
          <span style={{ fontSize: 11, color: "var(--accent, #6366f1)" }}>⚡</span>
          <span>
            {`Switched to ${answeredBy ?? "high-performance model"} (auto-routed for uptime)`}
          </span>
        </div>
      )}

      {/* Message bubble */}
      <div
        className="hinaa-work-bubble"
        style={{
          width: isUser ? "auto" : "100%",
          maxWidth: isUser ? 580 : "100%",
          padding: isUser ? "12px 18px" : "4px 0 8px 34px",
          borderRadius: isUser ? "18px 18px 4px 18px" : "0",
          background: isUser ? (isDark ? "#2b7fff" : "#1a232b") : "transparent",
          border: "none",
          boxShadow: isUser ? (isDark ? "0 2px 12px rgba(43, 127, 255, 0.3)" : "0 1px 3px rgba(0,0,0,0.1)") : "none",
          color: isUser ? "#ffffff" : (isDark ? "#ffffff" : "#334155"),
          fontSize: 14,
          lineHeight: 1.65,
          whiteSpace: isUser ? "pre-wrap" : "normal",
          wordBreak: "break-word",
        }}
      >
        {isUser && message.imageUrl && (
          <>
            <img
              src={message.imageUrl}
              alt="Your attached image"
              style={{
                display: "block",
                maxWidth: 220,
                width: "100%",
                borderRadius: 10,
                marginBottom: attachmentRole || message.text ? 8 : 0,
              }}
            />
            {attachmentRole && (
              <div
                style={{
                  fontSize: 11,
                  fontWeight: 600,
                  letterSpacing: "0.02em",
                  opacity: 0.7,
                  marginBottom: message.text ? 8 : 0,
                }}
              >
                {attachmentRole.label}
              </div>
            )}
          </>
        )}

        {/* Integrated Hina Brain & Grounded Sources */}
        {!isUser && (
          <HinaBrainThinking
            thought={thought}
            sources={brainSources}
            isLive={isThinkingLive || isSearchingLive || (isStreaming && !cleanText)}
            isSearching={isSearchingLive}
            searchQuery={searchQueryLive}
            latencyMs={plan?.latencyMs}
          />
        )}

        {isUser && editDraft !== null ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8, minWidth: 280 }}>
            <textarea
              aria-label="Edit message"
              autoFocus
              value={editDraft}
              onChange={(event) => setEditDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Escape") setEditDraft(null);
                else if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  submitEdit();
                }
              }}
              rows={Math.min(8, Math.max(2, editDraft.split("\n").length))}
              style={{ width: "100%", resize: "vertical", background: "rgba(255,255,255,0.12)", color: "inherit", border: "1px solid rgba(255,255,255,0.35)", borderRadius: 10, padding: "8px 10px", font: "inherit" }}
            />
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" onClick={() => setEditDraft(null)} style={{ background: "transparent", color: "inherit", border: "1px solid rgba(255,255,255,0.4)", borderRadius: 8, padding: "4px 12px", cursor: "pointer", fontSize: 12 }}>
                Cancel
              </button>
              <button type="button" onClick={submitEdit} disabled={!editDraft.trim()} style={{ background: "#ffffff", color: "#1a232b", border: "none", borderRadius: 8, padding: "4px 12px", cursor: "pointer", fontSize: 12, fontWeight: 600 }}>
                Send
              </button>
            </div>
          </div>
        ) : isUser ? (
          message.text
        ) : cleanText ? (
          <ResponseEnvelopeRenderer rawText={cleanText} streaming={isStreaming} />
        ) : isThinkingLive || isSearchingLive ? null : isStreaming && !thought ? (
          <span style={{ color: "rgba(255, 255, 255, 0.5)", fontStyle: "italic", fontSize: 13, display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span>Formulating response...</span>
            <span className="hina-live-stream-cursor" />
          </span>
        ) : thought ? (
          <div style={{ color: isDark ? "rgba(255, 255, 255, 0.75)" : "#64748b", fontSize: 13.5, fontStyle: "italic", paddingTop: 4 }}>
            <span>I've finished synthesizing the thoughts above for you! ✨</span>
          </div>
        ) : null}
      </div>

      {/* User message timestamp underneath on right */}
      {isUser && (message.createdAt || onEdit) && editDraft === null && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 11, color: "#94a3b8", marginTop: 4 }}>
          {onEdit && (
            <button
              type="button"
              onClick={() => setEditDraft(message.text)}
              aria-label="Edit message"
              title="Edit message"
              style={{ background: "none", border: "none", cursor: "pointer", color: "#94a3b8", display: "flex", alignItems: "center", padding: 2 }}
            >
              <Pencil size={12} />
            </button>
          )}
          {message.createdAt && new Date(message.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
        </div>
      )}

      {/* Assistant reactions */}
      {!isUser && (
        <div style={{ display: "flex", alignItems: "center", gap: 10, paddingLeft: 34, marginTop: 4 }}>
          <button
            type="button"
            onClick={() => setLiked(!liked)}
            style={{
              background: "none",
              border: "none",
              cursor: "pointer",
              color: liked ? "#10b981" : "#94a3b8",
              display: "flex",
              alignItems: "center",
              padding: 2,
            }}
            title="Good response"
          >
            <ThumbsUp size={13} />
          </button>
          <button
            type="button"
            onClick={handleCopy}
            style={{
              background: "none",
              border: "none",
              cursor: "pointer",
              color: "#94a3b8",
              display: "flex",
              alignItems: "center",
              padding: 2,
            }}
            title="Copy"
          >
            <Copy size={13} />
          </button>
          {onRegenerate && (
            <button
              type="button"
              onClick={onRegenerate}
              aria-label="Regenerate response"
              style={{
                background: "none",
                border: "none",
                cursor: "pointer",
                color: "#94a3b8",
                display: "flex",
                alignItems: "center",
                padding: 2,
              }}
              title="Regenerate"
            >
              <RefreshCw size={13} />
            </button>
          )}
        </div>
      )}

      {/* Action Object in thread */}
      {!isUser && renderActionObject()}

      {/* Tool Results with Source Cards */}
      {!isUser && renderToolResults()}
    </div>
  );
}, (prev, next) => {
  if (prev.isStreaming !== next.isStreaming) return false;
  if (prev.isThinkingLive !== next.isThinkingLive) return false;
  if (prev.isSearchingLive !== next.isSearchingLive) return false;
  if (prev.searchQueryLive !== next.searchQueryLive) return false;
  if (prev.isDark !== next.isDark) return false;
  // Callbacks are ref-stable from WorkMode, so only their presence can change.
  if (!prev.onRegenerate !== !next.onRegenerate) return false;
  if (!prev.onEdit !== !next.onEdit) return false;
  if (prev.message.id !== next.message.id) return false;
  if (prev.message.text !== next.message.text) return false;
  if (prev.message.plan !== next.message.plan) return false;
  if (prev.message.toolResults !== next.message.toolResults) return false;
  if (prev.message.toolActivity !== next.message.toolActivity) return false;
  if (prev.message.actionDraft !== next.message.actionDraft) return false;
  return true;
});


function StatusDot({ state }: { state: CompanionState }) {
  const color = state === "speaking" ? "#10b981" : state === "thinking" ? "#f59e0b" : "#94a3b8";
  return (
    <span
      style={{
        width: 8,
        height: 8,
        borderRadius: "50%",
        backgroundColor: color,
        display: "inline-block",
      }}
      title={`Companion state: ${state}`}
    />
  );
}

/* ── Welcome Screen ──────────────────────────────────────── */
function WorkWelcome({
  onAction,
  isDark = false,
}: {
  onAction: (action: string) => void;
  isDark?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [liked, setLiked] = useState(false);
  const [briefing, setBriefing] = useState<{
    greeting?: string;
    suggestions?: Array<{ id: string; title: string; subtitle: string; prompt: string }>;
  } | null>(null);

  const [sessionBootstrap, setSessionBootstrap] = useState<{
    has_prior_session?: boolean;
    last_session_id?: string;
    last_session_summary?: string;
    unresolved_items?: string[];
  } | null>(null);

  const hour = new Date().getHours();
  const daypart = hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening";
  const defaultGreetingText = isDark
    ? "Midnight sky through glass sculpture. Ask anything, orchestrate deep reasoning, or compose live intelligence."
    : `Good ${daypart} — I'm Hina, your AI workspace companion. Ask me anything, research the live web with citations, create documents and images, or switch brains anytime from the model menu.`;

  useEffect(() => {
    let mounted = true;
    fetch("/api/v1/companion/briefing")
      .then((r) => r.json())
      .then((d) => {
        if (mounted && d.status === "success") {
          setBriefing(d);
        }
      })
      .catch(() => {});

    fetch("/v1/cognitive/session-bootstrap")
      .then((r) => r.json())
      .then((d) => {
        if (mounted && d?.has_prior_session) {
          setSessionBootstrap(d);
        }
      })
      .catch(() => {});

    return () => {
      mounted = false;
    };
  }, []);

  const activeGreeting = briefing?.greeting || defaultGreetingText;

  const defaultSuggestions = [
    { label: "Explain a concept", prompt: "Explain Retrieval-Augmented Generation in simple terms with an example: " },
    { label: "Research live", prompt: "Research the latest developments in " },
    { label: "Create a document", prompt: "Create a comprehensive document about " },
    { label: "Create an illustration", prompt: "Generate a beautiful illustration of " },
  ];

  const activeSuggestions = useMemo(() => {
    const base = briefing?.suggestions?.length
      ? briefing.suggestions.map((s) => ({ label: s.title, prompt: s.prompt }))
      : defaultSuggestions;
    if (sessionBootstrap?.has_prior_session) {
      return [
        {
          label: "Resume prior session",
          prompt: "Let's pick up where we left off. What was our last state and what should we tackle next?",
        },
        ...base,
      ];
    }
    return base;
  }, [briefing, sessionBootstrap]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(activeGreeting);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {}
  };

  if (isDark) {
    return (
      <div style={{ maxWidth: 820, width: "100%", margin: "20px 0 28px 0" }}>
        {/* Air Hero Section: Anton 900 + Caveat cursive */}
        <div style={{ marginBottom: 28 }}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 12, flexWrap: "wrap", marginBottom: 10 }}>
            <h1
              style={{
                fontFamily: "var(--font-control-compressed, 'Anton', sans-serif)",
                fontSize: "clamp(2.6rem, 6.5vw, 4rem)",
                fontWeight: 900,
                letterSpacing: "0.04em",
                textTransform: "uppercase",
                lineHeight: 0.95,
                color: "#ffffff",
                margin: 0,
              }}
            >
              MAKE IT
            </h1>
            <span
              style={{
                fontFamily: "var(--font-control-cursive, 'Caveat', cursive)",
                fontSize: "clamp(3rem, 7.5vw, 4.6rem)",
                fontStyle: "italic",
                fontWeight: 600,
                color: "#ffffff",
                lineHeight: 0.9,
              }}
            >
              real.
            </span>
          </div>
          <p
            style={{
              fontFamily: "var(--font-control, 'Inter', sans-serif)",
              fontSize: 14.5,
              lineHeight: 1.6,
              color: "rgba(255, 255, 255, 0.7)",
              maxWidth: 620,
              margin: 0,
            }}
          >
            {activeGreeting}
          </p>
        </div>

        {/* Active Session Continuity Card */}
        {sessionBootstrap?.has_prior_session && (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "12px 18px",
              borderRadius: 14,
              background: "rgba(37, 99, 235, 0.15)",
              border: "1px solid rgba(96, 165, 250, 0.35)",
              backdropFilter: "blur(12px)",
              marginBottom: 16,
              gap: 12,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
              <div
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: "50%",
                  background: "#60a5fa",
                  boxShadow: "0 0 10px #3b82f6",
                  flexShrink: 0,
                }}
              />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: "#93c5fd", letterSpacing: "0.06em", textTransform: "uppercase" }}>
                  Active Session Continuity
                </div>
                <div
                  style={{
                    fontSize: 13,
                    color: "rgba(255, 255, 255, 0.9)",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {sessionBootstrap.last_session_summary
                    ? sessionBootstrap.last_session_summary.slice(0, 95) + "..."
                    : "Previous workspace telemetry and task history loaded"}
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => onAction("Let's pick up where we left off. What was our last state and what should we tackle next?")}
              style={{
                padding: "6px 14px",
                borderRadius: 8,
                fontSize: 12.5,
                fontWeight: 650,
                background: "#2563eb",
                color: "#ffffff",
                border: "none",
                cursor: "pointer",
                whiteSpace: "nowrap",
                flexShrink: 0,
                boxShadow: "0 2px 8px rgba(37, 99, 235, 0.4)",
              }}
            >
              Resume Context →
            </button>
          </div>
        )}

        {/* Air Pure Haze Cards Grid (#f5f5f5) */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
            gap: 12,
            marginTop: 18,
          }}
        >
          {activeSuggestions.map((s, idx) => (
            <button
              key={s.label}
              type="button"
              onClick={() => onAction(s.prompt)}
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "flex-start",
                justifyContent: "space-between",
                padding: "16px 18px",
                minHeight: 104,
                borderRadius: 14,
                background: "#f5f5f5",
                border: "1px solid rgba(255, 255, 255, 0.6)",
                color: "#1b1b1b",
                textAlign: "left",
                cursor: "pointer",
                boxShadow: "0 4px 20px -2px rgba(0, 0, 0, 0.35)",
                transition: "transform 0.15s ease, box-shadow 0.15s ease",
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.transform = "translateY(-2px)";
                e.currentTarget.style.boxShadow = "0 8px 24px -2px rgba(0, 0, 0, 0.45)";
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.transform = "none";
                e.currentTarget.style.boxShadow = "0 4px 20px -2px rgba(0, 0, 0, 0.35)";
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", width: "100%", marginBottom: 8 }}>
                <span
                  style={{
                    fontSize: 10.5,
                    fontWeight: 700,
                    letterSpacing: "0.08em",
                    textTransform: "uppercase",
                    color: "#426188",
                  }}
                >
                  0{idx + 1} // PROMPT
                </span>
                <span style={{ fontSize: 13, color: "#2b7fff", fontWeight: 700 }}>→</span>
              </div>
              <div
                style={{
                  fontFamily: "var(--font-control, 'Inter', sans-serif)",
                  fontSize: 14,
                  fontWeight: 650,
                  color: "#1b1b1b",
                  lineHeight: 1.3,
                }}
              >
                {s.label}
              </div>
            </button>
          ))}
        </div>

        {/* Hina OS Quick-Launch Modules */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))", gap: 10, marginTop: 14 }}>
          {[
            { href: "/os", title: "Hina OS Cockpit", sub: "Telemetry, approvals & jobs", icon: Cpu },
            { href: "/trendclip", title: "TrendClip Studio", sub: "YT discovery, whisper & 9:16", icon: Film },
            { href: "/scraper", title: "Google Maps Scraper", sub: "Managed B2B leads & CSV", icon: MapPin },
            { href: "/integrations", title: "Tools & Auto-Approve", sub: "Connectors & owner policy", icon: ShieldCheck },
          ].map((mod) => {
            const Icon = mod.icon;
            return (
              <a
                key={mod.href}
                href={mod.href}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 10,
                  padding: "10px 12px",
                  borderRadius: 12,
                  border: "1px solid rgba(255,255,255,0.14)",
                  background: "rgba(15, 23, 42, 0.55)",
                  color: "#f8fafc",
                  textDecoration: "none",
                }}
              >
                <Icon size={15} color="#38bdf8" />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 12.5, fontWeight: 700 }}>{mod.title}</div>
                  <div style={{ fontSize: 11, color: "#94a3b8" }}>{mod.sub}</div>
                </div>
              </a>
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <div style={{ maxWidth: 768, width: "100%", margin: "16px 0 24px 0" }}>
      {/* Header line */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div
            style={{
              width: 26,
              height: 26,
              borderRadius: 8,
              background: "#1a232b",
              color: "#ffffff",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <Sparkles size={13} />
          </div>
          <span style={{ fontWeight: 700, fontSize: 13, letterSpacing: "0.04em", color: "#1e293b" }}>
            HINA
          </span>
          <span style={{ fontSize: 11, color: "#94a3b8" }}>
            {new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <button
            type="button"
            onClick={handleCopy}
            title="Copy message"
            style={{ background: "none", border: "none", color: "#94a3b8", cursor: "pointer", padding: 4 }}
          >
            {copied ? <Check size={14} color="#10b981" /> : <Copy size={14} />}
          </button>
          <button
            type="button"
            onClick={() => onAction("research")}
            title="Regenerate"
            style={{ background: "none", border: "none", color: "#94a3b8", cursor: "pointer", padding: 4 }}
          >
            <RefreshCw size={14} />
          </button>
        </div>
      </div>

      {/* Greeting text */}
      <div
        style={{
          padding: "6px 0 12px 34px",
          fontSize: 14,
          lineHeight: 1.65,
          color: "#334155",
        }}
      >
        {activeGreeting}
      </div>

      {/* Subtle feedback reaction buttons */}
      <div style={{ display: "flex", alignItems: "center", gap: 10, paddingLeft: 34 }}>
        <button
          type="button"
          onClick={() => setLiked(!liked)}
          style={{
            background: "none",
            border: "none",
            cursor: "pointer",
            color: liked ? "#10b981" : "#94a3b8",
            display: "flex",
            alignItems: "center",
            padding: 2,
          }}
          title="Good response"
        >
          <ThumbsUp size={13} />
        </button>
        <button
          type="button"
          onClick={handleCopy}
          style={{
            background: "none",
            border: "none",
            cursor: "pointer",
            color: "#94a3b8",
            display: "flex",
            alignItems: "center",
            padding: 2,
          }}
          title="Copy"
        >
          <Copy size={13} />
        </button>
      </div>

      {/* Active Session Continuity Card (Light Mode) */}
      {sessionBootstrap?.has_prior_session && (
        <div
          style={{
            margin: "12px 0 0 34px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "10px 14px",
            borderRadius: 10,
            background: "#eff6ff",
            border: "1px solid #bfdbfe",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
            <div style={{ width: 8, height: 8, borderRadius: "50%", background: "#2563eb", flexShrink: 0 }} />
            <span style={{ fontSize: 13, color: "#1e40af", fontWeight: 550, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              Prior session state active: {sessionBootstrap.last_session_summary ? sessionBootstrap.last_session_summary.slice(0, 75) + "..." : "Workspace context preserved"}
            </span>
          </div>
          <button
            type="button"
            onClick={() => onAction("Let's pick up where we left off. What was our last state and what should we tackle next?")}
            style={{
              padding: "4px 10px",
              borderRadius: 6,
              fontSize: 12,
              fontWeight: 600,
              background: "#2563eb",
              color: "#ffffff",
              border: "none",
              cursor: "pointer",
              whiteSpace: "nowrap",
              flexShrink: 0,
            }}
          >
            Resume Context →
          </button>
        </div>
      )}

      {/* Starter suggestion chips — real prompts, one click to start */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, paddingLeft: 34, marginTop: 14 }}>
        {activeSuggestions.map((s) => (
          <button
            key={s.label}
            type="button"
            onClick={() => onAction(s.prompt)}
            style={{
              padding: "6px 12px",
              borderRadius: 999,
              border: "1px solid var(--border-default, #e2e8f0)",
              background: "var(--bg-surface, #ffffff)",
              color: "var(--text-secondary, #475569)",
              fontSize: 12,
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            {s.label}
          </button>
        ))}
      </div>

      {/* Hina OS Quick-Launch Modules (Light Mode) */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(165px, 1fr))", gap: 10, paddingLeft: 34, marginTop: 16 }}>
        {[
          { href: "/os", title: "Hina OS Cockpit", sub: "Live telemetry & queue", icon: Cpu, tint: "#2563eb" },
          { href: "/trendclip", title: "TrendClip Studio", sub: "YouTube -> 9:16 reels", icon: Film, tint: "#7c3aed" },
          { href: "/scraper", title: "Maps Scraper", sub: "B2B lead extractor", icon: MapPin, tint: "#059669" },
          { href: "/integrations", title: "Tools & Policy", sub: "Owner auto-approve", icon: ShieldCheck, tint: "#0284c7" },
        ].map((mod) => {
          const Icon = mod.icon;
          return (
            <a
              key={mod.href}
              href={mod.href}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                padding: "10px 12px",
                borderRadius: 12,
                border: "1px solid #e2e8f0",
                background: "#ffffff",
                color: "#0f172a",
                textDecoration: "none",
                boxShadow: "0 1px 3px rgba(15,23,42,0.05)",
              }}
            >
              <Icon size={15} color={mod.tint} />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 12.5, fontWeight: 700 }}>{mod.title}</div>
                <div style={{ fontSize: 11, color: "#64748b" }}>{mod.sub}</div>
              </div>
            </a>
          );
        })}
      </div>
    </div>
  );
}

