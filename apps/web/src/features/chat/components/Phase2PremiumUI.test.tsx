import { render, screen, act, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { HinaBrainThinking } from "../../../components/ui/HinaBrainThinking";
import { AgentActivityCard } from "./AgentActivityCard";
import { HinaOrb } from "../../../components/three/HinaOrb";
import { createInitialAgentTurnState, reduceAgentTurnEvent } from "../contracts/agentEvents";

describe("Phase 2 Premium Agent UI", () => {
  it("reduces thought.delta and render.progress into AgentTurnState", () => {
    let state = createInitialAgentTurnState();
    state = reduceAgentTurnEvent(state, { type: "turn.started", turnId: "t1" });
    state = reduceAgentTurnEvent(state, { type: "thought.delta", text: "Planning architecture..." });
    state = reduceAgentTurnEvent(state, {
      type: "render.progress",
      shot: "Scene 1",
      pct: 0.45,
      thumb: "/thumbs/s1.jpg",
    });
    expect(state.thought).toContain("Planning architecture...");
    expect(state.renders).toHaveLength(1);
    expect(state.renders[0]).toMatchObject({ shot: "Scene 1", pct: 0.45, thumb: "/thumbs/s1.jpg" });
  });

  it("shows live shimmer text and advancing running timer in HinaBrainThinking", () => {
    vi.useFakeTimers();
    try {
      render(<HinaBrainThinking isLive thought="Inspecting event bus..." />);
      expect(screen.getByText("Hina is thinking & synthesizing...")).toHaveClass("thinking-shimmer-text");
      act(() => {
        vi.advanceTimersByTime(1200);
      });
      expect(screen.getByTestId("thinking-timer-badge").textContent).toMatch(/1\.[12]s/);
    } finally {
      vi.useRealTimers();
    }
  });

  it("renders AgentActivityCard with gradient border and render progress bar", () => {
    render(
      <AgentActivityCard
        isActive
        steps={[
          {
            id: "s1",
            toolName: "render_code_animation",
            title: "Rendering 60fps animation",
            status: "running",
            message: "Shot 1 / 4",
            stepNumber: 1,
            totalSteps: 2,
          },
        ]}
        renderProgress={{ shot: "Hero Katana Cut", pct: 0.65 }}
      />
    );
    const card = screen.getByTestId("agent-activity-card");
    expect(card).toHaveClass("hina-glass");
    expect(card).toHaveClass("hina-gradient-border");
    const rp = screen.getByTestId("render-progress-card");
    expect(rp.textContent).toContain("Rendering Hero Katana Cut");
    expect(rp.textContent).toContain("65%");
  });

  it("renders HinaOrb safely with canvas fallback in non-WebGL environments", () => {
    render(<HinaOrb mode="thinking" audioLevel={0.4} size={180} />);
    expect(screen.getByTestId("hina-orb-fallback")).toBeInTheDocument();
  });
});
