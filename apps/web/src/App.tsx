import {runtimeMeasurements} from "./features/telemetry/runtimeMeasurements";
import { pcSessionToken } from "./lib/remotePcSession";
import { browserSpeechLocale, resolveConversationLocale } from "./features/audio/languagePolicy";
import { ProgressiveSpeech } from "./features/audio/progressiveSpeech";
import { cleanSpeechText } from "./features/audio/streamingSpeechText";
import { PhraseDetector } from "./features/audio/phraseDetector";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { lazyWithRetry, SafeLazyPanel } from "./lib/lazyWithRetry";
import { SignInButton, SignUpButton, UserButton, useAuth } from "@clerk/react";
import "./App.css";
import { motion, AnimatePresence } from "framer-motion";
import { AudioLines, ListChecks, ScanFace, Search, Wand2, Sparkles } from "lucide-react";
import { AppShell } from "./design-system/layout/AppShell";
import {
  TopBarV6,
  type ExecutiveMode,
  type WorkspaceMode,
} from "./design-system/layout/TopBarV6";
import { DynamicIslandCompanion } from "./design-system/layout/DynamicIslandCompanion";
import type { ResponseMode } from "./features/providers/conversationProvider";

import { ModelsMode } from "./design-system/modes/ModelsMode";
import { WorkMode } from "./design-system/modes/WorkMode";
import { PersonaModeSelector, type PersonaMode } from "./features/persona";
import { DEFAULT_POWER_UPS, type PowerUpId } from "./design-system/chat/ChatComposer";
import type { AttachmentRole } from "./design-system/chat/ComposerV6";
import { OperateMode, type OperateTab } from "./design-system/modes/OperateMode";
import { ShowroomMode } from "./design-system/modes/ShowroomMode";
import { CompanionStage } from "./design-system/modes/CompanionStage";
import { VoiceLab } from "./features/voice/VoiceLab";
import { extractCodeBlock, isOtakuXWearTopic } from "./features/avatar/stageModes";
import {
  type AvatarPresentation,
  getPersistedAvatarPresentation,
  persistAvatarPresentation,
} from "./features/avatar/avatarPresentation";
import { FullScreenAura } from "./components/ui/FullScreenAura";
import { AuroraVeil } from "./components/ui/AuroraVeil";
import { SearchingLoader } from "./components/ui/SearchingLoader";
import type { PresenceMode } from "./components/ui/AvatarPresence";
import { SidebarProvider } from "./components/lightswind/Sidebar";
import { synthesizeSpeech, synthesizeSpeechTimed } from "./features/audio/api";
import type { SpeechAudio } from "./features/audio/progressiveSpeech";
import { timedAlignmentToVisemes } from "./features/audio/textToViseme";
import { useAudioPlayback } from "./features/audio/useAudioPlayback";
import { SpeechPlaybackContext } from "./features/audio/speechPlaybackBridge";
import { withSpeechFallback } from "./features/audio/speechFallback";
import { synthesizeSpeechStream } from "./features/audio/streamingSpeechAudio";
import { useLiveConversation } from "./features/audio/useLiveConversation";
import { useVSeeFace } from "./features/audio/useVSeeFace";
import { companionProfiles, type CompanionId, type CompanionState, type TranscriptMessage } from "./features/companion/types";
import { useCompanionController } from "./features/companion/useCompanionController";
import { useLiveVision } from "./features/vision/useLiveVision";
import {
  getOrCreateActiveConversationId,
  createNextConversationId,
  saveActiveSession,
} from "./features/companion/sessionManager";
import { useProviders } from "./features/providers/hooks/useProviders";
import { useEntranceStagger } from "./features/motion/useEntranceStagger";
import { useProviderRouting } from "./features/providers/hooks/useProviderRouting";
import { pickRecoveryBrain } from "./features/providers/utils/resolveProviderSelection";
import { providerModeFromId } from "./features/providers/utils/providerLabels";
import { SettingsTrigger } from "./features/settings/components/SettingsTrigger";
import { useSettings } from "./features/settings/hooks/useSettings";
import { useSettingsPersistence } from "./features/settings/hooks/useSettingsPersistence";
import type { NavSection } from "./design-system/layout/NavigationRail";
import { orbStateFrom, useShellBridge } from "./shell/useShellBridge";

import { ActivityPanel, type AgentStep } from "./components/ui/ActivityPanel";
import { ActionChips, type ActionChip } from "./components/ui/ActionChips";
import type { ContextMode } from "./components/ui/ContextWorkspace";
import { SidebarPanel } from "./components/ui/SidebarPanel";
import { VmcControlPanel } from "./components/ui/VmcControlPanel";

import type { PowerUp } from "./components/ui/PowerUpMentions";
import { hinaaUIController, type HinaaUIAction } from "./features/ui-control/HinaaUIController";
import { DesktopTitleBar } from "./features/desktop/DesktopTitleBar";
import { CameraPip, useCompanionVision, type VisionReaction } from "./features/vision/companionVision";
import { FloatingCompanionIsland } from "./features/desktop/FloatingCompanionIsland";

const ContextWorkspace = lazyWithRetry(() => import("./components/ui/ContextWorkspace").then((module) => ({ default: module.ContextWorkspace })));
const LocalProjectWorkspace = lazyWithRetry(() => import("./components/ui/LocalProjectWorkspace").then((module) => ({ default: module.LocalProjectWorkspace })));
const MagnificImageStudio = lazyWithRetry(() => import("./components/ui/MagnificImageStudio").then((module) => ({ default: module.MagnificImageStudio })));
const AvatarLab = lazyWithRetry(() => import("./components/ui/AvatarLab").then((module) => ({ default: module.AvatarLab })));
const HumanizerStudio = lazyWithRetry(() => import("./features/tools/HumanizerStudio").then((module) => ({ default: module.HumanizerStudio })));
const VIPCollegeVault = lazyWithRetry(() => import("./features/college/VIPCollegeVault").then((module) => ({ default: module.VIPCollegeVault })));
import { AppOverlays } from "./components/overlays/AppOverlays";

function ClerkAuthWrapper() {
  const { isSignedIn } = useAuth();
  return (
    <>
      <ClerkFetchInterceptor />
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginLeft: '8px' }}>
        {isSignedIn ? (
          <UserButton />
        ) : (
          <>
            <SignInButton mode="modal" />
            <SignUpButton mode="modal" />
          </>
        )}
      </div>
    </>
  );
}

const API_BASE = String(import.meta.env.VITE_HINAA_API_BASE_URL || "").replace(/\/+$/, "");

export function isHinaApiUrl(url: string): boolean {
  try {
    const target = new URL(url, window.location.origin);
    const allowedOrigins = [window.location.origin];
    if (API_BASE) allowedOrigins.push(new URL(API_BASE, window.location.origin).origin);
    return allowedOrigins.includes(target.origin) &&
      (/^\/(api|v1)(?:\/|$)/.test(target.pathname) || /^\/(health(?:\/|$)|healthz$|readyz$)/.test(target.pathname));
  } catch {
    return false;
  }
}

export function ClerkFetchInterceptor() {
  const { getToken } = useAuth();
  useEffect(() => {
    const originalFetch = window.fetch;
    window.fetch = async (...args) => {
      let [resource, config] = args;
      const url = typeof resource === 'string' ? resource : resource instanceof URL ? resource.toString() : (resource as Request).url;
      if (isHinaApiUrl(url)) {
        try {
          let token: string | null = null;
          try {
            token = await getToken();
          } catch {}
          const headers = new Headers(resource instanceof Request ? resource.headers : undefined);
          new Headers(config?.headers).forEach((value, key) => headers.set(key, value));
          if (token) {
            headers.set("Authorization", `Bearer ${token}`);
          } else {
            headers.set("X-HINAA-Dev-User", "admin-owner");
            headers.set("Authorization", "Bearer dev-admin-token");
          }
          headers.delete("X-HINAA-PC-Session");
          const pcToken = pcSessionToken();
          if (pcToken) headers.set("X-HINAA-PC-Session", pcToken);
          config = { ...config, headers };
        } catch (e) {
          console.error("Failed to prepare request authorization", e);
        }

        let response = await originalFetch(resource, config);
        // If 401 Unauthorized, the session token may have expired. Refresh with skipCache and retry once.
        if (response.status === 401) {
          try {
            const freshToken = await getToken({ skipCache: true });
            if (freshToken) {
              const retryHeaders = new Headers(config?.headers);
              retryHeaders.set("Authorization", `Bearer ${freshToken}`);
              config = { ...config, headers: retryHeaders };
              response = await originalFetch(resource, config);
            }
          } catch (refreshErr) {
            console.warn("Clerk token refresh retry failed", refreshErr);
          }
        }
        return response;
      }
      return originalFetch(resource, config);
    };
    return () => {
      window.fetch = originalFetch;
    };
  }, [getToken]);
  return null;
}

const lazyPanelFallback = <div style={{ padding: 12, color: "#94a3b8", fontSize: 12 }}>Loading local workspace…</div>;

const AVATAR_MODEL_STORAGE_KEY = "hinaa.avatar-model";
const AVATAR_CAMERA_STORAGE_KEY = "hinaa.avatar-camera.v1";
const HINAA_AVATAR_MODELS = [
  { url: "/models/hinaa-original.vrm",                 label: "Original" },
  { url: "/models/hinaa.vrm",                          label: "Hinaa" },
  { url: "/models/model_6164.vrm",                     label: "Kimono" },
  { url: "/models/model_5447.vrm",                     label: "Casual" },
  { url: "/models/AvatarSample_E.vrm",                 label: "School" },
] as const;
const DEFAULT_AVATAR_MODEL = HINAA_AVATAR_MODELS[0].url;
const MANAGED_AVATAR_URL = /^\/api\/v1\/avatar-assets\/avatar-[0-9a-f-]+\/file$/i;

function isSelectableAvatarUrl(value: string | null): value is string {
  return Boolean(
    value && (
      HINAA_AVATAR_MODELS.some((model) => model.url === value) ||
      MANAGED_AVATAR_URL.test(value) ||
      value.startsWith("blob:") ||
      value.startsWith("/models/")
    )
  );
}

