"""JARVIS Kinetic Reel Tool: Renders 1080x1920 30FPS H.264 kinetic typography reels.

Fully self-contained: produces Claude Keynote / Higgsfield Liquid / Cyberpunk Redline
style reels directly in the background using Playwright headless Chromium and FFmpeg.
"""
from __future__ import annotations

import asyncio
import logging
import re
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .registry import ToolDefinition, registry

logger = logging.getLogger("hinaa.tools.kinetic_reel")

PRESET_CONFIGS: dict[str, dict[str, Any]] = {
    "claude-keynote": {
        "name": "Claude Keynote",
        "tagline": "PROTOCOL // 01",
        "hook_line1": "EVERYONE",
        "hook_line2": "THINKS IT'S",
        "hook_highlight": "MAGIC.",
        "contrast_strike1": "NO SPELLS.",
        "contrast_strike2": "NO MIRACLES.",
        "contrast_highlight": "JUST PURE MATH.",
        "climax_metric": "175B",
        "climax_label": "WEIGHT TENSORS",
        "climax_punch": "FIRING IN SYNC",
        "outro_line1": "AI IS NOT",
        "outro_accent": "MAGIC.",
        "outro_highlight": "IT'S ENGINEERED.",
        "outro_brand": "@CLAUDE // KEYNOTE",
        "bg": "#06050b",
        "primary": "#00f0ff",
        "secondary": "#ff0055",
        "accent": "#ccff00",
        "glow": "rgba(0, 240, 255, 0.4)",
    },
    "higgsfield-liquid": {
        "name": "Higgsfield Liquid Mesh",
        "tagline": "HIGGSFIELD // LIQUID",
        "hook_line1": "THE LIQUID",
        "hook_line2": "STATE OF",
        "hook_highlight": "THOUGHT.",
        "contrast_strike1": "STATIC CODE.",
        "contrast_strike2": "RIGID LOGIC.",
        "contrast_highlight": "ORGANIC INTELLIGENCE.",
        "climax_metric": "8.4K",
        "climax_label": "VECTOR FLUIDS",
        "climax_punch": "CONTINUOUS FLOW",
        "outro_line1": "COMPUTATION IS",
        "outro_accent": "FLUID.",
        "outro_highlight": "THE FUTURE POURS.",
        "outro_brand": "@HIGGSFIELD.AI",
        "bg": "#040810",
        "primary": "#00e5ff",
        "secondary": "#7928ca",
        "accent": "#00dfd8",
        "glow": "rgba(0, 229, 255, 0.5)",
    },
    "cyber-redline": {
        "name": "Cyberpunk Redline",
        "tagline": "CYBER // REDLINE",
        "hook_line1": "SYSTEM",
        "hook_line2": "BREACH AT",
        "hook_highlight": "00:00:01",
        "contrast_strike1": "FIREWALLS.",
        "contrast_strike2": "PASSWORDS.",
        "contrast_highlight": "DECIMATED BY CODE.",
        "climax_metric": "0.2MS",
        "climax_label": "LATENCY WINDOW",
        "climax_punch": "ROOT PRIVILEGE",
        "outro_line1": "WE DO NOT ASK",
        "outro_accent": "PERMISSION.",
        "outro_highlight": "WE EXECUTE.",
        "outro_brand": "@REDLINE.ROOT",
        "bg": "#080205",
        "primary": "#ff0044",
        "secondary": "#00ffff",
        "accent": "#ffea00",
        "glow": "rgba(255, 0, 68, 0.5)",
    },
    "tokyo-sakuga": {
        "name": "Tokyo Sakuga Anime",
        "tagline": "SAKUGA // CUT 04",
        "hook_line1": "BEFORE THE",
        "hook_line2": "BLADE EVEN",
        "hook_highlight": "STRIKES.",
        "contrast_strike1": "THE SOUND.",
        "contrast_strike2": "THE THUNDER.",
        "contrast_highlight": "CUT THROUGH AIR.",
        "climax_metric": "24FPS",
        "climax_label": "GENGA PRECISION",
        "climax_punch": "INSTANT CUT",
        "outro_line1": "THE INK DRIES",
        "outro_accent": "SILENT.",
        "outro_highlight": "ONE FRAME VICTORY.",
        "outro_brand": "@SAKUGA.GENGA",
        "bg": "#0c0a14",
        "primary": "#ff3b3b",
        "secondary": "#d5e2ff",
        "accent": "#f0c36a",
        "glow": "rgba(255, 59, 59, 0.5)",
    },
    "brutalist-swiss": {
        "name": "Brutalist Swiss International",
        "tagline": "GRID // TYPOGRAPHIE",
        "hook_line1": "SIMPLICITY",
        "hook_line2": "IS ABSOLUTE",
        "hook_highlight": "STRUCTURE.",
        "contrast_strike1": "ORNAMENT.",
        "contrast_strike2": "DECORATION.",
        "contrast_highlight": "PURE FUNCTION.",
        "climax_metric": "100%",
        "climax_label": "GRID ALIGNMENT",
        "climax_punch": "MAXIMAL CONTRAST",
        "outro_line1": "FORM FOLLOWS",
        "outro_accent": "SYSTEM.",
        "outro_highlight": "DESIGN REVOLUTION.",
        "outro_brand": "@SWISS.TYPO",
        "bg": "#f5f5f5",
        "primary": "#000000",
        "secondary": "#ff3b00",
        "accent": "#000000",
        "glow": "rgba(0, 0, 0, 0.2)",
    },
    "neon-monolith": {
        "name": "Neon Monolith",
        "tagline": "CYBER // MONOLITH",
        "hook_line1": "RISING ABOVE",
        "hook_line2": "THE CITY",
        "hook_highlight": "IMMORTAL.",
        "contrast_strike1": "SHADOWS.",
        "contrast_strike2": "SILENCE.",
        "contrast_highlight": "BLINDING LIGHT.",
        "climax_metric": "10M",
        "climax_label": "LUMENS FLUX",
        "climax_punch": "OVERCHARGE",
        "outro_line1": "THE SKY IS",
        "outro_accent": "BURNING.",
        "outro_highlight": "NEON ASCENSION.",
        "outro_brand": "@MONOLITH.NEON",
        "bg": "#050508",
        "primary": "#00ffcc",
        "secondary": "#ff007f",
        "accent": "#7928ca",
        "glow": "rgba(0, 255, 204, 0.5)",
    },
    "quantum-void": {
        "name": "Quantum Void",
        "tagline": "SUBATOMIC // ZERO",
        "hook_line1": "BEYOND THE",
        "hook_line2": "EVENT",
        "hook_highlight": "HORIZON.",
        "contrast_strike1": "CLASSICAL.",
        "contrast_strike2": "PREDICTABLE.",
        "contrast_highlight": "SUPERPOSITION.",
        "climax_metric": "10^-35M",
        "climax_label": "PLANCK SCALE",
        "climax_punch": "WAVE COLLAPSE",
        "outro_line1": "NOTHING IS",
        "outro_accent": "FIXED.",
        "outro_highlight": "PROBABILITY REALIZED.",
        "outro_brand": "@QUANTUM.VOID",
        "bg": "#020205",
        "primary": "#9d4edd",
        "secondary": "#e0aaff",
        "accent": "#3c096c",
        "glow": "rgba(157, 78, 221, 0.5)",
    },
    "hyper-grid": {
        "name": "Hyper Grid Matrix",
        "tagline": "SYNTHWAVE // VECTOR",
        "hook_line1": "ACCELERATING",
        "hook_line2": "ACROSS THE",
        "hook_highlight": "HORIZON.",
        "contrast_strike1": "SPEED LIMITS.",
        "contrast_strike2": "ANALOG BOUNDS.",
        "contrast_highlight": "HYPERDRIVE.",
        "climax_metric": "299,792",
        "climax_label": "KM/S SPEED",
        "climax_punch": "WARP FACTOR 9",
        "outro_line1": "PAST THE",
        "outro_accent": "SUNSET.",
        "outro_highlight": "INFINITE RUNWAY.",
        "outro_brand": "@HYPER.GRID",
        "bg": "#0b001a",
        "primary": "#ff71ce",
        "secondary": "#01cdfe",
        "accent": "#05ffa1",
        "glow": "rgba(255, 113, 206, 0.5)",
    },
    "velvet-noir": {
        "name": "Velvet Noir Cinema",
        "tagline": "35MM // SHADOWS",
        "hook_line1": "EVERY TRUTH",
        "hook_line2": "LIVES IN",
        "hook_highlight": "SHADOW.",
        "contrast_strike1": "ALIBIS.",
        "contrast_strike2": "DECEPTIONS.",
        "contrast_highlight": "THE HARD EVIDENCE.",
        "climax_metric": "2.39:1",
        "climax_label": "ANAMORPHIC RATIO",
        "climax_punch": "FINAL CUT",
        "outro_line1": "THE CASE IS",
        "outro_accent": "CLOSED.",
        "outro_highlight": "DARK CITY FALLS.",
        "outro_brand": "@VELVET.NOIR",
        "bg": "#0a0a0c",
        "primary": "#d4af37",
        "secondary": "#c0c0c0",
        "accent": "#e5e5e5",
        "glow": "rgba(212, 175, 55, 0.4)",
    },
    "acid-gradient": {
        "name": "Acid Gradient Rave",
        "tagline": "ACID // SPECTRUM",
        "hook_line1": "DETONATE",
        "hook_line2": "THE VISUAL",
        "hook_highlight": "SPECTRUM.",
        "contrast_strike1": "GRAYSCALE.",
        "contrast_strike2": "DULL MONOTONE.",
        "contrast_highlight": "CHROMATICITY.",
        "climax_metric": "32-BIT",
        "climax_label": "FLOAT COLOR",
        "climax_punch": "BLINDING SPECTRUM",
        "outro_line1": "THE BEAT",
        "outro_accent": "DROPS.",
        "outro_highlight": "SYNTHETIC NIRVANA.",
        "outro_brand": "@ACID.RAVE",
        "bg": "#0d0221",
        "primary": "#00f5d4",
        "secondary": "#f72585",
        "accent": "#7209b7",
        "glow": "rgba(0, 245, 212, 0.6)",
    },
    "retro-terminal": {
        "name": "Retro Green Terminal",
        "tagline": "VT100 // TTY1",
        "hook_line1": "INITIALIZING",
        "hook_line2": "MAINFRAME",
        "hook_highlight": "DAEMON.",
        "contrast_strike1": "GUI OVERHEAD.",
        "contrast_strike2": "BLOATED LAYERS.",
        "contrast_highlight": "RAW POSIX SHELL.",
        "climax_metric": "9600",
        "climax_label": "BAUD SERIAL",
        "climax_punch": "BUFFER FLUSHED",
        "outro_line1": "PROCESS EXITED",
        "outro_accent": "CODE 0.",
        "outro_highlight": "SYSTEM STABLE.",
        "outro_brand": "@VT100.TTY",
        "bg": "#031105",
        "primary": "#00ff41",
        "secondary": "#008f11",
        "accent": "#003b00",
        "glow": "rgba(0, 255, 65, 0.6)",
    },
    "solar-flare": {
        "name": "Solar Flare",
        "tagline": "STELLAR // CORONA",
        "hook_line1": "THERMONUCLEAR",
        "hook_line2": "IGNITION AT",
        "hook_highlight": "THE CORE.",
        "contrast_strike1": "COLD EMBERS.",
        "contrast_strike2": "DORMANT DUST.",
        "contrast_highlight": "STELLAR FUSION.",
        "climax_metric": "15M C",
        "climax_label": "CORE TEMPERATURE",
        "climax_punch": "CORONAL MASS EJECTION",
        "outro_line1": "THE STAR",
        "outro_accent": "AWAKENS.",
        "outro_highlight": "SUPERNOVA DAWN.",
        "outro_brand": "@SOLAR.STELLAR",
        "bg": "#0f0501",
        "primary": "#ff6b35",
        "secondary": "#f7c59f",
        "accent": "#efefd0",
        "glow": "rgba(255, 107, 53, 0.6)",
    },
    "cobalt-matrix": {
        "name": "Cobalt Matrix",
        "tagline": "COBALT // SECURE",
        "hook_line1": "DECENTRALIZED",
        "hook_line2": "CONSENSUS",
        "hook_highlight": "VERIFIED.",
        "contrast_strike1": "CENTRAL POINTS.",
        "contrast_strike2": "SINGLE FAILURES.",
        "contrast_highlight": "CONSENSUS LOCK.",
        "climax_metric": "500K",
        "climax_label": "TPS THROUGHPUT",
        "climax_punch": "ZERO KNOWLEDGE",
        "outro_line1": "VERIFIED ON",
        "outro_accent": "CHAIN.",
        "outro_highlight": "IMMUTABLE LEDGER.",
        "outro_brand": "@COBALT.CHAIN",
        "bg": "#020b14",
        "primary": "#0066ff",
        "secondary": "#00c3ff",
        "accent": "#ffffff",
        "glow": "rgba(0, 102, 255, 0.5)",
    },
    "titanium-apex": {
        "name": "Titanium Apex Minimal",
        "tagline": "AEROSPACE // GRADE",
        "hook_line1": "ENGINEERED",
        "hook_line2": "TO THE",
        "hook_highlight": "MICRON.",
        "contrast_strike1": "COMPROMISES.",
        "contrast_strike2": "DEFECTS.",
        "contrast_highlight": "TOLERANCE ZERO.",
        "climax_metric": "0.001MM",
        "climax_label": "CNC TOLERANCE",
        "climax_punch": "AEROSPACE GRADE",
        "outro_line1": "PERFECTION IS",
        "outro_accent": "STANDARD.",
        "outro_highlight": "TITANIUM BUILT.",
        "outro_brand": "@TITANIUM.APEX",
        "bg": "#0d0e11",
        "primary": "#e2e8f0",
        "secondary": "#94a3b8",
        "accent": "#38bdf8",
        "glow": "rgba(226, 232, 240, 0.4)",
    },
    "starlight-horizon": {
        "name": "Starlight Horizon",
        "tagline": "DEEP SPACE // ODYSSEY",
        "hook_line1": "VOYAGING INTO",
        "hook_line2": "THE UNCHARTED",
        "hook_highlight": "NEBULA.",
        "contrast_strike1": "GRAVITY WELLS.",
        "contrast_strike2": "BOUNDARIES.",
        "contrast_highlight": "INTERSTELLAR.",
        "climax_metric": "4.2 LY",
        "climax_label": "ALPHA CENTAURI",
        "climax_punch": "FIRST CONTACT",
        "outro_line1": "AMONG THE",
        "outro_accent": "STARS.",
        "outro_highlight": "HUMANITY PERSISTS.",
        "outro_brand": "@STARLIGHT.VOYAGER",
        "bg": "#05060f",
        "primary": "#818cf8",
        "secondary": "#c084fc",
        "accent": "#f472b6",
        "glow": "rgba(129, 140, 248, 0.5)",
    },
}


