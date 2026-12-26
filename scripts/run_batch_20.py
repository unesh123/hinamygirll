"""20-video 15s Remotion stress-test batch runner with ffprobe/LUFS/contact-sheet receipts."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from hinaa_api.remotion import render_remotion_video

OUT_DIR = Path(r"c:\Users\unesh\OneDrive\all my cloud stroge\Desktop\APPS\HINAMYGIRL\receipts\web-v2\batch-20")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _make_cases() -> list[dict]:
    presets = [
        ("v01_katana_longtext", "SHADOW BLADE LONG TEXT", "noir", "#38bdf8", "#f43f5e", "UNBREAKABLE WILL", "STRIKE NOW", "RISE ABOVE THE NOISE", "ENDLESS MOMENTUM"),
        ("v02_neon_cyber_hindi", "NEON CYBER HINDI", "neon", "#22d3ee", "#ff5ae4", "HINA 2026", "राधा कृष्ण", "VELOCITY", "UNSTOPPABLE"),
        ("v03_teal_orange_launch", "TEAL ORANGE LAUNCH", "tealOrange", "#2dd4bf", "#fb923c", "INTRODUCING", "SORA ENGINE", "PURE SPEED", "ORDER TODAY"),
        ("v04_warmfilm_devotional", "WARMFILM DEVOTIONAL", "warmFilm", "#e3b567", "#fb7185", "HEARTBEAT", "SILENCE", "GOLDEN HOUR", "FOREVER"),
        ("v05_noir_minimal_mono", "NOIR MINIMAL MONO", "noir", "#e2e8f0", "#94a3b8", "PRECISION", "CLEAN CODE", "ZERO NOISE", "CRAFTED"),
        ("v06_neon_gaming_drop", "NEON GAMING DROP", "neon", "#a855f7", "#22d3ee", "LEVEL UP", "OVERDRIVE", "CLUTCH TIME", "CHAMPION"),
        ("v07_warmfilm_travel", "WARMFILM TRAVEL", "warmFilm", "#f59e0b", "#fcd34d", "HIMALAYAS", "ABOVE CLOUDS", "WILD HORIZON", "EXPLORE"),
        ("v08_teal_fitness", "TEAL FITNESS HYPE", "tealOrange", "#14b8a6", "#f97316", "NO EXCUSES", "PUSH HARDER", "IRON MIND", "BEAST MODE"),
        ("v09_noir_startup_pitch", "NOIR STARTUP PITCH", "noir", "#60a5fa", "#a78bfa", "FUTURE OS", "BUILT FAST", "ZERO LIMITS", "SHIP NOW"),
        ("v10_neon_anime_katana", "NEON ANIME KATANA", "neon", "#f43f5e", "#22d3ee", "FINAL SLASH", "BANKAI", "SPEED OF LIGHT", "VICTORY"),
        ("v11_warmfilm_hindi_love", "WARMFILM HINDI LOVE", "warmFilm", "#ff9be0", "#ffd83d", "तुम ही हो", "मेरा सपना", "दिल की बात", "हमेशा"),
        ("v12_teal_music_drop", "TEAL MUSIC DROP", "tealOrange", "#38bdf8", "#fb7185", "BASS DROP", "FEEL THE BEAT", "LOUDER NOW", "ENCORE"),
        ("v13_noir_luxury_watch", "NOIR LUXURY WATCH", "noir", "#eab308", "#f8fafc", "CHRONOGRAPH", "SWISS CRAFT", "TIMELESS", "ETERNA"),
        ("v14_neon_ai_agent", "NEON AI AGENT", "neon", "#10b981", "#22d3ee", "HINA AGENT", "AUTONOMOUS", "THINK ACT VERIFY", "LIVE NOW"),
        ("v15_warmfilm_coffee", "WARMFILM COFFEE", "warmFilm", "#d97706", "#fde68a", "FIRST POUR", "SLOW MORNING", "ROASTED GOLD", "SAVOUR"),
        ("v16_teal_coding_reel", "TEAL CODING REEL", "tealOrange", "#06b6d4", "#a855f7", "TYPE CHECK", "ZERO ERRORS", "CLEAN BUILD", "DEPLOYED"),
        ("v17_noir_trailer_hook", "NOIR TRAILER HOOK", "noir", "#ef4444", "#f8fafc", "ONE CHANCE", "NO TURNING BACK", "DARKNESS RISES", "COMING SOON"),
        ("v18_neon_synthwave", "NEON SYNTHWAVE", "neon", "#ec4899", "#3b82f6", "MIDNIGHT RUN", "RETRO PULSE", "HYPERDRIVE", "1984"),
        ("v19_warmfilm_gratitude", "WARMFILM GRATITUDE", "warmFilm", "#f59e0b", "#ff9be0", "BREATHE IN", "STAY PRESENT", "KEEP BUILDING", "SHINE ON"),
        ("v20_teal_finale_reel", "TEAL FINALE REEL", "tealOrange", "#2dd4bf", "#facc15", "TWENTY REELS", "FRAME VERIFIED", "CODE RENDERED", "HINA 2026"),
    ]
    cases = []
    for cid, title, grade, c1, c2, t1, t2, t3, t4 in presets:
        shots = [
            {"id": "s1", "start": 0.0, "end": 3.75, "component": "AuraTitle", "props": {"text": t1, "subtext": title, "color": c1}, "shake": 0.15, "transitionOut": "flash"},
            {"id": "s2", "start": 3.75, "end": 7.5, "component": "KatanaSlice", "props": {"text": t2, "subtext": "PRECISION CUT", "slashAt": 16, "accent": c2}, "shake": 0.55, "transitionOut": "lightLeak"},
            {"id": "s3", "start": 7.5, "end": 11.25, "component": "SpeedLinesHit", "props": {"text": t3, "subtext": "ON THE BEAT", "accent": c1}, "shake": 0.4, "transitionOut": "zoomThrough"},
            {"id": "s4", "start": 11.25, "end": 15.0, "component": "AuraTitle", "props": {"text": t4, "subtext": "BUILT IN CODE", "color": c2}, "shake": 0.1, "transitionOut": "none"},
        ]
        events = [
            {"t": 0.5, "kind": "riser"},
            {"t": 3.75, "kind": "slash"},
            {"t": 7.5, "kind": "impact"},
            {"t": 11.25, "kind": "text_slam"},
        ]
        cases.append({"id": cid, "title": title, "grade": grade, "shots": shots, "events": events})
    return cases


async def run_batch(indices: list[int], report_name: str) -> None:
    cases = _make_cases()
    results = []
    for idx in indices:
        c = cases[idx]
        spec = {
            "fps": 30,
            "width": 1080,
            "height": 1920,
            "duration": 15.0,
            "music": None,
            "grade": c["grade"],
            "shots": c["shots"],
        }
        res = await render_remotion_video(
            title=c["title"],
            creative_brief=c["title"],
            spec_json=spec,
            events=c["events"],
            aspect="9:16",
            duration_seconds=15.0,
            fps=30,
            mode="preview",
            auto_music=True,
            include_sfx=True,
            normalize_audio=True,
        )
        rc = res.get("receipt") or {}
        mp4 = rc.get("mp4_path") or ""
        sheet = OUT_DIR / f"{c['id']}_sheet.jpg"
        if mp4 and Path(mp4).exists():
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-i", mp4, "-vf", "fps=0.6,scale=270:480,tile=3x3", "-frames:v", "1", str(sheet)],
                check=True,
            )
        row = {
            "id": c["id"],
            "grade": c["grade"],
            "status": res.get("status"),
            "asset_id": res.get("asset_id"),
            "mp4_path": mp4,
            "sheet": str(sheet),
            "duration_s": rc.get("duration_s"),
            "width": rc.get("width"),
            "height": rc.get("height"),
            "fps": rc.get("fps"),
            "size_bytes": rc.get("size_bytes"),
            "lufs": ((rc.get("audio") or {}).get("loudness") or {}).get("integrated_lufs"),
            "audio_codec": (rc.get("audio") or {}).get("codec"),
        }
        results.append(row)
        print(f"[{len(results)}/{len(indices)}] DONE {c['id']} status={row['status']} dur={row['duration_s']}s lufs={row['lufs']}", flush=True)

    (OUT_DIR / report_name).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"SAVED {report_name} ({len(results)} videos)", flush=True)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "round1"
    if mode == "round1":
        asyncio.run(run_batch([0, 1, 2, 3], "round1_report.json"))
    elif mode == "round2":
        asyncio.run(run_batch(list(range(4, 20)), "round2_report.json"))
    else:
        asyncio.run(run_batch(list(range(20)), "full_20_report.json"))
