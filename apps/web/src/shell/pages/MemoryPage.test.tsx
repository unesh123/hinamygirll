import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import MemoryPage from "./MemoryPage";
import { memoryRequest } from "../../features/memory/api";
vi.mock("../../features/memory/api", () => ({ memoryRequest: vi.fn() }));
const request = vi.mocked(memoryRequest);
const saved = { id: "one", content: "User lives in Willowford", category: "fact", status: "approved", confidence: .97 };
afterEach(() => vi.restoreAllMocks());
describe("MemoryPage", () => {
  it("lists real records, edits and deletes through the private API", async () => {
    request.mockReset().mockResolvedValueOnce({ memories: [saved] })
      .mockResolvedValueOnce({ ...saved, content: "User lives in Brookmere" }).mockResolvedValueOnce({ forgotten: true });
    render(<MemoryPage />);
    await screen.findByText(saved.content);
    fireEvent.click(screen.getByRole("button", { name: "Edit " + saved.content }));
    fireEvent.change(screen.getByRole("textbox", { name: "Edit memory" }), { target: { value: "User lives in Brookmere" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await screen.findByText("User lives in Brookmere");
    expect(request).toHaveBeenCalledWith("memories/one", { method: "PUT", body: JSON.stringify({ content: "User lives in Brookmere" }) });
    fireEvent.click(screen.getByRole("button", { name: "Delete User lives in Brookmere" }));
    await waitFor(() => expect(screen.queryByText("User lives in Brookmere")).not.toBeInTheDocument());
    expect(request).toHaveBeenLastCalledWith("memories/one", { method: "DELETE" });
  });
  it("preserves typed edits when saving fails", async () => {
    request.mockReset().mockResolvedValueOnce({ memories: [saved] }).mockRejectedValueOnce(new Error("Save refused"));
    render(<MemoryPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit " + saved.content }));
    fireEvent.change(screen.getByRole("textbox", { name: "Edit memory" }), { target: { value: "Keep this draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Save refused");
    expect(screen.getByRole("textbox", { name: "Edit memory" })).toHaveValue("Keep this draft");
  });
  it("exports actual backend JSON and revokes its object URL", async () => {
    request.mockReset().mockResolvedValueOnce({ memories: [saved] }).mockResolvedValueOnce({ memories: [saved] });
    const create = vi.fn(() => "blob:memory-export");
    const revoke = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: create });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: revoke });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    render(<MemoryPage />);
    await screen.findByText(saved.content);
    fireEvent.click(screen.getByRole("button", { name: "Export JSON" }));
    await waitFor(() => expect(click).toHaveBeenCalledOnce());
    await waitFor(() => expect(revoke).toHaveBeenCalledWith("blob:memory-export"));
    expect(request).toHaveBeenLastCalledWith("export");
    expect(create).toHaveBeenCalledOnce();
  });
});
