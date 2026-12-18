import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryNotice } from "./MemoryNotice";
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
