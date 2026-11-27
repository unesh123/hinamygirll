import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import MotionStudioPage from "./MotionStudioPage";

const CAPS = {
  versions: [1, 2],
  limits: { v1_max_duration_s: 30, v2_max_duration_s: 90 },
  aspects: {
    "9:16": { width: 1080, height: 1920 },
    "16:9": { width: 1920, height: 1080 },
    "1:1": { width: 1080, height: 1080 },
  },
  easings: ["linear", "cubic", "expo", "spring", "bounceOut"],
  motions: ["mask_rise", "scale_blur_in", "slice_in"],
  layer_kinds: ["text", "particles", "poly"],
  atmospheres: ["bokeh", "rain", "stars"],
  particle_presets: ["sparks", "sakura"],
  transitions: ["cut", "wipe"],
  cameras: ["dolly", "orbit"],
  palettes: [{ name: "obsidian", bg: "#0b0f1c", text: "#f8fafc", accent: "#22d3ee" }],
};

const VAULT = {
  roots_configured: [],
  indexed_count: 0,
  assets: [],
  note: "Configure local stock paths explicitly before indexing; empty by default.",
};

describe("MotionStudioPage", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/capabilities")) {
          return { ok: true, status: 200, json: async () => CAPS } as Response;
        }
        if (url.endsWith("/vault")) {
          return { ok: true, status: 200, json: async () => VAULT } as Response;
        }
        if (url.endsWith("/plan")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              composition: { version: 2, scenes: [{ duration: 3, layers: [{ kind: "text", text: "DEMO" }] }] },
              meta: { aspect: "9:16", width: 1080, height: 1920, fps: 30, palette: "obsidian", atmosphere_seed: "bokeh", warnings: [] },
              warnings: [],
              preview_html: "<!doctype html><html><body>Preview</body></html>",
            }),
          } as Response;
        }
        if (url.endsWith("/render")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              status: "success",
              stage: "preview_render",
              renderer: "hina_motion_studio_local",
              asset_id: "asset-ui1",
              filename: "demo.mp4",
              download_url: "/v1/creative/assets/asset-ui1/download",
              url: "/v1/creative/assets/asset-ui1/download",
              summary: "Rendered 1080x1920 H264 MP4; 3.00s (90 frames @ 30 fps); 120000 bytes; audio AAC 2ch (-14.01 LUFS).",
              receipt: {
                schema_version: 1,
                rendered: true,
                renderer: "hina_motion_studio_local",
                asset_id: "asset-ui1",
                mp4_path: "/tmp/demo.mp4",
                download_url: "/v1/creative/assets/asset-ui1/download",
                width: 1080,
                height: 1920,
                fps: 30,
                duration_s: 3.0,
                frame_count: 90,
                video_codec: "h264",
                size_bytes: 120000,
                sha256: "abcdef0123456789abcdef0123456789",
                audio: {
                  codec: "aac",
                  channels: 2,
                  sample_rate_hz: 96000,
                  source_kind: "preset",
                  preset_name: "kinetic_pulse",
                  loudness: { integrated_lufs: -14.01, true_peak_db: -1.0, lra_lu: 1.2, target_lufs: -14.0 },
                },
                beats_count: 0,
                bpm: null,
                warnings: [],
                render_seconds: 1.5,
                ffprobe_verified: true,
                created_at: "2026-11-27T00:00:00Z",
              },
            }),
          } as Response;
        }
        return { ok: false, status: 404, json: async () => ({}) } as Response;
      }),
    );
  });

  afterEach(() => vi.unstubAllGlobals());

  it("loads capabilities, plans a v2 composition, shows opt-in vault state, and renders verified receipt", async () => {
    render(<MotionStudioPage />);

    expect(await screen.findByText("90s")).toBeInTheDocument();
    expect(screen.getByText(/Configure local stock paths explicitly/i)).toBeInTheDocument();
    expect(screen.getByText(/No MP4 rendered yet/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Plan v2 Scenes/i }));
    await waitFor(() => expect(screen.getByTitle("HINA Motion Studio Preview")).toBeInTheDocument());

    await userEvent.click(screen.getByRole("button", { name: /Render MP4/i }));
    await waitFor(() => expect(screen.getByText(/ffprobe verified/i)).toBeInTheDocument());
    expect(screen.getAllByText(/AAC 2ch \(-14\.01 LUFS\)/)).toHaveLength(2);
  });
});
