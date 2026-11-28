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
  return <figure style={{ margin: "12px 0", color: "var(--text-primary)" }}>
    <video controls playsInline preload="metadata" aria-label={title} src={media}
      style={{ width: "100%", maxHeight: "60vh", borderRadius: 12, background: "#101018" }} />
    <figcaption style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
      <a href={media} download={title + ".mp4"}>Download MP4</a>
      {scenes != null && <a href={"data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(scenes, null, 2))} download="scenes.json">Editable scenes</a>}
    </figcaption>
  </figure>;
}
