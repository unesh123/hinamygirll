import { useEffect, useState } from "react";

export function VideoArtifact({ assetId, title, scenes }: { assetId: string; title: string; scenes?: unknown }) {
  const [media, setMedia] = useState("");
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let url = "";
    async function load() {
      try {
        const base = String(import.meta.env.VITE_HINAA_API_BASE_URL || "").replace(/\/+$/, "");
        const response = await fetch(`${base}/v1/creative/assets/${encodeURIComponent(assetId)}/download`, { signal: controller.signal });
        if (!response.ok) throw new Error(`Download returned HTTP ${response.status}`);
        const blob = await response.blob();
        if (!blob.size || blob.type.split(";")[0] !== "video/mp4") throw new Error("The download contained no playable MP4");
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setMedia(url);
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Download failed");
      }
    }
    void load();
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [assetId, attempt]);
  if (error) return <div role="alert">{error} <button onClick={() => { setError(""); setAttempt(value => value + 1); }}>Retry MP4 download</button></div>;
  if (!media) return <p role="status">Loading your MP4…</p>;
  return <figure
    data-testid="video-artifact-card"
    className="hina-glass hina-gradient-border"
    style={{ margin: "12px 0", borderRadius: 16, overflow: "hidden", color: "var(--text-primary)" }}
  >
    <video controls playsInline preload="metadata" aria-label={title} src={media}
      style={{ width: "100%", maxHeight: "60vh", display: "block", background: "#060608" }} />
    <figcaption style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", padding: "10px 14px" }}>
      <a
        href={media}
        download={title + ".mp4"}
        style={{
          padding: "6px 14px",
          borderRadius: 9999,
          background: "var(--chat-user-bubble-bg, #ffffff)",
          color: "var(--chat-user-bubble-text, #060608)",
          fontWeight: 600,
          fontSize: 12,
          textDecoration: "none",
        }}
      >
        Download MP4
      </a>
      {scenes != null && (
        <a
          href={"data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(scenes, null, 2))}
          download="scenes.json"
          style={{
            padding: "6px 12px",
            borderRadius: 9999,
            border: "1px solid var(--border-subtle, rgba(255,255,255,0.14))",
            color: "var(--text-muted, inherit)",
            fontSize: 12,
            textDecoration: "none",
          }}
        >
          Editable scenes
        </a>
      )}
    </figcaption>
  </figure>;
}
