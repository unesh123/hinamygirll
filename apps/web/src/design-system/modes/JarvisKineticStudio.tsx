import React, { useState, useEffect, useRef } from "react";
import { withTokenUrl, hinaFetch } from "@/lib/api";
import { motion, AnimatePresence } from "framer-motion";
import {
  Sparkles,
  Zap,
  Play,
  Pause,
  RotateCcw,
  Download,
  Film,
  Sliders,
  Code,
  Layers,
  Cpu,
  Radio,
  CheckCircle2,
  ExternalLink,
  ChevronRight,
  Flame,
  Wand2,
  Share2,
  FolderOpen,
  ArrowLeft,
  RefreshCw,
  Copy,
  Clock,
  Video,
} from "lucide-react";

export interface ReelItem {
  name: string;
  filename: string;
  type: "video" | "html";
  url: string;
  size_bytes: number;
  size_display: string;
  updated_at: number;
}

export interface Preset {
  id: string;
  name: string;
  subtitle: string;
  tagline: string;
  scene1: { line1: string; line2: string; highlight: string };
  scene2: { strike1: string; strike2: string; highlight: string };
  scene3: { metric: string; metricLabel: string; punch: string };
  scene4: { line1: string; accent: string; highlight: string; brand: string };
  theme: {
    bg: string;
    primary: string;
    secondary: string;
    accent: string;
    glow: string;
  };
}

const PRESETS: Preset[] = [
  {
    id: "claude-keynote",
    name: "Claude Keynote",
    subtitle: "High-contrast brutalist kinetic type",
    tagline: "PROTOCOL // 01",
    scene1: { line1: "EVERYONE", line2: "THINKS IT'S", highlight: "MAGIC." },
    scene2: { strike1: "NO SPELLS.", strike2: "NO MIRACLES.", highlight: "JUST PURE MATH." },
    scene3: { metric: "175B", metricLabel: "WEIGHT TENSORS", punch: "FIRING IN SYNC" },
    scene4: { line1: "AI IS NOT", accent: "MAGIC.", highlight: "IT'S ENGINEERED.", brand: "@CLAUDE // KEYNOTE" },
    theme: {
      bg: "#06050b",
      primary: "#00f0ff",
      secondary: "#ff0055",
      accent: "#ccff00",
      glow: "rgba(0, 240, 255, 0.4)",
    },
  },
  {
    id: "higgsfield-liquid",
    name: "Higgsfield Liquid Mesh",
    subtitle: "Fluid dynamic sine wave distortion",
    tagline: "HIGGSFIELD // LIQUID",
    scene1: { line1: "THE LIQUID", line2: "STATE OF", highlight: "THOUGHT." },
    scene2: { strike1: "STATIC CODE.", strike2: "RIGID LOGIC.", highlight: "ORGANIC INTELLIGENCE." },
    scene3: { metric: "8.4K", metricLabel: "VECTOR FLUIDS", punch: "CONTINUOUS FLOW" },
    scene4: { line1: "COMPUTATION IS", accent: "FLUID.", highlight: "THE FUTURE POURS.", brand: "@HIGGSFIELD.AI" },
    theme: {
      bg: "#040810",
      primary: "#00e5ff",
      secondary: "#7928ca",
      accent: "#00dfd8",
      glow: "rgba(0, 229, 255, 0.5)",
    },
  },
  {
    id: "cyber-redline",
    name: "Cyberpunk Redline",
    subtitle: "Glitch RGB split & Matrix code waterfall",
    tagline: "CYBER // REDLINE",
    scene1: { line1: "SYSTEM", line2: "BREACH AT", highlight: "00:00:01" },
    scene2: { strike1: "FIREWALLS.", strike2: "PASSWORDS.", highlight: "DECIMATED BY CODE." },
    scene3: { metric: "0.2MS", metricLabel: "LATENCY WINDOW", punch: "ROOT PRIVILEGE" },
    scene4: { line1: "WE DO NOT ASK", accent: "PERMISSION.", highlight: "WE EXECUTE.", brand: "@REDLINE.ROOT" },
    theme: {
      bg: "#080205",
      primary: "#ff0044",
      secondary: "#00ffff",
      accent: "#ffea00",
      glow: "rgba(255, 0, 68, 0.5)",
    },
  },
  {
    id: "tokyo-sakuga",
    name: "Tokyo Sakuga Anime",
    subtitle: "24fps katana smear & brutal cuts",
    tagline: "SAKUGA // CUT 04",
    scene1: { line1: "BEFORE THE", line2: "BLADE EVEN", highlight: "STRIKES." },
    scene2: { strike1: "THE SOUND.", strike2: "THE THUNDER.", highlight: "CUT THROUGH AIR." },
    scene3: { metric: "24FPS", metricLabel: "GENGA PRECISION", punch: "INSTANT CUT" },
    scene4: { line1: "THE INK DRIES", accent: "SILENT.", highlight: "ONE FRAME VICTORY.", brand: "@SAKUGA.GENGA" },
    theme: {
      bg: "#0c0a14",
      primary: "#ff3b3b",
      secondary: "#d5e2ff",
      accent: "#f0c36a",
      glow: "rgba(255, 59, 59, 0.5)",
    },
  },
  {
    id: "apple-pro",
    name: "Apple Keynote Pro",
    subtitle: "Clean obsidian brutalism & typography precision",
    tagline: "KEYNOTE // 2026",
    scene1: { line1: "PRECISION", line2: "AT EVERY", highlight: "SCALE." },
    scene2: { strike1: "NO COMPROMISE.", strike2: "NO LATENCY.", highlight: "SIMPLY PRO." },
    scene3: { metric: "3.2X", metricLabel: "FASTER INFERENCE", punch: "SILICON ARCHITECTURE" },
    scene4: { line1: "ENGINEERED FOR", accent: "PROS.", highlight: "THIS IS HINA.", brand: "@HINA.KEYNOTE" },
    theme: {
      bg: "#050608",
      primary: "#ffffff",
      secondary: "#38bdf8",
      accent: "#a855f7",
      glow: "rgba(56, 189, 248, 0.4)",
    },
  },
];

