import {expect, it} from "vitest";
import {codexComposerUrl, requestedCodexDraft} from "./codexDraft";

it("opens the local composer and round-trips the complete dictated draft", () => {
  expect(requestedCodexDraft("Open Codex")).toBe("");
  const prompt = "Explain A & B?\nUse नेपाली and # headings.";
  expect(requestedCodexDraft("Hey Hina, open Codex with this prompt: " + prompt)).toBe(prompt);
  expect(new URL(codexComposerUrl(prompt)).searchParams.get("prompt")).toBe(prompt);
  expect(requestedCodexDraft("Yesterday I said open Codex")).toBeUndefined();
});
