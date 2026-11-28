/**
 * Central HINA Security API Client.
 * Automatically attaches X-HINA-Token to all fetch requests,
 * and appends ?token= to EventSource and WebSocket URLs.
 */

declare global {
  interface Window {
    __HINA_TOKEN__?: string;
  }
}

export function getHinaToken(): string {
  if (typeof window !== "undefined" && window.__HINA_TOKEN__) {
    return window.__HINA_TOKEN__;
  }
  const envToken = import.meta.env.VITE_HINA_TOKEN;
  if (typeof envToken === "string" && envToken) {
    return envToken;
  }
  if (typeof window !== "undefined") {
    const stored = localStorage.getItem("hinaa_auth_token");
    if (stored) return stored;
  }
  return "";
}

/**
 * Appends the local authentication token to any URL's query parameters.
 */
export function withTokenUrl(rawUrl: string): string {
  if (!rawUrl) return rawUrl;
  const token = getHinaToken();
  if (!token) return rawUrl;
  try {
    const base = typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:5173";
    const parsed = new URL(rawUrl, base);
    parsed.searchParams.set("token", token);
    return parsed.toString();
  } catch {
    const separator = rawUrl.includes("?") ? "&" : "?";
    return `${rawUrl}${separator}token=${encodeURIComponent(token)}`;
  }
}

/**
 * Central fetch wrapper with automatic authentication headers.
 */
export async function hinaFetch(
  input: RequestInfo | URL,
  init?: RequestInit
): Promise<Response> {
  const token = getHinaToken();
  const headers = new Headers(init?.headers);

  if (token && !headers.has("X-HINA-Token")) {
    headers.set("X-HINA-Token", token);
  }
  if (!headers.has("X-HINAA-Dev-User")) {
    headers.set("X-HINAA-Dev-User", "local-dev-user");
  }

  return fetch(input, {
    ...init,
    headers,
  });
}

/**
 * Central EventSource factory that automatically appends the token query parameter.
 */
export function hinaEventSource(
  url: string | URL,
  eventSourceInitDict?: EventSourceInit
): EventSource {
  const tokenizedUrl = withTokenUrl(url.toString());
  return new EventSource(tokenizedUrl, eventSourceInitDict);
}

/**
 * Central WebSocket factory that automatically appends the token query parameter.
 */
export function hinaWebSocket(
  url: string,
  protocols?: string | string[]
): WebSocket {
  const tokenizedUrl = withTokenUrl(url);
  return new WebSocket(tokenizedUrl, protocols);
}
