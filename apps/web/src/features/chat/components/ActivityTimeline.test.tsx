import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ActivityTimeline, type TimelineStep } from "./ActivityTimeline";

const runningStep: TimelineStep = {
  id: "step-term",
  toolName: "terminal_execute",
  title: "Ran list chat components",
  verb: "Ran",
  target: "list chat components",
  meta: "exit 0",
  status: "running",
  parameters: { command: 'Get-ChildItem -Path "apps/web" | Select-Object Name' },
  thought: "Checking where the chat components are stored...",
};

const completedSteps: TimelineStep[] = [
  {
    id: "step-read",
    toolName: "read_file",
    title: "Analyzed react_runner.py #L870–915",
    verb: "Analyzed",
    target: "react_runner.py #L870–915",
    meta: "· 45 lines",
    status: "completed",
    durationMs: 42,
    parameters: { file_path: "react_runner.py", offset_line: 870, line_count: 45 },
    result: { content: "async def run(self, goal): pass", total_lines: 45 },
  },
  {
    id: "step-edit",
    toolName: "edit_file",
    title: "Edited services.py +3 −1",
    verb: "Edited",
    target: "services.py",
    meta: "+3 −1",
    status: "completed",
    durationMs: 25,
    parameters: {
      file_path: "services.py",
      target: "old_code()",
      replacement: "new_optimized_code()\nlog_step()\nemit()",
    },
    result: { status: "success" },
  },
];

const failedStep: TimelineStep = {
  id: "step-fail",
  toolName: "terminal_execute",
  title: "Ran pytest on security auth",
  verb: "Ran",
  target: "pytest on security auth",
  meta: "exit 1",
  status: "failed",
  error: "1 test failed in test_security_auth.py",
  parameters: { command: "pytest tests/test_security_auth.py" },
  result: { exit_code: 1, stderr: "AssertionError: 403 != 200" },
};

