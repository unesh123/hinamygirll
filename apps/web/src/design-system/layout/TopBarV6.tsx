import { createPortal } from "react-dom";
import { UserButton } from "@clerk/react";
import React, { useState, useRef, useEffect, useLayoutEffect, useId } from "react";
import {
  MessageSquare,
  Brain,
  FileText,
  Search,
  ChevronDown,
  Bell,
  Sun,
  Moon,
  Settings,
  Sparkles,
  Plus,
  Mic,
  Zap,
  Volume2,
  VolumeX,
  ExternalLink,
} from "lucide-react";
import { ModelSelectorV7 } from "../chat/ModelSelectorV7";
import { useCapabilities } from "../../features/providers/hooks/useCapabilities";
import { loadSavedLibreChatUrl, sanitizeLibreChatUrl } from "../../features/integrations/librechatLink";
import { DynamicIslandCompanion, type DynamicIslandCompanionProps } from "./DynamicIslandCompanion";
import { VOICE_ENGINES } from "./ModelControlBar";
import { PersonaControlDrawer } from "../../features/persona/PersonaControlDrawer";
import { VoiceWaveBars } from "../../features/audio/VoiceWaveBars";
import { useShell } from "../../shell/store";

export type WorkspaceMode = "talk" | "work" | "operate" | "showroom" | "vault" | "models" | "companion";
export type ExecutiveMode = "chat" | "deep-reasoning" | "report" | "research";

export interface TopBarV6Props {
  currentMode: WorkspaceMode;
  onModeChange: (mode: WorkspaceMode) => void;
  activeProject?: { id: string; name: string; repo?: string } | null;
  activeGoal?: { id: string; title: string; criteriaCount?: number } | null;
  isDark?: boolean;
  onToggleTheme?: () => void;
  onOpenSearch?: () => void;
  onOpenProjectSettings?: () => void;
  onOpenGoalDetails?: () => void;
  onSelectModel?: (modelId: string, providerId: string) => void;
  selectedModelId?: string | null;
  selectedProviderId?: string | null;
  isAutoRouter?: boolean;
  executiveMode: ExecutiveMode;
  onExecutiveModeChange: (mode: ExecutiveMode) => void;
  personaMode?: string;
  onPersonaModeChange?: (mode: any) => void;
  onNewChat?: () => void;
  islandProps?: DynamicIslandCompanionProps;
  voiceEngine?: string;
  onSelectVoiceEngine?: (engine: string) => void;
  isSpeaking?: boolean;
  isMuted?: boolean;
  onToggleMute?: () => void;
  jawEnergyRef?: React.MutableRefObject<number>;
  librechatUrl?: string | null;
}

