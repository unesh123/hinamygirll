import { expect, it } from "vitest";
import { createNextConversationId, getOrCreateActiveConversationId, isUnsavedDraft,
  saveActiveSession, saveConversationMessages } from "./sessionManager";

it("skips empty drafts across reloads and syncs existing threads and submitted messages", () => {
  const id = createNextConversationId();
  expect(isUnsavedDraft(getOrCreateActiveConversationId())).toBe(true);
  saveConversationMessages(id, [{ id: "welcome", role: "assistant", text: "Welcome" }]);
  expect(isUnsavedDraft(id)).toBe(true);
  saveConversationMessages(id, [{ id: "first", role: "user", text: "Hi" }]);
  expect(isUnsavedDraft(id)).toBe(false);
  createNextConversationId();
  saveActiveSession({ conversationId: "existing" });
  expect(isUnsavedDraft("existing")).toBe(false);
});
