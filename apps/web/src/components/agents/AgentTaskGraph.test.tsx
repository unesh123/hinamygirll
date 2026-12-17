import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AgentTaskGraph, type TaskNodeData } from "./AgentTaskGraph";

describe("simulated agent receipts", () => {
  it("labels a completed simulation visibly", () => {
    const node: TaskNodeData = {
      node_id: "node", task_id: "task", title: "QA simulation",
      specialist_role: "qa", dependencies: [], allowed_tools: ["run_test_suite"],
      permission_tier: "TIER_A", status: "COMPLETED", attempts: 1, simulated: true,
      result_data: { simulated: true, tests_executed: false, qa_passed: null },
    };
    render(<AgentTaskGraph nodes={[node]} />);
    expect(screen.getByLabelText("Simulated dispatch")).toBeVisible();
    expect(screen.queryByText(/tests passed/i)).toBeNull();
  });
});
