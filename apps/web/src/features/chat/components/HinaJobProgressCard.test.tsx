import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";
import { HinaJobProgressCard } from "./HinaJobProgressCard";

// Mock api methods
vi.mock("@/lib/api", () => ({
  hinaEventSource: vi.fn(() => ({
    addEventListener: vi.fn(),
    close: vi.fn(),
  })),
  hinaFetch: vi.fn(async (url: string, opts?: any) => {
    if (url.includes("/retry")) {
      return {
        ok: true,
        json: async () => ({
          job_id: "new_job_456",
          status: "running",
          progress: 0,
        }),
      };
    }
    return {
      ok: true,
      json: async () => ({ status: "interrupted", progress: 50 }),
    };
  }),
  withTokenUrl: (url: string) => url,
}));

describe("HinaJobProgressCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders interrupted status with Retry button on startup interruption", () => {
    render(
      <HinaJobProgressCard
        jobId="job_interrupted_1"
        toolName="Kinetic Reel"
        initialStatus="interrupted"
        initialMessage="Interrupted by backend restart"
        initialProgress={45}
      />
    );

    expect(screen.getByText("INTERRUPTED")).toBeDefined();
    expect(screen.getByText("Interrupted by backend restart")).toBeDefined();
    expect(screen.getByText("Retry")).toBeDefined();
  });

  it("triggers retry endpoint when Retry button is clicked", async () => {
    const { hinaFetch } = await import("@/lib/api");

    render(
      <HinaJobProgressCard
        jobId="job_interrupted_1"
        toolName="Kinetic Reel"
        initialStatus="interrupted"
        initialMessage="Interrupted by backend restart"
      />
    );

    const retryBtn = screen.getByText("Retry");
    await fireEvent.click(retryBtn);

    expect(hinaFetch).toHaveBeenCalledWith(
      "/v1/jobs/job_interrupted_1/retry",
      expect.objectContaining({ method: "POST" })
    );
  });
});
