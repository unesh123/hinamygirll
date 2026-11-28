import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ShellRoutes } from "./ShellApp";
import { shell } from "./store";

vi.mock("../App", () => ({ default: () => <div data-testid="legacy-app">legacy app</div> }));

const sampleTelemetry = {
  ok: true,
  system: {
    cpu_percent: 18.4,
    memory_percent: 42.1,
    memory_used_gb: 6.7,
    memory_total_gb: 16.0,
    disk_percent: 67.0,
    disk_free_gb: 120.5,
    network_sent_mb: 12.2,
    network_recv_mb: 48.9,
  },
  router: { mode: "Smart", active_model: "claude-fable-5" },
  jobs: [
    {
      job_id: "job_tc_1",
      tool_name: "trendclip_batch_slice",
      status: "running",
      progress: 65,
      message: "Rendering clip 8/12",
    },
  ],
  pending_approvals: [],
  continuity: {
    active_repo_dir: "trendclip-studio",
    last_topic: "GTA 6 clips",
    recent_artifacts: [
      { path: "GTA6_Best_Moments_Clips/CLIPS_INDEX.md", kind: "clip_catalog", label: "GTA6 (14 clips)" },
    ],
  },
  toolchains: { python: { available: true, version: "3.14.4" }, ffmpeg: { available: true, version: "ready" } },
  counts: { trendclip_projects: 2, scraper_projects: 1, active_jobs: 1, pending_approvals: 0 },
};

beforeEach(() => {
  localStorage.clear();
  shell.reset();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/cockpit/telemetry")) {
        return new Response(JSON.stringify(sampleTelemetry), { status: 200 });
      }
      return new Response(JSON.stringify({ ok: true, projects: [] }), { status: 200 });
    }),
  );
});

afterEach(() => vi.unstubAllGlobals());

describe("Hina OS Cockpit & Studio Routes", () => {
  it("renders Hina OS cockpit (/os) with live telemetry cards and Health inspector", async () => {
    render(
      <MemoryRouter initialEntries={["/os"]}>
        <ShellRoutes />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: /What would you like to build today/i })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("18.4%")).toBeInTheDocument());
    expect(screen.getByRole("heading", { name: /Live Execution/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Generated Artifacts/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Approval Gate/i })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: /Files/i }));
    expect(screen.getByText("trendclip-studio")).toBeInTheDocument();
  });

  it("renders TrendClip Studio (/trendclip) and Google Maps Scraper (/scraper)", async () => {
    render(
      <MemoryRouter initialEntries={["/trendclip"]}>
        <ShellRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { name: /Turn trending videos into review-ready shorts/i })).toBeInTheDocument();
    expect(screen.getByText(/Chrome YouTube session/i)).toBeInTheDocument();

    render(
      <MemoryRouter initialEntries={["/scraper"]}>
        <ShellRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { name: /Structured Google Maps Lead Engine/i })).toBeInTheDocument();
  });
});