export const TopBarV6: React.FC<TopBarV6Props> = ({
  currentMode,
  onModeChange,
  activeProject = { id: "default", name: "HINA Workspace", repo: "main" },
  isDark = true,
  onToggleTheme,
  onOpenSearch,
  onSelectModel,
  selectedModelId,
  selectedProviderId,
  isAutoRouter,
  executiveMode,
  onExecutiveModeChange,
  personaMode,
  onPersonaModeChange,
  onNewChat,
  islandProps,
  voiceEngine = "elevenlabs",
  onSelectVoiceEngine,
  isSpeaking = false,
  isMuted = false,
  onToggleMute,
  jawEnergyRef,
  librechatUrl,
}) => {
  const safeLibreChatUrl = sanitizeLibreChatUrl(librechatUrl) || loadSavedLibreChatUrl();
  const hosted = useShell((s) => s.hosted);
  const { models, providers, runtime, loading, refetch } = useCapabilities();
  const isAuto = isAutoRouter ?? !selectedModelId;
  const [personaDrawerOpen, setPersonaDrawerOpen] = useState(false);
  const [voiceDropdownOpen, setVoiceDropdownOpen] = useState(false);
  const voiceRef = useRef<HTMLDivElement>(null);
  const voiceMenuRef = useRef<HTMLDivElement>(null);
  const voiceButtonRef = useRef<HTMLButtonElement>(null);
  const voiceMenuId = useId();
  const [voicePosition, setVoicePosition] = useState({ left: 10, top: 60, width: 290, maxHeight: 420 });
  useLayoutEffect(() => {
    if (!voiceDropdownOpen) return;
    const update = () => {
      const rect = voiceButtonRef.current?.getBoundingClientRect();
      if (!rect) return;
      const viewport = window.visualViewport;
      const width = viewport?.width ?? window.innerWidth;
      const height = viewport?.height ?? window.innerHeight;
      const x = viewport?.offsetLeft ?? 0;
      const y = viewport?.offsetTop ?? 0;
      const menuWidth = Math.min(290, Math.max(0, width - 20));
      const below = y + height - rect.bottom - 18;
      const above = rect.top - y - 18;
      const openAbove = below < 160 && above > below;
      const maxHeight = Math.max(0, Math.min(420, openAbove ? above : below));
      setVoicePosition({ left: Math.max(x + 10, Math.min(rect.right - menuWidth, x + width - menuWidth - 10)), top: openAbove ? rect.top - maxHeight - 8 : rect.bottom + 8, width: menuWidth, maxHeight });
    };
    update();
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    window.visualViewport?.addEventListener("resize", update);
    window.visualViewport?.addEventListener("scroll", update);
    return () => {
      window.removeEventListener("resize", update);
      window.removeEventListener("scroll", update, true);
      window.visualViewport?.removeEventListener("resize", update);
      window.visualViewport?.removeEventListener("scroll", update);
    };
  }, [voiceDropdownOpen]);
  useEffect(() => {
    if (voiceDropdownOpen) voiceMenuRef.current?.querySelector<HTMLButtonElement>('button[aria-checked="true"]')?.focus();
  }, [voiceDropdownOpen]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (voiceRef.current && !voiceRef.current.contains(e.target as Node) && !voiceMenuRef.current?.contains(e.target as Node)) {
        setVoiceDropdownOpen(false);
      }
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setVoiceDropdownOpen(false); voiceButtonRef.current?.focus(); }
    };
    if (voiceDropdownOpen) {
      document.addEventListener("mousedown", handleClickOutside);
      document.addEventListener("keydown", escape);
      return () => { document.removeEventListener("mousedown", handleClickOutside); document.removeEventListener("keydown", escape); };
    }
  }, [voiceDropdownOpen]);

  const activeVoiceObj = VOICE_ENGINES.find((v) => v.id === voiceEngine) || VOICE_ENGINES[0];

  const handleModeClick = (mode: ExecutiveMode) => {
    onExecutiveModeChange(mode);
    onModeChange("work");
  };

  return (
    <header
      className="topbar-v6"
      data-testid="executive-topbar"
      style={{
        width: "100%",
        minWidth: 0,
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        flexWrap: "nowrap",
        gap: 8,
        overflowX: "auto",
        overflowY: "hidden",
        scrollbarWidth: "none",
        background: hosted
          ? isDark
            ? "rgba(11, 15, 25, 0.72)"
            : "rgba(255, 255, 255, 0.85)"
          : isDark
            ? "rgba(9, 10, 15, 0.98)"
            : "#ffffff",
        borderBottom: isDark ? "1px solid rgba(255, 255, 255, 0.06)" : "1px solid #e2e8f0",
        backdropFilter: hosted ? "blur(12px)" : undefined,
        zIndex: 2500,
        userSelect: "none",
        fontFamily: "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', sans-serif",
        padding: hosted ? "0 16px" : "0 14px",
        height: hosted ? 42 : 52,
        position: "relative",
      }}
    >
      {!hosted && <span className="topbar-v6__mobile-brand">HINA</span>}
      {/* ── Left: Breadcrumb & Executive Workspace Modes ── */}
      <div className="topbar-v6__left" style={{ display: "flex", alignItems: "center", gap: 10 }}>
        {/* Breadcrumb (collapsed when ShellBar already renders Hina branding & page routes) */}
        {!hosted && (
          <div className="topbar-v6__breadcrumb" style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <button
              type="button"
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 4,
                background: "transparent",
                border: "none",
                color: isDark ? "#94a3b8" : "#64748b",
                fontSize: 12,
                fontWeight: 600,
                cursor: "pointer",
                padding: 0,
              }}
            >
              <span>HINA STUDIO</span>
              <ChevronDown size={11} style={{ opacity: 0.7 }} />
            </button>
            <span style={{ color: isDark ? "rgba(255, 255, 255, 0.2)" : "#cbd5e1", fontSize: 12 }}>/</span>
            <span style={{ fontSize: 12, fontWeight: 700, color: isDark ? "#ffffff" : "#0f172a" }}>
              {{
                chat: "Chat",
                work: "Chat",
                talk: "Talk",
                showroom: "Studio",
                companion: "Companion",
                operate: "Dashboard",
                dashboard: "Dashboard",
                models: "Models",
                reports: "Workspace",
                vault: "Storage",
                settings: "Settings",
              }[currentMode] || "Chat"}
            </span>
          </div>
        )}

        {/* Executive Mode Tabs (Adobe Premiere / AE Workspace Tab Style) */}
        <div
          className="topbar-v6__modes"
          style={{
            display: "flex",
            alignItems: "center",
            gap: 2,
            background: isDark ? "rgba(255, 255, 255, 0.05)" : "#f1f5f9",
            padding: "2px 3px",
            borderRadius: 8,
            border: isDark ? "1px solid rgba(255, 255, 255, 0.08)" : "1px solid #e2e8f0",
            overflow: "hidden",
            flexShrink: 1,
            minWidth: 0,
          }}
        >
          <button
            type="button"
            data-testid="mode-chat"
            onClick={() => handleModeClick("chat")}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 5,
              borderRadius: 6,
              border: "none",
              padding: "4px 8px",
              fontSize: 11,
              fontWeight: executiveMode === "chat" ? 700 : 500,
              background: executiveMode === "chat" ? (isDark ? "rgba(255,255,255,0.14)" : "#ffffff") : "transparent",
              color: executiveMode === "chat" ? (isDark ? "#ffffff" : "#0f172a") : (isDark ? "#94a3b8" : "#64748b"),
              cursor: "pointer",
              boxShadow: executiveMode === "chat" ? (isDark ? "0 1px 4px rgba(0,0,0,0.4)" : "0 1px 2px rgba(0,0,0,0.08)") : "none",
            }}
          >
            <MessageSquare size={12} color={executiveMode === "chat" ? "#00d4ff" : undefined} />
            <span>Chat</span>
          </button>

          <button
            type="button"
            data-testid="mode-deep-reasoning"
            onClick={() => handleModeClick("deep-reasoning")}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 5,
              borderRadius: 6,
              border: "none",
              padding: "4px 8px",
              fontSize: 11,
              fontWeight: executiveMode === "deep-reasoning" ? 700 : 500,
              background: executiveMode === "deep-reasoning" ? (isDark ? "rgba(255,255,255,0.14)" : "#ffffff") : "transparent",
              color: executiveMode === "deep-reasoning" ? (isDark ? "#ffffff" : "#0f172a") : (isDark ? "#94a3b8" : "#64748b"),
              cursor: "pointer",
              boxShadow: executiveMode === "deep-reasoning" ? (isDark ? "0 1px 4px rgba(0,0,0,0.4)" : "0 1px 2px rgba(0,0,0,0.08)") : "none",
            }}
          >
            <Brain size={12} color={executiveMode === "deep-reasoning" ? "#ec4899" : undefined} />
            <span>Deep Reasoning</span>
          </button>

          <button
            type="button"
            data-testid="mode-research"
            onClick={() => handleModeClick("research")}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 5,
              borderRadius: 6,
              border: "none",
              padding: "4px 8px",
              fontSize: 11,
              fontWeight: executiveMode === "research" ? 700 : 500,
              background: executiveMode === "research" ? (isDark ? "rgba(255,255,255,0.14)" : "#ffffff") : "transparent",
              color: executiveMode === "research" ? (isDark ? "#ffffff" : "#0f172a") : (isDark ? "#94a3b8" : "#64748b"),
              cursor: "pointer",
              boxShadow: executiveMode === "research" ? (isDark ? "0 1px 4px rgba(0,0,0,0.4)" : "0 1px 2px rgba(0,0,0,0.08)") : "none",
            }}
          >
            <Search size={12} color={executiveMode === "research" ? "#10b981" : undefined} />
            <span>Research</span>
          </button>
        </div>
      </div>

      {/* ── Center: INA ISLAND APEX CORE ─────────────────── */}
      {islandProps && (
        <div
          className="topbar-v6__island-container"
          style={{
            position: "relative",
            flexShrink: 0,
            display: "flex",
            justifyContent: "center",
            alignItems: "center",
            pointerEvents: "auto",
            zIndex: 10,
          }}
        >
          <DynamicIslandCompanion
            {...islandProps}
            inlineInTopBar={true}
            isDark={isDark}
            availableModels={models}
            onSelectModel={onSelectModel}
          />
        </div>
      )}

      {/* ── Right: Executive Actions (Model Selector stays standalone when Composer already hosts it in Shell) ── */}
      <div className="topbar-v6__actions" style={{ display: "flex", alignItems: "center", gap: 8 }}>
        {/* Real Model Selector V7 */}
        {!hosted && (
          <ModelSelectorV7
            models={models}
            providers={providers}
            selectedModelId={selectedModelId}
            selectedProviderId={selectedProviderId}
            isAutoRouter={isAuto}
            onSelectAuto={() => onSelectModel?.("auto", "auto")}
            onSelectModel={(model) => onSelectModel?.(model.id, model.provider)}
            backendConnected={runtime.backendConnected}
            isDark={isDark}
          />
        )}

        {/* ⚡ Persona Prime Trigger */}
        <button
          type="button"
          data-testid="topbar-persona-prime-btn"
          onClick={() => setPersonaDrawerOpen(true)}
          title="HINA PERSONA PRIME: Calibrate Directness, Sarcasm, Technical Depth & Formality"
          style={{
            height: 32,
            padding: "0 10px",
            borderRadius: 8,
            border: isDark ? "1px solid rgba(0, 212, 255, 0.4)" : "1px solid rgba(0, 212, 255, 0.45)",
            background: isDark
              ? "linear-gradient(135deg, rgba(0, 212, 255, 0.15) 0%, rgba(37, 99, 235, 0.08) 100%)"
              : "linear-gradient(135deg, rgba(0, 212, 255, 0.08) 0%, rgba(37, 99, 235, 0.05) 100%)",
            color: isDark ? "#00d4ff" : "#0284c7",
            display: "flex",
            alignItems: "center",
            gap: 5,
            fontSize: 12,
            fontWeight: 700,
            cursor: "pointer",
            transition: "all 0.15s ease",
            boxShadow: isDark ? "0 0 10px rgba(0, 212, 255, 0.15)" : "none",
            flexShrink: 0,
          }}
        >
          <Zap size={13} strokeWidth={2.5} style={{ color: "#00d4ff" }} />
          <span className="topbar-persona-btn-text">Prime</span>
        </button>

        {/* 💖 TopBar Voice Engine Selector */}
        <div ref={voiceRef} style={{ position: "relative" }}>
          <button
            type="button"
            data-testid="topbar-voice-engine-btn"
            ref={voiceButtonRef}
            aria-label="Choose voice engine"
            aria-haspopup="menu"
            aria-expanded={voiceDropdownOpen}
            aria-controls={voiceDropdownOpen ? voiceMenuId : undefined}
            onClick={() => setVoiceDropdownOpen((o) => !o)}
            title={`Voice Engine: ${activeVoiceObj.label} — ${activeVoiceObj.desc}`}
            style={{
              height: 32,
              padding: "0 10px",
              borderRadius: 8,
              border: isDark ? "1px solid rgba(236, 72, 153, 0.4)" : "1px solid rgba(236, 72, 153, 0.45)",
              background: isDark
                ? "linear-gradient(135deg, rgba(236, 72, 153, 0.15) 0%, rgba(139, 92, 246, 0.08) 100%)"
                : "linear-gradient(135deg, rgba(236, 72, 153, 0.08) 0%, rgba(139, 92, 246, 0.05) 100%)",
              color: isDark ? "#f472b6" : "#db2777",
              display: "flex",
              alignItems: "center",
              gap: 6,
              fontSize: 12,
              fontWeight: 650,
              cursor: "pointer",
              transition: "all 0.15s ease",
              boxShadow: isDark ? "0 0 12px rgba(236, 72, 153, 0.2)" : "none",
            }}
          >
            <Mic size={13} strokeWidth={2.5} style={{ color: "#ec4899" }} />
            <span style={{ maxWidth: 130, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {activeVoiceObj.id === "elevenlabs" ? "💖 Aisha (ElevenLabs)" : activeVoiceObj.label}
            </span>
            <ChevronDown size={11} style={{ opacity: 0.7, transform: voiceDropdownOpen ? "rotate(180deg)" : "none", transition: "transform 0.15s" }} />
          </button>

          {voiceDropdownOpen && createPortal(
            <div
              data-testid="topbar-voice-dropdown"
              ref={voiceMenuRef}
              id={voiceMenuId}
              role="menu"
              aria-label="Voice engines"
              onKeyDown={(event) => {
                if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
                event.preventDefault();
                const items = Array.from(voiceMenuRef.current?.querySelectorAll<HTMLButtonElement>('button[role="menuitemradio"]') ?? []);
                const index = items.indexOf(document.activeElement as HTMLButtonElement);
                const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
                items[next]?.focus();
              }}
              style={{
                position: "fixed",
                ...voicePosition,
                overflowY: "auto",
                boxSizing: "border-box",
                background: isDark ? "#0d1018" : "#ffffff",
                border: isDark ? "1px solid rgba(255, 255, 255, 0.14)" : "1px solid #e2e8f0",
                borderRadius: 12,
                boxShadow: isDark
                  ? "0 20px 50px rgba(0, 0, 0, 0.9), 0 0 0 1px rgba(236, 72, 153, 0.2)"
                  : "0 16px 40px rgba(0, 0, 0, 0.15)",
                backdropFilter: "blur(20px)",
                WebkitBackdropFilter: "blur(20px)",
                padding: "8px 6px",
                zIndex: 99999,
              }}
            >
              <div
                style={{
                  padding: "4px 8px 8px 8px",
                  fontSize: 10,
                  fontWeight: 750,
                  letterSpacing: "0.08em",
                  color: isDark ? "#94a3b8" : "#64748b",
                  textTransform: "uppercase",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  borderBottom: isDark ? "1px solid rgba(255, 255, 255, 0.08)" : "1px solid #f1f5f9",
                  marginBottom: 4,
                }}
              >
                <span>HINA Voice Engine</span>
                <span style={{ color: "#ec4899", fontSize: 9, fontWeight: 700 }}>Aisha Neural</span>
              </div>
              {VOICE_ENGINES.map((voice) => {
                const isSelected = (voiceEngine || "elevenlabs") === voice.id;
                return (
                  <button
                    key={voice.id}
                    type="button"
                    data-testid={`topbar-voice-option-${voice.id}`}
                    role="menuitemradio"
                    aria-checked={isSelected}
                    onClick={() => {
                      onSelectVoiceEngine?.(voice.id);
                      setVoiceDropdownOpen(false);
                      voiceButtonRef.current?.focus();
                    }}
                    style={{
                      width: "100%",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      padding: "8px 10px",
                      background: isSelected
                        ? (isDark ? "rgba(236, 72, 153, 0.18)" : "rgba(236, 72, 153, 0.1)")
                        : "transparent",
                      border: isSelected
                        ? (isDark ? "1px solid rgba(236, 72, 153, 0.4)" : "1px solid rgba(236, 72, 153, 0.3)")
                        : "1px solid transparent",
                      borderRadius: 8,
                      color: isDark ? "#ffffff" : "#0f172a",
                      cursor: "pointer",
                      textAlign: "left",
                      fontSize: 12,
                      fontWeight: isSelected ? 700 : 500,
                      gap: 8,
                      transition: "all 0.12s ease",
                      marginBottom: 2,
                    }}
                  >
                    <div style={{ display: "flex", flexDirection: "column", minWidth: 0, flex: 1 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <span>{voice.icon}</span>
                        <span style={{ color: isSelected ? "#ec4899" : (isDark ? "#f1f5f9" : "#1e293b") }}>
                          {voice.label}
                        </span>
                      </div>
                      <span style={{ fontSize: 10, color: isDark ? "#64748b" : "#94a3b8", marginTop: 2, whiteSpace: "normal" }}>
                        {voice.desc}
                      </span>
                    </div>
                    {isSelected && <span style={{ color: "#ec4899", fontSize: 13, fontWeight: 800 }}>✓</span>}
                  </button>
                );
              })}
            </div>, document.body
          )}
        </div>

        {/* + New Chat Session (standalone only; NavigationRail owns + New Session when hosted) */}
        {!hosted && onNewChat && (
          <button
            type="button"
            data-testid="topbar-new-chat-btn"
            onClick={onNewChat}
            title="Start new conversation (⌘N / Ctrl+N)"
            style={{
              height: 32,
              padding: "0 10px",
              borderRadius: 8,
              border: isDark ? "1px solid rgba(255, 255, 255, 0.14)" : "1px solid #cbd5e1",
              background: isDark ? "rgba(255, 255, 255, 0.08)" : "#f8fafc",
              color: isDark ? "#ffffff" : "#0f172a",
              display: "flex",
              alignItems: "center",
              gap: 5,
              fontSize: 12,
              fontWeight: 650,
              cursor: "pointer",
              transition: "all 0.12s ease",
            }}
          >
            <Plus size={13} strokeWidth={2.5} />
            <span>New Chat</span>
          </button>
        )}

        <button type="button" className="workspace-connection" onClick={() => void refetch()}
          title="Refresh workspace connection" aria-label={`Workspace ${runtime.backendConnected ? "connected" : loading ? "connecting" : "offline"}. Refresh connection.`}
          style={{ display:"flex", alignItems:"center", gap:5, border:"1px solid currentColor", borderRadius:20, padding:"5px 8px", background:"transparent", fontSize:10, color:runtime.backendConnected ? "#87cba9" : "#d6ab87", cursor:"pointer", flexShrink:0, whiteSpace:"nowrap" }}>
          <span style={{ width:5, height:5, background:"currentColor", borderRadius:"50%" }} />
          <span>{runtime.backendConnected ? "Connected" : loading ? "Connecting" : "Offline"}</span>
        </button>
        {/* Hina OS Cockpit shortcut (only standalone; ShellBar renders it when hosted) */}
        {!hosted && (
        <a
          href="/os"
          className="topbar-v6__desktop-only"
          title="Open Hina OS Cockpit (/os)"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 5,
            padding: "4px 10px",
            height: 32,
            borderRadius: 8,
            border: isDark ? "1px solid rgba(139, 92, 246, 0.4)" : "1px solid rgba(139, 92, 246, 0.3)",
            background: isDark ? "rgba(139, 92, 246, 0.15)" : "rgba(139, 92, 246, 0.08)",
            color: isDark ? "#c4b5fd" : "#7c3aed",
            fontSize: 11,
            fontWeight: 700,
            textDecoration: "none",
            cursor: "pointer",
            transition: "all 0.15s ease",
          }}
        >
          <Zap size={13} style={{ fill: "currentColor" }} />
          <span>Hina OS</span>
        </a>
        )}
        {safeLibreChatUrl && (
          <a
            href={safeLibreChatUrl}
            target="_blank"
            rel="noopener noreferrer"
            data-testid="topbar-librechat-link"
            className="topbar-v6__desktop-only"
            title="Open separately authenticated LibreChat workspace"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              padding: "4px 8px",
              height: 32,
              borderRadius: 8,
              border: isDark ? "1px solid rgba(255, 255, 255, 0.14)" : "1px solid #cbd5e1",
              background: "transparent",
              color: isDark ? "#cbd5e1" : "#334155",
              fontSize: 11,
              fontWeight: 600,
              textDecoration: "none",
              whiteSpace: "nowrap",
            }}
          >
            <span>LibreChat</span>
            <ExternalLink size={11} aria-hidden="true" />
          </a>
        )}

        {/* Voice Wave Bars + Speaker Autoplay Toggle */}
        <div
          className="topbar-v6__wave-box"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
            padding: "2px 6px",
            borderRadius: 8,
            border: isDark ? "1px solid rgba(255, 255, 255, 0.08)" : "1px solid #e2e8f0",
            background: isDark ? "rgba(255, 255, 255, 0.04)" : "#ffffff",
            height: 32,
          }}
        >
          <VoiceWaveBars active={Boolean(isSpeaking && !isMuted)} energyRef={jawEnergyRef} compact />
          {onToggleMute && (
            <button
              type="button"
              data-testid="topbar-speaker-toggle"
              aria-pressed={!isMuted}
              onClick={onToggleMute}
              title={isMuted ? "Voice autoplay muted — click to enable" : "Voice autoplay on — click to mute"}
              aria-label={isMuted ? "Unmute voice autoplay" : "Mute voice autoplay"}
              style={{
                width: 24,
                height: 24,
                borderRadius: 6,
                border: "none",
                background: !isMuted
                  ? (isDark ? "rgba(139, 92, 246, 0.18)" : "rgba(139, 92, 246, 0.1)")
                  : "transparent",
                color: !isMuted ? "#8b5cf6" : (isDark ? "#64748b" : "#94a3b8"),
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                cursor: "pointer",
              }}
            >
              {isMuted ? <VolumeX size={14} /> : <Volume2 size={14} />}
            </button>
          )}
        </div>

        {/* Search / Theme / Account (standalone only; ShellBar provides search, theme & nav when hosted) */}
        {!hosted && (
          <>
        <button
          type="button"
          onClick={onOpenSearch}
          title="Search (⌘K)"
          style={{
            width: 32,
            height: 32,
            borderRadius: 8,
            border: isDark ? "1px solid rgba(255, 255, 255, 0.1)" : "1px solid #e2e8f0",
            background: isDark ? "rgba(255, 255, 255, 0.06)" : "#ffffff",
            color: isDark ? "#cbd5e1" : "#64748b",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            cursor: "pointer",
          }}
        >
          <Search size={14} />
        </button>

        {/* Dark/Light Theme */}
        {onToggleTheme && (
          <button
            type="button"
            className="topbar-v6__desktop-only"
            onClick={onToggleTheme}
            title={isDark ? "Light Mode" : "Dark Mode"}
            style={{
              width: 32,
              height: 32,
              borderRadius: 8,
              border: isDark ? "1px solid rgba(255, 255, 255, 0.1)" : "1px solid #e2e8f0",
              background: isDark ? "rgba(255, 255, 255, 0.06)" : "#ffffff",
              color: isDark ? "#cbd5e1" : "#64748b",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
            }}
          >
            {isDark ? <Moon size={14} /> : <Sun size={14} />}
          </button>
        )}

        {/* Account controls use the actual Clerk session in the live workspace. */}
        <div className="topbar-v6__desktop-only">
        {import.meta.env.VITE_HINAA_AUTH_MODE === "clerk" ? <UserButton /> : <div
          style={{
            width: 30,
            height: 30,
            borderRadius: 9999,
            background: "linear-gradient(135deg, #ec4899 0%, #8b5cf6 100%)",
            color: "#ffffff",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontSize: 11,
            fontWeight: 800,
            flexShrink: 0,
            boxShadow: "0 0 10px rgba(236,72,153,0.4)",
          }}
        >
          UB
        </div>}
        </div>
          </>
        )}
      </div>

      <PersonaControlDrawer
        isOpen={personaDrawerOpen}
        onClose={() => setPersonaDrawerOpen(false)}
        isDark={isDark}
      />
    </header>
  );
};
