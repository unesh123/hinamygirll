import { afterEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConversationSidebar } from "./ConversationSidebar";

const chat = { id: "chat-1", title: "Project chat", message_count: 2,
  created_at: new Date().toISOString(), last_message_preview: "", companion_id: "hinaa" };
afterEach(() => vi.unstubAllGlobals());
function mount(fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => [chat] })) {
  vi.stubGlobal("fetch", fetcher);
  const select = vi.fn();
  render(<ConversationSidebar isOpen onClose={vi.fn()} activeConversationId={null}
    onSelectConversation={select} />);
  return select;
}

it("selects from row, icon, title and keyboard while edit/delete stay independent", async () => {
  const select = mount();
  const row = await screen.findByTestId("conversation-entry");
  fireEvent.click(row);
  fireEvent.click(row.querySelector("svg")!);
  fireEvent.click(screen.getByTestId("conversation-row"));
  row.focus();
  fireEvent.keyDown(row, { key: "Enter" });
  fireEvent.keyDown(row, { key: " " });
  expect(select).toHaveBeenCalledTimes(5);
  expect(select).toHaveBeenLastCalledWith(chat.id);
  fireEvent.click(screen.getByTitle("Rename"));
  const editor = screen.getByDisplayValue(chat.title);
  fireEvent.keyDown(editor, { key: " " });
  expect(select).toHaveBeenCalledTimes(5);
  fireEvent.keyDown(editor, { key: "Escape" });
  fireEvent.click(screen.getByTitle("Delete"));
  expect(select).toHaveBeenCalledTimes(5);
  fireEvent.click(screen.getByRole("button", { name: "Cancel delete" }));
  expect(select).toHaveBeenCalledTimes(5);
});

it("keeps a failed rename editable with the typed title and permits retry", async () => {
  let patches = 0;
  const fetcher = vi.fn().mockImplementation((_url, init) => Promise.resolve(
    init?.method === "PATCH" ? { ok: ++patches > 1 } : { ok: true, json: async () => [chat] },
  ));
  const select = mount(fetcher);
  await screen.findByTestId("conversation-entry");
  fireEvent.click(screen.getByTitle("Rename"));
  fireEvent.change(screen.getByDisplayValue(chat.title), { target: { value: "My typed title" } });
  fireEvent.click(screen.getByRole("button", { name: "Save conversation title" }));
  await screen.findByText("Could not rename this chat. Try again.");
  expect(screen.getByDisplayValue("My typed title")).toBeVisible();
  expect(select).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Save conversation title" }));
  await waitFor(() => expect(screen.queryByDisplayValue("My typed title")).toBeNull());
  expect(screen.getByText("My typed title")).toBeVisible();
  expect(fetcher.mock.calls.filter(c => c[1]?.method === "PATCH")).toHaveLength(2);
});

it("does not show an empty-chat claim when loading fails", async () => {
  mount(vi.fn().mockResolvedValue({ ok: false }));
  await screen.findByRole("alert");
  expect(screen.queryByText("No conversations yet. Start chatting!")).toBeNull();
});


it("confirms deletion without selecting the conversation", async () => {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => [chat] });
  const select = mount(fetcher);
  await screen.findByTestId("conversation-entry");
  fireEvent.click(screen.getByTitle("Delete"));
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(screen.queryByTestId("conversation-entry")).toBeNull());
  expect(select).not.toHaveBeenCalled();
  expect(fetcher.mock.calls.some(c => c[1]?.method === "DELETE")).toBe(true);
});
