"""M1/M2 Sandboxed per-job Remotion workspace (`jobs/{jobId}/`), file tools, typecheck, still/preview/final renders."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from ..errors import HinaaError
from ..motion_studio.audio_track import normalize_and_mux_audio
from ..remotion.renderer import _find_chromium_executable, remotion_app_dir
from ..runtime_paths import project_root

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")

_FORBIDDEN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:globalThis\.|window\.)?fetch\s*\("), "Network fetch() is forbidden inside sandboxed Remotion compositions."),
    (re.compile(r"\bXMLHttpRequest\b"), "XMLHttpRequest is forbidden inside sandboxed Remotion compositions."),
    (re.compile(r"\bWebSocket\b"), "WebSocket is forbidden inside sandboxed Remotion compositions."),
    (re.compile(r"""(?:from|require\s*\()\s*["'](?:node:)?(?:http|https|net|dgram|tls|child_process)["']"""), "Node network/process modules are forbidden inside sandboxed Remotion compositions."),
    (re.compile(r"\bMath\.random\s*\("), "Use deterministic random(seed) from 'remotion' instead of Math.random()."),
    (re.compile(r"\bnew\s+Function\b|\beval\s*\("), "Dynamic code evaluation is forbidden."),
]

_RENDER_JOB_MJS = r'''import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createRequire } from "node:module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// M1 Sandbox: block non-loopback TCP / HTTP(S) / fetch during bundle & render
const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1"]);
function isLoopbackHost(host) {
  if (!host) return false;
  const h = String(host).replace(/^\[|\]$/g, "").toLowerCase();
  return LOOPBACK_HOSTS.has(h) || h.startsWith("127.");
}
const origNetConnect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const opts = typeof args[0] === "object" ? args[0] : { host: typeof args[1] === "string" ? args[1] : "127.0.0.1" };
  const host = opts?.host || opts?.hostname;
  if (host && !isLoopbackHost(host)) {
    throw new Error(`SANDBOX_NETWORK_BLOCKED: outbound connection to ${host} blocked during render`);
  }
  return origNetConnect.apply(this, args);
};
const origFetch = globalThis.fetch;
if (typeof origFetch === "function") {
  globalThis.fetch = async (input, init) => {
    const raw = typeof input === "string" ? input : input?.url || "";
    try {
      const u = new URL(raw, "http://127.0.0.1");
      if (!isLoopbackHost(u.hostname)) {
        throw new Error(`SANDBOX_NETWORK_BLOCKED: fetch(${u.hostname}) blocked during render`);
      }
    } catch (e) {
      if (String(e?.message || "").includes("SANDBOX_NETWORK_BLOCKED")) throw e;
    }
    return origFetch(input, init);
  };
}
void http;
void https;

const [, , action = "final", optsPath = ""] = process.argv;
const opts = optsPath && fs.existsSync(optsPath) ? JSON.parse(fs.readFileSync(optsPath, "utf8")) : {};
const remotionNm = path.resolve(opts.remotionNodeModules || path.join(__dirname, "node_modules"));
const bundlerEntry = fs.realpathSync(path.join(remotionNm, "@remotion/bundler/dist/index.js"));
const rendererEntry = fs.realpathSync(path.join(remotionNm, "@remotion/renderer/dist/index.js"));
const { bundle } = await import(pathToFileURL(bundlerEntry).href);
const { renderMedia, renderStill, selectComposition } = await import(pathToFileURL(rendererEntry).href);
const remotionRequire = createRequire(path.join(remotionNm, "_hina_anchor.js"));

function findBrowser() {
  if (process.env.REMOTION_BROWSER_EXECUTABLE && fs.existsSync(process.env.REMOTION_BROWSER_EXECUTABLE)) {
    return process.env.REMOTION_BROWSER_EXECUTABLE;
  }
  const candidates = [];
  const localApp = process.env.LOCALAPPDATA;
  if (localApp) {
    const pwRoot = path.join(localApp, "ms-playwright");
    if (fs.existsSync(pwRoot)) {
      const dirs = fs.readdirSync(pwRoot).filter((d) => d.startsWith("chromium-")).sort().reverse();
      for (const dir of dirs) {
        candidates.push(path.join(pwRoot, dir, "chrome-win64", "chrome.exe"));
        candidates.push(path.join(pwRoot, dir, "chrome-win", "chrome.exe"));
      }
    }
  }
  if (process.platform === "win32") {
    candidates.push(
      "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
      "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    );
  }
  return candidates.find((p) => fs.existsSync(p)) || undefined;
}

const motionCoreSrc = opts.motionCoreSrc || path.resolve(__dirname, "../../packages/motion-core/src");
const jobNodeModules = path.join(__dirname, "node_modules");
const publicDir = path.join(__dirname, "public");
fs.mkdirSync(publicDir, { recursive: true });

const serveUrl = await bundle({
  entryPoint: path.join(__dirname, "src/index.ts"),
  publicDir,
  webpackOverride: (config) => {
    const existingAlias = config.resolve?.alias ?? {};
    const existingModules = Array.isArray(config.resolve?.modules) ? config.resolve.modules : ["node_modules"];
    const remotionDir = fs.realpathSync(path.dirname(remotionRequire.resolve("remotion/package.json")));
    const reactDir = fs.realpathSync(path.dirname(remotionRequire.resolve("react/package.json")));
    const reactDomDir = fs.realpathSync(path.dirname(remotionRequire.resolve("react-dom/package.json")));
    const remotionParent = path.resolve(remotionDir, "..");
    return {
      ...config,
      resolve: {
        ...config.resolve,
        alias: {
          ...existingAlias,
          "@hina/motion-core/remotion": path.join(motionCoreSrc, "remotion/index.tsx"),
          "@hina/motion-core/math": path.join(motionCoreSrc, "math.ts"),
          "@hina/motion-core/model": path.join(motionCoreSrc, "model.ts"),
          "@hina/motion-core/text": path.join(motionCoreSrc, "text.ts"),
          "@hina/motion-core/kinetic": path.join(motionCoreSrc, "kinetic.ts"),
          "@hina/motion-core/render": path.join(motionCoreSrc, "render.ts"),
          "@hina/motion-core/bridge": path.join(motionCoreSrc, "remotionBridge.ts"),
          "@hina/motion-core": path.join(motionCoreSrc, "index.ts"),
          remotion: remotionDir,
          react: reactDir,
          "react-dom": reactDomDir,
        },
        modules: [...existingModules, jobNodeModules, remotionNm, remotionParent],
      },
    };
  },
});

const browserExecutable = findBrowser();
const chromiumOptions = {
  headless: true,
  args: [
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
    "--disable-background-networking",
    "--no-sandbox",
  ],
};

const inputProps = opts.inputProps || {};
const composition = await selectComposition({
  serveUrl,
  id: opts.compositionId || "Main",
  inputProps,
  ...(browserExecutable ? { browserExecutable } : {}),
  chromiumOptions,
});

if (action === "still") {
  const frame = Math.max(0, Math.min(composition.durationInFrames - 1, Number(opts.frame) || 0));
  const outFile = path.resolve(__dirname, opts.outPath || `out/still_${frame}.png`);
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  await renderStill({
    composition,
    serveUrl,
    frame,
    inputProps,
    output: outFile,
    imageFormat: "png",
    scale: Number(opts.scale) || 1,
    ...(browserExecutable ? { browserExecutable } : {}),
    chromiumOptions,
  });
  process.stdout.write(JSON.stringify({ ok: true, action: "still", frame, path: outFile, width: composition.width, height: composition.height }) + "\n");
} else {
  const isPreview = action === "preview";
  const outFile = path.resolve(__dirname, opts.outPath || (isPreview ? "out/preview.mp4" : "out/final_video_only.mp4"));
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  const scale = Number(opts.scale) || (isPreview ? 0.5 : 1);
  const frameRange = Array.isArray(opts.frameRange) && opts.frameRange.length === 2
    ? [
        Math.max(0, Math.min(composition.durationInFrames - 1, Number(opts.frameRange[0]) || 0)),
        Math.max(0, Math.min(composition.durationInFrames - 1, Number(opts.frameRange[1]) || composition.durationInFrames - 1)),
      ]
    : null;
  await renderMedia({
    composition,
    serveUrl,
    inputProps,
    outputLocation: outFile,
    codec: "h264",
    crf: isPreview ? 26 : 16,
    scale,
    pixelFormat: "yuv420p",
    muted: Boolean(opts.muted ?? true),
    ...(frameRange ? { frameRange } : {}),
    concurrency: Math.max(1, Math.min(4, Number(opts.concurrency) || Math.min(4, os.cpus().length))),
    ...(browserExecutable ? { browserExecutable } : {}),
    chromiumOptions,
    onProgress: ({ progress, renderedFrames, encodedFrames }) => {
      process.stdout.write(JSON.stringify({ progress, renderedFrames, encodedFrames }) + "\n");
    },
  });
  process.stdout.write(
    JSON.stringify({
      ok: true,
      action,
      path: outFile,
      width: Math.round(composition.width * scale),
      height: Math.round(composition.height * scale),
      fps: composition.fps,
      durationInFrames: composition.durationInFrames,
    }) + "\n",
  );
}
'''


def jobs_root() -> Path:
    override = os.environ.get("HINAA_MOTION_JOBS_DIR", "").strip()
    root = Path(override).resolve() if override else (project_root() / "jobs").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_job_dir(job_id: str) -> Path:
    clean = str(job_id or "").strip()
    if not _JOB_ID_RE.match(clean):
        raise HinaaError("INVALID_JOB_ID", f"Invalid motion jobId '{job_id}'.", 400, False)
    return (jobs_root() / clean).resolve()


def _resolve_in_job(job_dir: Path, rel_path: str, *, allow_root: bool = False) -> Path:
    norm = str(rel_path or "").strip().replace("\\", "/")
    if norm in ("", "."):
        if allow_root:
            return job_dir
        raise HinaaError("INVALID_PATH", "Relative file path is required.", 400, False)
    if Path(norm).is_absolute() or ":" in norm:
        raise HinaaError("SANDBOX_PATH_VIOLATION", f"Absolute paths are forbidden: {rel_path}", 400, False)
    target = (job_dir / norm).resolve()
    try:
        rel = target.relative_to(job_dir.resolve())
    except ValueError as exc:
        raise HinaaError("SANDBOX_PATH_VIOLATION", f"Path escapes job workspace: {rel_path}", 400, False) from exc
    first_part = rel.parts[0] if rel.parts else ""
    if first_part == "node_modules":
        raise HinaaError("SANDBOX_PATH_VIOLATION", "node_modules is read-only.", 400, False)
    return target


def _ensure_junction(link_path: Path, target_dir: Path) -> None:
    resolved_target = target_dir.resolve()
    if link_path.exists():
        return
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(resolved_target)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode == 0 and link_path.exists():
            return
    os.symlink(resolved_target, link_path, target_is_directory=True)


def _populate_job_node_modules(job_dir: Path, remotion_nm: Path) -> None:
    """Create job_dir/node_modules with real-target junctions (avoiding broken pnpm relative symlinks)."""
    nm_dir = job_dir / "node_modules"
    # If nm_dir was previously a direct junction (e.g. broken relative pnpm symlink chain), remove it cleanly.
    if nm_dir.is_symlink() or (os.name == "nt" and nm_dir.exists() and not any(nm_dir.iterdir())):
        try:
            subprocess.run(["cmd", "/c", "rmdir", str(nm_dir)], capture_output=True, timeout=10, check=False)
        except Exception:
            pass
    if os.name == "nt" and nm_dir.exists():
        # Check if nm_dir itself is a reparse point pointing to remotion_nm
        ts_test = nm_dir / "typescript" / "bin" / "tsc"
        if not ts_test.is_file():
            try:
                out = subprocess.run(["cmd", "/c", "rmdir", str(nm_dir)], capture_output=True, timeout=10, check=False)
                if out.returncode != 0 and nm_dir.is_symlink():
                    nm_dir.unlink(missing_ok=True)
            except Exception:
                pass
    nm_dir.mkdir(parents=True, exist_ok=True)

    for pkg in ("remotion", "react", "react-dom", "typescript", "zod"):
        src = remotion_nm / pkg
        if src.exists():
            _ensure_junction(nm_dir / pkg, src.resolve())

    for scope in ("@remotion", "@types"):
        scope_src = remotion_nm / scope
        if not scope_src.is_dir():
            continue
        scope_dst = nm_dir / scope
        scope_dst.mkdir(parents=True, exist_ok=True)
        for child in scope_src.iterdir():
            if child.is_dir() or child.is_symlink():
                _ensure_junction(scope_dst / child.name, child.resolve())


def create_motion_workspace(
    job_id: str,
    *,
    fps: int = 60,
    width: int = 1080,
    height: int = 1920,
    duration: float = 15.0,
    audio_path: str | Path | None = None,
    audio_bundle: dict[str, Any] | None = None,
) -> Path:
    """Create or ensure a sandboxed Remotion project workspace at jobs/{jobId}/ (M1)."""
    job_dir = resolve_job_dir(job_id)
    (job_dir / "src" / "data").mkdir(parents=True, exist_ok=True)
    (job_dir / "src" / "scenes").mkdir(parents=True, exist_ok=True)
    (job_dir / "public").mkdir(parents=True, exist_ok=True)
    (job_dir / "out").mkdir(parents=True, exist_ok=True)

    app_remotion = remotion_app_dir()
    remotion_nm = (app_remotion / "node_modules").resolve()
    if not remotion_nm.is_dir():
        raise HinaaError("REMOTION_MISSING", f"Shared Remotion node_modules missing at {remotion_nm}", 503, False)
    _populate_job_node_modules(job_dir, remotion_nm)

    remotion_pkg = (remotion_nm / "remotion").resolve()
    react_pkg = (remotion_nm / "react").resolve()
    react_dom_pkg = (remotion_nm / "react-dom").resolve()
    types_react_pkg = (remotion_nm / "@types" / "react").resolve()
    zod_pkg = (remotion_nm / "zod").resolve()
    types_root = (remotion_nm / "@types").resolve()

    motion_core_src = (project_root() / "packages" / "motion-core" / "src").resolve()
    dur_frames = max(1, int(math.ceil(float(duration) * int(fps))))

    pkg = {
        "name": f"hina-motion-{job_id}",
        "version": "1.0.0",
        "private": True,
        "type": "module",
        "scripts": {
            "typecheck": "tsc --noEmit",
            "render": "node render_job.mjs",
        },
    }
    tsconfig = {
        "compilerOptions": {
            "target": "ES2022",
            "module": "ES2022",
            "moduleResolution": "bundler",
            "jsx": "react-jsx",
            "strict": True,
            "skipLibCheck": True,
            "esModuleInterop": True,
            "resolveJsonModule": True,
            "noEmit": True,
            "typeRoots": ["./node_modules/@types", types_root.as_posix()],
            "paths": {
                "remotion": [remotion_pkg.as_posix() + "/dist/cjs/index.d.ts", "./node_modules/remotion/dist/cjs/index.d.ts"],
                "remotion/*": [remotion_pkg.as_posix() + "/*", "./node_modules/remotion/*"],
                "react": [types_react_pkg.as_posix() + "/index.d.ts", "./node_modules/@types/react/index.d.ts"],
                "react/jsx-runtime": [types_react_pkg.as_posix() + "/jsx-runtime.d.ts", "./node_modules/@types/react/jsx-runtime.d.ts"],
                "react-dom": [react_dom_pkg.as_posix(), "./node_modules/react-dom"],
                "zod": [zod_pkg.as_posix(), "./node_modules/zod"],
                "@hina/motion-core": [motion_core_src.as_posix() + "/index.ts"],
                "@hina/motion-core/remotion": [motion_core_src.as_posix() + "/remotion/index.tsx"],
                "@hina/motion-core/*": [motion_core_src.as_posix() + "/*"],
            },
        },
        "include": ["src/**/*.ts", "src/**/*.tsx"],
    }
    (job_dir / "package.json").write_text(json.dumps(pkg, indent=2), encoding="utf-8")
    (job_dir / "tsconfig.json").write_text(json.dumps(tsconfig, indent=2), encoding="utf-8")
    (job_dir / "render_job.mjs").write_text(_RENDER_JOB_MJS, encoding="utf-8")

    # Seed empty M5 data files if audio_bundle hasn't been written yet
    from .audio_inputs import write_audio_data_files

    if audio_bundle is not None:
        write_audio_data_files(job_dir / "src" / "data", audio_bundle)
    else:
        for name, default_obj in (
            ("beats.json", {"fps": fps, "bpm": 120, "duration": duration, "beats": [], "beat_frames": [], "downbeats": [], "downbeat_frames": []}),
            ("downbeats.json", {"fps": fps, "downbeats": [], "downbeat_frames": []}),
            ("onsets.json", {"fps": fps, "onsets": [], "onset_frames": []}),
            ("sections.json", {"drops": [], "drop_frames": [], "sections": []}),
            ("energy.json", {"fps": fps, "total_frames": dur_frames, "frames": []}),
            ("lyrics.json", {"fps": fps, "mode": "none", "word_count": 0, "words": []}),
        ):
            fp = job_dir / "src" / "data" / name
            if not fp.exists():
                fp.write_text(json.dumps(default_obj, indent=2), encoding="utf-8")

    audio_filename: str | None = None
    if audio_path is not None:
        src_audio = Path(audio_path).resolve()
        if src_audio.is_file():
            safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", src_audio.name)
            shutil.copy2(src_audio, job_dir / "public" / safe_name)
            audio_filename = safe_name

    # Starter entry files if missing
    index_ts = job_dir / "src" / "index.ts"
    if not index_ts.exists():
        index_ts.write_text('import { registerRoot } from "remotion";\nimport { RemotionRoot } from "./Root";\nregisterRoot(RemotionRoot);\n', encoding="utf-8")

    root_tsx = job_dir / "src" / "Root.tsx"
    if not root_tsx.exists():
        root_tsx.write_text(
            f'''import {{ Composition }} from "remotion";
import {{ Main }} from "./Main";

export const RemotionRoot = () => (
  <Composition
    id="Main"
    component={{Main}}
    fps={{{int(fps)}}}
    width={{{int(width)}}}
    height={{{int(height)}}}
    durationInFrames={{{dur_frames}}}
  />
);
''',
            encoding="utf-8",
        )

    main_tsx = job_dir / "src" / "Main.tsx"
    if not main_tsx.exists():
        audio_tag = f'<Audio src={{staticFile("{audio_filename}")}} />' if audio_filename else ""
        main_tsx.write_text(
            f'''import type React from "react";
import {{ AbsoluteFill, Audio, KatanaSlice, PostFX, staticFile }} from "@hina/motion-core/remotion";

export const Main: React.FC = () => (
  <AbsoluteFill style={{{{ background: "#05070e" }}}}>
    <KatanaSlice text="HINA MOTION" subtext="REMOTION CODE MODE" slashAtSec={{0.4}} />
    <PostFX grade="tealOrange" />
    {audio_tag}
  </AbsoluteFill>
);
''',
            encoding="utf-8",
        )

    meta = {
        "job_id": job_id,
        "fps": int(fps),
        "width": int(width),
        "height": int(height),
        "duration": float(duration),
        "duration_in_frames": dur_frames,
        "audio_file": audio_filename,
        "audio_source_path": str(Path(audio_path).resolve()) if audio_path else None,
        "motion_core_src": str(motion_core_src),
        "remotion_node_modules": str(remotion_nm),
    }
    (job_dir / "job_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return job_dir


def list_job_files(job_id: str, rel_dir: str = "") -> list[dict[str, Any]]:
    job_dir = resolve_job_dir(job_id)
    base = _resolve_in_job(job_dir, rel_dir, allow_root=True)
    if not base.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(job_dir).as_posix()
        if rel == "node_modules" or rel.startswith("node_modules/"):
            continue
        if p.is_file():
            out.append({"path": rel, "bytes": p.stat().st_size})
    return out


def read_job_file(job_id: str, rel_path: str, *, start_line: int | None = None, end_line: int | None = None) -> dict[str, Any]:
    job_dir = resolve_job_dir(job_id)
    target = _resolve_in_job(job_dir, rel_path)
    if not target.is_file():
        raise HinaaError("FILE_NOT_FOUND", f"File not found: {rel_path}", 404, False)
    text = target.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    if start_line is not None or end_line is not None:
        s = max(1, int(start_line or 1))
        e = min(len(lines), int(end_line or len(lines)))
        content = "\n".join(lines[s - 1 : e])
    else:
        s, e = 1, len(lines)
        content = text
    return {"path": rel_path, "total_lines": len(lines), "start_line": s, "end_line": e, "content": content}


def write_job_file(job_id: str, rel_path: str, content: str) -> dict[str, Any]:
    job_dir = resolve_job_dir(job_id)
    norm = rel_path.replace("\\", "/").lstrip("/")
    if norm in ("render_job.mjs", "package.json", "tsconfig.json", "job_meta.json"):
        raise HinaaError("SANDBOX_READONLY", f"Workspace harness file '{norm}' cannot be overwritten.", 400, False)
    target = _resolve_in_job(job_dir, norm)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"ok": True, "path": norm, "bytes": len(content.encode("utf-8")), "lines": len(content.splitlines())}


def edit_job_file(job_id: str, rel_path: str, target_text: str, replacement: str) -> dict[str, Any]:
    job_dir = resolve_job_dir(job_id)
    norm = rel_path.replace("\\", "/").lstrip("/")
    if norm in ("render_job.mjs", "package.json", "tsconfig.json", "job_meta.json"):
        raise HinaaError("SANDBOX_READONLY", f"Workspace harness file '{norm}' cannot be edited.", 400, False)
    target = _resolve_in_job(job_dir, norm)
    if not target.is_file():
        raise HinaaError("FILE_NOT_FOUND", f"File not found: {norm}", 404, False)
    src = target.read_text(encoding="utf-8")
    if target_text not in src:
        raise HinaaError("EDIT_TARGET_NOT_FOUND", f"Target snippet not found in {norm}.", 400, False)
    count = src.count(target_text)
    updated = src.replace(target_text, replacement, 1)
    target.write_text(updated, encoding="utf-8")
    return {"ok": True, "path": norm, "occurrences": count, "lines": len(updated.splitlines())}


def audit_job_sandbox(job_dir: Path) -> list[dict[str, Any]]:
    """Static guard ensuring Remotion code in src/ contains zero network/process escapes."""
    src_dir = job_dir / "src"
    if not src_dir.is_dir():
        return []
    violations: list[dict[str, Any]] = []
    for p in sorted(src_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in {".ts", ".tsx", ".js", ".mjs"}:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("/*"):
                continue
            for pat, msg in _FORBIDDEN_PATTERNS:
                if pat.search(line):
                    violations.append({
                        "file": p.relative_to(job_dir).as_posix(),
                        "line": idx,
                        "message": msg,
                    })
    return violations


def _sandbox_env(max_heap_mb: int = 3072) -> dict[str, str]:
    env = os.environ.copy()
    env["NODE_OPTIONS"] = f"--max-old-space-size={int(max_heap_mb)}"
    browser = _find_chromium_executable()
    if browser:
        env["REMOTION_BROWSER_EXECUTABLE"] = browser
    return env


def run_typecheck(job_id: str, *, timeout_s: int = 45) -> dict[str, Any]:
    job_dir = resolve_job_dir(job_id)
    violations = audit_job_sandbox(job_dir)
    if violations:
        return {"ok": False, "exit_code": 2, "sandbox_violations": violations, "errors": violations, "output": violations[0]["message"]}

    tsc_js = job_dir / "node_modules" / "typescript" / "bin" / "tsc"
    if not tsc_js.is_file():
        tsc_js = (remotion_app_dir() / "node_modules" / "typescript" / "bin" / "tsc").resolve()
    node_bin = shutil.which("node")
    if not node_bin or not tsc_js.is_file():
        raise HinaaError("TSC_UNAVAILABLE", f"TypeScript compiler missing at {tsc_js}", 503, False)

    try:
        proc = subprocess.run(
            [node_bin, str(tsc_js), "-p", str(job_dir / "tsconfig.json"), "--noEmit"],
            cwd=str(job_dir),
            env=_sandbox_env(2048),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": 124, "errors": [{"file": "tsconfig.json", "line": 0, "message": f"Typecheck timed out after {timeout_s}s"}], "output": "Typecheck timed out."}

    combined = "\n".join(x for x in (proc.stdout, proc.stderr) if x).strip()
    errors: list[dict[str, Any]] = []
    for ln in combined.splitlines():
        m = re.match(r"^(.+?)\((\d+),(\d+)\):\s+error\s+(TS\d+):\s+(.+)$", ln.strip())
        if m:
            errors.append({"file": m.group(1), "line": int(m.group(2)), "col": int(m.group(3)), "code": m.group(4), "message": m.group(5)})
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "errors": errors,
        "output": combined[-2000:],
    }


def _run_render_node(job_dir: Path, action: str, opts: dict[str, Any], *, timeout_s: int = 240) -> dict[str, Any]:
    violations = audit_job_sandbox(job_dir)
    if violations:
        raise HinaaError("SANDBOX_CODE_VIOLATION", f"{violations[0]['file']}:{violations[0]['line']} {violations[0]['message']}", 400, False)

    node_bin = shutil.which("node")
    if not node_bin:
        raise HinaaError("NODE_UNAVAILABLE", "Node.js binary not found on PATH.", 503, False)

    opts_file = job_dir / "out" / f"_opts_{action}_{int(time.time() * 1000)}.json"
    opts_file.parent.mkdir(parents=True, exist_ok=True)
    meta = json.loads((job_dir / "job_meta.json").read_text(encoding="utf-8")) if (job_dir / "job_meta.json").is_file() else {}
    opts = {
        **opts,
        "motionCoreSrc": meta.get("motion_core_src"),
        "remotionNodeModules": meta.get("remotion_node_modules") or str((remotion_app_dir() / "node_modules").resolve()),
    }
    opts_file.write_text(json.dumps(opts, ensure_ascii=False), encoding="utf-8")

    try:
        proc = subprocess.run(
            [node_bin, str(job_dir / "render_job.mjs"), action, str(opts_file)],
            cwd=str(job_dir),
            env=_sandbox_env(3072),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HinaaError("RENDER_TIMEOUT", f"Remotion {action} timed out after {timeout_s}s.", 504, True) from exc
    finally:
        opts_file.unlink(missing_ok=True)

    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    last_json: dict[str, Any] = {}
    for ln in reversed(lines):
        if ln.startswith("{") and ln.endswith("}"):
            try:
                last_json = json.loads(ln)
                if last_json.get("ok"):
                    break
            except Exception:
                pass
    if proc.returncode != 0 or not last_json.get("ok"):
        err_tail = ((proc.stderr or "") + "\n" + (proc.stdout or ""))[-1500:]
        raise HinaaError("REMOTION_RENDER_FAILED", f"Remotion {action} failed (exit={proc.returncode}): {err_tail}", 500, True)
    return last_json


def render_still_frame(job_id: str, *, frame: int = 0, out_rel: str | None = None, scale: float = 1.0) -> dict[str, Any]:
    job_dir = resolve_job_dir(job_id)
    rel = out_rel or f"out/still_f{int(frame):05d}.png"
    res = _run_render_node(job_dir, "still", {"frame": int(frame), "outPath": rel, "scale": float(scale)}, timeout_s=60)
    return {**res, "rel_path": rel}


def render_preview_clip(
    job_id: str,
    *,
    frame_range: tuple[int, int] | None = None,
    scale: float = 0.5,
    out_rel: str = "out/preview.mp4",
) -> dict[str, Any]:
    job_dir = resolve_job_dir(job_id)
    opts: dict[str, Any] = {"outPath": out_rel, "scale": float(scale), "muted": True}
    if frame_range is not None:
        opts["frameRange"] = [int(frame_range[0]), int(frame_range[1])]
    res = _run_render_node(job_dir, "preview", opts, timeout_s=120)
    return {**res, "rel_path": out_rel}


def render_final_video(
    job_id: str,
    *,
    out_rel: str = "out/final.mp4",
    target_lufs: float = -14.0,
) -> dict[str, Any]:
    """Render full-res 60fps MP4 in sandbox and normalize/mux audio to -14 LUFS via two-pass FFmpeg."""
    job_dir = resolve_job_dir(job_id)
    meta = json.loads((job_dir / "job_meta.json").read_text(encoding="utf-8"))
    video_only_rel = "out/_final_video_only.mp4"
    render_res = _run_render_node(job_dir, "final", {"outPath": video_only_rel, "scale": 1.0, "muted": True}, timeout_s=300)
    video_only_path = job_dir / video_only_rel
    final_path = _resolve_in_job(job_dir, out_rel)
    final_path.parent.mkdir(parents=True, exist_ok=True)

    audio_src = None
    if meta.get("audio_source_path") and Path(str(meta["audio_source_path"])).is_file():
        audio_src = Path(str(meta["audio_source_path"]))
    elif meta.get("audio_file") and (job_dir / "public" / str(meta["audio_file"])).is_file():
        audio_src = job_dir / "public" / str(meta["audio_file"])

    loudnorm_receipt: dict[str, Any] = {}
    if audio_src is not None:
        loudnorm_receipt = normalize_and_mux_audio(
            video_only_path,
            audio_src,
            final_path,
            target_lufs=target_lufs,
            duration_seconds=float(meta.get("duration") or 15.0),
        )
    else:
        # Silent AAC track normalized cleanly or faststart copy so downstream containers are uniform
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            dur = float(meta.get("duration") or 15.0)
            subprocess.run(
                [
                    ffmpeg, "-y", "-loglevel", "error",
                    "-i", str(video_only_path),
                    "-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=44100:duration={dur:.3f}",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final_path),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            )
        else:
            shutil.copy2(video_only_path, final_path)

    return {
        **render_res,
        "path": str(final_path),
        "rel_path": out_rel,
        "loudness": loudnorm_receipt,
    }


def extract_frames_from_video(
    job_id: str,
    *,
    video_rel: str = "out/preview.mp4",
    timestamps_sec: list[float] | None = None,
    out_dir_rel: str = "out/extracted",
) -> list[dict[str, Any]]:
    job_dir = resolve_job_dir(job_id)
    vpath = _resolve_in_job(job_dir, video_rel)
    if not vpath.is_file():
        raise HinaaError("VIDEO_NOT_FOUND", f"Video not found: {video_rel}", 404, False)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HinaaError("FFMPEG_MISSING", "ffmpeg is required to extract frames.", 503, False)

    out_dir = _resolve_in_job(job_dir, out_dir_rel)
    out_dir.mkdir(parents=True, exist_ok=True)
    times = [max(0.0, float(t)) for t in (timestamps_sec or [0.2, 1.5, 4.0, 7.5, 11.0, 14.0])]
    extracted: list[dict[str, Any]] = []
    for idx, t in enumerate(times[:24]):
        fp = out_dir / f"frame_{idx:03d}_{t:.2f}s.png"
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-ss", f"{t:.4f}", "-i", str(vpath), "-frames:v", "1", str(fp)],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        if fp.is_file() and fp.stat().st_size > 0:
            extracted.append({"t": round(t, 3), "rel_path": fp.relative_to(job_dir).as_posix(), "path": str(fp)})
    return extracted


def build_contact_sheet(
    job_id: str,
    *,
    frame_paths: list[dict[str, Any]],
    out_rel: str = "out/contact_sheet.png",
    columns: int = 4,
    thumb_width: int = 360,
) -> dict[str, Any]:
    """Assemble timestamped contact sheet PNG from extracted frames (M2 / M6)."""
    job_dir = resolve_job_dir(job_id)
    out_path = _resolve_in_job(job_dir, out_rel)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    loaded: list[tuple[str, Image.Image]] = []
    for item in frame_paths[:24]:
        p = Path(str(item.get("path") or "")) if item.get("path") else _resolve_in_job(job_dir, str(item.get("rel_path") or ""))
        if not p.is_file():
            continue
        im = Image.open(p).convert("RGB")
        im.load()
        label = str(item.get("label") or f"{float(item.get('t') or 0):.2f}s")
        loaded.append((label, im))

    if not loaded:
        raise HinaaError("NO_FRAMES", "No frames available to build contact sheet.", 400, False)

    cols = max(1, min(6, int(columns)))
    rows = int(math.ceil(len(loaded) / cols))
    sample_w, sample_h = loaded[0][1].size
    th = max(120, int(round(thumb_width * (sample_h / max(1, sample_w)))))
    pad = 12
    sheet_w = cols * thumb_width + (cols + 1) * pad
    sheet_h = rows * th + (rows + 1) * pad
    canvas = Image.new("RGB", (sheet_w, sheet_h), (12, 14, 20))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=22)

    for idx, (label, im) in enumerate(loaded):
        r = idx // cols
        c = idx % cols
        x = pad + c * (thumb_width + pad)
        y = pad + r * (th + pad)
        resized = im.resize((thumb_width, th), Image.Resampling.LANCZOS)
        canvas.paste(resized, (x, y))
        draw.rectangle([x, y, x + min(thumb_width, len(label) * 14 + 16), y + 30], fill=(8, 10, 16))
        draw.text((x + 6, y + 4), label, fill=(255, 255, 255), font=font)

    canvas.save(out_path, format="PNG")
    return {
        "ok": True,
        "path": str(out_path),
        "rel_path": out_rel,
        "count": len(loaded),
        "width": sheet_w,
        "height": sheet_h,
    }
