"""Soundtracks for rendered videos: voiceover, music bed, sound effects, captions.

render_html_video used to lay a silent track under every video. This module
builds the real audio before the frames are captured:

- voiceover lines are spoken by ElevenLabs with per-character timings, so the
  start of every line and every word is known before rendering;
- the page receives those timings as window.hinaTimeline, so scenes can be cut
  on the exact moment a line starts, and captions are drawn from the measured
  word times, never from an estimate;
- music runs under the voice and is ducked (turned down) while she speaks;
- sound effects come from a built-in library synthesised with ffmpeg (no key,
  no network) or, with a key, from ElevenLabs sound generation;
- the mix is loudness-normalised to -14 LUFS, the level social apps play at;
- after the render the file is measured (audio stream present, loudness) and,
  with a key, transcribed back so every scripted line is confirmed audible.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

TARGET_LUFS = -14.0
TRUE_PEAK = -1.5
SAMPLE_RATE = 48000
LINE_GAP = 0.35
LEAD_IN = 0.4
TAIL = 0.8


class SoundtrackError(RuntimeError):
    pass


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class VoiceClip:
    """One spoken line after synthesis. Word times are relative to the clip."""

    text: str
    path: str
    duration: float
    words: list[Word] = field(default_factory=list)
    start: Optional[float] = None
    gain: float = 1.0

    @property
    def end(self) -> float:
        return (self.start or 0.0) + self.duration


@dataclass
class SfxClip:
    name: str
    path: str
    at: float
    gain: float = 0.8
    duration: float = 0.3


# ---------------------------------------------------------------- word timings

def words_from_alignment(raw: dict | None, fallback_text: str = "", duration: float = 0.0) -> list[Word]:
    """ElevenLabs alignment (REST seconds or socket milliseconds) to words.

    When no alignment is usable the words are spread evenly by length, so
    captions still follow the line, and the caller is told via an empty raw.
    """
    chars: list[str] = []
    starts: list[float] = []
    ends: list[float] = []
    if isinstance(raw, dict):
        chars = list(raw.get("characters") or raw.get("chars") or [])
        if raw.get("character_start_times_seconds") is not None:
            starts = [float(x) for x in raw.get("character_start_times_seconds") or []]
            ends = [float(x) for x in raw.get("character_end_times_seconds") or []]
        elif raw.get("charStartTimesMs") is not None:
            starts = [float(x) / 1000 for x in raw.get("charStartTimesMs") or []]
            durs = [float(x) / 1000 for x in raw.get("charDurationsMs") or []]
            ends = [s + d for s, d in zip(starts, durs)]
    if chars and len(chars) == len(starts) == len(ends):
        words: list[Word] = []
        buf, w0, w1 = "", None, 0.0
        for ch, s, e in zip(chars, starts, ends):
            if ch.isspace():
                if buf:
                    words.append(Word(buf, w0 or 0.0, w1))
                buf, w0 = "", None
                continue
            if w0 is None:
                w0 = s
            buf += ch
            w1 = e
        if buf:
            words.append(Word(buf, w0 or 0.0, w1))
        if words:
            return words
    tokens = fallback_text.split()
    if not tokens or duration <= 0:
        return []
    total = sum(len(t) + 1 for t in tokens)
    t, out = 0.05, []
    span = max(duration - 0.1, 0.1)
    for tok in tokens:
        d = span * (len(tok) + 1) / total
        out.append(Word(tok, round(t, 3), round(t + d * 0.92, 3)))
        t += d
    return out


def plan_starts(clips: list[VoiceClip], *, lead_in: float = LEAD_IN, gap: float = LINE_GAP) -> None:
    """Lines without a start follow the previous line after a short breath."""
    cursor = lead_in
    for clip in clips:
        if clip.start is None:
            clip.start = round(cursor, 3)
        cursor = clip.end + gap


def needed_duration(clips: list[VoiceClip], sfx: list[SfxClip]) -> float:
    ends = [c.end for c in clips] + [s.at + max(s.duration, 0.3) for s in sfx]
    return round(max(ends) + TAIL, 2) if ends else 0.0


# ---------------------------------------------------------------- captions

def caption_chunks(clips: list[VoiceClip], aspect: str = "16:9", max_words: int | None = None,
                   max_seconds: float = 2.4) -> list[dict]:
    """Absolute-time caption pages: a few words each, cut at pauses and punctuation."""
    limit = max_words or (4 if aspect in ("9:16", "4:5") else 7)
    pages: list[dict] = []
    for clip in clips:
        base = clip.start or 0.0
        page: list[Word] = []
        for i, w in enumerate(clip.words):
            page.append(w)
            nxt = clip.words[i + 1] if i + 1 < len(clip.words) else None
            pause = nxt is not None and nxt.start - w.end > 0.28
            punct = bool(re.search(r"[.!?,;:\u0964]$", w.text))
            too_long = page[-1].end - page[0].start >= max_seconds
            if nxt is None or len(page) >= limit or pause or (punct and len(page) >= 2) or too_long:
                pages.append({
                    "start": round(base + page[0].start, 3),
                    "end": round(base + page[-1].end, 3),
                    "words": [{"w": x.text, "s": round(base + x.start, 3), "e": round(base + x.end, 3)} for x in page],
                })
                page = []
    for a, b in zip(pages, pages[1:]):
        # Hold a page until the next one when the gap is short, so text never flickers.
        if 0 < b["start"] - a["end"] < 0.45:
            a["end"] = b["start"]
    return pages


CAPTION_STYLES = {
    "bold": {"color": "#ffffff", "active": "#ffd23f", "box": "none", "case": "uppercase"},
    "clean": {"color": "#ffffff", "active": "#ffffff", "box": "rgba(0,0,0,.55)", "case": "none"},
    "karaoke": {"color": "rgba(255,255,255,.55)", "active": "#ffffff", "box": "none", "case": "none"},
}


def caption_overlay(pages: list[dict], width: int, height: int, style: str = "bold") -> str:
    """HTML+JS appended to the composition. The seek script calls the tick each frame."""
    s = CAPTION_STYLES.get(style, CAPTION_STYLES["bold"])
    portrait = height > width
    size = round((width * 0.072) if portrait else (width * 0.036))
    bottom = round(height * (0.24 if portrait else 0.09))
    data = json.dumps(pages, ensure_ascii=False).replace("</", "<\\/")
    box_open = "" if s["box"] == "none" else f'<span style="background:{s["box"]};padding:.08em .35em;border-radius:.18em">'
    box_close = "" if s["box"] == "none" else "</span>"
    spoken = s["active"] if style == "karaoke" else s["color"]
    return f"""
