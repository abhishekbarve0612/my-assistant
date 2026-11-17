import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "@fontsource/kalam/400.css";
import "@fontsource/kalam/700.css";

async function start() {
  // Development without every backend route: `VITE_FAKE_API=1 npm run dev` serves an in-memory API.
  if (import.meta.env.DEV && import.meta.env.VITE_FAKE_API === "1") {
    const { installFakeApi } = await import("./api/fake");
    const fake = installFakeApi({ onboarded: import.meta.env.VITE_FAKE_ONBOARDED !== "0" });
    Object.assign(window, { assistantFake: fake });
  }
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

void start();

// The installed phone app: a service worker keeps the app shell for offline opening. Only the
// production build registers it, so development reloads are never served stale files.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // Not a secure context, or blocked: the app works the same without it.
    });
  });
}