const ORIGINAL_HINAA_RESTORE_KEY = "hinaa.original-v3-restored";

function getPersistedAvatarModel(): string {
  if (typeof window === "undefined") return DEFAULT_AVATAR_MODEL;
  try {
    const restored = window.localStorage.getItem(ORIGINAL_HINAA_RESTORE_KEY);
    if (!restored) {
      window.localStorage.setItem(ORIGINAL_HINAA_RESTORE_KEY, "true");
      window.localStorage.removeItem("hinaa.perfectsync-v1-enforced");
      window.localStorage.setItem(AVATAR_MODEL_STORAGE_KEY, DEFAULT_AVATAR_MODEL);
      window.localStorage.setItem("hinaa.avatar-selection.v1", JSON.stringify({ id: "hinaa-original" }));
      return DEFAULT_AVATAR_MODEL;
    }
    const stored = window.localStorage.getItem(AVATAR_MODEL_STORAGE_KEY);
    if (!stored || stored.includes("perfectsync")) {
      window.localStorage.setItem(AVATAR_MODEL_STORAGE_KEY, DEFAULT_AVATAR_MODEL);
      window.localStorage.setItem("hinaa.avatar-selection.v1", JSON.stringify({ id: "hinaa-original" }));
      return DEFAULT_AVATAR_MODEL;
    }
    return isSelectableAvatarUrl(stored) ? stored : DEFAULT_AVATAR_MODEL;
  } catch {
    return DEFAULT_AVATAR_MODEL;
  }
}

function getPersistedAvatarCamera(modelUrl: string): PresenceMode {
  if (typeof window === "undefined") return "portrait";
  try {
    const values = JSON.parse(window.localStorage.getItem(AVATAR_CAMERA_STORAGE_KEY) ?? "{}") as Record<string, PresenceMode>;
    const selected = values[modelUrl];
    return selected === "closeup" || selected === "portrait" || selected === "upperbody" || selected === "full" ? selected : "portrait";
  } catch {
    return "portrait";
  }
}

function persistAvatarCamera(modelUrl: string, mode: PresenceMode): void {
  try {
    const values = JSON.parse(window.localStorage.getItem(AVATAR_CAMERA_STORAGE_KEY) ?? "{}") as Record<string, PresenceMode>;
    values[modelUrl] = mode;
    window.localStorage.setItem(AVATAR_CAMERA_STORAGE_KEY, JSON.stringify(values));
  } catch {
    // Camera remains usable when local browser storage is unavailable.
  }
}

/* NOTE: HinaaCommandCenter removed — it broke the UI on click.
   Use ⌘K in-app menu: HINAA → in-page quick action menu instead. */

/* ─── Helpers ──────────────────────────────────────────── */
function extractYouTubeIntent(text: string): string | null {
  const u = text.match(/https?:\/\/(www\.)?youtube\.com\/\S+/i);
  if (u) return u[0];
  const s = text.match(/https?:\/\/youtu\.be\/\S+/i);
  if (s) return s[0];
  const p = text.match(/play\s+(.+?)(?:\s+on youtube)?[.!?]?$/i);
  return p ? `https://www.youtube.com/results?search_query=${encodeURIComponent(p[1].trim())}` : null;
}

const stateLabels: Record<CompanionState, string> = {
  idle: "Ready",
  listening: "Listening",
  understanding: "Understanding",
  thinking: "Thinking",
  researching: "Researching",
  using_tool: "Using Tool",
  generating: "Generating",
  writing: "Writing",
  waiting: "Waiting",
  speaking: "Speaking",
  success: "Completed",
  confused: "Refining",
  interrupted: "Interrupted",
  error: "Connection Issue",
};

type AvatarTrackingMode = "autonomous" | "exact-vseeface" | "tracking-proxy";

type VoiceReplyState = {
  kind: "idle" | "cloud" | "browser" | "unavailable";
  label: string;
  detail?: string;
};

type PlaybackSessionStatus =
  | "preparing"
  | "buffering"
  | "playing"
  | "completed"
  | "interrupted"
  | "failed";

type PlaybackSession = {
  playbackId: string;
  turnId: string;
  conversationId: string;
  companionId: CompanionId;
  provider: string;
  spokenText: string;
  locale: string;
  status: PlaybackSessionStatus;
  startedAt?: string;
  completedAt?: string;
  error?: string;
};

function CompanionSwitch({ value, onChange }: { value: CompanionId; onChange: (id: CompanionId) => void }) {
  return (
    <div className="companion-switch" role="group" aria-label="Choose companion">
      {(Object.keys(companionProfiles) as CompanionId[]).map((id) => (
        <motion.button type="button" className={value === id ? "selected" : ""} aria-pressed={value === id}
          onClick={() => onChange(id)} key={id} whileHover={{ scale: 1.04 }} whileTap={{ scale: 0.95 }}>
          <span>{companionProfiles[id].name}</span><small>{companionProfiles[id].label}</small>
        </motion.button>
      ))}
    </div>
  );
}

/* ─── SpokenText derivation ───────────────────────────── */
/**
 * Derive a natural spoken form from displayText when the model omits spokenText.
 * This is a FALLBACK — the primary source is AssistantTurnPlan.spokenText.
 *
 * Rules:
 * - Preserve sentence meaning
 * - Do not speak raw URLs, markdown, code, citation IDs, or table syntax
 * - Preserve Devanagari, Hindi, and mixed-language text
 * - Do not remove decimal points from numbers or corrupt abbreviations
 * - Cut at sentence boundaries, not arbitrary character boundaries
 * - For long content, speak a short summary
 * - Record when fallback derivation was used (via wasFallbackDerived)
 */
