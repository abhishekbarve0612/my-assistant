import { useCallback, useEffect, useState } from "react";
import { ApiError, UNAUTHENTICATED, getAuthSession, getHealth, getProfile } from "./api/client";
import type { AuthSession, Health, ProfileResponse } from "./api/contracts";
import { Login } from "./features/auth/Login";
import { CapturePage } from "./features/capture/CapturePage";
import { Onboarding } from "./features/me/Onboarding";
import { WorkspaceShell } from "./features/workspaces/WorkspaceShell";
import { navigate } from "./router";
import { Button } from "./ui/Button";
import { Loading } from "./ui/Notice";
import "./styles.css";
import "./theme/themes.css";
import "./theme/styles-pages.css";
import "./learning-experience.css";
import "./features/conversation/chat-layout.css";
import { appearanceStore } from "./theme/appearance";
import { OwnerTimeProvider } from "./features/today/useLocalDate";

type Boot =
  | { stage: "loading" }
  | { stage: "offline"; message: string }
  | { stage: "login" }
  | { stage: "onboarding"; about: ProfileResponse }
  | { stage: "ready"; session: AuthSession; health: Health };

/**
 * Decides what the owner sees first: the login page off loopback, onboarding on the first run,
 * otherwise the app shell.
 */
export default function App() {
  useEffect(() => appearanceStore.start(), []);
  // The bookmarklet's page stands alone: it uses a capture key, not the sign-in (V4 task K).
  return window.location.pathname === "/capture" ? <CapturePage /> : <Shell />;
}

function Shell() {
  const [boot, setBoot] = useState<Boot>({ stage: "loading" });

  const load = useCallback(async () => {
    setBoot({ stage: "loading" });
    try {
      const session = await getAuthSession();
      if (!session.authenticated) { setBoot({ stage: "login" }); return; }
      const [health, about] = await Promise.all([getHealth(), getProfile()]);
      if (!about.profile.onboarded_at) { setBoot({ stage: "onboarding", about }); return; }
      setBoot({ stage: "ready", session, health });
    } catch (error) {
      if (error instanceof ApiError && error.code === "unauthenticated") { setBoot({ stage: "login" }); return; }
      setBoot({ stage: "offline", message: error instanceof ApiError ? error.message : "Can't reach the assistant server." });
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  // The installed phone app comes back to the foreground often: retry a failed start then.
  useEffect(() => {
    if (boot.stage !== "offline") return;
    const retry = () => { if (document.visibilityState === "visible") void load(); };
    document.addEventListener("visibilitychange", retry);
    window.addEventListener("online", retry);
    return () => { document.removeEventListener("visibilitychange", retry); window.removeEventListener("online", retry); };
  }, [boot.stage, load]);

  useEffect(() => {
    const signedOut = () => setBoot((current) => current.stage === "login" ? current : { stage: "login" });
    window.addEventListener(UNAUTHENTICATED, signedOut);
    return () => window.removeEventListener(UNAUTHENTICATED, signedOut);
  }, []);

  switch (boot.stage) {
    case "loading":
      return <main className="boot"><Loading label="Opening your assistant…" /></main>;
    case "offline":
      return <main className="boot">
        <div className="boot-card">
          <h1>The assistant isn't reachable</h1>
          {isLoopbackPage()
            ? <p>{boot.message} Start it with <code>python -m assistant run</code>, then try again.</p>
            : <p>The assistant runs on your Mac. Check that the Mac is awake with the assistant running, and that Tailscale is on here, then try again.</p>}
          <Button type="button" variant="primary" onClick={() => void load()}>Try again</Button>
        </div>
      </main>;
    case "login":
      return <Login onSignedIn={() => void load()} />;
    case "onboarding":
      return <Onboarding about={boot.about} firstRun onDone={() => { navigate("/today", { replace: true }); void load(); }} />;
    case "ready":
      return <OwnerTimeProvider><WorkspaceShell session={boot.session} health={boot.health} onSignedOut={() => setBoot({ stage: "login" })} /></OwnerTimeProvider>;
  }
}

function isLoopbackPage(): boolean {
  return ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
}
