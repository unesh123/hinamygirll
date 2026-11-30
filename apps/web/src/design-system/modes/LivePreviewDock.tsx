import React, { useMemo, useState } from "react";
import {
  ExternalLink,
  Globe,
  Monitor,
  RefreshCw,
  Smartphone,
  Sparkles,
  X,
} from "lucide-react";
import type { LivePreviewState } from "../../features/companion/useCompanionController";

export interface LivePreviewDockProps {
  livePreview: LivePreviewState;
  isDark?: boolean;
  dockOrder?: number;
  onShowCompanion: () => void;
  onClose: () => void;
}

function buildCacheBustedUrl(rawUrl: string, revision: number, nonce: number): string {
  const token = `v=${revision}_${nonce}`;
  const hashIdx = rawUrl.indexOf("#");
  const base = hashIdx >= 0 ? rawUrl.slice(0, hashIdx) : rawUrl;
  const hash = hashIdx >= 0 ? rawUrl.slice(hashIdx) : "";
  const sep = base.includes("?") ? "&" : "?";
  return `${base}${sep}${token}${hash}`;
}

export const LivePreviewDock: React.FC<LivePreviewDockProps> = React.memo(({
  livePreview,
  isDark = true,
  dockOrder = 1,
  onShowCompanion,
  onClose,
}) => {
  const [viewport, setViewport] = useState<"desktop" | "mobile">("desktop");
  const [reloadNonce, setReloadNonce] = useState(0);

  const isPdfPreview = useMemo(() => {
    const u = (livePreview.url || "").toLowerCase();
    const fp = (livePreview.filePath || "").toLowerCase();
    return fp.endsWith(".pdf") || u.includes(".pdf") || (u.includes("/generated-docs/") && u.includes("inline=1"));
  }, [livePreview.url, livePreview.filePath]);

  const iframeSrc = useMemo(() => {
    if (!livePreview.url) return undefined;
    return buildCacheBustedUrl(livePreview.url, livePreview.revision, reloadNonce);
  }, [livePreview.url, livePreview.revision, reloadNonce]);

  const displayLabel = useMemo(() => {
    if (livePreview.filePath) {
      const parts = livePreview.filePath.replace(/\\/g, "/").split("/");
      return parts[parts.length - 1] || livePreview.filePath;
    }
    if (livePreview.url) {
      return livePreview.url.replace(/^\/api\/v1\/workspace\/preview\//, "");
    }
    return livePreview.title || "Live Preview";
  }, [livePreview.filePath, livePreview.url, livePreview.title]);

  const handleOpenExternal = () => {
    if (livePreview.url) {
      window.open(livePreview.url, "_blank", "noopener,noreferrer");
      return;
    }
    if (livePreview.htmlCode) {
      const blob = new Blob([livePreview.htmlCode], { type: "text/html" });
      const blobUrl = URL.createObjectURL(blob);
      window.open(blobUrl, "_blank", "noopener,noreferrer");
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
    }
  };

  return (
    <aside
      data-testid="work-live-preview-panel"
      aria-label="Live site preview panel"
      style={{
        position: "relative",
        width: "clamp(360px, 42vw, 600px)",
        maxWidth: "52vw",
        height: "100%",
        order: dockOrder,
        display: "flex",
        flexDirection: "column",
        borderLeft: dockOrder >= 0 ? "1px solid var(--border-subtle)" : "none",
        borderRight: dockOrder < 0 ? "1px solid var(--border-subtle)" : "none",
        background: "var(--bg-surface)",
        flexShrink: 0,
        zIndex: 20,
      }}
    >
      {/* Top Bar: Switcher [Live Preview | 3D Hina] + Viewport + Actions */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 8,
          padding: "8px 10px",
          borderBottom: "1px solid var(--border-subtle)",
          background: "var(--bg-surface-raised)",
          flexShrink: 0,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
          {/* Mode Tabs */}
          <div
            role="tablist"
            aria-label="Right panel view switcher"
            style={{
              display: "inline-flex",
              alignItems: "center",
              padding: 2,
              borderRadius: 8,
              background: "var(--bg-surface)",
              border: "1px solid var(--border-subtle)",
            }}
          >
            <button
              type="button"
              role="tab"
              aria-selected={true}
              data-testid="right-pane-preview-tab"
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 5,
                padding: "4px 9px",
                borderRadius: 6,
                border: "none",
                background: "rgba(56, 189, 248, 0.16)",
                color: isDark ? "#38bdf8" : "#0284c7",
                fontSize: "0.72rem",
                fontWeight: 700,
                cursor: "default",
              }}
            >
              <Globe size={12} />
              <span>Live Preview</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={false}
              data-testid="right-pane-companion-tab"
              onClick={onShowCompanion}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 5,
                padding: "4px 9px",
                borderRadius: 6,
                border: "none",
                background: "transparent",
                color: "var(--text-secondary)",
                fontSize: "0.72rem",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              <Sparkles size={12} />
              <span>3D Hina</span>
            </button>
          </div>

          {/* Active File / URL Badge */}
          <span
            title={livePreview.url || livePreview.filePath || "Live Preview"}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 5,
              maxWidth: 185,
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
              padding: "3px 8px",
              borderRadius: 6,
              border: "1px solid var(--border-subtle)",
              background: "var(--bg-surface)",
              color: "var(--text-secondary)",
              fontSize: "0.7rem",
              fontFamily: "monospace",
            }}
          >
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: "50%",
                background: "#10b981",
                flexShrink: 0,
              }}
            />
            {displayLabel}
          </span>
        </div>

        {/* Viewport + Refresh + External + Close */}
        <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
          <button
            type="button"
            aria-label="Desktop Preview Viewport"
            title="Desktop Viewport (100%)"
            onClick={() => setViewport("desktop")}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: 26,
              height: 26,
              borderRadius: 6,
              border: "none",
              background: viewport === "desktop" ? "rgba(56, 189, 248, 0.16)" : "transparent",
              color: viewport === "desktop" ? (isDark ? "#38bdf8" : "#0284c7") : "var(--text-tertiary)",
              cursor: "pointer",
            }}
          >
            <Monitor size={14} />
          </button>
          <button
            type="button"
            aria-label="Mobile Preview Viewport"
            title="Mobile Viewport (390px)"
            onClick={() => setViewport("mobile")}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: 26,
              height: 26,
              borderRadius: 6,
              border: "none",
              background: viewport === "mobile" ? "rgba(56, 189, 248, 0.16)" : "transparent",
              color: viewport === "mobile" ? (isDark ? "#38bdf8" : "#0284c7") : "var(--text-tertiary)",
              cursor: "pointer",
            }}
          >
            <Smartphone size={14} />
          </button>
          <button
            type="button"
            aria-label="Reload Live Preview"
            title="Refresh Live Preview"
            onClick={() => setReloadNonce((n) => n + 1)}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: 26,
              height: 26,
              borderRadius: 6,
              border: "none",
              background: "transparent",
              color: "var(--text-secondary)",
              cursor: "pointer",
            }}
          >
            <RefreshCw size={13} />
          </button>
          <button
            type="button"
            aria-label="Open Preview in New Tab"
            title="Open Fullscreen in New Tab"
            onClick={handleOpenExternal}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: 26,
              height: 26,
              borderRadius: 6,
              border: "none",
              background: "transparent",
              color: "var(--text-secondary)",
              cursor: "pointer",
            }}
          >
            <ExternalLink size={13} />
          </button>
          <button
            type="button"
            aria-label="Close Live Preview"
            title="Return to 3D Hina"
            onClick={onClose}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: 26,
              height: 26,
              borderRadius: 6,
              border: "none",
              background: "transparent",
              color: "var(--text-tertiary)",
              cursor: "pointer",
            }}
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {/* Preview Canvas */}
      <div
        style={{
          flex: 1,
          minHeight: 0,
          display: "flex",
          justifyContent: "center",
          alignItems: "stretch",
          padding: viewport === "mobile" ? 14 : 0,
          background: isDark ? "#05070e" : "#eef2f7",
          overflow: "auto",
        }}
      >
        <iframe
          key={`${livePreview.url || "doc"}-${livePreview.revision}-${reloadNonce}`}
          data-testid="live-preview-iframe"
          title={displayLabel}
          src={iframeSrc}
          srcDoc={!iframeSrc ? livePreview.htmlCode : undefined}
          sandbox={
            isPdfPreview
              ? undefined
              : "allow-scripts allow-same-origin allow-forms allow-popups allow-modals"
          }
          style={{
            width: viewport === "mobile" ? 390 : "100%",
            maxWidth: "100%",
            height: "100%",
            border: viewport === "mobile" ? "1px solid var(--border-strong)" : "none",
            borderRadius: viewport === "mobile" ? 18 : 0,
            background: "#ffffff",
            boxShadow: viewport === "mobile" ? "0 20px 50px rgba(0,0,0,0.45)" : "none",
          }}
        />
      </div>
    </aside>
  );
});
