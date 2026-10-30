import { useEffect, useRef, useState } from "react";
import { ApiError, newRequestId, request } from "../../api/client";
import type { Activity } from "../../api/learningActivities";
import type { LearnSession } from "../../api/maps";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

type Command = { finished: "check"; activity_run_id: string; checkpoint_id: string; expected_revision: number; request_id: string };
const valid = (v: unknown): v is { pending: Command | null } => !!v && typeof v === "object" && "pending" in v;
export function FinishCheckpoint({ run, session, onFinished }: { run: Activity; session: LearnSession; onFinished: (session: LearnSession) => void }) {
  const saved = useStoredDraft(`learn-check:${session.id}:${session.checkpoint_id}`, { pending: null as Command | null }, valid);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null); const live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const send = async (command: Command) => { setBusy(true); setError(null); saved.setValue({ pending: command }); try { const next = await request<LearnSession>("POST", `/threads/${encodeURIComponent(session.thread_id)}/learn/finish`, command); if (!next.id) throw new ApiError({ code: "not_found", message: "This saved checkpoint is no longer available." }, 404); if (live.current) { onFinished(next); saved.clear(); } } catch (e) { if (live.current) { if (e instanceof ApiError && e.code !== "offline" && e.status < 500) saved.clear(); setError(e instanceof Error ? e.message : "Couldn't confirm lesson progress. Your answer stays saved."); } } finally { if (live.current) setBusy(false); } };
  const bound = session.state === "active" && session.step === "check" && session.revision && session.checkpoint_id && run.session_id === session.id && run.checkpoint_id === session.checkpoint_id;
  if (!bound || run.state !== "submitted" || !run.feedback) return null;
  return <div><Button variant="primary" busy={busy} disabled={busy || !!saved.value.pending} onClick={() => void send({ finished: "check", activity_run_id: run.id, checkpoint_id: session.checkpoint_id!, expected_revision: session.revision!, request_id: newRequestId() })}>Continue lesson with this saved answer</Button>{error && <Notice notice={{ message: error }} />}{saved.value.pending && <Button busy={busy} onClick={() => void send(saved.value.pending!)}>Retry saved lesson progress</Button>}</div>;
}