export function JarvisKineticStudio({ isDark = true, onBack }: { isDark?: boolean; onBack?: () => void }) {
  const [selectedPreset, setSelectedPreset] = useState<Preset>(PRESETS[0]);
  const [activeTab, setActiveTab] = useState<"designer" | "vault">("designer");

  // Topic auto-script prompt
  const [topicPrompt, setTopicPrompt] = useState("");
  const [isGeneratingScript, setIsGeneratingScript] = useState(false);

  // Scene 1: Hook
  const [scene1Line1, setScene1Line1] = useState(PRESETS[0].scene1.line1);
  const [scene1Line2, setScene1Line2] = useState(PRESETS[0].scene1.line2);
  const [scene1Highlight, setScene1Highlight] = useState(PRESETS[0].scene1.highlight);

  // Scene 2: Contrast
  const [scene2Strike1, setScene2Strike1] = useState(PRESETS[0].scene2.strike1);
  const [scene2Strike2, setScene2Strike2] = useState(PRESETS[0].scene2.strike2);
  const [scene2Highlight, setScene2Highlight] = useState(PRESETS[0].scene2.highlight);

  // Scene 3: Climax Metric
  const [scene3Metric, setScene3Metric] = useState(PRESETS[0].scene3.metric);
  const [scene3MetricLabel, setScene3MetricLabel] = useState(PRESETS[0].scene3.metricLabel);
  const [scene3Punch, setScene3Punch] = useState(PRESETS[0].scene3.punch);

  // Scene 4: Outro
  const [scene4Line1, setScene4Line1] = useState(PRESETS[0].scene4.line1);
  const [scene4Accent, setScene4Accent] = useState(PRESETS[0].scene4.accent);
  const [scene4Highlight, setScene4Highlight] = useState(PRESETS[0].scene4.highlight);
  const [scene4Brand, setScene4Brand] = useState(PRESETS[0].scene4.brand);

  const [durationSec, setDurationSec] = useState(14);
  const [playbackKey, setPlaybackKey] = useState(0);

  // Rendering status
  const [isRendering, setIsRendering] = useState(false);
  const [renderProgress, setRenderProgress] = useState("");
  const [latestRenderResult, setLatestRenderResult] = useState<{ mp4_url: string; html_url: string; size_display?: string } | null>(null);

  // Vault Reels
  const [reels, setReels] = useState<ReelItem[]>([]);
  const [loadingReels, setLoadingReels] = useState(false);
  const [selectedVaultVideo, setSelectedVaultVideo] = useState<string | null>(null);

  // Apply a preset
  const applyPreset = (preset: Preset) => {
    setSelectedPreset(preset);
    setScene1Line1(preset.scene1.line1);
    setScene1Line2(preset.scene1.line2);
    setScene1Highlight(preset.scene1.highlight);

    setScene2Strike1(preset.scene2.strike1);
    setScene2Strike2(preset.scene2.strike2);
    setScene2Highlight(preset.scene2.highlight);

    setScene3Metric(preset.scene3.metric);
    setScene3MetricLabel(preset.scene3.metricLabel);
    setScene3Punch(preset.scene3.punch);

    setScene4Line1(preset.scene4.line1);
    setScene4Accent(preset.scene4.accent);
    setScene4Highlight(preset.scene4.highlight);
    setScene4Brand(preset.scene4.brand);

    setPlaybackKey((k) => k + 1);
  };

  // AI Script Generator based on topic
  const handleAutoScript = () => {
    if (!topicPrompt.trim()) return;
    setIsGeneratingScript(true);

    const topic = topicPrompt.trim().toUpperCase();
    const words = topic.split(/\s+/);
    const shortTopic = words.slice(0, 3).join(" ");

    // Smart script generation
    setTimeout(() => {
      setScene1Line1("THE TRUTH");
      setScene1Line2("ABOUT");
      setScene1Highlight(shortTopic || "INNOVATION");

      setScene2Strike1("OLD PARADIGMS.");
      setScene2Strike2("VANITY METRICS.");
      setScene2Highlight("DECIMATED BY ARCHITECTURE.");

      setScene3Metric("99.8%");
      setScene3MetricLabel("EFFICIENCY FACTOR");
      setScene3Punch("NEXT-GEN PERFORMANCE");

      setScene4Line1("WE DO NOT CHASE");
      setScene4Accent("TRENDS.");
      setScene4Highlight(shortTopic || "WE BUILD.");
      setScene4Brand("@HINA // STUDIO");

      setPlaybackKey((k) => k + 1);
      setIsGeneratingScript(false);
    }, 400);
  };

  // Fetch Reels Vault
  const fetchReels = async () => {
    setLoadingReels(true);
    try {
      const resp = await hinaFetch("/v1/reels");
      if (resp.ok) {
        const data = await resp.json();
        setReels(data.reels || []);
      }
    } catch (e) {
      console.error("Failed to load reels vault:", e);
    } finally {
      setLoadingReels(false);
    }
  };

  useEffect(() => {
    fetchReels();
  }, []);

  // Generate self-contained HTML for kinetic composition
  const generateCompositionHtml = (): string => {
    const p = selectedPreset;
    return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=1080, height=1920, initial-scale=1.0">
<title>${p.name} Reel</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@700;900&family=JetBrains+Mono:wght@500;800&family=Inter:wght@800;900&display=swap');
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    width: 1080px; height: 1920px; background: ${p.theme.bg}; color: #ffffff;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    overflow: hidden; position: relative; user-select: none;
  }
  #canvas-bg { position: absolute; inset: 0; width: 1080px; height: 1920px; z-index: 1; pointer-events: none; }
  .vignette { position: absolute; inset: 0; background: radial-gradient(circle at center, transparent 30%, rgba(4, 5, 8, 0.9) 85%); z-index: 2; pointer-events: none; }
  .scanlines { position: absolute; inset: 0; background: linear-gradient(rgba(18, 16, 16, 0) 50%, rgba(0, 0, 0, 0.25) 50%), linear-gradient(90deg, rgba(255, 0, 0, 0.03), rgba(0, 255, 0, 0.01), rgba(0, 0, 255, 0.03)); background-size: 100% 4px, 6px 100%; z-index: 3; pointer-events: none; opacity: 0.7; }
  .progress-bar-container { position: absolute; top: 0; left: 0; width: 100%; height: 8px; background: rgba(255, 255, 255, 0.1); z-index: 50; }
  .progress-bar { height: 100%; width: 0%; background: linear-gradient(90deg, ${p.theme.primary}, ${p.theme.secondary}, ${p.theme.accent}); box-shadow: 0 0 20px ${p.theme.primary}; animation: progressFill ${durationSec}s linear forwards; }
  @keyframes progressFill { 0% { width: 0%; } 100% { width: 100%; } }
  .reticle { position: absolute; width: 30px; height: 30px; border: 2px solid ${p.theme.primary}; opacity: 0.5; z-index: 15; }
  .reticle-tl { top: 40px; left: 40px; border-right: none; border-bottom: none; }
  .reticle-tr { top: 40px; right: 40px; border-left: none; border-bottom: none; }
  .reticle-bl { bottom: 40px; left: 40px; border-right: none; border-top: none; }
  .reticle-br { bottom: 40px; right: 40px; border-left: none; border-top: none; }
  .hud-layer { position: absolute; inset: 0; z-index: 20; pointer-events: none; font-family: 'JetBrains Mono', monospace; font-size: 18px; letter-spacing: 3px; color: rgba(255, 255, 255, 0.5); padding: 60px 50px; display: flex; flex-direction: column; justify-content: space-between; }
  .hud-top { display: flex; justify-content: space-between; align-items: center; }
  .rec-badge { display: flex; align-items: center; gap: 12px; color: #fff; font-weight: 800; }
  .rec-dot { width: 16px; height: 16px; background: #ff2222; border-radius: 50%; box-shadow: 0 0 15px #ff0000; animation: blink 1s infinite alternate; }
  @keyframes blink { 0% { opacity: 0.2; } 100% { opacity: 1; } }
  .hud-bottom { display: flex; justify-content: space-between; align-items: flex-end; border-top: 1px solid rgba(255, 255, 255, 0.1); padding-top: 25px; }
  .stage { position: absolute; inset: 0; z-index: 10; display: flex; justify-content: center; align-items: center; }
  .scene { position: absolute; width: 100%; height: 100%; display: flex; flex-direction: column; justify-content: center; align-items: center; padding: 80px 60px; opacity: 0; pointer-events: none; }
  .scene-1 { animation: s1 3.5s forwards 0.2s; }
  .scene-2 { animation: s2 3.5s forwards 3.7s; }
  .scene-3 { animation: s3 3.5s forwards 7.2s; }
  .scene-4 { animation: s4 3.5s forwards 10.7s; }
  @keyframes s1 { 0% { opacity: 0; transform: scale(0.9); } 8% { opacity: 1; transform: scale(1); } 88% { opacity: 1; } 100% { opacity: 0; transform: scale(1.1) translateY(-30px); } }
  @keyframes s2 { 0% { opacity: 0; transform: scale(0.88); } 8% { opacity: 1; transform: scale(1); } 88% { opacity: 1; } 100% { opacity: 0; transform: scale(1.12) rotate(-1deg); } }
  @keyframes s3 { 0% { opacity: 0; transform: scale(0.92); } 8% { opacity: 1; transform: scale(1); } 88% { opacity: 1; } 100% { opacity: 0; transform: scale(1.15); filter: blur(10px); } }
  @keyframes s4 { 0% { opacity: 0; transform: scale(0.9); } 10% { opacity: 1; transform: scale(1); } 100% { opacity: 1; transform: scale(1); } }
  .tagline { font-family: 'JetBrains Mono', monospace; font-size: 22px; letter-spacing: 10px; text-transform: uppercase; color: ${p.theme.primary}; margin-bottom: 25px; background: rgba(0, 240, 255, 0.1); padding: 10px 24px; border-left: 4px solid ${p.theme.primary}; }
  .huge-title { font-family: 'Inter', sans-serif; font-size: 110px; font-weight: 900; line-height: 0.9; letter-spacing: -6px; text-transform: uppercase; text-align: center; }
  .impact-word { display: inline-block; animation: slam 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275) both; }
  @keyframes slam { 0% { transform: scale(2.2) translateY(-60px); opacity: 0; filter: blur(20px); } 100% { transform: scale(1) translateY(0); opacity: 1; filter: blur(0); } }
  .highlight-box { background: ${p.theme.primary}; color: #000; padding: 14px 40px; display: inline-block; box-shadow: 0 0 60px ${p.theme.primary}; transform: rotate(-1.5deg); margin-top: 25px; }
  .highlight-box-accent { background: ${p.theme.accent}; color: #000; padding: 14px 40px; display: inline-block; box-shadow: 0 0 60px ${p.theme.accent}; margin-top: 25px; }
  .strikethrough { position: relative; display: inline-block; }
  .strikethrough::after { content: ''; position: absolute; left: -5%; top: 50%; width: 110%; height: 12px; background: ${p.theme.secondary}; box-shadow: 0 0 20px ${p.theme.secondary}; transform: rotate(-6deg); animation: strike 0.3s cubic-bezier(0.16, 1, 0.3, 1) forwards 0.4s; transform-origin: left; scale: 0 1; }
  @keyframes strike { to { scale: 1 1; } }
  .metric-card { background: rgba(255, 255, 255, 0.04); border: 2px solid ${p.theme.primary}; border-radius: 20px; padding: 60px 50px; text-align: center; backdrop-filter: blur(20px); box-shadow: 0 0 80px ${p.theme.glow}; width: 90%; margin: 40px 0; }
  .number-huge { font-family: 'Space Grotesk', sans-serif; font-size: 140px; font-weight: 900; color: ${p.theme.accent}; text-shadow: 0 0 40px ${p.theme.accent}; line-height: 1; letter-spacing: -6px; }
  .brand-pill { display: flex; align-items: center; gap: 16px; background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.2); padding: 16px 36px; border-radius: 100px; margin-top: 40px; font-family: 'JetBrains Mono', monospace; font-size: 26px; font-weight: 700; color: #fff; }
  .brand-logo-dot { width: 18px; height: 18px; border-radius: 50%; background: ${p.theme.primary}; box-shadow: 0 0 20px ${p.theme.primary}; }
  .code-waterfall { position: absolute; inset: 0; font-family: 'JetBrains Mono', monospace; font-size: 20px; line-height: 1.6; color: rgba(0, 240, 255, 0.15); white-space: pre; z-index: 2; overflow: hidden; pointer-events: none; transform: perspective(600px) rotateX(15deg); mask-image: linear-gradient(to bottom, rgba(0,0,0,0) 0%, rgba(0,0,0,1) 40%, rgba(0,0,0,0) 90%); }
</style>
</head>
<body>
  <div class="progress-bar-container"><div class="progress-bar"></div></div>
  <div class="reticle reticle-tl"></div><div class="reticle reticle-tr"></div>
  <div class="reticle reticle-bl"></div><div class="reticle reticle-br"></div>
  <div class="scanlines"></div><div class="vignette"></div>
  <canvas id="canvas-bg"></canvas>
  <div class="hud-layer">
    <div class="hud-top">
      <div class="rec-badge"><div class="rec-dot"></div><span>REC ● 4K 60FPS</span></div>
      <div>[ 9:16 JARVIS ]</div>
      <div id="timecode">00:00:00</div>
    </div>
    <div class="hud-bottom">
      <div>HINA JARVIS ENGINE // V8.0</div>
      <div>LATENCY: 0.8MS</div>
      <div>RENDER: 60FPS</div>
    </div>
  </div>
  <div class="code-waterfall">
import torch
import torch.nn as nn

class KineticEngine(nn.Module):
    def __init__(self, fps=60, resolution=(1080, 1920)):
        super().__init__()
        self.stream = SwiGLU(4096, 16384)
        self.render = PlaywrightChromiumH264()
  </div>
  <div class="stage">
    <div class="scene scene-1">
      <div class="tagline">${p.tagline}</div>
      <h1 class="huge-title">
        <span class="impact-word" style="animation-delay: 0.1s;">${scene1Line1}</span><br>
        <span class="impact-word" style="animation-delay: 0.3s; color: rgba(255,255,255,0.7);">${scene1Line2}</span><br>
        <div class="highlight-box">${scene1Highlight}</div>
      </h1>
    </div>
    <div class="scene scene-2">
      <div class="tagline" style="color: ${p.theme.secondary}; border-color: ${p.theme.secondary};">DECONSTRUCTION</div>
      <h1 class="huge-title">
        <span class="strikethrough impact-word" style="animation-delay: 0.1s; color: #888;">${scene2Strike1}</span><br>
        <span class="strikethrough impact-word" style="animation-delay: 0.3s; color: #888;">${scene2Strike2}</span><br>
        <div class="highlight-box-accent impact-word" style="animation-delay: 0.6s;">${scene2Highlight}</div>
      </h1>
    </div>
    <div class="scene scene-3">
      <div class="tagline" style="color: ${p.theme.accent}; border-color: ${p.theme.accent};">OVERDRIVE</div>
      <div class="metric-card">
        <div class="number-huge">${scene3Metric}</div>
        <div style="font-family: 'JetBrains Mono'; font-size: 26px; letter-spacing: 6px; color: #fff; margin-top: 10px;">${scene3MetricLabel}</div>
      </div>
      <h1 class="huge-title" style="font-size: 85px;">${scene3Punch}</h1>
    </div>
    <div class="scene scene-4">
      <div class="tagline">OUTRO</div>
      <h1 class="huge-title" style="font-size: 96px; line-height: 1.05;">
        <span>${scene4Line1}</span><br>
        <span style="color: ${p.theme.secondary};">${scene4Accent}</span><br>
        <div class="highlight-box" style="margin-top: 20px; font-size: 88px;">${scene4Highlight}</div>
      </h1>
      <div class="brand-pill"><div class="brand-logo-dot"></div><span>${scene4Brand}</span></div>
    </div>
  </div>
  <script>
    const canvas = document.getElementById('canvas-bg');
    const ctx = canvas.getContext('2d');
    canvas.width = 1080; canvas.height = 1920;
    let frame = 0;
    const waves = [
      { y: 1920 * 0.75, length: 0.003, amplitude: 80, speed: 0.03, color: '${p.theme.glow}' },
      { y: 1920 * 0.82, length: 0.002, amplitude: 110, speed: 0.02, color: '${p.theme.secondary}22' },
    ];
    function draw() {
      ctx.fillStyle = '${p.theme.bg}'; ctx.fillRect(0, 0, canvas.width, canvas.height);
      waves.forEach(w => {
        ctx.fillStyle = w.color; ctx.beginPath(); ctx.moveTo(0, canvas.height);
        for(let x=0; x<=canvas.width; x+=10) {
          const y = w.y + Math.sin(x * w.length + frame * w.speed) * w.amplitude;
          ctx.lineTo(x, y);
        }
        ctx.lineTo(canvas.width, canvas.height); ctx.closePath(); ctx.fill();
      });
      frame++;
      requestAnimationFrame(draw);
    }
    draw();
  </script>
</body>
</html>`;
  };

  // Render MP4 with local Playwright Chromium + FFmpeg
  const handleRenderMp4 = async () => {
    setIsRendering(true);
    setRenderProgress("1/3 Initializing Playwright Headless 1080x1920 Chromium...");
    setLatestRenderResult(null);

    const htmlContent = generateCompositionHtml();
    const cleanTopic = topicPrompt.trim().replace(/[^A-Za-z0-9_-]+/g, "_").toLowerCase() || selectedPreset.id;
    const reelName = `jarvis_${cleanTopic}_${Date.now()}`;

    try {
      setRenderProgress("2/3 Capturing 1080x1920 30FPS kinetic video frames...");
      const res = await hinaFetch("/v1/reels/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          reel_name: reelName,
          html_content: htmlContent,
          duration: durationSec,
        }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Video rendering failed.");
      }

      setRenderProgress("3/3 Encoding high-bitrate MP4 (H.264 YUV420P)...");
      const data = await res.json();
      setLatestRenderResult({
        ...data,
        size_display: data.size_bytes ? `${(data.size_bytes / (1024 * 1024)).toFixed(1)} MB` : "Rendered",
      });
      fetchReels(); // Refresh vault
    } catch (err: any) {
      alert(`Render error: ${err.message || err}`);
    } finally {
      setIsRendering(false);
      setRenderProgress("");
    }
  };

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        background: "var(--bg-canvas, #000000)",
        color: "var(--text-primary, #ffffff)",
        overflow: "hidden",
        fontFamily: "'Inter', sans-serif",
      }}
    >
      {/* ── Top Navigation / Control Bar (Aligned to HINA Theme) ── */}
      <div
        style={{
          height: 64,
          padding: "0 28px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          borderBottom: "1px solid var(--border-subtle, rgba(255, 255, 255, 0.08))",
          background: "var(--bg-surface, rgba(10, 11, 20, 0.85))",
          backdropFilter: "blur(20px)",
          zIndex: 30,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              title="Return to Chat"
              style={{
                background: "rgba(255, 255, 255, 0.06)",
                border: "1px solid rgba(255, 255, 255, 0.12)",
                color: "var(--text-primary, #fff)",
                padding: "7px 12px",
                borderRadius: 8,
                fontSize: 12,
                fontWeight: 700,
                cursor: "pointer",
                display: "flex",
                alignItems: "center",
                gap: 6,
              }}
            >
              <ArrowLeft size={14} />
              <span>Back to Chat</span>
            </button>
          )}

          <div
            style={{
              width: 34,
              height: 34,
              borderRadius: "50%",
              background: "linear-gradient(135deg, #00f0ff 0%, #a855f7 100%)",
              boxShadow: "0 0 20px rgba(0, 240, 255, 0.5)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <Zap size={18} color="#000" />
          </div>

          <div>
            <div style={{ fontSize: 15, fontWeight: 900, letterSpacing: 1.5, display: "flex", alignItems: "center", gap: 8 }}>
              <span>JARVIS KINETIC STUDIO</span>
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
                PRO 4K
              </span>
            </div>
            <div style={{ fontSize: 11, color: "var(--text-secondary, rgba(255, 255, 255, 0.5))", letterSpacing: 0.5 }}>
              1080x1920 30FPS H.264 Kinetic Typography Engine
            </div>
          </div>
        </div>

        {/* Center Mode Switch */}
        <div
          style={{
            display: "flex",
            background: "rgba(255, 255, 255, 0.05)",
            padding: 4,
            borderRadius: 10,
            border: "1px solid var(--border-subtle, rgba(255, 255, 255, 0.08))",
          }}
        >
          <button
            type="button"
            onClick={() => setActiveTab("designer")}
            style={{
              padding: "7px 20px",
              borderRadius: 8,
              fontSize: 12,
              fontWeight: 800,
              cursor: "pointer",
              border: "none",
              display: "flex",
              alignItems: "center",
              gap: 8,
              background: activeTab === "designer" ? "rgba(0, 240, 255, 0.2)" : "transparent",
              color: activeTab === "designer" ? "#00f0ff" : "rgba(255, 255, 255, 0.6)",
              boxShadow: activeTab === "designer" ? "0 0 12px rgba(0, 240, 255, 0.2)" : "none",
            }}
          >
            <Film size={14} />
            <span>Studio Designer</span>
          </button>
          <button
            type="button"
            onClick={() => { setActiveTab("vault"); fetchReels(); }}
            style={{
              padding: "7px 20px",
              borderRadius: 8,
              fontSize: 12,
              fontWeight: 800,
              cursor: "pointer",
              border: "none",
              display: "flex",
              alignItems: "center",
              gap: 8,
              background: activeTab === "vault" ? "rgba(0, 240, 255, 0.2)" : "transparent",
              color: activeTab === "vault" ? "#00f0ff" : "rgba(255, 255, 255, 0.6)",
              boxShadow: activeTab === "vault" ? "0 0 12px rgba(0, 240, 255, 0.2)" : "none",
            }}
          >
            <FolderOpen size={14} />
            <span>Reels Vault ({reels.length})</span>
          </button>
        </div>

        {/* Telemetry Status */}
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12, color: "#00f0ff", fontWeight: 700 }}>
            <Radio size={14} />
            <span>60 FPS PREVIEW READY</span>
          </div>
        </div>
      </div>

      {/* ── Main Workspace ── */}
      <div style={{ flex: 1, display: "flex", overflow: "hidden" }}>
        
        {/* ── Left Panel: Controls, Presets & Text Editor ── */}
        <div
          style={{
            width: 490,
            borderRight: "1px solid var(--border-subtle, rgba(255, 255, 255, 0.08))",
            display: "flex",
            flexDirection: "column",
            background: "var(--bg-surface, rgba(8, 9, 14, 0.75))",
            overflowY: "auto",
            padding: 24,
            gap: 20,
          }}
        >
          {/* AI Auto-Script Generator */}
          <div
            style={{
              background: "rgba(139, 92, 246, 0.08)",
              border: "1px solid rgba(139, 92, 246, 0.3)",
              borderRadius: 14,
              padding: 16,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#c084fc", fontSize: 12, fontWeight: 900, letterSpacing: 1, marginBottom: 10 }}>
              <Wand2 size={15} />
              <span>AI AUTO-SCRIPT GENERATOR</span>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                type="text"
                placeholder="Topic: e.g. AI is Engineered, Not Magic"
                value={topicPrompt}
                onChange={(e) => setTopicPrompt(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleAutoScript()}
                style={{
                  flex: 1,
                  background: "rgba(0, 0, 0, 0.4)",
                  border: "1px solid rgba(255, 255, 255, 0.12)",
                  borderRadius: 8,
                  padding: "8px 12px",
                  color: "#fff",
                  fontSize: 12,
                }}
              />
              <button
                type="button"
                onClick={handleAutoScript}
                disabled={isGeneratingScript || !topicPrompt.trim()}
                style={{
                  background: "linear-gradient(135deg, #a855f7 0%, #ec4899 100%)",
                  color: "#fff",
                  border: "none",
                  borderRadius: 8,
                  padding: "8px 14px",
                  fontSize: 12,
                  fontWeight: 800,
                  cursor: isGeneratingScript ? "wait" : "pointer",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                }}
              >
                <Sparkles size={13} />
                <span>Auto-Fill</span>
              </button>
            </div>
          </div>

          {/* Preset Selector */}
          <div>
            <div style={{ fontSize: 11, fontWeight: 900, letterSpacing: 2, color: "#00f0ff", marginBottom: 10 }}>
              CINEMATIC VISUAL PRESETS
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              {PRESETS.map((p) => {
                const isSelected = selectedPreset.id === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => applyPreset(p)}
                    style={{
                      background: isSelected ? "rgba(0, 240, 255, 0.12)" : "rgba(255, 255, 255, 0.03)",
                      border: `1px solid ${isSelected ? "#00f0ff" : "rgba(255, 255, 255, 0.08)"}`,
                      borderRadius: 10,
                      padding: "12px 14px",
                      textAlign: "left",
                      cursor: "pointer",
                      transition: "all 0.2s",
                      boxShadow: isSelected ? "0 0 16px rgba(0, 240, 255, 0.2)" : "none",
                    }}
                  >
                    <div style={{ fontSize: 13, fontWeight: 800, color: isSelected ? "#00f0ff" : "#fff" }}>
                      {p.name}
                    </div>
                    <div style={{ fontSize: 10, color: "rgba(255, 255, 255, 0.4)", marginTop: 4 }}>
                      {p.subtitle}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Storyboard 4-Scene Controls */}
          <div style={{ background: "rgba(255, 255, 255, 0.02)", border: "1px solid var(--border-subtle, rgba(255, 255, 255, 0.08))", borderRadius: 14, padding: 18 }}>
            <div style={{ fontSize: 11, fontWeight: 900, letterSpacing: 2, color: "#ccff00", marginBottom: 14, display: "flex", justifyContent: "space-between" }}>
              <span>4-SCENE STORYBOARD CONTROLS</span>
              <span style={{ color: "rgba(255, 255, 255, 0.4)" }}>LIVE BINDING</span>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              {/* Scene 1 */}
              <div>
                <label style={{ fontSize: 11, color: "rgba(255, 255, 255, 0.6)", display: "block", marginBottom: 6, fontWeight: 700 }}>
                  SCENE 1: THE HOOK
                </label>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 6 }}>
                  <input
                    type="text"
                    value={scene1Line1}
                    onChange={(e) => { setScene1Line1(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="Line 1"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "6px 10px", color: "#fff", fontSize: 12 }}
                  />
                  <input
                    type="text"
                    value={scene1Line2}
                    onChange={(e) => { setScene1Line2(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="Line 2"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "6px 10px", color: "#fff", fontSize: 12 }}
                  />
                </div>
                <input
                  type="text"
                  value={scene1Highlight}
                  onChange={(e) => { setScene1Highlight(e.target.value); setPlaybackKey((k) => k + 1); }}
                  placeholder="Neon Highlight Word"
                  style={{ width: "100%", background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(0, 240, 255, 0.4)", borderRadius: 6, padding: "7px 12px", color: "#00f0ff", fontWeight: 800, fontSize: 12 }}
                />
              </div>

              {/* Scene 2 */}
              <div>
                <label style={{ fontSize: 11, color: "rgba(255, 255, 255, 0.6)", display: "block", marginBottom: 6, fontWeight: 700 }}>
                  SCENE 2: CONTRAST / DECONSTRUCTION
                </label>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 6 }}>
                  <input
                    type="text"
                    value={scene2Strike1}
                    onChange={(e) => { setScene2Strike1(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="Strike 1"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "6px 10px", color: "#888", fontSize: 12 }}
                  />
                  <input
                    type="text"
                    value={scene2Strike2}
                    onChange={(e) => { setScene2Strike2(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="Strike 2"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "6px 10px", color: "#888", fontSize: 12 }}
                  />
                </div>
                <input
                  type="text"
                  value={scene2Highlight}
                  onChange={(e) => { setScene2Highlight(e.target.value); setPlaybackKey((k) => k + 1); }}
                  placeholder="Contrast statement"
                  style={{ width: "100%", background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(204, 255, 0, 0.4)", borderRadius: 6, padding: "7px 12px", color: "#ccff00", fontWeight: 800, fontSize: 12 }}
                />
              </div>

              {/* Scene 3 */}
              <div>
                <label style={{ fontSize: 11, color: "rgba(255, 255, 255, 0.6)", display: "block", marginBottom: 6, fontWeight: 700 }}>
                  SCENE 3: OVERDRIVE CLIMAX METRIC
                </label>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 2fr", gap: 6, marginBottom: 6 }}>
                  <input
                    type="text"
                    value={scene3Metric}
                    onChange={(e) => { setScene3Metric(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="175B"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 0, 85, 0.4)", borderRadius: 6, padding: "6px 10px", color: "#ff0055", fontWeight: 900, fontSize: 13 }}
                  />
                  <input
                    type="text"
                    value={scene3MetricLabel}
                    onChange={(e) => { setScene3MetricLabel(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="Metric Label"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "6px 10px", color: "#fff", fontSize: 12 }}
                  />
                </div>
                <input
                  type="text"
                  value={scene3Punch}
                  onChange={(e) => { setScene3Punch(e.target.value); setPlaybackKey((k) => k + 1); }}
                  placeholder="Climax Punchline"
                  style={{ width: "100%", background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "7px 12px", color: "#fff", fontWeight: 700, fontSize: 12 }}
                />
              </div>

              {/* Scene 4 */}
              <div>
                <label style={{ fontSize: 11, color: "rgba(255, 255, 255, 0.6)", display: "block", marginBottom: 6, fontWeight: 700 }}>
                  SCENE 4: PUNCHLINE & OUTRO
                </label>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 6 }}>
                  <input
                    type="text"
                    value={scene4Line1}
                    onChange={(e) => { setScene4Line1(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="Outro Line 1"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "6px 10px", color: "#fff", fontSize: 12 }}
                  />
                  <input
                    type="text"
                    value={scene4Accent}
                    onChange={(e) => { setScene4Accent(e.target.value); setPlaybackKey((k) => k + 1); }}
                    placeholder="Accent word"
                    style={{ background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 0, 85, 0.4)", borderRadius: 6, padding: "6px 10px", color: "#ff0055", fontSize: 12 }}
                  />
                </div>
                <input
                  type="text"
                  value={scene4Highlight}
                  onChange={(e) => { setScene4Highlight(e.target.value); setPlaybackKey((k) => k + 1); }}
                  placeholder="Final Highlight Statement"
                  style={{ width: "100%", background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(0, 240, 255, 0.4)", borderRadius: 6, padding: "7px 12px", color: "#00f0ff", fontWeight: 800, fontSize: 12, marginBottom: 6 }}
                />
                <input
                  type="text"
                  value={scene4Brand}
                  onChange={(e) => { setScene4Brand(e.target.value); setPlaybackKey((k) => k + 1); }}
                  placeholder="Brand: @handle"
                  style={{ width: "100%", background: "rgba(0, 0, 0, 0.5)", border: "1px solid rgba(255, 255, 255, 0.1)", borderRadius: 6, padding: "6px 10px", color: "rgba(255, 255, 255, 0.6)", fontSize: 11, fontFamily: "monospace" }}
                />
              </div>
            </div>
          </div>

          {/* Render Action Button */}
          <div style={{ marginTop: "auto" }}>
            <button
              type="button"
              onClick={handleRenderMp4}
              disabled={isRendering}
              style={{
                width: "100%",
                padding: "16px",
                background: isRendering ? "rgba(0, 240, 255, 0.3)" : "linear-gradient(90deg, #00f0ff 0%, #0077ff 100%)",
                border: "none",
                borderRadius: 12,
                color: "#000",
                fontWeight: 900,
                fontSize: 13,
                letterSpacing: 2,
                cursor: isRendering ? "wait" : "pointer",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 10,
                boxShadow: isRendering ? "none" : "0 4px 30px rgba(0, 240, 255, 0.4)",
              }}
            >
              <Zap size={18} />
              <span>{isRendering ? "RENDER IN PROGRESS..." : "⚡ RENDER 1080x1920 MP4"}</span>
            </button>

            {isRendering && (
              <div style={{ marginTop: 12, fontSize: 11, color: "#00f0ff", textAlign: "center", fontFamily: "monospace" }}>
                {renderProgress}
              </div>
            )}

            {latestRenderResult && (
              <div
                style={{
                  marginTop: 14,
                  padding: 14,
                  background: "rgba(0, 240, 255, 0.08)",
                  border: "1px solid #00f0ff",
                  borderRadius: 12,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <div>
                  <div style={{ fontSize: 13, fontWeight: 800, color: "#fff" }}>
                    MP4 Render Complete!
                  </div>
                  <div style={{ fontSize: 11, color: "rgba(255, 255, 255, 0.5)", marginTop: 2 }}>
                    1080x1920 30FPS • {latestRenderResult.size_display || "Ready"}
                  </div>
                </div>
                <a
                  href={withTokenUrl(latestRenderResult.mp4_url)}
                  download
                  style={{
                    background: "#00f0ff",
                    color: "#000",
                    padding: "8px 14px",
                    borderRadius: 8,
                    fontSize: 12,
                    fontWeight: 800,
                    textDecoration: "none",
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                  }}
                >
                  <Download size={13} />
                  <span>Download MP4</span>
                </a>
              </div>
            )}
          </div>
        </div>

        {/* ── Center/Right: Live 9:16 Vertical HUD Preview & Player ── */}
        <div
          style={{
            flex: 1,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            background: "radial-gradient(circle at center, rgba(15, 23, 42, 0.6) 0%, rgba(5, 5, 8, 0.95) 80%)",
            position: "relative",
            overflow: "hidden",
            padding: 30,
          }}
        >
          {activeTab === "designer" ? (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", height: "100%", justifyContent: "center" }}>
              
              {/* Playback Controls Header */}
              <div style={{ display: "flex", alignItems: "center", gap: 16, marginBottom: 16 }}>
                <button
                  type="button"
                  onClick={() => setPlaybackKey((k) => k + 1)}
                  style={{
                    background: "rgba(255, 255, 255, 0.08)",
                    border: "1px solid rgba(255, 255, 255, 0.15)",
                    color: "#fff",
                    padding: "7px 18px",
                    borderRadius: 8,
                    fontSize: 12,
                    fontWeight: 700,
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                  }}
                >
                  <RotateCcw size={14} />
                  <span>Restart Animation</span>
                </button>

                <div style={{ fontSize: 12, color: "rgba(255, 255, 255, 0.5)", fontFamily: "monospace" }}>
                  RATIO: 9:16 VERTICAL (1080x1920)
                </div>
              </div>

              {/* Mobile Phone Mockup Viewport */}
              <div
                style={{
                  width: 360,
                  height: 640,
                  borderRadius: 24,
                  border: "2px solid rgba(0, 240, 255, 0.4)",
                  boxShadow: "0 0 60px rgba(0, 240, 255, 0.2), inset 0 0 30px rgba(0, 0, 0, 0.8)",
                  overflow: "hidden",
                  position: "relative",
                  background: "#000",
                }}
              >
                <iframe
                  key={playbackKey}
                  srcDoc={generateCompositionHtml()}
                  title="Live Kinetic Reel Preview"
                  style={{
                    width: 1080,
                    height: 1920,
                    border: "none",
                    transform: "scale(0.3333)", // Scale 1080x1920 down to 360x640
                    transformOrigin: "top left",
                    pointerEvents: "none",
                  }}
                />
              </div>

              <div style={{ marginTop: 14, fontSize: 11, color: "rgba(255, 255, 255, 0.4)", letterSpacing: 1 }}>
                REALTIME 60FPS WEBGPU / CSS TIMELINE HARNESS
              </div>
            </div>
          ) : (
            /* ── Reels Vault View ── */
            <div style={{ width: "100%", maxWidth: 900, height: "100%", overflowY: "auto", padding: 24 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 20 }}>
                <div style={{ fontSize: 18, fontWeight: 900, letterSpacing: 1.5, color: "#00f0ff" }}>
                  RENDERED REELS VAULT
                </div>
                <button
                  type="button"
                  onClick={fetchReels}
                  style={{
                    background: "rgba(255, 255, 255, 0.08)",
                    border: "1px solid rgba(255, 255, 255, 0.12)",
                    color: "#fff",
                    padding: "6px 14px",
                    borderRadius: 8,
                    fontSize: 12,
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                  }}
                >
                  <RefreshCw size={13} />
                  <span>Refresh</span>
                </button>
              </div>

              {loadingReels ? (
                <div style={{ color: "rgba(255, 255, 255, 0.5)", fontSize: 13 }}>Scanning output/reels...</div>
              ) : reels.length === 0 ? (
                <div style={{ color: "rgba(255, 255, 255, 0.4)", fontSize: 13 }}>No rendered reels found yet.</div>
              ) : (
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
                  {reels.map((reel) => (
                    <div
                      key={reel.filename}
                      style={{
                        background: "rgba(255, 255, 255, 0.03)",
                        border: "1px solid rgba(255, 255, 255, 0.08)",
                        borderRadius: 14,
                        padding: 16,
                        display: "flex",
                        flexDirection: "column",
                        gap: 12,
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                        <div>
                          <div style={{ fontSize: 14, fontWeight: 800, color: "#fff" }}>
                            {reel.name}
                          </div>
                          <div style={{ fontSize: 11, color: "rgba(255, 255, 255, 0.4)", marginTop: 4 }}>
                            {reel.type.toUpperCase()} • {reel.size_display}
                          </div>
                        </div>
                        <span
                          style={{
                            fontSize: 10,
                            padding: "2px 8px",
                            borderRadius: 6,
                            background: reel.type === "video" ? "rgba(0, 240, 255, 0.2)" : "rgba(204, 255, 0, 0.2)",
                            color: reel.type === "video" ? "#00f0ff" : "#ccff00",
                            fontWeight: 800,
                          }}
                        >
                          {reel.type}
                        </span>
                      </div>

                      {/* Inline Video Player in Vault if video */}
                      {reel.type === "video" && (
                        <div
                          style={{
                            width: "100%",
                            height: 200,
                            borderRadius: 10,
                            overflow: "hidden",
                            background: "#000",
                          }}
                        >
                          <video
                            src={withTokenUrl(reel.url)}
                            controls
                            playsInline
                            style={{ width: "100%", height: "100%", objectFit: "cover" }}
                          />
                        </div>
                      )}

                      <div style={{ display: "flex", gap: 10, marginTop: "auto" }}>
                        <a
                          href={withTokenUrl(reel.url)}
                          target="_blank"
                          rel="noreferrer"
                          style={{
                            flex: 1,
                            background: "rgba(255, 255, 255, 0.08)",
                            color: "#fff",
                            padding: "8px",
                            borderRadius: 8,
                            textAlign: "center",
                            fontSize: 12,
                            fontWeight: 700,
                            textDecoration: "none",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            gap: 6,
                          }}
                        >
                          <Play size={12} />
                          <span>View</span>
                        </a>
                        <a
                          href={reel.url}
                          download
                          style={{
                            background: "#00f0ff",
                            color: "#000",
                            padding: "8px 14px",
                            borderRadius: 8,
                            fontSize: 12,
                            fontWeight: 800,
                            textDecoration: "none",
                            display: "flex",
                            alignItems: "center",
                            gap: 6,
                          }}
                        >
                          <Download size={12} />
                          <span>Save</span>
                        </a>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

      </div>
    </div>
  );
}
