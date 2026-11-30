/**
 * Strict URL validator and local link state for separately authenticated LibreChat.
 *
 * Security invariants (ANTIGRAVITY integration spec):
 * - No iframes with shared credentials.
 * - Never appends HINA auth tokens, session IDs, or passwords to the URL.
 * - Accepts HTTP/HTTPS URLs only and rejects userinfo (`user:pass@`),
 *   `javascript:`, `data:`, `file:`, and malformed schemes.
 */

export const LIBRECHAT_LOCAL_STORAGE_KEY = "hinaa.upstream.librechatUrl";

export function sanitizeLibreChatUrl(raw: string | null | undefined): string | null {
  const text = (raw || "").trim();
  if (!text || text.length > 512) return null;
  try {
    const parsed = new URL(text);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    if (parsed.username || parsed.password) {
      return null;
    }
    if (!parsed.hostname) {
      return null;
    }
    return parsed.toString().replace(/\/+$/, "");
  } catch {
    return null;
  }
}

export function loadSavedLibreChatUrl(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return sanitizeLibreChatUrl(window.localStorage.getItem(LIBRECHAT_LOCAL_STORAGE_KEY));
  } catch {
    return null;
  }
}

export function saveLibreChatUrl(raw: string | null | undefined): string | null {
  const safe = sanitizeLibreChatUrl(raw);
  if (typeof window !== "undefined") {
    try {
      if (safe) {
        window.localStorage.setItem(LIBRECHAT_LOCAL_STORAGE_KEY, safe);
      } else {
        window.localStorage.removeItem(LIBRECHAT_LOCAL_STORAGE_KEY);
      }
    } catch {
      // Ignore storage quota / privacy mode restrictions cleanly.
    }
  }
  return safe;
}
