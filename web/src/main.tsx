import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";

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