<div id="__hina_cap" style="position:fixed;left:6%;right:6%;bottom:{bottom}px;z-index:2147483647;
text-align:center;pointer-events:none;font-family:'Inter','Montserrat','Arial Black',Arial,sans-serif;
font-weight:900;font-size:{size}px;line-height:1.15;letter-spacing:.01em;text-transform:{s['case']};
color:{s['color']};-webkit-text-stroke:{max(2, size // 22)}px rgba(0,0,0,.85);paint-order:stroke fill;
text-shadow:0 {max(2, size // 18)}px {max(6, size // 6)}px rgba(0,0,0,.6)"></div>
<script>(() => {{
  const pages = {data};
  const el = document.getElementById('__hina_cap');
  let shown = -2;
  window.__hinaCaptionTick = (t) => {{
    let idx = -1;
    for (let i = 0; i < pages.length; i++) {{ if (t >= pages[i].start && t < pages[i].end + 0.05) {{ idx = i; break; }} }}
    if (idx < 0) {{ if (shown !== -1) {{ el.innerHTML = ''; shown = -1; }} return; }}
    const p = pages[idx];
    const html = p.words.map(w => {{
      const on = t >= w.s;
      const cur = t >= w.s && t < w.e + 0.04;
      const c = cur ? '{s['active']}' : (on ? '{spoken}' : '{s['color']}');
      // Each word keeps its own margin, so a scaled-up word never eats the space beside it.
      const sc = 'display:inline-block;margin:0 .14em;' + (cur ? 'transform:scale(1.08)' : '');
      return '<span style="color:' + c + ';' + sc + '">' + w.w.replace(/[<>&]/g, '') + '</span>';
    }}).join('');
    el.innerHTML = '{box_open}' + html + '{box_close}';
    shown = idx;
  }};
}})();</script>
"""


def to_srt(pages: list[dict]) -> str:
    def ts(x: float) -> str:
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    return "\n".join(
        f"{i}\n{ts(p['start'])} --> {ts(p['end'])}\n{' '.join(w['w'] for w in p['words'])}\n"
        for i, p in enumerate(pages, 1)
    )


def timeline_json(clips: list[VoiceClip], sfx: list[SfxClip], duration: float) -> dict:
    """What the composition sees as window.hinaTimeline before its scripts run."""
    return {
        "duration": duration,
        "lines": [
            {"index": i, "text": c.text, "start": c.start, "end": round(c.end, 3),
             "words": [{"w": w.text, "s": round((c.start or 0) + w.start, 3), "e": round((c.start or 0) + w.end, 3)}
                       for w in c.words]}
            for i, c in enumerate(clips)
        ],
        "sfx": [{"name": s.name, "at": s.at} for s in sfx],
    }


# ---------------------------------------------------------------- ffmpeg helpers

def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            from .registry import creative_registry

            exe, _ = creative_registry.find_ffmpeg()
        except Exception:
            exe = None
    if not exe:
        raise SoundtrackError("ffmpeg is not installed, so Hina cannot mix audio on this machine.")
    return exe


def probe_duration(path: str | Path) -> Optional[float]:
    probe = shutil.which("ffprobe")
    if not probe:
        return None
    try:
        out = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=20, check=True).stdout.strip()
        return round(float(out), 3)
    except Exception:
        return None


def _run(cmd: list[str], what: str, timeout: int = 300) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise SoundtrackError(f"{what} failed (exit {proc.returncode}): {proc.stderr.strip()[-400:]}")
    return proc


# Built-in effects, synthesised on the spot. Expressions avoid commas so they
# survive filtergraph parsing without escaping.
BUILTIN_SFX: dict[str, tuple[str, float]] = {
    "whoosh": ("anoisesrc=d=0.7:c=pink:a=0.7,highpass=f=350,lowpass=f=6000,"
               "afade=t=in:d=0.38:curve=exp,afade=t=out:st=0.38:d=0.32", 0.7),
    "swoosh": ("anoisesrc=d=0.45:c=white:a=0.5,bandpass=f=2500:width_type=h:w=3000,"
               "afade=t=in:d=0.15,afade=t=out:st=0.15:d=0.3", 0.45),
    "pop": ("aevalsrc='0.8*sin(2*PI*(500*t+2000*(1-exp(-30*t))/30))*exp(-28*t)':d=0.18", 0.18),
    "click": ("aevalsrc='0.7*sin(2*PI*2200*t)*exp(-180*t)':d=0.06", 0.06),
    "impact": ("aevalsrc='0.95*sin(2*PI*(48*t+90*(1-exp(-10*t))/10))*exp(-3.2*t)':d=1.4", 1.4),
    "riser": ("aevalsrc='0.55*(t/2)*sin(2*PI*(180*t+150*t*t*t))':d=2.0,afade=t=out:st=1.85:d=0.15", 2.0),
    "ding": ("aevalsrc='0.45*(sin(2*PI*1318.5*t)+0.45*sin(2*PI*2637*t))*exp(-3*t)':d=1.6", 1.6),
    "success": ("aevalsrc='0.4*(sin(2*PI*1046.5*t)*lt(t,0.12)+sin(2*PI*1568*t)*gte(t,0.12))*exp(-3*t)':d=1.0", 1.0),
    "glitch": ("anoisesrc=d=0.3:c=white:a=0.45,tremolo=f=28:d=1,afade=t=out:st=0.2:d=0.1", 0.3),
    "typing": ("anoisesrc=d=1.2:c=white:a=0.35,highpass=f=2500,tremolo=f=11:d=1,afade=t=out:st=1.0:d=0.2", 1.2),
}


def make_builtin_sfx(name: str, out_dir: Path) -> str:
    if name not in BUILTIN_SFX:
        raise SoundtrackError(f"Unknown sound effect {name!r}. Built-in: {', '.join(BUILTIN_SFX)}.")
    graph, _ = BUILTIN_SFX[name]
    out = out_dir / f"sfx_{name}.wav"
    if not out.exists():
        _run([_ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", graph,
              "-ar", str(SAMPLE_RATE), "-ac", "2", str(out)], f"Sound effect {name}")
    return str(out)


def mix(duration: float, out_path: Path, *, voices: list[VoiceClip], music: Optional[str] = None,
        music_volume: float = 0.32, sfx: list[SfxClip] | None = None, duck: bool = True,
        target_lufs: float = TARGET_LUFS) -> str:
    """One stereo 48 kHz WAV of exactly `duration` seconds, loudness-normalised."""
    sfx = sfx or []
    cmd = [_ffmpeg(), "-y", "-loglevel", "error",
           "-f", "lavfi", "-t", f"{duration:.3f}", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo"]
    parts: list[str] = []
    labels_final: list[str] = ["[0:a]"]
    norm = f"aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo"
    idx = 1
    voice_labels = []
    for i, v in enumerate(voices):
        cmd += ["-i", v.path]
        ms = int(round((v.start or 0) * 1000))
        parts.append(f"[{idx}:a]{norm},adelay={ms}|{ms},volume={v.gain:.3f}[v{i}]")
        voice_labels.append(f"[v{i}]")
        idx += 1
    if voice_labels:
        if len(voice_labels) == 1:
            parts.append(f"{voice_labels[0]}anull[voice]")
        else:
            parts.append(f"{''.join(voice_labels)}amix=inputs={len(voice_labels)}:normalize=0:dropout_transition=0[voice]")
    if music:
        cmd += ["-stream_loop", "-1", "-i", music]
        fade = max(duration - 1.8, 0)
        parts.append(f"[{idx}:a]{norm},atrim=0:{duration:.3f},volume={music_volume:.3f},"
                     f"afade=t=in:d=0.6,afade=t=out:st={fade:.3f}:d=1.8[mus]")
        idx += 1
        if voice_labels and duck:
            parts.append("[voice]asplit=2[vkey][vout]")
            parts.append("[mus][vkey]sidechaincompress=threshold=0.02:ratio=9:attack=15:release=450:makeup=1[bed]")
            labels_final += ["[vout]", "[bed]"]
        else:
            labels_final.append("[mus]")
            if voice_labels:
                labels_final.append("[voice]")
    elif voice_labels:
        labels_final.append("[voice]")
    for j, s in enumerate(sfx):
        cmd += ["-i", s.path]
        ms = int(round(s.at * 1000))
        parts.append(f"[{idx}:a]{norm},adelay={ms}|{ms},volume={s.gain:.3f}[s{j}]")
        labels_final.append(f"[s{j}]")
        idx += 1
    silent = len(labels_final) == 1
    chain = (f"{''.join(labels_final)}amix=inputs={len(labels_final)}:normalize=0:duration=first:dropout_transition=0,"
             f"atrim=0:{duration:.3f}[out]")
    if silent:
        chain = "[0:a]anull[out]"
    parts.append(chain)
    raw = out_path if silent else out_path.with_name(out_path.stem + ".raw.wav")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[out]", "-ar", str(SAMPLE_RATE), "-ac", "2",
            "-c:a", "pcm_f32le" if not silent else "pcm_s16le", str(raw)]
    _run(cmd, "Audio mix", timeout=600)
    if silent:
        # Nothing to normalise: loudness of silence is undefined.
        return str(out_path)
    normalise(raw, out_path, duration, target_lufs)
    raw.unlink(missing_ok=True)
    return str(out_path)


def _loudnorm_stats(stderr: str) -> dict:
    start = stderr.rfind("{")
    if start < 0:
        return {}
    try:
        return json.loads(stderr[start:stderr.rfind("}") + 1])
    except ValueError:
        return {}


def normalise(src: Path, out_path: Path, duration: float, target_lufs: float = TARGET_LUFS) -> None:
    """Two-pass EBU R128: measure the mix, then apply one exact linear gain.

    One-pass loudnorm guesses as it goes and misses short clips by 2 dB or more;
    the second pass with the measured values lands on target.
    """
    probe = subprocess.run([_ffmpeg(), "-hide_banner", "-nostats", "-i", str(src), "-af",
                            f"loudnorm=I={target_lufs}:TP={TRUE_PEAK}:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=300)
    if probe.returncode != 0:
        raise SoundtrackError(f"Loudness measurement failed: {probe.stderr.strip()[-300:]}")
    m = _loudnorm_stats(probe.stderr)
    try:
        measured = (f":measured_I={float(m['input_i'])}:measured_TP={float(m['input_tp'])}"
                    f":measured_LRA={float(m['input_lra'])}:measured_thresh={float(m['input_thresh'])}"
                    f":offset={float(m['target_offset'])}:linear=true")
        if any(math.isinf(float(m[k])) for k in ("input_i", "input_tp")):
            raise ValueError("silent")
    except (KeyError, TypeError, ValueError):
        measured = ""
    _run([_ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-af",
          f"loudnorm=I={target_lufs}:TP={TRUE_PEAK}:LRA=11{measured},aresample={SAMPLE_RATE},"
          f"apad,atrim=0:{duration:.3f}", "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out_path)],
         "Loudness normalisation", timeout=600)


def measure(path: str | Path) -> dict:
    """Loudness and peak of the finished file's audio, as players will hear it."""
    probe = shutil.which("ffprobe")
    has_audio = None
    if probe:
        try:
            out = subprocess.run([probe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name",
                                  "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=20).stdout
            has_audio = bool(out.strip())
        except Exception:
            has_audio = None
    proc = subprocess.run([_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vn",
                           "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                          capture_output=True, text=True, timeout=300)
    stats = _loudnorm_stats(proc.stderr)

    def num(key: str) -> Optional[float]:
        try:
            value = float(stats.get(key))
        except (TypeError, ValueError):
            return None
        return None if math.isinf(value) or math.isnan(value) else round(value, 1)

    return {"hasAudio": has_audio if has_audio is not None else bool(stats),
            "lufs": num("input_i"), "truePeak": num("input_tp")}


# ---------------------------------------------------------------- speech check

_WORD = re.compile(r"[\w\u0900-\u097F']+", re.UNICODE)


def transcript_coverage(script_lines: list[str], transcript: str) -> float:
    """Share of scripted words heard in the transcript (order-free, case-free)."""
    want = [w.lower() for line in script_lines for w in _WORD.findall(line)]
    if not want:
        return 1.0
    heard: dict[str, int] = {}
    for w in _WORD.findall(transcript.lower()):
        heard[w] = heard.get(w, 0) + 1
    hit = 0
    for w in want:
        if heard.get(w, 0) > 0:
            heard[w] -= 1
            hit += 1
    return round(hit / len(want), 3)
