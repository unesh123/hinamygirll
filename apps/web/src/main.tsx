import { ClerkProvider } from "@clerk/react";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./design-system/global.css";
import ShellApp from "./shell/ShellApp";
import { installStaleBuildRecovery } from "./lib/staleBuildRecovery";
import { installLocalIdentityFetch } from "./lib/hinaaIdentity";
import { ClerkSessionGate } from "./features/auth/ClerkSessionGate";
import { RouteErrorBoundary } from "./shell/RouteErrorBoundary";
// Aurora Veil must arrive after App.css (and its imports) so the elevation
// layer refines every surface without fighting the base stylesheet.
import "./app/styles/aurora.css";

// NOTE: BrowserRouter removed — no routes are registered yet.
// Reintroduce when /playground, /settings, or another genuine route exists.

if (typeof window !== "undefined" && "serviceWorker" in navigator) {
  void navigator.serviceWorker
    .getRegistrations()
    .then((registrations) =>
      Promise.all(
        registrations.map((registration) => registration.unregister()),
      ),
    )
    .then(() => ("caches" in window ? caches.keys() : []))
    .then((keys) => Promise.all(keys.map((key) => caches.delete(key))))
    .catch(() => {
      // Best-effort cleanup
    });
}

const authMode = import.meta.env.VITE_HINAA_AUTH_MODE;
const PUBLISHABLE_KEY = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY;

import { initGlobalUiSounds } from "./lib/uiSound";

installStaleBuildRecovery();
initGlobalUiSounds();
if (authMode === "clerk" && !PUBLISHABLE_KEY) throw new Error("The private workspace needs its Clerk publishable key.");
// Clerk mode authorizes through ClerkFetchInterceptor; local mode needs the dev identity on every API call.
if (!(authMode === "clerk" && PUBLISHABLE_KEY)) installLocalIdentityFetch(String(import.meta.env.VITE_HINAA_API_BASE_URL || ""));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouteErrorBoundary resetKey="root">
      {authMode === "clerk" && PUBLISHABLE_KEY ? (
        <ClerkProvider publishableKey={PUBLISHABLE_KEY} afterSignOutUrl="/"
          localization={{ signIn: { start: { title: "Sign in to Hina", subtitle: "Continue with your existing owner account." } } }}
          appearance={{ elements: { footerAction: { display: "none" } } }}>
          <ClerkSessionGate />
        </ClerkProvider>
      ) : (
        <ShellApp />
      )}
    </RouteErrorBoundary>
  </StrictMode>,
);
