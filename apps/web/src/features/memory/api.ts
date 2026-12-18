import { hinaaIdentityHeaders } from "../../lib/hinaaIdentity";
const apiBase = String(import.meta.env.VITE_HINAA_API_BASE_URL || "").replace(/\/+$/, "");
export async function memoryRequest(path: string, init: RequestInit = {}) {
  const response = await fetch(apiBase + "/api/v1/privacy/" + path, {
    ...init, headers: { "Content-Type": "application/json", ...hinaaIdentityHeaders(), ...init.headers },
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.message || error.detail || "Memory request failed (" + response.status + ").");
  }
  return response.json();
}
export interface MemoryReceipt { eventId: string; id: string; content: string; confidence?: number }
