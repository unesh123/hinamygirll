/** A new local composer. The prompt is data, including any newlines or ampersands. */
export function codexComposerUrl(prompt: string) {
  return prompt ? "codex://threads/new?prompt=" + encodeURIComponent(prompt) : "codex://threads/new";
}

export function requestedCodexDraft(text: string): string | undefined {
  const match = /^(?:hey hina[, ]+)?(?:please\s+)?(?:open|launch)\s+codex(?:\s+(?:with (?:the |this |a )?prompt|and (?:type|enter|put)(?: (?:the |this )?prompt)?)\s*[:,]?\s+([\s\S]+)|[.!]?)$/i.exec(text.trim());
  return match ? (match[1]?.trim() ?? "") : undefined;
}
