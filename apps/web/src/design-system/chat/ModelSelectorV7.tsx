import { fastChatCandidate } from "../../features/providers/fastChat";
import React, { useState, useRef, useEffect, useLayoutEffect, useId } from "react";
import { createPortal } from "react-dom";
import {
  ChevronDown,
  Cpu,
  Sparkles,
  CheckCircle2,
  Brain,
  CircleDot,
} from "lucide-react";
import type { DiscoveredModel, DiscoveredProvider } from "../../features/providers/hooks/useCapabilities";
import { providerModeFromId } from "../../features/providers/utils/providerLabels";

export interface ModelSelectorV7Props {
  models?: DiscoveredModel[];
  providers?: DiscoveredProvider[];
  selectedModelId?: string | null;
  selectedProviderId?: string | null;
  isAutoRouter?: boolean;
  onSelectAuto: () => void;
  onSelectModel: (model: DiscoveredModel) => void;
  backendConnected?: boolean;
  placement?: "top" | "bottom";
  isDark?: boolean;
}

export const ModelSelectorV7: React.FC<ModelSelectorV7Props> = ({
  models = [],
  providers = [],
  selectedModelId,
  selectedProviderId,
  isAutoRouter = true,
  onSelectAuto,
  onSelectModel,
  backendConnected = true,
  placement = "bottom",
  isDark = false,
}) => {
  const fastChat = backendConnected && providers.find(p => p.id === "xkiro")?.configured !== false
    ? fastChatCandidate(models) : undefined;
  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuId = useId();
  const [position, setPosition] = useState({left:10, top:54, width:300, maxHeight:420});
  useLayoutEffect(() => {
    if (!isOpen) return;
    const update = () => {
      const rect = buttonRef.current?.getBoundingClientRect();
      if (!rect) return;
      const viewport = window.visualViewport;
      const width = viewport?.width ?? window.innerWidth;
      const height = viewport?.height ?? window.innerHeight;
      const offsetTop = viewport?.offsetTop ?? 0;
      const offsetLeft = viewport?.offsetLeft ?? 0;
      const menuWidth = Math.min(320, width - 20);
      const below = offsetTop + height - rect.bottom - 18;
      const above = rect.top - offsetTop - 18;
      const openAbove = placement === "top" ? above >= 160 || above > below : below < 160 && above > below;
      const maxHeight = Math.max(80, Math.min(420, openAbove ? above : below));
      const left = Math.max(offsetLeft + 10, Math.min(rect.left, offsetLeft + width - menuWidth - 10));
      setPosition({left, top:openAbove ? rect.top - maxHeight - 8 : rect.bottom + 8, width:menuWidth, maxHeight});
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
  }, [isOpen, placement]);
  useEffect(() => {
    if (isOpen) {
      const selected = menuRef.current?.querySelector<HTMLButtonElement>('button[aria-checked="true"]:not(:disabled)');
      (selected ?? menuRef.current?.querySelector<HTMLButtonElement>('button:not(:disabled)'))?.focus();
    }
  }, [isOpen]);

  // Close on outside click
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        menuRef.current &&
        !menuRef.current.contains(event.target as Node) &&
        buttonRef.current &&
        !buttonRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
      }
    }
    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isOpen]);

  // Close on Escape
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && isOpen) {
        setIsOpen(false);
        buttonRef.current?.focus();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen]);

  // Find active model details
  const selectionProvider = selectedProviderId === "real" ? "gemini" : selectedProviderId;
  const activeModel = models.find((m) => m.id === selectedModelId && (!selectionProvider || m.provider === selectionProvider));
  const activeLabel = isAutoRouter
    ? "Auto (Router)"
    : activeModel?.name || selectedModelId || "Model";

  // Group models by provider
  const providerGroups: { [key: string]: DiscoveredModel[] } = {};
  for (const m of models) {
    if (m.id === "*") continue;
    if (m.provider === "articul8" || providers.find(p => p.id === m.provider)?.role === "decision") continue;
    if (!providerGroups[m.provider]) {
      providerGroups[m.provider] = [];
    }
    providerGroups[m.provider].push(m);
  }

  const getProviderName = (providerId: string) => {
    const p = providers.find((pr) => pr.id === providerId);
    if (p) return p.name;
    if (providerId === "claude") return "Anthropic Claude";
    if (providerId === "gemini") return "Google Gemini";
    if (providerId === "deepseek") return "DeepSeek AI";
    if (providerId === "openai") return "OpenAI / Codex";
    if (providerId === "codecraft") return "CodeCraft AI";
    if (providerId === "agent-router") return "Agent Router (Bynara)";
    if (providerId === "pgsgrove") return "PGSGrove AI";
    if (providerId === "xkiro") return "XKiro AI";
    if (providerId === "seekai") return "SeekAI Gateway";
    if (providerId === "tokentable") return "TokenTable Asia";
    if (providerId === "cavoti") return "Cavoti AI";
    if (providerId === "apmix") return "APMIX.AI";
    if (providerId === "oxion") return "Oxion AI";
    if (providerId === "respan") return "Respan AI";
    if (providerId === "experiential") return "Experiential Labs";
    if (providerId === "cx-gateway") return "CX Gateway";
    return providerId.toUpperCase();
  };

  return (
    <div style={{ position: "relative", display: "inline-block" }}>
      <button
        ref={buttonRef}
        type="button"
        data-testid="composer-model-selector-btn"
        aria-haspopup="menu"
        aria-controls={isOpen ? menuId : undefined}
        aria-expanded={isOpen}
        onClick={() => setIsOpen(!isOpen)}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 5,
          padding: "4px 9px",
          borderRadius: 9999,
          background: isDark
            ? (isAutoRouter ? "rgba(255, 255, 255, 0.06)" : "rgba(43, 127, 255, 0.15)")
            : (isAutoRouter ? "var(--surface-subtle, #f6f3f7)" : "rgba(220, 95, 139, 0.1)"),
          border: isDark
            ? (isAutoRouter ? "1px solid rgba(255, 255, 255, 0.1)" : "1px solid rgba(43, 127, 255, 0.35)")
            : (isAutoRouter ? "1px solid var(--border-subtle, rgba(0,0,0,0.08))" : "1px solid rgba(220, 95, 139, 0.35)"),
          fontSize: 11,
          fontWeight: 600,
          color: isDark
            ? (isAutoRouter ? "rgba(255, 255, 255, 0.75)" : "#2b7fff")
            : (isAutoRouter ? "var(--text-secondary, #5e545d)" : "var(--accent-primary, #dc5f8b)"),
          cursor: "pointer",
          transition: "all 0.15s ease",
        }}
        aria-label={`Select model: ${activeLabel}`}
      >
        {isAutoRouter ? (
          <Cpu size={11} style={{ opacity: 0.8 }} />
        ) : (
          <Brain size={11} style={{ color: isDark ? "#2b7fff" : "var(--accent-primary, #dc5f8b)" }} />
        )}
        <span className="model-selector-v7__label">{activeLabel}</span>
        <ChevronDown size={10} style={{ opacity: 0.6 }} />
      </button>

      {isOpen && createPortal(
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label="AI model selection"
          onKeyDown={(event) => {
            if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
            event.preventDefault();
            const options = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
            if (!options.length) return;
            const current = options.indexOf(document.activeElement as HTMLButtonElement);
            const next = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1
              : (current + (event.key === "ArrowUp" ? -1 : 1) + options.length) % options.length;
            options[next].focus();
          }}
          data-testid="composer-model-dropdown"
          className="model-selector-v7__dropdown"
          style={{
            position: "fixed",
            left: position.left,
            top: position.top,
            width: position.width,
            maxHeight: position.maxHeight,
            overflowY: "auto",
            WebkitOverflowScrolling: "touch",
            padding: 6,
            background: isDark ? "rgba(11, 14, 20, 0.98)" : "var(--surface-overlay, #ffffff)",
            borderRadius: 12,
            boxShadow: isDark
              ? "0 16px 40px rgba(0,0,0,0.6)"
              : "0 12px 32px -4px rgba(0,0,0,0.18), 0 4px 12px -2px rgba(0,0,0,0.08)",
            border: isDark ? "1px solid rgba(255, 255, 255, 0.1)" : "1px solid var(--border-default, rgba(0,0,0,0.12))",
            zIndex: 9999,
            fontFamily: "inherit",
            boxSizing: "border-box",
          }}
        >
          {/* Header */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "6px 8px 4px 8px",
              borderBottom: isDark ? "1px solid rgba(255, 255, 255, 0.08)" : "1px solid var(--border-subtle, rgba(0,0,0,0.06))",
              marginBottom: 4,
            }}
          >
            <span style={{ fontSize: 10, fontWeight: 700, letterSpacing: "0.05em", color: isDark ? "#426188" : "var(--text-tertiary, #847a83)" }}>
              INTELLIGENCE & ROUTING
            </span>
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 4,
                fontSize: 10,
                color: backendConnected ? "#10b981" : "#f59e0b",
                fontWeight: 500,
              }}
            >
              <CircleDot size={8} />
              {backendConnected ? "Live Backend" : "Standby"}
            </span>
          </div>

          {/* Option 1: Auto (Router) */}
          <button
            type="button"
            data-testid="model-option-auto"
            role="menuitemradio"
            aria-checked={isAutoRouter}
            onClick={() => {
              onSelectAuto();
              setIsOpen(false);
              buttonRef.current?.focus();
            }}
            style={{
              width: "100%",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "7px 8px",
              borderRadius: 8,
              border: "none",
              background: isAutoRouter
                ? (isDark ? "rgba(255, 255, 255, 0.08)" : "var(--surface-subtle, #f6f3f7)")
                : "transparent",
              cursor: "pointer",
              textAlign: "left",
              marginBottom: 4,
              transition: "background 0.12s ease",
            }}
          >
            <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
              <Sparkles
                size={14}
                style={{
                  marginTop: 2,
                  color: isAutoRouter
                    ? (isDark ? "#2b7fff" : "var(--accent-primary, #dc5f8b)")
                    : (isDark ? "rgba(255, 255, 255, 0.5)" : "var(--text-secondary, #5e545d)"),
                }}
              />
              <div>
                <div
                  style={{
                    fontSize: 12,
                    fontWeight: 600,
                    color: isAutoRouter
                      ? (isDark ? "#ffffff" : "var(--accent-primary, #dc5f8b)")
                      : (isDark ? "#e2e8f0" : "var(--text-primary, #1e191d)"),
                  }}
                >
                  Auto (Adaptive Router)
                </div>
                <div style={{ fontSize: 10, color: isDark ? "#426188" : "var(--text-tertiary, #847a83)", marginTop: 1 }}>
                  Infers task depth & routes to optimal model
                </div>
              </div>
            </div>
            {isAutoRouter && (
              <CheckCircle2
                size={13}
                style={{ color: isDark ? "#2b7fff" : "var(--accent-primary, #dc5f8b)" }}
              />
            )}
          </button>

          <div style={{ height: 1, background: isDark ? "rgba(255, 255, 255, 0.06)" : "var(--border-subtle, rgba(0,0,0,0.06))", margin: "4px 0" }} />

          {/* Empty / loading state — never silently show only "Auto" */}
          {Object.keys(providerGroups).length === 0 && (
            <div
              data-testid="model-selector-empty"
              style={{
                padding: "10px 8px 12px 8px",
                fontSize: 11,
                lineHeight: 1.45,
                color: "var(--text-tertiary, #847a83)",
              }}
            >
              {backendConnected
                ? "No live models are currently configured on the backend. Auto routing will use the default brain."
                : "Loading available models… If this persists, Hina's backend is unreachable."}
            </div>
          )}

          {fastChat && (
            <button type="button" role="menuitem" onClick={() => {
              onSelectModel(fastChat);
              setIsOpen(false);
              buttonRef.current?.focus();
            }} style={{ display: "block", width: "100%", padding: "10px 12px", cursor: "pointer",
              textAlign: "left", background: "transparent", color: "inherit", border: 0 }}>
              <strong>Fast Chat</strong> · {fastChat.name || fastChat.id}
            </button>
          )}

          {/* Discovered Real Models Grouped by Provider */}
          {Object.entries(providerGroups).map(([providerKey, groupModels]) => {
            const providerName = getProviderName(providerKey);
            const providerConfig = providers.find((p) => p.id === providerKey);
            const isConfigured = providerConfig ? providerConfig.configured : groupModels.some((m) => m.configured);
            // Green has to mean a live call answered, not that a key exists.
            const health = providerConfig?.health;
            const healthBadge = !isConfigured
              ? { label: "Unconfigured", background: "rgba(100, 116, 139, 0.1)", color: "#64748b" }
              : health === "healthy"
                ? { label: "Live", background: "rgba(16, 185, 129, 0.1)", color: "#059669" }
                : health === "degraded"
                  ? { label: "Standby", background: "rgba(245, 158, 11, 0.12)", color: "#b45309" }
                  : health === "unavailable"
                    ? { label: "Failing", background: "rgba(239, 68, 68, 0.1)", color: "#dc2626" }
                    : { label: "Untested", background: "rgba(100, 116, 139, 0.1)", color: "#64748b" };

            return (
              <div key={providerKey} style={{ marginTop: 6, marginBottom: 4 }}>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    padding: "3px 8px",
                    fontSize: 10,
                    fontWeight: 700,
                    letterSpacing: "0.04em",
                    color: "var(--text-tertiary, #847a83)",
                    textTransform: "uppercase",
                  }}
                >
                  <span>{providerName}</span>
                  <span
                    title={providerConfig?.healthMessage}
                    style={{
                      fontSize: 9,
                      padding: "1px 5px",
                      borderRadius: 4,
                      background: healthBadge.background,
                      color: healthBadge.color,
                      fontWeight: 600,
                    }}
                  >
                    {healthBadge.label}
                  </span>
                </div>

                {groupModels.map((model) => {
                  const isSelected = !isAutoRouter && selectedModelId === model.id && (!selectionProvider || model.provider === selectionProvider);
                  const canSelect = backendConnected && isConfigured && model.configured && providerModeFromId(model.provider) !== null && model.id !== "*";

                  return (
                    <button
                      key={model.id}
                      type="button"
                      data-testid={`model-option-${model.id}`}
                      role="menuitemradio"
                      aria-checked={isSelected}
                      disabled={!canSelect}
                      title={providerConfig?.healthMessage}
                      onClick={() => {
                        onSelectModel(model);
                        setIsOpen(false);
                        buttonRef.current?.focus();
                      }}
                      style={{
                        width: "100%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        padding: "6px 8px",
                        borderRadius: 6,
                        border: "none",
                        background: isSelected
                          ? (isDark ? "rgba(43, 127, 255, 0.15)" : "var(--surface-subtle, #f6f3f7)")
                          : "transparent",
                        cursor: canSelect ? "pointer" : "not-allowed",
                        opacity: canSelect ? 1 : 0.5,
                        textAlign: "left",
                        marginTop: 1,
                        transition: "background 0.12s ease",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
                        <CircleDot
                          size={11}
                          style={{
                            marginTop: 3,
                            color: model.configured ? "#10b981" : (isDark ? "#64748b" : "#94a3b8"),
                          }}
                        />
                        <div>
                          <div
                            style={{
                              fontSize: 12,
                              fontWeight: isSelected ? 600 : 500,
                              color: isSelected
                                ? (isDark ? "#2b7fff" : "var(--accent-primary, #dc5f8b)")
                                : (isDark ? "#ffffff" : "var(--text-primary, #1e191d)"),
                              display: "flex",
                              alignItems: "center",
                              gap: 6,
                            }}
                          >
                            <span>{model.name}</span>
                            {model.tier === "frontier" && (
                              <span
                                style={{
                                  fontSize: 9,
                                  padding: "0 4px",
                                  borderRadius: 3,
                                  background: isDark ? "rgba(43, 127, 255, 0.2)" : "rgba(220, 95, 139, 0.1)",
                                  color: isDark ? "#2b7fff" : "var(--accent-primary, #dc5f8b)",
                                  fontWeight: 600,
                                }}
                              >
                                Frontier
                              </span>
                            )}
                          </div>
                          <div
                            style={{
                              fontSize: 10,
                              color: isDark ? "#426188" : "var(--text-tertiary, #847a83)",
                              marginTop: 1,
                              lineHeight: 1.25,
                            }}
                          >
                            {model.description}
                          </div>
                        </div>
                      </div>
                      {isSelected && (
                        <CheckCircle2
                          size={13}
                          style={{
                            color: isDark ? "#2b7fff" : "var(--accent-primary, #dc5f8b)",
                            flexShrink: 0,
                          }}
                        />
                      )}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>, document.body
      )}
    </div>
  );
};
