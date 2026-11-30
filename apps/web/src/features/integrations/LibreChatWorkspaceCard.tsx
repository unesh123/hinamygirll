import React, { useEffect, useState } from "react";
import { ExternalLink, ShieldCheck } from "lucide-react";
import { loadSavedLibreChatUrl, sanitizeLibreChatUrl, saveLibreChatUrl } from "./librechatLink";

export interface UpstreamStatusSnapshot {
  openaiResponses?: {
    providerId: string;
    optInOnly: boolean;
    configured: boolean;
    defaultModel: string;
  };
  codexSpecialist?: {
    readOnly: boolean;
    commit: string;
    license: string;
    cliAvailable: boolean;
    workspaceIds: string[];
  };
  librechat?: {
    enabled: boolean;
    url: string | null;
    commit: string;
    license: string;
    isolatedDatabase: boolean;
    iframeAllowed: boolean;
  };
}

export function LibreChatWorkspaceCard() {
  const [serverStatus, setServerStatus] = useState<UpstreamStatusSnapshot | null>(null);
  const [customUrl, setCustomUrl] = useState<string>(() => loadSavedLibreChatUrl() ?? "");
  const [inputValue, setInputValue] = useState<string>(() => loadSavedLibreChatUrl() ?? "");
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/upstream/status", { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: UpstreamStatusSnapshot | null) => {
        if (data && typeof data === "object") {
          setServerStatus(data);
        }
      })
      .catch(() => {
        // Optional readiness endpoint; ignore transient offline failures cleanly.
      });
    return () => controller.abort();
  }, []);

  const serverUrl = sanitizeLibreChatUrl(serverStatus?.librechat?.url);
  const resolvedUrl = customUrl || serverUrl;

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (!inputValue.trim()) {
      saveLibreChatUrl(null);
      setCustomUrl("");
      setValidationError(null);
      return;
    }
    const safe = saveLibreChatUrl(inputValue);
    if (!safe) {
      setValidationError("Enter a valid http:// or https:// URL without embedded credentials.");
      return;
    }
    setCustomUrl(safe);
    setInputValue(safe);
    setValidationError(null);
  };

  return (
    <section
      aria-label="Upstream AI Workspaces"
      className="shell-card"
      data-testid="librechat-workspace-card"
      style={{ display: "grid", gap: 8, marginTop: 8 }}
    >
      <div className="shell-card__row">
        <span style={{ fontWeight: 600, fontSize: 12 }}>LibreChat Workspace</span>
        <span
          className="shell-card__meta"
          style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 11 }}
        >
          <ShieldCheck size={12} aria-hidden="true" />
          Separate Auth & DB
        </span>
      </div>

      <p className="shell-card__meta" style={{ fontSize: 11, margin: 0 }}>
        Opens the standalone LibreChat instance in a new tab with independent authentication (no shared cookies, tokens, or iframes).
      </p>

      {resolvedUrl ? (
        <a
          href={resolvedUrl}
          target="_blank"
          rel="noopener noreferrer"
          data-testid="librechat-external-link"
          style={{
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 6,
            padding: "6px 10px",
            borderRadius: 8,
            border: "1px solid var(--border-subtle)",
            background: "var(--bg-subtle)",
            color: "var(--accent-primary)",
            fontSize: 12,
            fontWeight: 600,
            textDecoration: "none",
          }}
        >
          <span>Open LibreChat</span>
          <ExternalLink size={12} aria-hidden="true" />
        </a>
      ) : (
        <div className="shell-card__meta" style={{ fontSize: 11 }}>
          Set a loopback URL (e.g. <code>http://127.0.0.1:3080</code>) or configure <code>HINAA_LIBRECHAT_URL</code>.
        </div>
      )}

      <form onSubmit={handleSave} style={{ display: "flex", gap: 6 }}>
        <input
          type="url"
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          placeholder="http://127.0.0.1:3080"
          aria-label="LibreChat URL"
          style={{
            flex: 1,
            minWidth: 0,
            fontSize: 11,
            padding: "4px 8px",
            borderRadius: 6,
            border: "1px solid var(--border-subtle)",
            background: "var(--bg-canvas)",
            color: "var(--text-primary)",
          }}
        />
        <button
          type="submit"
          style={{
            fontSize: 11,
            padding: "4px 10px",
            borderRadius: 6,
            border: "1px solid var(--border-subtle)",
            background: "var(--bg-elevated)",
            color: "var(--text-primary)",
            cursor: "pointer",
          }}
        >
          Save
        </button>
      </form>
      {validationError && (
        <p role="alert" style={{ color: "#ef4444", fontSize: 11, margin: 0 }}>
          {validationError}
        </p>
      )}
    </section>
  );
}
