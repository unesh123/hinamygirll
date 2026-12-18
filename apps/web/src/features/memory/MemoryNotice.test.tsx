import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryNotice, MemoryUpdates } from "./MemoryNotice";
import { memoryRequest } from "./api";
vi.mock("./api", () => ({ memoryRequest: vi.fn() }));
const request = vi.mocked(memoryRequest);
const receipt = { eventId: "receipt-1", id: "memory-1", content: "User lives in Willowford" };
afterEach(() => vi.resetAllMocks());
describe("MemoryNotice", () => {
  it("shows a verified receipt and Undo removes it", async () => {
    request.mockResolvedValueOnce({ active: true }).mockResolvedValueOnce({ undone: true });
    render(<MemoryNotice receipt={receipt} />);
    expect(await screen.findByText("Hina remembered: User lives in Willowford")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Memory undone.");
    expect(request).toHaveBeenLastCalledWith("memory-receipts/receipt-1/undo", { method: "POST" });
  });
  it("does not claim a deleted receipt is remembered after reload", async () => {
    request.mockResolvedValue({ active: false });
    const { container } = render(<MemoryNotice receipt={receipt} />);
    await waitFor(() => expect(request).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
  it("keeps Undo available and reports a failed request", async () => {
    request.mockResolvedValueOnce({ active: true }).mockRejectedValueOnce(new Error("API unavailable"));
    render(<MemoryNotice receipt={receipt} />);
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("API unavailable");
    expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled();
  });
});


describe("MemoryUpdates", () => {
  it("polls actual work and only shows a verified saved receipt, with Undo", async () => {
    request.mockImplementation(async (path: string) => {
      if (path.endsWith("/undo")) return { undone: true };
      if (path.startsWith("memory-receipts/")) return { active: true };
      const jobs = request.mock.calls.filter(([url]) => url.startsWith("memory-jobs/")).length;
      return jobs === 1 ? { status: "running", receipts: [] } : { status: "completed", receipts: [receipt] };
    });
    render(<MemoryUpdates source="source-1" />);
    expect(await screen.findByText("Updating memory…")).toBeInTheDocument();
    expect(screen.queryByText(/Hina remembered:/)).not.toBeInTheDocument();
    expect(await screen.findByText("Hina remembered: User lives in Willowford", {}, { timeout: 2000 })).toBeInTheDocument();
    expect(screen.queryByText("Updating memory…")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("Memory undone.")).toBeInTheDocument();
  });
  it("aborts an unfinished poll on unmount", async () => {
    request.mockImplementation(() => new Promise(() => undefined));
    const { unmount } = render(<MemoryUpdates source="source-2" />);
    await waitFor(() => expect(request).toHaveBeenCalled());
    const signal = request.mock.calls[0][1]?.signal;
    unmount();
    expect(signal?.aborted).toBe(true);
  });
  it("renders legacy receipts received after mounting without a job source", async () => {
    request.mockResolvedValue({ active: true });
    const { rerender } = render(<MemoryUpdates />);
    rerender(<MemoryUpdates initial={[receipt]} />);
    expect(await screen.findByText("Hina remembered: User lives in Willowford")).toBeInTheDocument();
    expect(request.mock.calls.every(([url]) => url.startsWith("memory-receipts/"))).toBe(true);
  });
});