def build_kinetic_reel_html(
    preset_key: str,
    topic: str,
    hook_highlight: str | None = None,
    contrast_highlight: str | None = None,
    climax_metric: str | None = None,
    climax_punch: str | None = None,
    outro_highlight: str | None = None,
    duration_sec: int = 14,
) -> str:
    """Generate self-contained 1080x1920 HTML5 kinetic typography composition."""
    preset = PRESET_CONFIGS.get(preset_key, PRESET_CONFIGS["claude-keynote"])

    # Adapt copy if custom topic is given
    h_high = hook_highlight or (topic.upper() if len(topic) < 18 else preset["hook_highlight"])
    c_high = contrast_highlight or preset["contrast_highlight"]
    m_val = climax_metric or preset["climax_metric"]
    m_punch = climax_punch or preset["climax_punch"]
    o_high = outro_highlight or (topic.upper() if len(topic) < 22 else preset["outro_highlight"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=1080, height=1920, initial-scale=1.0">
<title>{preset['name']} - {topic}</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@700;900&family=JetBrains+Mono:wght@500;800&family=Inter:wght@800;900&display=swap');
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    width: 1080px; height: 1920px; background: {preset['bg']}; color: #ffffff;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    overflow: hidden; position: relative; user-select: none;
  }}
  #canvas-bg {{ position: absolute; inset: 0; width: 1080px; height: 1920px; z-index: 1; pointer-events: none; }}
  .vignette {{ position: absolute; inset: 0; background: radial-gradient(circle at center, transparent 30%, rgba(4, 5, 8, 0.9) 85%); z-index: 2; pointer-events: none; }}
  .scanlines {{ position: absolute; inset: 0; background: linear-gradient(rgba(18, 16, 16, 0) 50%, rgba(0, 0, 0, 0.25) 50%), linear-gradient(90deg, rgba(255, 0, 0, 0.03), rgba(0, 255, 0, 0.01), rgba(0, 0, 255, 0.03)); background-size: 100% 4px, 6px 100%; z-index: 3; pointer-events: none; opacity: 0.7; }}
  .progress-bar-container {{ position: absolute; top: 0; left: 0; width: 100%; height: 8px; background: rgba(255, 255, 255, 0.1); z-index: 50; }}
  .progress-bar {{ height: 100%; width: 0%; background: linear-gradient(90deg, {preset['primary']}, {preset['secondary']}, {preset['accent']}); box-shadow: 0 0 20px {preset['primary']}; animation: progressFill {duration_sec}s linear forwards; }}
  @keyframes progressFill {{ 0% {{ width: 0%; }} 100% {{ width: 100%; }} }}
  .reticle {{ position: absolute; width: 30px; height: 30px; border: 2px solid {preset['primary']}; opacity: 0.5; z-index: 15; }}
  .reticle-tl {{ top: 40px; left: 40px; border-right: none; border-bottom: none; }}
  .reticle-tr {{ top: 40px; right: 40px; border-left: none; border-bottom: none; }}
  .reticle-bl {{ bottom: 40px; left: 40px; border-right: none; border-top: none; }}
  .reticle-br {{ bottom: 40px; right: 40px; border-left: none; border-top: none; }}
  .hud-layer {{ position: absolute; inset: 0; z-index: 20; pointer-events: none; font-family: 'JetBrains Mono', monospace; font-size: 18px; letter-spacing: 3px; color: rgba(255, 255, 255, 0.5); padding: 60px 50px; display: flex; flex-direction: column; justify-content: space-between; }}
  .hud-top {{ display: flex; justify-content: space-between; align-items: center; }}
  .rec-badge {{ display: flex; align-items: center; gap: 12px; color: #fff; font-weight: 800; }}
  .rec-dot {{ width: 16px; height: 16px; background: #ff2222; border-radius: 50%; box-shadow: 0 0 15px #ff0000; animation: blink 1s infinite alternate; }}
  @keyframes blink {{ 0% {{ opacity: 0.2; }} 100% {{ opacity: 1; }} }}
  .hud-bottom {{ display: flex; justify-content: space-between; align-items: flex-end; border-top: 1px solid rgba(255, 255, 255, 0.1); padding-top: 25px; }}
  .stage {{ position: absolute; inset: 0; z-index: 10; display: flex; justify-content: center; align-items: center; }}
  .scene {{ position: absolute; width: 100%; height: 100%; display: flex; flex-direction: column; justify-content: center; align-items: center; padding: 80px 60px; opacity: 0; pointer-events: none; }}
  .scene-1 {{ animation: s1 3.5s forwards 0.2s; }}
  .scene-2 {{ animation: s2 3.5s forwards 3.7s; }}
  .scene-3 {{ animation: s3 3.5s forwards 7.2s; }}
  .scene-4 {{ animation: s4 3.5s forwards 10.7s; }}
  @keyframes s1 {{ 0% {{ opacity: 0; transform: scale(0.9); }} 8% {{ opacity: 1; transform: scale(1); }} 88% {{ opacity: 1; }} 100% {{ opacity: 0; transform: scale(1.1) translateY(-30px); }} }}
  @keyframes s2 {{ 0% {{ opacity: 0; transform: scale(0.88); }} 8% {{ opacity: 1; transform: scale(1); }} 88% {{ opacity: 1; }} 100% {{ opacity: 0; transform: scale(1.12) rotate(-1deg); }} }}
  @keyframes s3 {{ 0% {{ opacity: 0; transform: scale(0.92); }} 8% {{ opacity: 1; transform: scale(1); }} 88% {{ opacity: 1; }} 100% {{ opacity: 0; transform: scale(1.15); filter: blur(10px); }} }}
  @keyframes s4 {{ 0% {{ opacity: 0; transform: scale(0.9); }} 10% {{ opacity: 1; transform: scale(1); }} 100% {{ opacity: 1; transform: scale(1); }} }}
  .tagline {{ font-family: 'JetBrains Mono', monospace; font-size: 22px; letter-spacing: 10px; text-transform: uppercase; color: {preset['primary']}; margin-bottom: 25px; background: rgba(0, 240, 255, 0.1); padding: 10px 24px; border-left: 4px solid {preset['primary']}; }}
  .huge-title {{ font-family: 'Inter', sans-serif; font-size: 110px; font-weight: 900; line-height: 0.9; letter-spacing: -6px; text-transform: uppercase; text-align: center; }}
  .impact-word {{ display: inline-block; animation: slam 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275) both; }}
  @keyframes slam {{ 0% {{ transform: scale(2.2) translateY(-60px); opacity: 0; filter: blur(20px); }} 100% {{ transform: scale(1) translateY(0); opacity: 1; filter: blur(0); }} }}
  .highlight-box {{ background: {preset['primary']}; color: #000; padding: 14px 40px; display: inline-block; box-shadow: 0 0 60px {preset['primary']}; transform: rotate(-1.5deg); margin-top: 25px; }}
  .highlight-box-accent {{ background: {preset['accent']}; color: #000; padding: 14px 40px; display: inline-block; box-shadow: 0 0 60px {preset['accent']}; margin-top: 25px; }}
  .strikethrough {{ position: relative; display: inline-block; }}
  .strikethrough::after {{ content: ''; position: absolute; left: -5%; top: 50%; width: 110%; height: 12px; background: {preset['secondary']}; box-shadow: 0 0 20px {preset['secondary']}; transform: rotate(-6deg); animation: strike 0.3s cubic-bezier(0.16, 1, 0.3, 1) forwards 0.4s; transform-origin: left; scale: 0 1; }}
  @keyframes strike {{ to {{ scale: 1 1; }} }}
  .metric-card {{ background: rgba(255, 255, 255, 0.04); border: 2px solid {preset['primary']}; border-radius: 20px; padding: 60px 50px; text-align: center; backdrop-filter: blur(20px); box-shadow: 0 0 80px {preset['glow']}; width: 90%; margin: 40px 0; }}
  .number-huge {{ font-family: 'Space Grotesk', sans-serif; font-size: 140px; font-weight: 900; color: {preset['accent']}; text-shadow: 0 0 40px {preset['accent']}; line-height: 1; letter-spacing: -6px; }}
  .brand-pill {{ display: flex; align-items: center; gap: 16px; background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.2); padding: 16px 36px; border-radius: 100px; margin-top: 40px; font-family: 'JetBrains Mono', monospace; font-size: 26px; font-weight: 700; color: #fff; }}
  .brand-logo-dot {{ width: 18px; height: 18px; border-radius: 50%; background: {preset['primary']}; box-shadow: 0 0 20px {preset['primary']}; }}
  .code-waterfall {{ position: absolute; inset: 0; font-family: 'JetBrains Mono', monospace; font-size: 20px; line-height: 1.6; color: rgba(0, 240, 255, 0.15); white-space: pre; z-index: 2; overflow: hidden; pointer-events: none; transform: perspective(600px) rotateX(15deg); mask-image: linear-gradient(to bottom, rgba(0,0,0,0) 0%, rgba(0,0,0,1) 40%, rgba(0,0,0,0) 90%); }}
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
      <div>TOPIC: {topic[:28].upper()}</div>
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
      <div class="tagline">{preset['tagline']}</div>
      <h1 class="huge-title">
        <span class="impact-word" style="animation-delay: 0.1s;">{preset['hook_line1']}</span><br>
        <span class="impact-word" style="animation-delay: 0.3s; color: rgba(255,255,255,0.7);">{preset['hook_line2']}</span><br>
        <div class="highlight-box">{h_high}</div>
      </h1>
    </div>
    <div class="scene scene-2">
      <div class="tagline" style="color: {preset['secondary']}; border-color: {preset['secondary']};">DECONSTRUCTION</div>
      <h1 class="huge-title">
        <span class="strikethrough impact-word" style="animation-delay: 0.1s; color: #888;">{preset['contrast_strike1']}</span><br>
        <span class="strikethrough impact-word" style="animation-delay: 0.3s; color: #888;">{preset['contrast_strike2']}</span><br>
        <div class="highlight-box-accent impact-word" style="animation-delay: 0.6s;">{c_high}</div>
      </h1>
    </div>
    <div class="scene scene-3">
      <div class="tagline" style="color: {preset['accent']}; border-color: {preset['accent']};">OVERDRIVE</div>
      <div class="metric-card">
        <div class="number-huge">{m_val}</div>
        <div style="font-family: 'JetBrains Mono'; font-size: 26px; letter-spacing: 6px; color: #fff; margin-top: 10px;">{preset['climax_label']}</div>
      </div>
      <h1 class="huge-title" style="font-size: 85px;">{m_punch}</h1>
    </div>
    <div class="scene scene-4">
      <div class="tagline">OUTRO</div>
      <h1 class="huge-title" style="font-size: 96px; line-height: 1.05;">
        <span>{preset['outro_line1']}</span><br>
        <span style="color: {preset['secondary']};">{preset['outro_accent']}</span><br>
        <div class="highlight-box" style="margin-top: 20px; font-size: 88px;">{o_high}</div>
      </h1>
      <div class="brand-pill"><div class="brand-logo-dot"></div><span>{preset['outro_brand']}</span></div>
    </div>
  </div>
  <script>
    const canvas = document.getElementById('canvas-bg');
    const ctx = canvas.getContext('2d');
    canvas.width = 1080; canvas.height = 1920;
    const durationSec = {duration_sec};
    const waves = [
      {{ y: 1920 * 0.75, length: 0.003, amplitude: 80, speed: 1.8, color: '{preset['glow']}' }},
      {{ y: 1920 * 0.82, length: 0.002, amplitude: 110, speed: 1.2, color: '{preset['secondary']}22' }},
    ];

    window.__drawCanvasAt = function(t) {{
      ctx.fillStyle = '{preset['bg']}';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      waves.forEach(w => {{
        ctx.fillStyle = w.color;
        ctx.beginPath();
        ctx.moveTo(0, canvas.height);
        for(let x=0; x<=canvas.width; x+=10) {{
          const y = w.y + Math.sin(x * w.length + t * w.speed) * w.amplitude;
          ctx.lineTo(x, y);
        }}
        ctx.lineTo(canvas.width, canvas.height);
        ctx.closePath();
        ctx.fill();
      }});
    }};

    window.__hinaSeek = function(t) {{
      const clamped = Math.max(0, Math.min(t, durationSec));
      const pBar = document.querySelector('.progress-bar');
      if (pBar) {{
        pBar.style.animation = 'none';
        pBar.style.width = ((clamped / durationSec) * 100) + '%';
      }}
      const tc = document.getElementById('timecode');
      if (tc) {{
        const s = Math.floor(clamped);
        const ms = Math.floor((clamped % 1) * 100);
        tc.textContent = '00:00:' + String(s).padStart(2, '0') + '.' + String(ms).padStart(2, '0');
      }}

      window.__drawCanvasAt(clamped);

      const sceneDur = durationSec / 4;
      const s1 = document.querySelector('.scene-1');
      const s2 = document.querySelector('.scene-2');
      const s3 = document.querySelector('.scene-3');
      const s4 = document.querySelector('.scene-4');
      const scenes = [s1, s2, s3, s4];

      scenes.forEach((sc, idx) => {{
        if (!sc) return;
        sc.style.animation = 'none';
        const startT = idx * sceneDur;
        const endT = (idx + 1) * sceneDur;
        if (clamped >= startT && clamped < endT) {{
          const rel = (clamped - startT) / sceneDur;
          let opacity = 1;
          let scale = 1;
          if (rel < 0.1) {{
            opacity = rel / 0.1;
            scale = 0.9 + 0.1 * (rel / 0.1);
          }} else if (rel > 0.88 && idx < 3) {{
            opacity = (1 - rel) / 0.12;
            scale = 1 + 0.1 * ((rel - 0.88) / 0.12);
          }}
          sc.style.opacity = String(opacity);
          sc.style.transform = `scale(${{scale}})`;
          sc.style.pointerEvents = 'auto';
        }} else {{
          sc.style.opacity = '0';
          sc.style.pointerEvents = 'none';
        }}
      }});
    }};

    // Live preview fallback
    let startTimestamp = null;
    function loop(now) {{
      if (!startTimestamp) startTimestamp = now;
      const elapsed = (now - startTimestamp) / 1000;
      if (!window.__manualSeek) {{
        window.__drawCanvasAt(elapsed);
      }}
      requestAnimationFrame(loop);
    }}
    requestAnimationFrame(loop);
  </script>
</body>
</html>"""


class KineticReelParams(BaseModel):
    topic: str = Field(default="AI is Engineered, Not Magic", description="Core topic or headline for the kinetic reel.")
    preset: str = Field(default="claude-keynote", description="Visual theme: claude-keynote, higgsfield-liquid, cyber-redline, tokyo-sakuga.")
    duration: int = Field(default=14, ge=5, le=30, description="Video duration in seconds.")
    hook_highlight: str | None = None
    contrast_highlight: str | None = None
    climax_metric: str | None = None
    climax_punch: str | None = None
    outro_highlight: str | None = None
    custom_html: str | None = None


async def create_kinetic_reel_handler(params: KineticReelParams) -> dict[str, Any]:
    """Execute background 1080x1920 kinetic reel rendering via Chromium and FFmpeg."""
    try:
        # Resolve repository root
        root_dir = next((p for p in Path(__file__).resolve().parents if (p / "scripts" / "reel_renderer.py").exists()), Path(__file__).resolve().parents[4])
        reels_dir = root_dir / "output" / "reels"
        reels_dir.mkdir(parents=True, exist_ok=True)

        clean_topic = re.sub(r"[^A-Za-z0-9_-]+", "_", params.topic).strip("_").lower() or "kinetic_reel"
        reel_name = f"{clean_topic}_{int(time.time())}"

        html_file = reels_dir / f"{reel_name}.html"
        mp4_file = reels_dir / f"{reel_name}.mp4"

        # Generate HTML
        html_content = params.custom_html or build_kinetic_reel_html(
            preset_key=params.preset,
            topic=params.topic,
            hook_highlight=params.hook_highlight,
            contrast_highlight=params.contrast_highlight,
            climax_metric=params.climax_metric,
            climax_punch=params.climax_punch,
            outro_highlight=params.outro_highlight,
            duration_sec=params.duration,
        )
        html_file.write_text(html_content, encoding="utf-8")

        # Render MP4 as a tracked background job
        renderer_script = root_dir / "scripts" / "reel_renderer.py"
        python_exe = sys.executable
        cmd = [str(python_exe), str(renderer_script), str(html_file), str(mp4_file), str(params.duration)]

        from ..jobs import JobManager
        manager = JobManager.get_instance()
        job_params = {
            **params.model_dump(),
            "_cmd": cmd,
            "_cwd": str(root_dir),
            "html_path": str(html_file),
            "mp4_path": str(mp4_file),
        }
        job = await manager.run_command_job(
            tool_name="create_kinetic_reel",
            cmd=cmd,
            cwd=str(root_dir),
            parameters=job_params,
            hard_timeout_seconds=600.0,
            silence_kill_seconds=60.0,
            expected_outputs=[str(mp4_file), str(html_file)],
        )

        return {
            "status": "running",
            "job_id": job.job_id,
            "tool_name": "create_kinetic_reel",
            "reel_name": reel_name,
            "title": params.topic,
            "preset": params.preset,
            "mp4_url": f"/v1/reels/{mp4_file.name}",
            "html_url": f"/v1/reels/{html_file.name}",
            "duration": params.duration,
            "progress": 0,
            "message": f"Rendering 1080x1920 kinetic reel ({params.preset})...",
            "output_paths": [str(mp4_file), str(html_file)],
            "parameters": job_params,
            "summary": f"Background render job {job.job_id} initiated for '{mp4_file.name}' ({params.preset}, {params.duration}s). Live progress is streaming in the task card below.",
        }
    except Exception as exc:
        logger.exception("create_kinetic_reel error")
        return {"status": "error", "error": f"Kinetic reel execution error: {exc}"}


create_kinetic_reel_tool_def = ToolDefinition(
    name="create_kinetic_reel",
    display_name="Create Kinetic Reel",
    description=(
        "Render an elite, viral vertical kinetic typography reel (1080x1920 30FPS H.264 MP4). "
        "Cyberpunk, Claude Keynote, or Higgsfield liquid aesthetic with brutalist typography, "
        "code waterfall, particle wave canvas, and 4-scene kinetic pacing. Runs deterministically in background."
    ),
    parameters={
        "topic": {"type": "string", "description": "Topic or core headline for the reel, e.g. 'AI is Engineered, Not Magic'."},
        "preset": {"type": "string", "enum": ["claude-keynote", "higgsfield-liquid", "cyber-redline", "tokyo-sakuga"], "description": "Visual style preset."},
        "duration": {"type": "integer", "description": "Duration in seconds (default: 14, range 5-30)."},
        "hook_highlight": {"type": "string", "description": "Optional custom word/phrase for Scene 1 highlight box."},
        "contrast_highlight": {"type": "string", "description": "Optional custom statement for Scene 2 highlight."},
        "climax_metric": {"type": "string", "description": "Optional big metric number for Scene 3 (e.g. '175B', '0.2MS')."},
        "climax_punch": {"type": "string", "description": "Optional punchline under metric in Scene 3."},
        "outro_highlight": {"type": "string", "description": "Optional final highlight word in Scene 4."},
    },
    required_parameters=[],
    requires_confirmation=False,
    risk_level="medium",
    timeout_seconds=180,
    is_long_running=True,
    is_concurrency_safe=False,
    max_retries=0,
)

registry.register(create_kinetic_reel_tool_def, create_kinetic_reel_handler)
