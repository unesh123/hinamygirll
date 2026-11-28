import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { ResponseEnvelopeRenderer } from "./ResponseEnvelopeRenderer";

describe("ResponseEnvelopeRenderer", () => {
  it("renders coding_task blocks using the Antigravity ActivityTimeline stream", () => {
    const rawEnvelope = JSON.stringify({
      status: "running",
      data: {
        taskType: "coding_task",
        goal: "Refactor API router",
        status: "running",
        steps: [
          {
            id: "step-1",
            title: "Analyzed react_runner.py #L870-915",
            status: "completed",
          },
          {
            id: "step-2",
            title: "Ran list chat components",
            status: "running",
            details: "AgentActivityCard.tsx\nActivityTimeline.tsx\nComposer.tsx",
          },
        ],
      },
    });

    render(<ResponseEnvelopeRenderer rawText={rawEnvelope} />);

    // Verified ActivityTimeline renders with test id
    expect(screen.getByTestId("activity-timeline")).toBeInTheDocument();
    expect(screen.getByText(/react_runner\.py/i)).toBeInTheDocument();
    expect(screen.getByText(/list chat components/i)).toBeInTheDocument();
  });

  it("renders plain markdown when input is standard text", () => {
    render(<ResponseEnvelopeRenderer rawText="Hello world, I am HINA." />);
    expect(screen.getByText(/Hello world, I am HINA\./i)).toBeInTheDocument();
  });
});
