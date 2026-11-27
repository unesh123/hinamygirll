/** Typed HTTP client matching HINA Motion Studio FastAPI endpoints & shared JSON Schema. */

export type AspectRatioKey = "9:16" | "16:9" | "1:1";

export interface PaletteSummary {
  name: string;
  bg: string;
  text: string;
  accent: string;
}

export interface MotionStudioCapabilities {
  versions: number[];
  limits: {
    v1_max_duration_s: number;
    v2_max_duration_s: number;
  };
  aspects: Record<AspectRatioKey, { width: number; height: number }>;
  easings: string[];
  motions: string[];
  layer_kinds: string[];
  atmospheres: string[];
  particle_presets: string[];
  transitions: string[];
  cameras: string[];
  palettes: PaletteSummary[];
}

export interface MotionValidateResponse {
  valid: boolean;
  repaired: boolean;
  version?: number;
  duration_s?: number;
  scene_count?: number;
  warnings: string[];
  errors?: Array<Record<string, unknown>>;
  composition?: Record<string, unknown>;
}

export interface MotionPlanResponse {
  composition: Record<string, unknown>;
  meta: {
    aspect: AspectRatioKey;
    width: number;
    height: number;
    fps: number;
    palette: string;
    atmosphere_seed: string;
    warnings: string[];
  };
  warnings: string[];
  preview_html: string;
}

export interface LoudnessMeasurement {
  integrated_lufs: number;
  true_peak_db: number | null;
  lra_lu: number | null;
  target_lufs: number;
}

export interface AudioReceipt {
  codec: string | null;
  channels: number;
  sample_rate_hz: number | null;
  source_kind: "none" | "file" | "preset";
  preset_name: string | null;
  loudness: LoudnessMeasurement | null;
}

export interface MotionRenderReceipt {
  schema_version: 1;
  rendered: boolean;
  renderer: string;
  asset_id: string | null;
  mp4_path: string | null;
  download_url: string | null;
  width: number;
  height: number;
  fps: number;
  duration_s: number;
  frame_count: number;
  video_codec: string | null;
  size_bytes: number;
  sha256: string;
  audio: AudioReceipt | null;
  beats_count: number;
  bpm: number | null;
  warnings: string[];
  render_seconds: number | null;
  ffprobe_verified: boolean;
  created_at: string;
}

export interface MotionRenderResponse {
  status: string;
  stage: string;
  renderer: string;
  asset_id: string;
  filename: string;
  download_url: string;
  url: string;
  disk_path?: string;
  receipt: MotionRenderReceipt;
  summary: string;
}

export interface VaultAsset {
  asset_id: string;
  root_label: string;
  rel_path: string;
  filename: string;
  media_type: "image" | "video" | "audio";
  extension: string;
  width: number | null;
  height: number | null;
  orientation: "portrait" | "landscape" | "square" | "audio";
  duration_seconds: number | null;
  size_bytes: number;
  sha256: string;
  tags: string[];
  source_license: string;
}

export interface MotionVaultResponse {
  roots_configured: string[];
  indexed_count: number;
  assets: VaultAsset[];
  note: string;
}

async function postJson<T>(url: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const parsed = (await res.json()) as { detail?: string; error?: string };
      detail = parsed.detail || parsed.error || detail;
    } catch {
      // keep status message
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function planMotionBrief(
  payload: {
    brief: string;
    aspect: AspectRatioKey;
    palette?: string;
    duration_seconds?: number;
    fps?: number;
  },
  signal?: AbortSignal,
): Promise<MotionPlanResponse> {
  return postJson<MotionPlanResponse>("/api/v1/motion-studio/plan", payload, signal);
}

export function validateMotionComposition(
  payload: {
    composition_json: Record<string, unknown>;
    width: number;
    height: number;
    auto_repair: boolean;
  },
  signal?: AbortSignal,
): Promise<MotionValidateResponse> {
  return postJson<MotionValidateResponse>("/api/v1/motion-studio/validate", payload, signal);
}

export function renderMotionComposition(
  payload: {
    title: string;
    composition_json?: Record<string, unknown>;
    creative_brief?: string;
    aspect: AspectRatioKey;
    palette?: string;
    fps: number;
    preview: boolean;
    audio_preset: string;
    normalize_audio: boolean;
  },
  signal?: AbortSignal,
): Promise<MotionRenderResponse> {
  return postJson<MotionRenderResponse>("/api/v1/motion-studio/render", payload, signal);
}
