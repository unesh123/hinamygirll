import React, { useState, useRef, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Play,
  Pause,
  Download,
  ExternalLink,
  Zap,
  Volume2,
  VolumeX,
  Maximize2,
  Film,
  Layers,
  ChevronDown,
  ChevronUp,
  Sparkles,
  CheckCircle2,
} from "lucide-react";

import { withTokenUrl } from "@/lib/api";

export interface JarvisReelData {
  reel_name?: string;
  title?: string;
  preset?: string;
  mp4_url?: string;
  html_url?: string;
  duration?: number;
  size_bytes?: number;
  size_display?: string;
  resolution?: string;
  fps?: number;
  scenes?: Array<{
    scene?: number;
    type?: string;
    title?: string;
    highlight?: string;
    metric?: string;
    punch?: string;
    text?: string;
  }>;
}

interface JarvisReelPlayerCardProps {
  reel: JarvisReelData;
  onOpenStudio?: () => void;
}

export function JarvisReelPlayerCard({ reel, onOpenStudio }: JarvisReelPlayerCardProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isMuted, setIsMuted] = useState(true);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(reel.duration || 14);
  const [showScenes, setShowScenes] = useState(false);
  const [copied, setCopied] = useState(false);

  // Normalize API URL with authentication token
  const apiBase = String(import.meta.env.VITE_HINAA_API_BASE_URL || "").replace(/\/+$/, "");
  const rawMp4 = reel.mp4_url?.startsWith("http")
    ? reel.mp4_url
    : `${apiBase}${reel.mp4_url || ""}`;
  const rawHtml = reel.html_url?.startsWith("http")
    ? reel.html_url
    : `${apiBase}${reel.html_url || ""}`;
  const mp4Url = withTokenUrl(rawMp4);
  const htmlUrl = withTokenUrl(rawHtml);

  const togglePlay = () => {
    if (!videoRef.current) return;
    if (isPlaying) {
      videoRef.current.pause();
      setIsPlaying(false);
    } else {
      videoRef.current.play().catch(() => {});
      setIsPlaying(true);
    }
  };

  const toggleMute = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!videoRef.current) return;
    videoRef.current.muted = !isMuted;
    setIsMuted(!isMuted);
  };

  const handleTimeUpdate = () => {
    if (videoRef.current) {
      setCurrentTime(videoRef.current.currentTime);
      if (videoRef.current.duration && !isNaN(videoRef.current.duration)) {
        setDuration(videoRef.current.duration);
      }
    }
  };

  const handleSeek = (e: React.ChangeEvent<HTMLInputElement>) => {
    const time = parseFloat(e.target.value);
    setCurrentTime(time);
    if (videoRef.current) {
      videoRef.current.currentTime = time;
    }
  };

  const toggleFullscreen = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!videoRef.current) return;
    if (videoRef.current.requestFullscreen) {
      videoRef.current.requestFullscreen();
    }
  };

  const formatTime = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  };

  const handleStudioClick = () => {
    if (onOpenStudio) {
      onOpenStudio();
    } else {
      // Trigger global event for App.tsx to switch view to studio
      window.dispatchEvent(new CustomEvent("hinaa:switch-view", { detail: { view: "studio" } }));
    }
  };

  return (
    <div
      style={{
        marginTop: 14,
        marginBottom: 14,
        width: "100%",
        maxWidth: 440,
        borderRadius: 20,
        background: "rgba(10, 11, 20, 0.92)",
        border: "1px solid rgba(0, 240, 255, 0.25)",
        boxShadow: "0 16px 40px -10px rgba(0, 240, 255, 0.25), 0 0 20px rgba(139, 92, 246, 0.15)",
        backdropFilter: "blur(24px)",
        overflow: "hidden",
        fontFamily: "'Inter', sans-serif",
        color: "#ffffff",
      }}
    >
      {/* ── Top Header Badge ── */}
      <div
        style={{
          padding: "12px 18px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          borderBottom: "1px solid rgba(255, 255, 255, 0.08)",
          background: "linear-gradient(90deg, rgba(0, 240, 255, 0.1) 0%, rgba(139, 92, 246, 0.08) 100%)",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div
            style={{
              width: 10,
              height: 10,
              borderRadius: "50%",
              background: "#00f0ff",
              boxShadow: "0 0 10px #00f0ff",
              animation: "pulse 2s infinite",
            }}
          />
          <span style={{ fontSize: 11, fontWeight: 900, letterSpacing: 2, color: "#00f0ff" }}>
            JARVIS KINETIC REEL
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span
            style={{
              fontSize: 10,
              fontWeight: 800,
              padding: "2px 8px",
              borderRadius: 6,
              background: "rgba(0, 240, 255, 0.15)",
              color: "#00f0ff",
              border: "1px solid rgba(0, 240, 255, 0.3)",
            }}
          >
            1080x1920 30FPS
          </span>
          <span
            style={{
              fontSize: 10,
              fontWeight: 800,
              padding: "2px 8px",
              borderRadius: 6,
              background: "rgba(255, 255, 255, 0.06)",
              color: "rgba(255, 255, 255, 0.7)",
            }}
          >
            {reel.duration || 14}s
          </span>
        </div>
      </div>

      {/* ── 9:16 Vertical Video Preview Container ── */}
      <div
        onClick={togglePlay}
        style={{
          position: "relative",
          width: "100%",
          paddingTop: "135%", // Compact vertical aspect ratio for chat
          background: "#040508",
          cursor: "pointer",
          overflow: "hidden",
        }}
      >
        <video
          ref={videoRef}
          src={mp4Url}
          playsInline
          loop
          muted={isMuted}
          onTimeUpdate={handleTimeUpdate}
          onEnded={() => setIsPlaying(false)}
          onPlay={() => setIsPlaying(true)}
          onPause={() => setIsPlaying(false)}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
          }}
        />

        {/* Play/Pause Overlay Button */}
        <AnimatePresence>
          {!isPlaying && (
            <motion.div
              initial={{ scale: 0.8, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.8, opacity: 0 }}
              style={{
                position: "absolute",
                inset: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                background: "rgba(0, 0, 0, 0.45)",
                backdropFilter: "blur(4px)",
              }}
            >
              <div
                style={{
                  width: 64,
                  height: 64,
                  borderRadius: "50%",
                  background: "linear-gradient(135deg, #00f0ff 0%, #0077ff 100%)",
                  boxShadow: "0 0 30px rgba(0, 240, 255, 0.6)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: "#000",
                }}
              >
                <Play size={26} fill="#000" style={{ marginLeft: 3 }} />
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Floating Quick Controls on Hover */}
        <div
          style={{
            position: "absolute",
            bottom: 12,
            right: 12,
            display: "flex",
            alignItems: "center",
            gap: 8,
            zIndex: 10,
          }}
        >
          <button
            type="button"
            onClick={toggleMute}
            style={{
              width: 32,
              height: 32,
              borderRadius: "50%",
              background: "rgba(0, 0, 0, 0.65)",
              border: "1px solid rgba(255, 255, 255, 0.2)",
              color: "#fff",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
            }}
          >
            {isMuted ? <VolumeX size={15} /> : <Volume2 size={15} />}
          </button>
          <button
            type="button"
            onClick={toggleFullscreen}
            style={{
              width: 32,
              height: 32,
              borderRadius: "50%",
              background: "rgba(0, 0, 0, 0.65)",
              border: "1px solid rgba(255, 255, 255, 0.2)",
              color: "#fff",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
            }}
          >
            <Maximize2 size={15} />
          </button>
        </div>
      </div>

      {/* ── Timeline Scrub Bar ── */}
      <div style={{ padding: "8px 18px 4px 18px", background: "rgba(0, 0, 0, 0.3)" }}>
        <input
          type="range"
          min={0}
          max={duration || 14}
          step={0.1}
          value={currentTime}
          onChange={handleSeek}
          style={{
            width: "100%",
            height: 4,
            accentColor: "#00f0ff",
            cursor: "pointer",
            borderRadius: 2,
          }}
        />
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            fontSize: 10,
            fontFamily: "monospace",
            color: "rgba(255, 255, 255, 0.5)",
            marginTop: 4,
          }}
        >
          <span>{formatTime(currentTime)}</span>
          <span>{formatTime(duration)}</span>
        </div>
      </div>

      {/* ── Meta & Info ── */}
      <div style={{ padding: "14px 18px" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div style={{ fontSize: 15, fontWeight: 800, color: "#fff", lineHeight: 1.25 }}>
              {reel.title || "Kinetic Typography Reel"}
            </div>
            <div
              style={{
                fontSize: 11,
                color: "rgba(255, 255, 255, 0.5)",
                marginTop: 4,
                display: "flex",
                alignItems: "center",
                gap: 8,
              }}
            >
              <span>{reel.preset ? reel.preset.toUpperCase() : "CLAUDE KEYNOTE"}</span>
              <span>•</span>
              <span>{reel.size_display || "MP4 Ready"}</span>
            </div>
          </div>
        </div>

        {/* Action Buttons */}
        <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
          <a
            href={mp4Url}
            download={reel.reel_name ? `${reel.reel_name}.mp4` : "reel.mp4"}
            style={{
              flex: 1,
              padding: "9px 12px",
              borderRadius: 8,
              background: "linear-gradient(90deg, #00f0ff 0%, #0077ff 100%)",
              color: "#000",
              fontWeight: 800,
              fontSize: 12,
              textDecoration: "none",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 6,
              boxShadow: "0 4px 15px rgba(0, 240, 255, 0.3)",
            }}
          >
            <Download size={14} />
            <span>Download MP4</span>
          </a>

          {reel.html_url && (
            <a
              href={htmlUrl}
              target="_blank"
              rel="noreferrer"
              title="Open full interactive HTML canvas in new tab"
              style={{
                padding: "9px 12px",
                borderRadius: 8,
                background: "rgba(255, 255, 255, 0.06)",
                border: "1px solid rgba(255, 255, 255, 0.12)",
                color: "#fff",
                fontWeight: 700,
                fontSize: 12,
                textDecoration: "none",
                display: "flex",
                alignItems: "center",
                gap: 6,
              }}
            >
              <ExternalLink size={14} />
              <span>HTML</span>
            </a>
          )}

          <button
            type="button"
            onClick={handleStudioClick}
            title="Open in JARVIS Kinetic Studio to customize copy or colors"
            style={{
              padding: "9px 12px",
              borderRadius: 8,
              background: "rgba(139, 92, 246, 0.15)",
              border: "1px solid rgba(139, 92, 246, 0.4)",
              color: "#c084fc",
              fontWeight: 700,
              fontSize: 12,
              cursor: "pointer",
              display: "flex",
              alignItems: "center",
              gap: 6,
            }}
          >
            <Zap size={14} />
            <span>Studio</span>
          </button>
        </div>

        {/* Collapsible Storyboard Breakdown */}
        {reel.scenes && reel.scenes.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <button
              type="button"
              onClick={() => setShowScenes(!showScenes)}
              style={{
                width: "100%",
                background: "none",
                border: "none",
                color: "rgba(255, 255, 255, 0.45)",
                fontSize: 11,
                cursor: "pointer",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "4px 0",
              }}
            >
              <span>4-Scene Kinetic Storyboard</span>
              {showScenes ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
            </button>

            {showScenes && (
              <div
                style={{
                  marginTop: 8,
                  padding: 10,
                  borderRadius: 8,
                  background: "rgba(255, 255, 255, 0.03)",
                  fontSize: 11,
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                }}
              >
                {reel.scenes.map((s, idx) => (
                  <div key={idx} style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
                    <span style={{ color: "#00f0ff", fontWeight: 800 }}>0{idx + 1}.</span>
                    <div>
                      <div style={{ color: "rgba(255, 255, 255, 0.7)", fontWeight: 700 }}>
                        {s.title || `Scene ${idx + 1}`}
                      </div>
                      <div style={{ color: "#fff", marginTop: 2 }}>
                        {s.highlight || s.metric || s.text || ""}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
