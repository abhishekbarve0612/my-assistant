import { useEffect, useMemo, useState } from "react";
import {
  ApiError, captureStudyTracks, captureWorkspaces, newRequestId, saveCapture, saveStudyCapture,
} from "../../api/client";
import type {
  CapturePayload, CaptureSaved, CaptureStudySaved, CaptureStudyTrack,
} from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading } from "../../ui/Notice";
import { CAPTURE, READY, storeToken, storedToken } from "./bookmarklet";

type Stage =
  | { kind: "waiting" }
  | { kind: "no-token" }
  | { kind: "refused"; message: string }
  | { kind: "preview"; page: CapturePayload }
  | { kind: "saved"; mode: "library"; saved: CaptureSaved; target: string }
  | { kind: "saved"; mode: "study"; saved: CaptureStudySaved; target: string };

/** Reads what the bookmarklet sent, if it came from the page it describes. */
function payloadFrom(event: MessageEvent): CapturePayload | string | null {
  if (event.source !== window.opener) return null;
  const data = event.data as Partial<CapturePayload> & { type?: string };
  if (!data || data.type !== CAPTURE) return null;
  let origin = "";
  try { origin = new URL(String(data.url)).origin; } catch { /* not a URL */ }
  if (origin !== event.origin) return "This page's address didn't match where it came from, so nothing was taken.";
  return { url: String(data.url), title: String(data.title ?? ""), text: String(data.text ?? ""), selection: Boolean(data.selection) };
}

/**
 * The page the bookmarklet opens (V4 task K). It shows exactly what will be saved, and saves it
 * with this device's capture token. It never uses the app's sign-in cookie.
 */
export function CapturePage() {
  const token = useMemo(storedToken, []);
  const [stage, setStage] = useState<Stage>(token ? { kind: "waiting" } : { kind: "no-token" });
  const [workspaces, setWorkspaces] = useState<{ id: string; title: string }[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [studyTracks, setStudyTracks] = useState<CaptureStudyTrack[]>([]);
  const [studyTracksLoaded, setStudyTracksLoaded] = useState(false);
  const [destination, setDestination] = useState<"library" | "study">("library");
  const [studyTrackId, setStudyTrackId] = useState("");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const requestId = useMemo(newRequestId, []);

  const refuse = (failure: unknown) => {
    if (failure instanceof ApiError && failure.status === 401) {
      storeToken(null);
      setStage({ kind: "refused", message: "Capture was turned off for this device. Set it up again in Settings > Capture." });
    } else setError(failure instanceof ApiError ? failure.message : "Couldn't reach the assistant.");
  };

  useEffect(() => {
    if (!token) return;
    const receive = (event: MessageEvent) => {
      const page = payloadFrom(event);
      if (typeof page === "string") setStage({ kind: "refused", message: page });
      else if (page) setStage({ kind: "preview", page });
    };
    window.addEventListener("message", receive);
    (window.opener as Window | null)?.postMessage(READY, "*");
    captureWorkspaces(token).then((items) => { setWorkspaces(items); setWorkspaceId(items[0]?.id ?? ""); }, refuse);
    return () => window.removeEventListener("message", receive);
  }, [token]);

  const loadStudyTracks = async () => {
    if (!token || studyTracksLoaded) return;
    setError(undefined);
    try {
      const tracks = await captureStudyTracks(token);
      setStudyTracks(tracks);
      setStudyTrackId(tracks[0]?.id ?? "");
      setStudyTracksLoaded(true);
    } catch (failure) { refuse(failure); }
  };

  const save = async (page: CapturePayload) => {
    if (!token) return;
    setBusy(true); setError(undefined);
    try {
      if (destination === "study") {
        const saved = await saveStudyCapture(token, studyTrackId, page, requestId);
        setStage({
          kind: "saved",
          mode: "study",
          saved,
          target: studyTracks.find((track) => track.id === studyTrackId)?.title ?? "",
        });
      } else {
        const saved = await saveCapture(token, workspaceId, page, requestId);
        setStage({
          kind: "saved",
          mode: "library",
          saved,
          target: workspaces.find((workspace) => workspace.id === workspaceId)?.title ?? "",
        });
      }
    } catch (failure) { refuse(failure); } finally { setBusy(false); }
  };

  return <main className="capture-page">
    <h1>Save to your assistant</h1>
    {stage.kind === "no-token" && <p className="callout">Capture isn't set up in this browser. Open the assistant's Settings, then Capture from the browser, and choose Set up this device.</p>}
    {stage.kind === "refused" && <p className="callout" role="alert">{stage.message}</p>}
    {stage.kind === "waiting" && <><Loading label="Waiting for the page…" /><p className="muted">Open this from the bookmarklet on the page you want to save.</p></>}
    {stage.kind === "preview" && <>
      <dl className="capture-facts">
        <div><dt>Title</dt><dd>{stage.page.title || "(no title)"}</dd></div>
        <div><dt>Address</dt><dd className="capture-url">{stage.page.url}</dd></div>
        <div><dt>What is saved</dt><dd>{stage.page.selection ? "The text you selected" : "The page's text"}, {stage.page.text.length.toLocaleString()} characters</dd></div>
      </dl>
      <pre className="capture-text" aria-label="Text to save">{stage.page.text}</pre>
      <Field label="Save as">
        <select
          value={destination}
          onChange={(event) => {
            const next = event.target.value;
            if (next !== "library" && next !== "study") return;
            setDestination(next);
            if (next === "study") void loadStudyTracks();
          }}
        >
          <option value="library">Library source</option>
          <option value="study">Private study-plan material</option>
        </select>
      </Field>
      {destination === "library" && (workspaces.length === 0
        ? <p className="callout">Make a workspace in the assistant first.</p>
        : <Field label="Workspace">
          <select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}>
            {workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
          </select>
        </Field>)}
      {destination === "study" && (studyTracks.length === 0
        ? <p className="callout">Set up the encrypted Study Coach vault and create an active track first.</p>
        : <Field label="Study track">
          <select value={studyTrackId} onChange={(e) => setStudyTrackId(e.target.value)}>
            {studyTracks.map((track) => <option key={track.id} value={track.id}>{track.title}</option>)}
          </select>
        </Field>)}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions">
        <Button
          type="button"
          variant="primary"
          busy={busy}
          disabled={destination === "library" ? !workspaceId : !studyTrackId}
          onClick={() => void save(stage.page)}
        >
          {destination === "study" ? "Save to encrypted study track" : "Save as a source"}
        </Button>
        <Button type="button" variant="ghost" onClick={() => window.close()}>Cancel</Button>
      </div>
    </>}
    {stage.kind === "saved" && stage.mode === "study" && <>
      <p role="status">Saved “{stage.saved.title}” to the encrypted study track “{stage.target}”.</p>
      <Button type="button" variant="primary" onClick={() => window.close()}>Close</Button>
    </>}
    {stage.kind === "saved" && stage.mode === "library" && <>
      <p role="status">Saved “{stage.saved.name}” to {stage.target}{stage.saved.changed ? "" : " (it was already there, unchanged)"}.</p>
      <Button type="button" variant="primary" onClick={() => window.close()}>Close</Button>
    </>}
  </main>;
}