describe("ActivityTimeline", () => {
  it("renders null when steps is empty", () => {
    const { container } = render(<ActivityTimeline steps={[]} />);
    expect(container.firstChild).toBeNull();
  });

  it("renders running state with live indicator and header", () => {
    render(<ActivityTimeline steps={[runningStep]} isLive={true} />);
    expect(screen.getByTestId("activity-timeline")).toBeInTheDocument();
    expect(screen.getByText("Ran list chat components")).toBeInTheDocument();
    expect(screen.getByText("running")).toBeInTheDocument();
  });

  it("renders completed state with worked duration and step count", () => {
    render(<ActivityTimeline steps={completedSteps} isLive={false} defaultExpanded={true} />);
    expect(screen.getByText(/Worked for/i)).toBeInTheDocument();
    expect(screen.getByText(/2 steps/i)).toBeInTheDocument();
    expect(screen.getByText("Analyzed")).toBeInTheDocument();
    expect(screen.getByText("react_runner.py #L870–915")).toBeInTheDocument();
    expect(screen.getByText("Edited")).toBeInTheDocument();
    expect(screen.getByText("services.py")).toBeInTheDocument();
  });

  it("renders failed state with alert indicator", () => {
    render(<ActivityTimeline steps={[failedStep]} isLive={false} defaultExpanded={true} />);
    expect(screen.getByText("failed")).toBeInTheDocument();
    expect(screen.getByText("pytest on security auth")).toBeInTheDocument();
  });

  it("shows model reasoning summary between steps", () => {
    render(<ActivityTimeline steps={[runningStep]} isLive={true} />);
    expect(screen.getByText(/Checking where the chat components are stored/i)).toBeInTheDocument();
  });

  it("expands inline drawer when a compact step line is clicked", () => {
    render(<ActivityTimeline steps={[runningStep]} isLive={true} />);
    
    // Click step line to expand drawer
    const stepLine = screen.getByText("list chat components");
    fireEvent.click(stepLine);

    // Verify terminal prompt is revealed in expanded drawer
    expect(screen.getByText(/APPS\\HINAMYGIRL/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /copy/i })).toBeInTheDocument();
  });

  it("expands edit diff drawer inline with additions and deletions", () => {
    render(<ActivityTimeline steps={completedSteps} isLive={false} defaultExpanded={true} />);

    // Click edit step to expand diff
    const editLine = screen.getByText("services.py");
    fireEvent.click(editLine);

    // Verify diff lines are rendered
    expect(screen.getByText(/- old_code\(\)/i)).toBeInTheDocument();
    expect(screen.getByText(/\+ new_optimized_code\(\)/i)).toBeInTheDocument();
  });

  it("toggles timeline visibility when header is clicked", () => {
    render(<ActivityTimeline steps={completedSteps} isLive={false} defaultExpanded={false} />);
    
    // Initially collapsed: steps are not visible
    expect(screen.queryByText("react_runner.py #L870–915")).not.toBeInTheDocument();

    // Click header to open
    const header = screen.getByText(/Worked for/i);
    fireEvent.click(header);

    // Steps are now visible
    expect(screen.getByText("react_runner.py #L870–915")).toBeInTheDocument();
  });

  it("calls onCancel when live cancel button is clicked", () => {
    const onCancel = vi.fn();
    render(<ActivityTimeline steps={[runningStep]} isLive={true} onCancel={onCancel} />);
    const cancelBtn = screen.getByRole("button", { name: /cancel/i });
    fireEvent.click(cancelBtn);
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("renders InlineApprovalCard when step is waiting_approval and handles approve", () => {
    const onResolve = vi.fn();
    const waitingStep: TimelineStep = {
      id: "step-approval",
      toolName: "terminal_execute",
      title: "Ran del /f database.sqlite",
      status: "waiting_approval",
      parameters: { command: "del /f database.sqlite" },
      approvalRequest: {
        challengeId: "chal-999",
        toolName: "terminal_execute",
        parameters: { command: "del /f database.sqlite" },
        riskLevel: "DANGEROUS",
        explanation: "Action modifies or executes shell commands on the host environment.",
        countdownSeconds: 300,
        untrustedContentWarning: true,
      },
    };

    render(
      <ActivityTimeline
        steps={[waitingStep]}
        isLive={true}
        onResolveApproval={onResolve}
      />
    );

    // Verify approval card presence
    expect(screen.getByTestId("inline-approval-card")).toBeInTheDocument();
    expect(screen.getByText(/HUMAN APPROVAL REQUIRED/i)).toBeInTheDocument();
    expect(screen.getByText("DANGEROUS")).toBeInTheDocument();
    expect(screen.getByText(/UNTRUSTED CONTENT WARNING/i)).toBeInTheDocument();

    // Click Approve button
    const approveBtn = screen.getByTestId("approval-approve-btn");
    fireEvent.click(approveBtn);
    expect(onResolve).toHaveBeenCalledWith("chal-999", true, expect.any(String));
  });

  it("handles denial from InlineApprovalCard", () => {
    const onResolve = vi.fn();
    const waitingStep: TimelineStep = {
      id: "step-approval-deny",
      toolName: "terminal_execute",
      title: "Ran del /f database.sqlite",
      status: "waiting_approval",
      parameters: { command: "del /f database.sqlite" },
      approvalRequest: {
        challengeId: "chal-888",
        toolName: "terminal_execute",
        parameters: { command: "del /f database.sqlite" },
        riskLevel: "DANGEROUS",
        explanation: "Action modifies host files.",
        countdownSeconds: 300,
        untrustedContentWarning: false,
      },
    };

    render(
      <ActivityTimeline
        steps={[waitingStep]}
        isLive={true}
        onResolveApproval={onResolve}
      />
    );

    // Click Deny button
    const denyBtn = screen.getByTestId("approval-deny-btn");
    fireEvent.click(denyBtn);
    expect(onResolve).toHaveBeenCalledWith("chal-888", false, expect.any(String));
  });
});
