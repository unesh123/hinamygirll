import type { DiscoveredModel } from "./hooks/useCapabilities";

// Ordered suggestions for an explicit click only. Never override saved choices.
export const fastChatPreference = [
  "minimax/minimax-m2.5-highspeed",
  "deepseek/deepseek-v3.2",
] as const;

export function fastChatCandidate(models: DiscoveredModel[]) {
  for (const id of fastChatPreference) {
    const candidate = models.find(m => m.provider === "xkiro" && m.configured && m.id === id);
    if (candidate) return candidate;
  }
}