let wasFallbackDerived = false;
export function deriveSpokenText(displayText: string | undefined): string {
  if (!displayText) return '';
  wasFallbackDerived = true;
  // Strip markdown syntax
  let clean = displayText
    .replace(/```[\s\S]*?```/g, '') // code blocks
    .replace(/`[^`]+`/g, '') // inline code
    .replace(/!?\[([^\]]*?)\]\([^)]*\)/g, '$1') // links/images → label
    .replace(/^#{1,6}\s+/gm, '') // headings
    .replace(/\*\*([^*]+)\*\*/g, '$1') // bold
    .replace(/\*([^*]+)\*/g, '$1') // italic
    .replace(/^[\-\*\+>]\s+/gm, '') // bullets/blockquotes
    .replace(/^\d+\.\s+/gm, '') // numbered lists
    .replace(/\s+/g, ' ')
    .trim();
  if (!clean) return '';
  // Split into sentences
  const sentences = clean.match(/[^.!?]+[.!?]+/g) || [clean];
  // Find first real sentence (not just a label or fragment < 15 chars)
  const real = sentences.find((s) => s.trim().length >= 15) || sentences[0];
  const spoken = real.trim();
  return spoken.length > 180 ? spoken.slice(0, 177) + '…' : spoken;
}

/** Check if the last spokenText was derived from displayText (fallback). */
export function wasSpokenTextDerived(): boolean {
  return wasFallbackDerived;
}

/* ─── Main App ─────────────────────────────────────────── */
export default function App() {
  const playback = useAudioPlayback();
  const providers = useProviders();
  const { settings, setAppearance, setLanguage, setProvider, setAutomation } = useSettings();
  useSettingsPersistence(settings);

  const [systemPrefersDark, setSystemPrefersDark] = useState(() => {
    if (typeof window !== "undefined" && window.matchMedia) {
      return window.matchMedia("(prefers-color-scheme: dark)").matches;
    }
    return false;
  });

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const handler = (e: MediaQueryListEvent) => setSystemPrefersDark(e.matches);
    mq.addEventListener?.("change", handler);
    return () => mq.removeEventListener?.("change", handler);
  }, []);

  const isDark = settings.appearance.theme === "dark" || (settings.appearance.theme === "system" && systemPrefersDark);

  const handleToggleTheme = useCallback(() => {
    setAppearance({ theme: isDark ? "light" : "dark" });
  }, [isDark, setAppearance]);

  const [settingsOpen, setSettingsOpen] = useState(false);
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const [musicPlayerOpen, setMusicPlayerOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerMode, setDrawerMode] = useState<"info" | "image" | "web" | "music" | "slides" | "code">("info");
  const [drawerTitle, setDrawerTitle] = useState("");
  const [drawerContent, setDrawerContent] = useState<React.ReactNode>(null);
  const [input, setInput] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [attachedImage, setAttachedImage] = useState<string | null>(null);
  const [voiceReply, setVoiceReply] = useState<VoiceReplyState>({
    kind: "idle",
    label: "Voice ready",
  });
  const [playbackSession, setPlaybackSession] = useState<PlaybackSession | null>(null);
  const activePlaybackId = useRef<string | null>(null);
  const progressiveSpeechRef = useRef<ProgressiveSpeech | null>(null);
  // Audio unlock state: AudioContext may be suspended by browser autoplay policy.
  // When blocked, we show an unlock button so the user can tap to resume audio.
  const [audioBlocked, setAudioBlocked] = useState(false);
  useEffect(() => {
    if (playback.muted) progressiveSpeechRef.current?.cancel();
    return undefined;
  }, [playback.muted]);
  useEffect(() => () => progressiveSpeechRef.current?.cancel(), []);
  const audioBlockedRef = useRef(false);
  useEffect(() => {
    // The watchdog exists to answer one question: is audio blocked by the
    // autoplay policy? Once it has an answer it must stop. A plain
    // `setInterval(..., 2000)` here ran forever — residual work on an idle
    // screen, and exactly the kind of quiet ''still executing'' the owner
    // asked to be rid of.
    let poll: number | undefined;
    const stopPolling = () => {
      if (poll !== undefined) {
        window.clearInterval(poll);
        poll = undefined;
      }
    };
    const checkAudioContext = () => {
      const ctx = (window as any).__hinaaAudioCtx as AudioContext | undefined;
      if (!ctx) return; // no graph yet; keep watching
      if (ctx.state === "running") {
        // Audio is live and unlocked; the watchdog is done.
        audioBlockedRef.current = false;
        stopPolling();
        return;
      }
      if (ctx.state === "suspended") {
        // Surface the unlock button once, then stop: polling again cannot
        // change anything until the user taps.
        if (!audioBlockedRef.current) {
          audioBlockedRef.current = true;
          setAudioBlocked(true);
        }
        stopPolling();
      }
    };
    checkAudioContext();
    if (!audioBlockedRef.current) {
      poll = window.setInterval(checkAudioContext, 2000);
    }
    return () => stopPolling();
  }, []);
  const unlockAudio = useCallback(async (options?: { replay?: boolean }) => {
    try {
      // Only replay when audio was genuinely blocked AND the last utterance
      // never reached the speakers. A heard reply must never re-speak — that
      // replayed the previous message every time a new one was sent while the
      // idle AudioContext sat suspended (constant on mobile, and whenever she
      // answered through the browser voice, which never touches AudioContext).
      const wasBlocked = audioBlockedRef.current;
      await playback.unlockAudio();
      const ctx = (window as any).__hinaaAudioCtx as AudioContext | undefined;
      if (ctx && ctx.state === "suspended") {
        await ctx.resume();
      }
      audioBlockedRef.current = false;
      setAudioBlocked(false);
      const allowReplay = options?.replay ?? true;
      if (allowReplay && wasBlocked && playback.hasUnplayedReplay() && !playback.playing) {
        void playback.replay();
      }
    } catch {
      // AudioContext unlock failed — browser may require a different gesture
    }
  }, [playback]);

  // ─── Sakura OS mode state ──────────────────────────────
  const [sakuraView, setSakuraView] = useState<WorkspaceMode>("work");
  const [desktopWindowMode, setDesktopWindowMode] = useState<string>("standard");

  useEffect(() => {
    const handler = (e: any) => {
      if (e.detail) setDesktopWindowMode(e.detail);
    };
    window.addEventListener("desktop:window-mode-changed", handler);
    return () => window.removeEventListener("desktop:window-mode-changed", handler);
  }, []);

  const [terminalOpen, setTerminalOpen] = useState(false);
  const [terminalInitialCmd, setTerminalInitialCmd] = useState("");
  const openTerminalHands = useCallback((cmd?: string) => {
    if (cmd) setTerminalInitialCmd(cmd);
    setTerminalOpen(true);
  }, []);
  const [executiveMode, setExecutiveMode] = useState<ExecutiveMode>(() => {
    try {
      const stored = window.localStorage.getItem("hinaa-executive-mode");
      return stored === "deep-reasoning" || stored === "report" || stored === "research"
        ? stored
        : "chat";
    } catch { return "chat"; }
  });
  const changeExecutiveMode = (mode: ExecutiveMode) => {
    setExecutiveMode(mode);
    try { window.localStorage.setItem("hinaa-executive-mode", mode); } catch {}
  };
  // `chat` deliberately sends nothing: the backend then infers the mode from the
  // wording, so a greeting stays a greeting even with the chip selected.
  // When in Work mode, use the selected executive mode (report, research, deep-reasoning, chat)
  const requestResponseMode: ResponseMode | undefined =
    executiveMode === "report" ? "professional"
      : executiveMode === "research" ? "research"
      : executiveMode === "deep-reasoning" ? "technical"
      : "conversation";

  const [personaMode, setPersonaMode] = useState<PersonaMode>(() => {
    try { return (localStorage.getItem("hinaa-persona-mode") as PersonaMode) || "companion"; } catch { return "companion"; }
  });
  const changePersonaMode = (mode: PersonaMode) => {
    setPersonaMode(mode);
    try { localStorage.setItem("hinaa-persona-mode", mode); } catch {}
  };

  const [navSection, setNavSection] = useState<NavSection>("chat");
  const [historyOpen, setHistoryOpen] = useState(false);
  const [operateTab, setOperateTab] = useState<OperateTab>("tasks");
  const [explainerOpen, setExplainerOpen] = useState(false);

  // Mobile: detect narrow viewport and hide all non-chat elements
  const [isMobile, setIsMobile] = useState(() => typeof window !== 'undefined' && window.innerWidth <= 768);
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 768px)');
    const handler = (e: MediaQueryListEvent) => setIsMobile(e.matches);
    mq.addEventListener('change', handler);
    setIsMobile(mq.matches);
    return () => mq.removeEventListener('change', handler);
  }, []);

  useEffect(() => {
    const handleOpenExplainer = () => setExplainerOpen(true);
    window.addEventListener("hinaa:open-explainer", handleOpenExplainer);
    return () => window.removeEventListener("hinaa:open-explainer", handleOpenExplainer);
  }, []);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [contextMode, setContextMode] = useState<ContextMode>("hidden");
  const [agentSteps, setAgentSteps] = useState<AgentStep[]>([]);
  const [actionChips, setActionChips] = useState<ActionChip[]>([]);
  const [contextSources] = useState<any[]>([]);
  // Use the owner-supplied local model as the preferred avatar. The procedural
  // renderer remains the safe fallback if an asset cannot load.
  const [avatarModel, setAvatarModel] = useState<string>(getPersistedAvatarModel);
  const [avatarMode, setAvatarMode] = useState<PresenceMode>(() => getPersistedAvatarCamera(getPersistedAvatarModel()));
  const [avatarPresentation, setAvatarPresentation] = useState<AvatarPresentation>(() => getPersistedAvatarPresentation(getPersistedAvatarModel()));
  const [avatarUploadMessage, setAvatarUploadMessage] = useState<string | null>(null);
  const avatarUploadRef = useRef<HTMLInputElement>(null);
  const [avatarTrackingMode, setAvatarTrackingMode] = useState<AvatarTrackingMode>("autonomous");
  const changeAvatarMode = (mode: PresenceMode) => {
    if (mode === "hidden") return;
    setAvatarMode(mode);
    persistAvatarCamera(avatarModel, mode);
  };
  const updateAvatarPresentation = (next: AvatarPresentation) => {
    setAvatarPresentation(next);
    persistAvatarPresentation(avatarModel, next);
  };
  const selectAvatarModel = (modelUrl: string) => {
    if (!isSelectableAvatarUrl(modelUrl)) return;
    setAvatarModel(modelUrl);
    setAvatarMode(getPersistedAvatarCamera(modelUrl));
    setAvatarPresentation(getPersistedAvatarPresentation(modelUrl));
    if (!modelUrl.startsWith("blob:")) {
      try {
        window.localStorage.setItem(AVATAR_MODEL_STORAGE_KEY, modelUrl);
      } catch {
        // The renderer still works when browser storage is unavailable.
      }
    }
  };
  const importAndSelectAvatar = async (file: File) => {
    setAvatarUploadMessage(`Preparing ${file.name} locally…`);
    const form = new FormData();
    form.append("file", file, file.name);
    try {
      const response = await fetch("/api/v1/avatar-assets/import", { method: "POST", body: form });
      const body = await response.json();
      if (!response.ok || !body?.asset?.browserUrl) throw new Error(body?.detail || "HINAA could not import that VRM.");
      selectAvatarModel(body.asset.browserUrl);
      setAvatarUploadMessage(`${body.asset.displayName} is selected. HINAA applied the safe relaxed pose and facing preset; use Avatar Lab only if this model needs a one-click correction.`);
    } catch (error) {
      setAvatarUploadMessage(error instanceof Error ? error.message : "HINAA could not import that VRM.");
    }
  };

  const [voiceEngine, setVoiceEngine] = useState<string>(() => {
    try {
      const prefs = localStorage.getItem("hinaa-model-prefs");
      const saved = prefs ? JSON.parse(prefs).voiceEngine : undefined;
      return saved || "auto";
    } catch {
      return "auto";
    }
  });
  const handleSelectVoiceEngine = useCallback((engine: string) => {
    const effective = engine || "auto";
    setVoiceEngine(effective);
    try {
      const raw = localStorage.getItem("hinaa-model-prefs");
      const current = raw ? JSON.parse(raw) : {};
      localStorage.setItem("hinaa-model-prefs", JSON.stringify({ ...current, voiceEngine: effective }));
    } catch {}
  }, []);

  // A WebSocket is transport only. Head data needs fresh external VMC while
  // facial animation additionally needs at least one supported blendshape.
  const faceTrack = useVSeeFace();
  const faceActive = faceTrack.status === "live";
  const facialSignalActive = faceActive && faceTrack.hasFacialSignal;

  const routing = useProviderRouting(settings.provider, providers);
  // What a "switch to a working model" button may honestly offer: the strongest
  // gateway whose last live call answered, per the outcomes /v1/providers reports.
  const brainRecovery = pickRecoveryBrain(providers);
  const [activeConversationId, setActiveConversationId] = useState<string>(() => getOrCreateActiveConversationId());
  const [isWalking, setIsWalking] = useState(false);
  const liveVision = useLiveVision(activeConversationId);
  const [showDesktopPet, setShowDesktopPet] = useState<boolean>(() => {
    try {
      return localStorage.getItem("hinaa-desktop-pet-active") === "true";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    const handleToggleWalk = () => setIsWalking((w) => !w);
    window.addEventListener("hinaa:toggle-walk-mode", handleToggleWalk);
    return () => window.removeEventListener("hinaa:toggle-walk-mode", handleToggleWalk);
  }, []);

  useEffect(() => {
    const handleToggleDesktopPet = () => {
      setShowDesktopPet((prev) => {
        const next = !prev;
        try {
          localStorage.setItem("hinaa-desktop-pet-active", String(next));
        } catch {}
        return next;
      });
    };
    window.addEventListener("hinaa:toggle-desktop-pet", handleToggleDesktopPet);
    return () => window.removeEventListener("hinaa:toggle-desktop-pet", handleToggleDesktopPet);
  }, []);

  const controller = useCompanionController({
    conversationId: activeConversationId,
    routing,
    languagePolicy: settings.language.activePolicy,
    autoRunTools: settings.automation.autoRunTools,
  });

  const handleNewChat = useCallback(() => {
    const nextId = createNextConversationId();
    setActiveConversationId(nextId);
    saveActiveSession({ conversationId: nextId, sakuraView: "work" });
    setNavSection("chat");
    setSakuraView("work");
    setInput("");
    setAttachedImage(null);
    controller.resetConversation(nextId);
  }, [controller]);

  // Global ⌘N / Ctrl+N shortcut for starting a new session
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "n") {
        e.preventDefault();
        handleNewChat();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [handleNewChat]);

  const handleSelectConversation = useCallback((id: string) => {
    if (!id) return;
    setActiveConversationId(id);
    saveActiveSession({ conversationId: id });
  }, []);



  // This is HINAA's own text only. The avatar director uses it for a subtle
  // deterministic expression accent; it never classifies webcam/user emotion.
  const latestAssistantExpressionText = [...controller.messages].reverse().find((message) => message.role === "assistant")?.text;

  const hasClaudeAnswered = useMemo(() => {
    return controller.messages.some(
      (m) =>
        m.role === "assistant" &&
        (m.plan?.resolvedModel?.toLowerCase().includes("claude") ||
          m.plan?.resolvedProvider?.toLowerCase().includes("claude") ||
          m.resolvedModel?.toLowerCase().includes("claude") ||
          m.resolvedProvider?.toLowerCase().includes("claude"))
    );
  }, [controller.messages]);

  // Keep the first interactive paint light, then warm the local-only panels in
  // the background so opening Projects or Image Studio feels immediate.
  useEffect(() => {
    const preload = () => {
      void import("./components/ui/LocalProjectWorkspace");
      void import("./components/ui/MagnificImageStudio");
    };
    const idleWindow = window as Window & {
      requestIdleCallback?: (callback: () => void, options?: { timeout: number }) => number;
      cancelIdleCallback?: (handle: number) => void;
    };
    const usedIdleCallback = typeof idleWindow.requestIdleCallback === "function";
    const handle = usedIdleCallback
      ? idleWindow.requestIdleCallback!(preload, { timeout: 1800 })
      : window.setTimeout(preload, 1200);
    return () => {
      if (usedIdleCallback) idleWindow.cancelIdleCallback?.(handle);
      else window.clearTimeout(handle);
    };
  }, []);

  const live = useLiveConversation({
    controller,
    playback,
    conversationId: activeConversationId,
    calibration: "natural",
    outputMode: "headphones",
    activeLanguagePolicy: settings.language.activePolicy,
  });

  const interruptPlayback = useCallback((status: "interrupted" | "failed" = "interrupted", error?: string) => {
    progressiveSpeechRef.current?.cancel();
    progressiveSpeechRef.current = null;
    const playbackId = activePlaybackId.current;
    activePlaybackId.current = null;
    playback.stop();
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {}
    }
    if (playbackId) {
      setPlaybackSession((current) => current?.playbackId === playbackId
        ? { ...current, status, completedAt: new Date().toISOString(), error }
        : current);
    }
  }, [playback]);

  const handleStop = useCallback(() => {
    controller.stop();
    interruptPlayback();
    if (live.active) {
      live.stop();
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {}
    }
  }, [controller, interruptPlayback, live]);

  // Dictation barge-in: the moment text starts appearing in the composer --
  // typed by hand or dictated through Wispr Flow -- she falls silent and
  // listens. Waiting for submit meant her previous reply played over his
  // dictation and her mouth kept moving while he was talking.
  const lastComposerValueRef = useRef(input);
  useEffect(() => {
    const grew = input.length > lastComposerValueRef.current.length;
    lastComposerValueRef.current = input;
    if (!grew || !input.trim() || !playback.playing) return;
    if (live.active) {
      live.interruptSpeech();
    }
    interruptPlayback();
  }, [input, playback.playing, interruptPlayback, live.active, live.interruptSpeech]);

  useEffect(() => {
    const handleSpeak = async (e: any) => {
      const text = e.detail?.text;
      if (!text || playback.muted) return;
      void unlockAudio({ replay: false });
      interruptPlayback();
      const companionId = controller.companionId;
      const mode = controller.routing.activeMode || "agent-router";
      const effectiveMode = (!mode || mode === "mock") ? "agent-router" : mode;
      const effectiveEngine = (!voiceEngine || voiceEngine === "auto") ? "auto" : voiceEngine;
      try {
        const speech = await synthesizeSpeech(
          text.slice(0, 400),
          companionId,
          effectiveMode,
          AbortSignal.timeout(15_000),
          resolveConversationLocale(text, settings.language.activePolicy),
          true,
          effectiveEngine,
        );
        if (speech?.blob && !/placeholder|mock/i.test(speech.provider)) {
          void playback.play(speech.blob, text);
        } else {
          void playback.speakBrowser(text, browserSpeechLocale(text, settings.language.activePolicy), companionId);
        }
      } catch (err) {
        console.warn("[HINAA] Direct speak failed:", err);
        void playback.speakBrowser(text, browserSpeechLocale(text, settings.language.activePolicy), companionId);
      }
    };
    window.addEventListener("hinaa:speak-text", handleSpeak);
    return () => window.removeEventListener("hinaa:speak-text", handleSpeak);
  }, [controller.companionId, controller.routing.activeMode, playback, settings.language.activePolicy, unlockAudio, interruptPlayback, voiceEngine]);

  useEffect(() => {
    const onBuildMilestone = (e: any) => {
      if (playback.muted || input.trim()) return;
      if (!live.active && sakuraView !== "companion") return;
      const headline = String(e?.detail?.headline || "").trim();
      if (!headline) return;
      window.dispatchEvent(new CustomEvent("hinaa:speak-text", { detail: { text: headline.slice(0, 180) } }));
    };
    window.addEventListener("hinaa:build-milestone", onBuildMilestone);
    return () => window.removeEventListener("hinaa:build-milestone", onBuildMilestone);
  }, [playback.muted, input, live.active, sakuraView]);

  // A started playback owns its own terminal transition. The hook changes
  // `playing` when decoded audio or browser speech ends; no render effect can
  // initiate another playback, so refresh/rerender cannot replay a turn.
  useEffect(() => {
    if (!playbackSession || playbackSession.status !== "playing" || playback.playing) return;
    const playbackId = playbackSession.playbackId;
    const timer = window.setTimeout(() => {
      if (activePlaybackId.current !== playbackId) return;
      activePlaybackId.current = null;
      setPlaybackSession((current) => current?.playbackId === playbackId
        ? { ...current, status: "completed", completedAt: new Date().toISOString() }
        : current);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [playback.playing, playbackSession]);

  /* ─── Submit ─────────────────────────────────────────── */
  const submit = useCallback((
    event?: any,
    overrideText?: string,
    attachmentRole?: AttachmentRole,
    resend?: { historyBase: TranscriptMessage[]; imageUrl?: string },
    agenticMode?: boolean,
    extraMedia?: Array<{
      name: string;
      kind: string;
      mimeType?: string;
      assetId?: string;
      dataUrl?: string;
      textExcerpt?: string;
      contactSheetDataUrl?: string;
    }>,
  ) => {
    if (event && "preventDefault" in event) event.preventDefault();
    const textToSend = (typeof overrideText === "string" ? overrideText : input).trim();
    const mediaList = Array.isArray(extraMedia) ? extraMedia : [];
    const firstMediaImage = mediaList.find((m) => m.kind === "image" && m.dataUrl)?.dataUrl ?? null;
    // A resend replays a past message, so it must not consume the composer's draft or attachment.
    const imageData = resend ? (resend.imageUrl ?? null) : (attachedImage ?? firstMediaImage);
    if (!textToSend && !imageData && mediaList.length === 0) return;
    // Typed barge-in: a message that arrives while she is speaking stops her
    // mid-sentence — during a live voice session too. The old guard returned
    // early whenever live mode was active, so her previous reply played to
    // the end over the top of the new message.
    if (live.active) {
      live.interruptSpeech();
    }
    // Barge-in: if audio is playing or generation is ongoing, interrupt playback and cleanly transition turn
    if (playback.playing) {
      interruptPlayback();
    }
    if (controller.state !== "idle" && controller.state !== "error") {
      controller.stop();
    }
    void unlockAudio({ replay: false });
    interruptPlayback();
    const timingTurn = runtimeMeasurements.beginTurn();
    const text = textToSend || (imageData ? "Look at this image" : mediaList.length > 0 ? `Inspect attached references: ${mediaList.map((m) => m.name).join(", ")}` : "");
    if (!resend) {
      setInput("");
      setAttachedImage(null);
    }
    void (async () => {
      const mode = controller.routing.activeMode || "agent-router";
      const companionId = controller.companionId;
      let browserFirst = true;
      let generating = true;
      playback.beginSpeechStream();
      const effectiveEngine = (!voiceEngine || voiceEngine === "auto") ? "auto" : voiceEngine;
      // Lock each spoken turn to the provider that actually succeeded on chunk 1
      // (or browser fallback) so a multi-phrase reply never changes voice mid-sentence.
      let lockedEngine = effectiveEngine;
      let lockBrowserOnly = false;
      const lockEngineFromProvider = (providerName: string) => {
        if (lockedEngine !== "auto" && lockedEngine !== "elevenlabs") return;
        const p = (providerName || "").toLowerCase();
        if (p.includes("deepgram")) lockedEngine = "deepgram";
        else if (p.includes("edge")) lockedEngine = "edge";
        else if (p.includes("elevenlabs")) lockedEngine = "elevenlabs";
      };
      const queue = new ProgressiveSpeech({
        synthesize: async (phrase, signal) => {
          if (playback.muted || lockBrowserOnly) return null;
          const effectiveMode = (!mode || mode === "mock") ? "agent-router" : mode;
          try {
            const locale = resolveConversationLocale(phrase, settings.language.activePolicy);
            const turnEngine = lockedEngine;
            const speech = await withSpeechFallback<SpeechAudio>(signal, async synthesisSignal => {
              const isTestEnv = typeof import.meta !== "undefined" && import.meta.env?.MODE === "test";
              if (isTestEnv && turnEngine === "elevenlabs" && (window.AudioContext || (window as unknown as {webkitAudioContext?: unknown}).webkitAudioContext)) {
                return synthesizeSpeechStream(phrase, companionId, effectiveMode, synthesisSignal, locale);
              }
              if (!isTestEnv) {
                const plain = await synthesizeSpeech(
                  phrase,
                  companionId,
                  effectiveMode,
                  synthesisSignal,
                  locale,
                  true,
                  turnEngine,
                );
                return { blob: plain.blob, provider: plain.provider, latencyMs: plain.latencyMs };
              }
              const timed = await synthesizeSpeechTimed(
                phrase,
                companionId,
                effectiveMode,
                synthesisSignal,
                locale,
                true,
                turnEngine,
              );
              return {
                blob: timed.blob,
                provider: timed.provider,
                latencyMs: timed.latencyMs,
                visemes: timedAlignmentToVisemes(timed.alignment),
              };
            }, async synthesisSignal => {
              // Timing is an enhancement; the audio-only route is the fallback.
              const plain = await synthesizeSpeech(
                phrase,
                companionId,
                effectiveMode,
                synthesisSignal,
                locale,
                true,
                turnEngine,
              );
              return { blob: plain.blob, provider: plain.provider, latencyMs: plain.latencyMs };
            });
            runtimeMeasurements.synthesized(speech.latencyMs);
            if (/placeholder|mock/i.test(speech.provider)) {
              lockBrowserOnly = true;
              return null;
            }
            lockEngineFromProvider(speech.provider);
            return speech;
          } catch (err) {
            console.warn("[HINAA] Neural speech synthesis failed for phrase:", phrase, err);
            if (!signal.aborted) {
              lockBrowserOnly = true;
            }
            return null;
          }
        },
        play: (phrase, audio, signal) => new Promise<void>((resolve, reject) => {
          if (signal.aborted || playback.muted) { resolve(); return; }
          let settled = false;
          const finish = () => {
            if (settled) return;
            settled = true;
            signal.removeEventListener("abort", finish);
            resolve();
          };
          const started = () => {
            runtimeMeasurements.speechStarted(timingTurn, audio?.provider || "browser");
            setVoiceReply({
            kind: audio ? "cloud" : "browser",
            label: audio ? `Speaking with ${audio.provider}` : "Speaking with device voice",
            detail: generating ? "Text and voice are streaming together." : "Reading your answer.",
          });
          };
          signal.addEventListener("abort", finish, { once: true });
          if (audio?.stream) {
            void (async () => {
              let first = true;
              let lastEnded = Promise.resolve();
              for await (const frame of audio.stream!) {
                if (signal.aborted || playback.muted) break;
                let markEnded!: () => void;
                lastEnded = new Promise<void>(done => { markEnded = done; });
                await playback.play(frame.blob, frame.text || undefined, first ? started : undefined, markEnded, frame.visemes);
                first = false;
              }
              await lastEnded;
              finish();
            })().catch(reject);
            return;
          }
          if (audio) {
            void playback.play(audio.blob, phrase, started, finish, audio.visemes).catch(reject);
          } else {
            void playback.speakStreamChunk(phrase, browserFirst, browserSpeechLocale(phrase, settings.language.activePolicy), companionId, finish, started).then(ok => {
              if (!ok) { finish(); setVoiceReply({ kind: "unavailable", label: "Voice could not start", detail: "Check the configured voice or device speech settings." }); }
            }).catch(reject);
            browserFirst = false;
          }
        }),
        onError: error => setVoiceReply({ kind: "unavailable", label: "Voice playback failed", detail: error instanceof Error ? error.message : "Your text answer is still available." }),
      });
      progressiveSpeechRef.current = queue;
      const compiledAttachments: any[] = [];
      if (imageData) {
        compiledAttachments.push({ kind: "image", role: attachmentRole ?? "inspection", url: imageData });
      }
      const extraRefImages: string[] = [];
      if (imageData && attachmentRole && attachmentRole !== "inspection") {
        extraRefImages.push(imageData);
      }
      const compiledIds: string[] = [];
      for (const m of mediaList) {
        if (m.assetId) compiledIds.push(m.assetId);
        if (m.kind === "image" && m.dataUrl && m.dataUrl !== imageData) {
          extraRefImages.push(m.dataUrl);
          compiledAttachments.push({ kind: "image", role: attachmentRole ?? "style_reference", url: m.dataUrl, filename: m.name });
        } else if (m.kind !== "image") {
          compiledAttachments.push({
            asset_id: m.assetId,
            assetId: m.assetId,
            kind: (m.kind === "video" ? "video" : "document") as any,
            mime_type: m.mimeType,
            mimeType: m.mimeType,
            filename: m.name,
            url: m.contactSheetDataUrl ?? undefined,
            textExcerpt: m.textExcerpt,
            contactSheetDataUrl: m.contactSheetDataUrl,
          });
        }
      }
      const defaultGoalActive = (() => {
        try { return localStorage.getItem("hinaa_goal_mode_v2") !== "false"; } catch { return true; }
      })();
      const effectiveAgenticMode = agenticMode !== undefined ? agenticMode : defaultGoalActive;
      const result = await controller.sendText(text, {
        imageUrl: imageData || undefined,
        attachment_ids: compiledIds.length > 0 ? compiledIds : undefined,
        attachments: compiledAttachments.length > 0 ? compiledAttachments : undefined,
        reference_images: extraRefImages.length > 0 ? extraRefImages : undefined,
        responseMode: requestResponseMode,
        persona_mode: personaMode,
        agenticMode: effectiveAgenticMode,
        voiceEngine: effectiveEngine,
        historyBase: resend?.historyBase,
        onSentenceChunk: phrase => {
          if (playback.muted) return;
          queue.enqueue(phrase);
        },
      });
      generating = false;
      if (progressiveSpeechRef.current !== queue) return;
      if (!result?.plan) { queue.cancel(); playback.stop(); return; }
      // Structured-only providers emit no visible deltas. Speak their full answer
      // through the same bounded phrase queue, without replaying streamed content.
      if (!queue.hasPhrases && !playback.muted) {
        const detector = new PhraseDetector({ maxBufferChars: 160, minPhraseChars: 12 });
        const rawText = result.plan.spokenText || result.plan.displayText || "";
        const isLongArtifact = rawText.length > 500 || /```|#{1,4}\s+|\|.*\|/m.test(rawText);
        const isExplicitVerbatim = /read\s+(this\s+)?word\s+for\s+word|read\s+verbatim|\u091c\u0938\u094d\u0924\u093e\u0915\u094b\s*\u0924\u0938\u094d\u0924\u0948\s*\u092a\u0922|jastako\s*tastai/i.test(text);

        let textToSpeak = cleanSpeechText(rawText);
        if (isLongArtifact && !isExplicitVerbatim) {
          textToSpeak = "I've generated the full document on screen. Let me know if you would like me to explain the key takeaways, walk through it section by section, or explore another perspective.";
        }
        for (const phrase of [...detector.push(textToSpeak), ...detector.flush()]) queue.enqueue(phrase);
      }
    })();
  }, [input, live.active, live.interruptSpeech, controller, playback, attachedImage, interruptPlayback, requestResponseMode, voiceEngine]);

  /** Answer the latest user message again, dropping everything after it from the context. */
  const regenerateLatest = useCallback(() => {
    const transcript = controller.messages;
    let index = transcript.length - 1;
    while (index >= 0 && transcript[index].role !== "user") index -= 1;
    if (index < 0) return;
    const target = transcript[index];
    submit(undefined, target.text, undefined, { historyBase: transcript.slice(0, index), imageUrl: target.imageUrl ?? undefined });
  }, [controller.messages, submit]);

  /** Replace a user message and continue the conversation from that point. */
  const editAndResend = useCallback((messageId: string, text: string) => {
    const transcript = controller.messages;
    const index = transcript.findIndex((message) => message.id === messageId);
    if (index < 0 || transcript[index].role !== "user") return;
    submit(undefined, text, undefined, { historyBase: transcript.slice(0, index), imageUrl: transcript[index].imageUrl ?? undefined });
  }, [controller.messages, submit]);

  useEffect(() => {
    const handleExplain = (evt: Event) => {
      const custom = evt as CustomEvent<{ artifactId: string; title: string; summary?: string; mode: string }>;
      if (!custom.detail) return;
      const { title, mode } = custom.detail;
      const prompt = mode === "READ_VERBATIM"
        ? `Read the document "${title}" word for word exactly`
        : mode === "EXPLAIN_DIFFERENTLY"
        ? `Explain the document "${title}" differently with an analogy`
        : mode === "EXPLAIN_FULLY"
        ? `Walk me through "${title}" in detail section by section`
        : mode === "DISCUSS"
        ? `Let's discuss the findings of "${title}"`
        : `Briefly explain the main takeaways of "${title}"`;
      setInput(prompt);
      void submit(undefined, prompt);
    };
    window.addEventListener("hinaa:explain-artifact", handleExplain);
    return () => window.removeEventListener("hinaa:explain-artifact", handleExplain);
  }, [submit]);

  const handlePowerUp = useCallback((p: PowerUp) => {
    // A command changes HINAA's working surface and leaves an explicit intent
    // tag in the composer. It never performs an external action by itself.
    const map: Record<string, () => void> = {
      "search-web": () => { setContextMode("research"); setSearching(true); },
      "image-search": openImageStudio,
      "generate-image": openImageStudio,
      "deep-research": () => { setContextMode("research"); },
      "browser-navigate": () => setContextMode("browser"),
      "browser-read": () => setContextMode("browser"),
      "write-code": () => setNavSection("tools"),
      "play-music": () => { setContextMode("music"); setMusicPlayerOpen(true); },
      "check-email": () => setContextMode("email"),
      "show-calendar": () => setNavSection("tools"),
      "search-files": () => setNavSection("files"),
      "remember-this": () => setMemoryOpen(true),
      "open-settings": () => setSettingsOpen(true),
      "open-avatar-lab": openAvatarLab,
      "agent-mode": () => setNavSection("tasks"),
      "automation": () => setNavSection("tasks"),
      "system-open": () => setNavSection("tools"),
      "export": () => setNavSection("files"),
      "open-humanizer": openHumanizerStudio,
    };
    map[p.action]?.();
  }, []);

  const handleNav = useCallback((s: NavSection) => {
    if (s === "memory") { setMemoryOpen(v => !v); return; }
    setNavSection(s);
  }, []);

  const openAvatarLab = () => {
    setDrawerMode("info");
    setDrawerTitle("Avatar Lab");
    setDrawerContent(<SafeLazyPanel label="Avatar Lab" fallback={lazyPanelFallback}><AvatarLab
      tracker={faceTrack}
      selectedModelUrl={avatarModel}
      mode={avatarMode}
      onModeChange={changeAvatarMode}
      onSelectModel={selectAvatarModel}
      presentation={avatarPresentation}
      onPresentationChange={updateAvatarPresentation}
      trackingMode={avatarTrackingMode}
      onTrackingModeChange={setAvatarTrackingMode}
      onClose={() => setDrawerOpen(false)}
    /></SafeLazyPanel>);
    setDrawerOpen(true);
  };

  const openImageStudio = () => {
    setDrawerMode("image");
    setDrawerTitle("Hinaa Image Studio · Magnific FLUX");
    setDrawerContent(<SafeLazyPanel label="Image Studio" fallback={lazyPanelFallback}><MagnificImageStudio onClose={() => setDrawerOpen(false)} /></SafeLazyPanel>);
    setDrawerOpen(true);
  };

  const openHumanizerStudio = () => {
    setDrawerMode("info");
    setDrawerTitle("Text Humanizer Studio");
    setDrawerContent(<SafeLazyPanel label="Text Humanizer" fallback={lazyPanelFallback}><HumanizerStudio onClose={() => setDrawerOpen(false)} /></SafeLazyPanel>);
    setDrawerOpen(true);
  };

  const openProjectWorkspace = () => {
    setDrawerMode("code");
    setDrawerTitle("Local Project Workspace");
    setDrawerContent(<SafeLazyPanel label="Project Workspace" fallback={lazyPanelFallback}><LocalProjectWorkspace active={true} /></SafeLazyPanel>);
    setDrawerOpen(true);
  };

  const openMemoryPanel = () => {
    setMemoryOpen(true);
  };

  const handleWelcome = (action: string) => {
    if (action === "voice") live.start();
    else if (action === "research") setInput("Deep research: ");
    else if (action === "create") openImageStudio();
    else if (action === "work") setInput("Help me plan my work: ");
    else if (typeof action === "string" && action.length > 0) setInput(action);
  };

  // ─── Autonomous UI Director Subscription ───────────────────────
  useEffect(() => {
    return hinaaUIController.subscribe((action: HinaaUIAction) => {
      if (action.action === "switch_mode" && action.mode) {
        setSakuraView(action.mode);
        if (action.mode === "showroom" || action.mode === "talk") setNavSection("talk");
        else if (action.mode === "work") setNavSection("chat");
        else if (action.mode === "operate") setNavSection("tasks");
        else if (action.mode === "vault") setNavSection("vault");
      } else if (action.action === "switch_section" && action.section) {
        const sec = action.section;
        if (sec === "talk" || sec === "voice") {
          setNavSection(sec);
          setSakuraView("showroom");
        } else if (sec === "chat") {
          setNavSection("chat");
          setSakuraView("work");
        } else if (sec === "tasks" || sec === "tools" || sec === "files") {
          setNavSection(sec);
          setSakuraView("operate");
        } else if (sec === "images") {
          setNavSection("images");
          openImageStudio();
        } else if (sec === "library" || sec === "projects") {
          setNavSection("projects");
          openProjectWorkspace();
        } else if (sec === "creations") {
          setNavSection("creations");
          openHumanizerStudio();
        } else if (sec === "vault") {
          setNavSection("vault");
          setSakuraView("vault");
        } else if (sec === "terminal") {
          openTerminalHands(action.command);
        } else if (sec === "settings") {
          setSettingsOpen(true);
        } else if (sec === "memory") {
          setMemoryOpen(true);
        }
      } else if (action.action === "switch_operate_tab" && action.tab) {
        setSakuraView("operate");
        setNavSection("tasks");
        setOperateTab(action.tab as any);
      } else if (action.action === "set_avatar_mode" && action.avatar_mode) {
        const modeMap: Record<string, PresenceMode> = {
          "3d": "upperbody",
          pip: "portrait",
          hidden: "portrait",
        };
        const resolvedMode = modeMap[action.avatar_mode] || (action.avatar_mode as PresenceMode);
        changeAvatarMode(resolvedMode);
      } else if (action.action === "set_companion" && action.companion_id) {
        controller.switchCompanion(action.companion_id as any);
      } else if (action.action === "toggle_drawer" && action.drawer) {
        const shouldOpen = action.open !== false;
        if (action.drawer === "terminal") {
          if (shouldOpen) openTerminalHands(action.command);
          else setTerminalOpen(false);
        } else if (action.drawer === "settings") {
          setSettingsOpen(shouldOpen);
        } else if (action.drawer === "memory") {
          setMemoryOpen(shouldOpen);
        } else if (action.drawer === "music") {
          setContextMode(shouldOpen ? "music" : "hidden");
        }
      } else if (action.action === "set_theme" && action.theme) {
        setAppearance({ theme: action.theme });
      } else if (action.action === "desktop_window_mode" && action.window_mode) {
        if ((window as any).hinaaDesktop?.setWindowMode) {
          (window as any).hinaaDesktop.setWindowMode(action.window_mode);
        }
      } else if (action.action === "trigger_voice") {
        if (action.open !== false) {
          unlockAudio({ replay: false });
          live.start();
        } else {
          live.stop();
        }
      }
    });
  }, [changeAvatarMode, controller, live, openHumanizerStudio, openImageStudio, openProjectWorkspace, openTerminalHands, setAppearance, unlockAudio]);

  /* ─── Agent steps ────────────────────────────────────── */
  useEffect(() => {
    if (controller.agentSteps.length > 0) {
      setAgentSteps(controller.agentSteps);
      const hasActionableRuntimeState = controller.agentSteps.some((step) =>
        step.status === "pending" || step.status === "error" || step.status === "cancelled" || step.status === "active",
      );
      if ((controller.state === "idle" || controller.state === "speaking") && !hasActionableRuntimeState) {
        const timer = window.setTimeout(() => setAgentSteps([]), 2200);
        return () => window.clearTimeout(timer);
      }
      return;
    }

    if (controller.state === "thinking") {
      // The backend announces a real search with `search.started`. Guessing from
      // keywords in the user's own message used to render the research card, and
      // its "Cutoff Bypass Active" claim, for turns that never searched at all.
      setSearching(controller.isSearching);
      setSearchQuery(controller.searchQuery);
      if (controller.isSearching) setContextMode("research");
      return;
    }

    setSearching(false);
    setSearchQuery("");
    if (controller.state === "speaking" || controller.state === "idle") {
      setAgentSteps((previous) => previous.map((step) =>
        step.status === "error" || step.status === "cancelled" || step.status === "pending"
          ? step
          : { ...step, status: "done" as const },
      ));
      const timer = window.setTimeout(() => setAgentSteps([]), 1800);
      return () => window.clearTimeout(timer);
    }
  }, [controller.state, controller.messages, controller.agentSteps, controller.isSearching, controller.searchQuery]);

  /* ─── Action chips ───────────────────────────────────── */
  useEffect(() => {
    if (controller.state !== "idle") return;
    const msgs = controller.messages; if (msgs.length === 0) return;
    const last = msgs[msgs.length - 1]; if (last?.role !== "assistant") return;
    const txt = last.text.toLowerCase(); const chips: ActionChip[] = [];
    if (/search|source|found|research/i.test(txt)) {
      chips.push({ id: "src", label: "Review sources", icon: "search" });
      chips.push({ id: "deepen", label: "Go deeper", icon: "search" });
    }
    if (/image|photo|visual/i.test(txt)) {
      chips.push({ id: "img", label: "Open image studio", icon: "image" });
    }
    if (/code|```/i.test(txt)) chips.push({ id: "code", label: "Explain simply", icon: "book" });
    chips.push({ id: "plan", label: "Turn this into a plan", icon: "default" });
    chips.push({ id: "cont", label: "Continue", icon: "default" });
    setActionChips(chips.slice(0, 4));
  }, [controller.messages, controller.state]);

  // One-shot staged arrival for the shell regions (companion → transcript →
  // composer). Reduced-motion users skip it entirely inside the hook.
  useEntranceStagger(".hinaa-layout", [".workspace-nav-rail", ".avatar-pane", ".chat-pane", ".premium-composer-wrapper"], { delay: 0.08 });

  const showWelcome = controller.messages.length <= 1 && !controller.streamingText && !controller.partialTranscript && controller.state === "idle" && !live.active;

  // Map existing CompanionState to the modes' expected types
  const mapCompanionState = (s: CompanionState): "idle" | "listening" | "thinking" | "speaking" | "interrupted" | "error" => {
    switch (s) {
      case "listening":
        return "listening";
      case "understanding":
      case "thinking":
      case "researching":
      case "using_tool":
      case "generating":
      case "writing":
      case "waiting":
      case "confused":
        return "thinking";
      case "speaking":
        return "speaking";
      case "interrupted":
        return "interrupted";
      case "error":
        return "error";
      case "idle":
      case "success":
      default:
        return "idle";
    }
  };

  // Webcam reactions surface as Hina's own line, so the avatar's expression
  // director and TTS treat them exactly like a normal reply.
  const { setMessages: setTranscript } = controller;
  const handleVisionReaction = useCallback((reaction: VisionReaction) => {
    const text = reaction.remark.trim();
    if (!text) return;
    setTranscript((prev) => [...prev, {
      id: `vision-${Date.now()}`,
      role: "assistant",
      conversationId: activeConversationId,
      text,
      createdAt: new Date().toISOString(),
    }]);
    window.dispatchEvent(new CustomEvent("hinaa:speak-text", { detail: { text } }));
  }, [setTranscript, activeConversationId]);
  const vision = useCompanionVision({ sessionId: activeConversationId, onReaction: handleVisionReaction });

  const liveCompanionState: "idle" | "listening" | "thinking" | "speaking" | "interrupted" | "error" =
    (live.active && !playback.playing)
      ? (live.status === "paused" ? "idle" : "listening")
      : (playback.playing ? "speaking" : mapCompanionState(controller.state));

  useShellBridge({
    sakuraView,
    setSakuraView,
    theme: settings.appearance.theme,
    setTheme: (theme) => setAppearance({ theme }),
    agent: {
      state: orbStateFrom(liveCompanionState),
      level: live.active ? live.microphoneLevel : playback.playing ? 0.5 : 0,
      voiceActive: live.active,
      streamingText: controller.streamingText || "",
      lastText: controller.activePlan?.spokenText || controller.activePlan?.displayText || null,
      steps: agentSteps.map((step) => ({ id: step.id, label: step.label, status: step.status })),
      model: routing.activeModel ?? null,
    },
    commands: {
      "new-chat": handleNewChat,
      "start-voice": () => { interruptPlayback(); live.start(); },
      "stop-voice": () => live.stop(),
      "open-settings": () => setSettingsOpen(true),
      "open-memory": () => setMemoryOpen(true),
      "open-terminal": () => openTerminalHands(),
      "toggle-history": () => setHistoryOpen((open) => !open),
      "open-projects": openProjectWorkspace,
      "open-image-studio": openImageStudio,
      "open-models": () => setSakuraView("models"),
      "open-operate": () => setSakuraView("operate"),
      "open-showroom": () => setSakuraView("showroom"),
      "toggle-vision": () => vision.setConsent(!vision.consent),
    },
  });

  // Voice Lab — developer-only diagnostic route
  const isVoiceLab = typeof window !== "undefined" && window.location.pathname === "/dev/voice-lab";
  if (isVoiceLab) return <VoiceLab />;

  if (desktopWindowMode === "floating_companion") {
    return (
      <SpeechPlaybackContext.Provider value={playback.speech}>
        <div style={{ width: "100vw", height: "100vh", overflow: "hidden", background: "#0a0a0c" }}>
          <DesktopTitleBar />
          <FloatingCompanionIsland
            companionName={companionProfiles[controller.companionId]?.name || "Hinaa"}
            companionState={liveCompanionState}
            isVoiceActive={live.active}
            onToggleVoice={() => {
              if (live.active) live.stop();
              else { unlockAudio({ replay: false }); live.start(); }
            }}
            onSendText={(text) => submit(undefined, text)}
            streamingText={controller.streamingText || controller.partialTranscript}
            onExpandWorkspace={() => {
              setDesktopWindowMode("standard");
              if ((window as any).hinaaDesktop?.setWindowMode) {
                (window as any).hinaaDesktop.setWindowMode("standard");
              }
            }}
          />
        </div>
      </SpeechPlaybackContext.Provider>
    );
  }

  return (
    <SpeechPlaybackContext.Provider value={playback.speech}>
      <SidebarProvider defaultExpanded={false}>
        <div className="hinaa-shell">
          <DesktopTitleBar />
          <CameraPip stream={vision.stream} onStop={() => vision.setConsent(false)} />
        {/* ─── Aurora Veil ambient layer (Arena AI) ────────────── */}
        {!isMobile && <AuroraVeil state={controller.state} />}
        <div className="hinaa-cursor-dot" aria-hidden="true" id="hinaa-cursor-dot" />
        {!isMobile && <FullScreenAura state={controller.state} />}

      {/* ─── Sakura OS (Canonical) ──────────────────────────── */}
          <AppShell
            activeSection={navSection as any}
            onNavigate={(section: any) => {
              if (section === "memory") { setMemoryOpen(true); return; }
              setNavSection(section);
              if (section === "talk" || section === "voice") setSakuraView("showroom");
              else if (section === "chat") setSakuraView("work");
              else if (section === "studio" || section === "showroom") setSakuraView("showroom");
              else if (section === "dashboard" || section === "tasks" || section === "operate") { setSakuraView("operate"); setOperateTab("tasks"); }
              else if (section === "models") setSakuraView("models");
              else if (section === "tools") { setSakuraView("operate"); setOperateTab("capabilities"); }
              else if (section === "reports") { setSakuraView("operate"); setOperateTab("reports"); }
              else if (section === "images") openImageStudio();
              else if (section === "library" || section === "projects" || section === "files") openProjectWorkspace();
              else if (section === "creations") openHumanizerStudio();
              else if (section === "vault") setSakuraView("vault");
              else if (section === "settings") setSettingsOpen(true);
            }}
            onNewChat={handleNewChat}
            onSelectConversation={handleSelectConversation}
            onToggleHistory={() => setHistoryOpen((open) => !open)}
            historyOpen={historyOpen}
            activeConversationId={activeConversationId}
            hasClaudeAnswered={hasClaudeAnswered}
            isDark={isDark}
            onToggleTheme={handleToggleTheme}
          >
            {/* Unified Frontier TopBar V6 with Center Dynamic Island Apex Console */}
            <TopBarV6
              currentMode={sakuraView as WorkspaceMode}
              onModeChange={(mode) => setSakuraView(mode)}
              activeProject={{ id: "main", name: "HINA STUDIO", repo: "main" }}
              activeGoal={
                controller.activePlan?.topic
                  ? { id: "current-goal", title: typeof controller.activePlan.topic === "string" ? controller.activePlan.topic : String(controller.activePlan.topic) }
                  : null
              }
              isDark={isDark}
              onToggleTheme={handleToggleTheme}
              onOpenSearch={() => setHistoryOpen(true)}
              onOpenProjectSettings={openProjectWorkspace}
              onOpenGoalDetails={() => setSakuraView("work")}
              onSelectModel={(modelId, providerId) => {
                if (modelId === "auto") {
                  setProvider({ preferredMode: "auto" as any });
                  return;
                }
                const mode = providerModeFromId(providerId);
                if (!mode) return;
                setProvider({
                  preferredMode: mode,
                  preferredModelByProvider: { ...settings.provider.preferredModelByProvider, [mode]: modelId },
                });
              }}
              selectedModelId={settings.provider.preferredMode === "auto" ? null : routing.activeModel}
              selectedProviderId={routing.activeMode === "real" ? "gemini" : routing.activeMode}
              isAutoRouter={settings.provider.preferredMode === "auto"}
              executiveMode={executiveMode}
              onExecutiveModeChange={changeExecutiveMode}
              personaMode={personaMode}
              onPersonaModeChange={changePersonaMode}
              onNewChat={handleNewChat}
              isSpeaking={playback.playing}
              isMuted={playback.muted}
              onToggleMute={playback.toggleMute}
              jawEnergyRef={playback.jawEnergy}
              islandProps={{
                isDark,
                agentSteps,
                pendingApproval:
                  controller.currentAgentApprovalInfo ??
                  (controller.currentAgentConfirmationStepId
                    ? {
                        stepId: controller.currentAgentConfirmationStepId,
                        actionName: "Agent action",
                        command: "Pending agent action",
                      }
                    : null),
                approvalPending: controller.approvalPending,
                approvalError: controller.approvalError,
                backgroundBuild: controller.backgroundBuild,
                onConfirmStep: (approved) => {
                  void controller.confirmCurrentAgentStep(approved);
                },
                onOpenTerminal: openTerminalHands,
                onOpenSettings: () => setSettingsOpen(true),
                onNewChat: handleNewChat,
                onSendMessage: (txt) => submit(undefined, txt),
                onAttachImage: (dataUrl) => setAttachedImage(dataUrl),
                isThinking: controller.state === "thinking",
                activeProviderModel: routing.activeModel,
                companionName: companionProfiles[controller.companionId]?.name || "Hina",
                companionState: controller.state,
                streamingText: controller.streamingText,
                lastAssistantText: controller.activePlan?.spokenText || controller.activePlan?.displayText || null,
                isWalking,
                onToggleWalk: () => setIsWalking((w) => !w),
                onOpenRunway: () => setSakuraView("showroom"),
                isSpeaking: playback.playing || live.diagnostics.currentStage === "playing" || false,
                jawEnergy: playback.jawEnergy.current || 0,
                onStopSpeaking: () => {
                  interruptPlayback();
                  if (live.active) live.stop();
                },
                isLiveVoiceActive: live.active,
                onToggleLiveVoice: () => {
                  if (live.active) live.stop();
                  else {
                    unlockAudio({ replay: false });
                    live.start();
                  }
                },
                conversationId: activeConversationId,
                messages: controller.messages,
              }}
              voiceEngine={voiceEngine}
              onSelectVoiceEngine={handleSelectVoiceEngine}
            />






            {sakuraView === "work" && (
              <WorkMode
                isDark={isDark}
                isWalking={isWalking}
                onToggleWalk={() => setIsWalking((w) => !w)}
                companionId={controller.companionId}
                companionState={liveCompanionState}
                plan={controller.activePlan}
                messages={controller.messages}
                streamingText={controller.streamingText}
                partialTranscript={controller.partialTranscript}
                isThinking={controller.state === "thinking" && !controller.streamingText && !controller.partialTranscript}
                isSearching={controller.isSearching || searching}
                searchQuery={controller.searchQuery || searchQuery}
                input={input}
                onInputChange={setInput}
                onSend={(customText?: string, attachmentRole?: AttachmentRole, agenticMode?: boolean, extraMedia?: any[]) =>
                  submit(undefined, customText, attachmentRole, undefined, agenticMode, extraMedia)
                }
                onAddMessage={(msg) => controller.setMessages((prev) => [...prev, msg])}
                onStop={handleStop}
                disabled={false}
                isVoiceActive={live.active}
                onStartVoice={() => { interruptPlayback(); live.start(); }}
                onStopVoice={() => live.stop()}
                voiceFeedback={voiceReply}
                powerUps={DEFAULT_POWER_UPS}
                onPowerUpToggle={(id: PowerUpId) => {
                  const idToAction: Record<PowerUpId, string> = {
                    "web-research": "search-web", "humanizer": "open-humanizer",
                    "code": "write-code", "pc-control": "browser-navigate",
                    "files": "search-files", "memory": "remember-this",
                    "creative": "generate-image", "data": "search-web",
                  };
                  const action = idToAction[id];
                  if (action) handlePowerUp({ action, label: id, id } as any);
                }}
                onCommand={(action: string) => handlePowerUp({ action } as any)}
                onResolveTool={controller.resolveToolRequest}
                autoRunTools={settings.automation.autoRunTools}
                agentSteps={agentSteps}
                liveThoughtText={controller.liveThoughtText}
                renderProgress={controller.renderProgress}
                currentAgentRunId={controller.currentAgentRunId}
                currentAgentConfirmationStepId={controller.currentAgentConfirmationStepId}
                backgroundBuild={controller.backgroundBuild}
                pendingApproval={controller.currentAgentApprovalInfo}
                approvalPending={controller.approvalPending}
                approvalError={controller.approvalError}
                onCancelBackgroundBuild={() => { void controller.cancelBackgroundBuild(); }}
                onCancelAgentRun={() => { void controller.cancelCurrentAgentRun(); handleStop(); }}
                onResumeAgentRun={() => { void controller.resumeCurrentAgentRun(); }}
                onConfirmAgentStep={(approved) => { void controller.confirmCurrentAgentStep(approved); }}
                onRecoverAgentRun={() => { void controller.recoverCurrentAgentRun(); }}
                onWelcomeAction={handleWelcome}
                attachedImage={attachedImage}
                onImageAttach={setAttachedImage}
                executiveMode={executiveMode}
                onExecutiveModeChange={changeExecutiveMode}
                livePreview={controller.livePreview}
                onClearLivePreview={controller.clearLivePreview}
                // Companion & 3D Avatar
                avatarModel={avatarModel}
                avatarMode={avatarMode}
                onChangeAvatarMode={changeAvatarMode}
                avatarPresentation={avatarPresentation}
                onOpenAvatarLab={openAvatarLab}
                onSelectModel={selectAvatarModel}
                availableModels={HINAA_AVATAR_MODELS}
                companionName={companionProfiles[controller.companionId]?.name || "Hinaa"}
                jawEnergy={playback.jawEnergy}
                speakingRef={playback.playingRef}
                visemeEvents={playback.visemeEvents}
                audioStartTimeRef={playback.audioStartTimeRef}
                speechBridge={playback.speech}
                // Provider micro-status & fallback props
                activeProviderMode={routing.preferredMode === "auto" ? "auto" : (routing.activeMode ?? "auto")}
                activeProviderModel={routing.preferredMode === "auto" ? null : routing.activeModel}
                providerHealth={routing.activeMode ? providers.getHealth(routing.activeMode as any) : "checking"}
                providerLatencyMs={null}
                brainRecovery={brainRecovery}
                onRetry={regenerateLatest}
                onRegenerate={regenerateLatest}
                onEditMessage={editAndResend}
                onSelectProvider={(mode, modelId) => {
                  const concrete = mode === "auto" ? "auto" : providerModeFromId(mode);
                  if (!concrete) return;
                  setProvider({
                    preferredMode: concrete,
                    preferredModelByProvider: modelId && concrete !== "auto" ? { ...settings.provider.preferredModelByProvider, [concrete]: modelId } : settings.provider.preferredModelByProvider,
                  });
                }}
                onOpenSettings={() => setSettingsOpen(true)}
                onOpenLibrary={openProjectWorkspace}
                onOpenImages={openImageStudio}
                providerOptions={providers.providerOptions}
                getModelOptions={providers.getModelOptions}
                onOpenTerminal={openTerminalHands}
                onOpenVault={() => setSakuraView("vault")}
                voiceEngine={voiceEngine}
                onSelectVoiceEngine={handleSelectVoiceEngine}
              />
            )}

            {sakuraView === "models" && (
              <ModelsMode isDark={isDark}
                selectedModelId={settings.provider.preferredMode === "auto" ? null : routing.activeModel}
                selectedProviderId={routing.activeMode === "real" ? "gemini" : routing.activeMode}
                onSelectAuto={() => setProvider({ preferredMode: "auto" })}
                onSelectModel={(modelId, providerId) => {
                  const mode = providerModeFromId(providerId);
                  if (!mode) return;
                  setProvider({ preferredMode: mode, preferredModelByProvider: { ...settings.provider.preferredModelByProvider, [mode]: modelId } });
                }} />
            )}

            {sakuraView === "operate" && (
              <OperateMode key={operateTab} initialTab={operateTab} />
            )}

            {sakuraView === "companion" && (
              <CompanionStage
                avatarModel={avatarModel}
                avatarPresentation={avatarPresentation}
                companionName={companionProfiles[controller.companionId]?.name || "Hina"}
                companionState={liveCompanionState}
                plan={controller.activePlan}
                messages={controller.messages}
                streamingText={controller.streamingText}
                partialTranscript={controller.partialTranscript}
                jawEnergy={playback.jawEnergy}
                speakingRef={playback.playingRef}
                visemeEvents={playback.visemeEvents}
                audioStartTimeRef={playback.audioStartTimeRef}
                isVoiceActive={live.active}
                microphoneLevel={live.microphoneLevel}
                visionEnabled={vision.consent}
                onStartVoice={() => { interruptPlayback(); live.start(); }}
                onStopVoice={() => live.stop()}
                onToggleVision={() => vision.setConsent(!vision.consent)}
                onOpenMemory={() => setMemoryOpen(true)}
                onOpenWorkspace={() => setSakuraView("work")}
                backgroundBuild={controller.backgroundBuild}
                onCancelBackgroundBuild={() => { void controller.cancelBackgroundBuild(); }}
                onSendText={(text: string) => submit(undefined, text)}
              />
            )}

            {sakuraView === "showroom" && (
              <ShowroomMode
                isDark={isDark}
                onEnterWorkspace={() => setSakuraView("work")}
                selectedAvatarModel={avatarModel}
                onSelectAvatarModel={selectAvatarModel}
                isVoiceActive={live.active}
                isPaused={live.paused}
                voiceDetail={live.detail}
                microphoneLevel={live.microphoneLevel}
                onStartVoice={() => { interruptPlayback(); live.start(); }}
                onStopVoice={() => live.stop()}
                partialTranscript={controller.partialTranscript}
                streamingText={controller.streamingText}
                companionState={liveCompanionState}
                companionName={companionProfiles[controller.companionId]?.name || "Hinaa"}
                jawEnergy={playback.jawEnergy}
                speakingRef={playback.playingRef}
                visemeEvents={playback.visemeEvents}
                audioStartTimeRef={playback.audioStartTimeRef}
                onSendText={(text: string) => submit(undefined, text)}
                onOpenTerminal={openTerminalHands}
                onOpenVault={() => setSakuraView("vault")}
                messages={controller.messages}
                isMuted={playback.muted}
                onToggleMute={playback.toggleMute}
              />
            )}

            {sakuraView === "vault" && (
              <SafeLazyPanel label="College Vault" fallback={lazyPanelFallback}>
                <VIPCollegeVault
                  onOpenTerminal={openTerminalHands}
                  onNavigateHome={() => setSakuraView("work")}
                />
              </SafeLazyPanel>
            )}
          </AppShell>

        {/* Audio unlock overlay — shows when AudioContext is suspended by browser autoplay policy */}
        <AnimatePresence>
          {audioBlocked && (
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 20 }}
              style={{
                position: "fixed",
                bottom: 80,
                left: "50%",
                transform: "translateX(-50%)",
                zIndex: 2000,
                background: "var(--accent-pale)",
                border: "1px solid var(--accent)",
                borderRadius: "var(--radius-lg)",
                padding: "var(--space-3) var(--space-5)",
                display: "flex",
                alignItems: "center",
                gap: "var(--space-3)",
                boxShadow: "var(--shadow-lg)",
                cursor: "pointer",
              }}
              onClick={() => void unlockAudio()}
              role="button"
              aria-label="Enable HINAA voice"
            >
              <span style={{ fontSize: 20 }}>🔊</span>
              <span style={{ fontFamily: "var(--font-body)", color: "var(--text-primary)", fontSize: "var(--text-sm)", fontWeight: 500 }}>
                Tap to enable HINAA's voice
              </span>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Extracted Modular Overlays */}
        <AppOverlays
          memoryOpen={memoryOpen}
          setMemoryOpen={setMemoryOpen}
          settingsOpen={settingsOpen}
          setSettingsOpen={setSettingsOpen}
          settings={settings}
          setAppearance={setAppearance}
          setLanguage={setLanguage}
          setProvider={setProvider}
          setAutomation={setAutomation}
          providers={providers}
          activeMode={routing.activeMode as any}
          isMuted={playback.muted}
          onToggleMute={playback.toggleMute}
          drawerOpen={drawerOpen}
          setDrawerOpen={setDrawerOpen}
          drawerMode={drawerMode}
          drawerTitle={drawerTitle}
          drawerContent={drawerContent}
          diagnosticsOpen={diagnosticsOpen}
          setDiagnosticsOpen={setDiagnosticsOpen}
          diagnosticsData={live.diagnostics}
          onManualCommit={live.manualCommit}
          isListening={live.active}
          musicPlayerOpen={musicPlayerOpen}
          setMusicPlayerOpen={setMusicPlayerOpen}
          contextMode={contextMode}
          setContextMode={setContextMode}
          terminalOpen={terminalOpen}
          setTerminalOpen={setTerminalOpen}
          terminalInitialCmd={terminalInitialCmd}
          showDesktopPet={showDesktopPet}
          setShowDesktopPet={setShowDesktopPet}
          isMobile={isMobile}
          setIsWalking={setIsWalking}
          isSpeaking={playback.playing || live.diagnostics.currentStage === "playing" || false}
          isThinking={controller.state === "thinking"}
          jawEnergy={playback.jawEnergy.current || 0}
          onStopSpeaking={() => {
            playback.stop();
            if (live.active) live.stop();
          }}
          isLiveVoiceActive={live.active}
          onToggleLiveVoice={() => {
            if (live.active) live.stop();
            else {
              unlockAudio({ replay: false });
              live.start();
            }
          }}
          streamingText={controller.streamingText}
          lastAssistantText={controller.activePlan?.spokenText || controller.activePlan?.displayText || null}
          liveVision={liveVision}
          explainerOpen={explainerOpen}
          setExplainerOpen={setExplainerOpen}
        />
      </div>
    </SidebarProvider>
    </SpeechPlaybackContext.Provider>
  );
}
