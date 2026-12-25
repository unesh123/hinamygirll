import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const [, , propsPath, outPath, mode = "final"] = process.argv;

if (!propsPath || !outPath) {
  console.error("Usage: node render.mjs <props.json> <outPath> [preview|final|h265]");
  process.exit(2);
}

function findFallbackBrowser() {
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

const inputProps = JSON.parse(fs.readFileSync(path.resolve(propsPath), "utf8"));
const browserExecutable = findFallbackBrowser();
const publicDir = path.resolve(__dirname, "public");
fs.mkdirSync(publicDir, { recursive: true });

process.stdout.write(JSON.stringify({ stage: "bundle_start" }) + "\n");
const serveUrl = await bundle({
  entryPoint: path.resolve(__dirname, "src/index.ts"),
  publicDir,
});

const composition = await selectComposition({
  serveUrl,
  id: "Main",
  inputProps,
  ...(browserExecutable ? { browserExecutable } : {}),
});

const normalizedMode = String(mode || "final").toLowerCase();
const isPreview = normalizedMode === "preview";
const isProres = normalizedMode === "prores";
const isH265 = normalizedMode === "h265";

fs.mkdirSync(path.dirname(path.resolve(outPath)), { recursive: true });

await renderMedia({
  composition,
  serveUrl,
  inputProps,
  outputLocation: path.resolve(outPath),
  codec: isProres ? "prores" : isH265 ? "h265" : "h264",
  ...(isProres ? { proResProfile: "4444" } : {}),
  ...(!isProres ? { crf: isPreview ? 26 : 16 } : {}),
  scale: isPreview ? 0.5 : 1,
  pixelFormat: "yuv420p",
  concurrency: Math.max(1, Math.min(4, os.cpus().length)),
  ...(browserExecutable ? { browserExecutable } : {}),
  onProgress: ({ progress, renderedFrames, encodedFrames }) => {
    process.stdout.write(
      JSON.stringify({ progress, renderedFrames, encodedFrames }) + "\n",
    );
  },
});

process.stdout.write(
  JSON.stringify({
    done: true,
    out: path.resolve(outPath),
    width: isPreview ? Math.floor(composition.width / 2) : composition.width,
    height: isPreview ? Math.floor(composition.height / 2) : composition.height,
    fps: composition.fps,
    durationInFrames: composition.durationInFrames,
  }) + "\n",
);
