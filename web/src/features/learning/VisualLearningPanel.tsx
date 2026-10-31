import { useEffect, useRef, useState } from "react";
import { rejectedMutation } from "../../api/errors";
import { newRequestId } from "../../api/client";
import { missionCatalog, startMission, type Mission, type MissionCatalogItem } from "../../api/learningMissions";
import { createBoard, type TeachingBoardData } from "../../api/teachingBoards";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import { MissionPanel } from "./MissionPanel";
import { TeachingBoard } from "./TeachingBoard";

type Pending = { type: "board" | "mission"; catalog?: string; requestId: string };
const valid = (v: unknown): v is { pending: Pending | null } => !!v && typeof v === "object" && "pending" in v;
export function VisualLearningPanel({ workspaceId, threadId, board, mission, onBoard, onMission, onReturn }: { workspaceId: string; threadId: string; board?: TeachingBoardData | null; mission?: Mission | null; onBoard: (board: TeachingBoardData) => void; onMission: (mission: Mission) => void; onReturn: () => void }) {
  const [catalog, setCatalog] = useState<MissionCatalogItem[]>([]); const [selected, setSelected] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null); const live = useRef(true);
  const draft = useStoredDraft(`visual-request:${threadId}`, { pending: null as Pending | null }, valid);
  useEffect(() => { live.current = true; const abort = new AbortController(); void missionCatalog(abort.signal).then(result => { if (!abort.signal.aborted) setCatalog(result.items); }).catch(() => { if (!abort.signal.aborted) setError("Mission starters are unavailable. Your saved drawing remains usable."); }); return () => { live.current = false; abort.abort(); }; }, [threadId]);
  const send = async (pending: Pending) => { setBusy(true); setError(null); draft.setValue({ pending }); try { if (pending.type === "board") { const next = await createBoard({ workspace_id: workspaceId, thread_id: threadId, fixture_id: "request-path", request_id: pending.requestId }); if (live.current) onBoard(next); } else { const next = await startMission({ workspace_id: workspaceId, thread_id: threadId, catalog_id: pending.catalog!, request_id: pending.requestId }); if (live.current) onMission(next); } if (live.current) draft.clear(); } catch (e) { if (live.current) { if (rejectedMutation(e)) draft.clear(); setError(e instanceof Error ? e.message : "Couldn't confirm this visual practice request."); } } finally { if (live.current) setBusy(false); } };
  const locked = busy || !!draft.value.pending;
  return <section aria-label="Drawing and missions">
    <details open={!!board || !!mission}><summary>Draw an idea or try a mission</summary><p className="muted">Step through a saved drawing or make decisions in a short fictional scenario. These interactions run without extra AI calls.</p>
      <Button disabled={locked} onClick={() => void send({ type: "board", requestId: newRequestId() })}>Open a web-request drawing</Button>
      <p className="muted">For a different idea, ask your tutor for a structured drawing in the conversation.</p>
      {board && <TeachingBoard key={board.id} board={board} onChange={onBoard} />}
      <Field label="Learning mission"><select disabled={locked} value={selected} onChange={e => setSelected(e.target.value)}><option value="">Choose a mission</option>{catalog.map(item => <option key={item.catalog_id} value={item.catalog_id}>{item.title} · {item.checkpoint_count} checkpoints</option>)}</select></Field>
      <Button disabled={locked || !selected} onClick={() => void send({ type: "mission", catalog: selected, requestId: newRequestId() })}>Start chosen mission</Button>
      {mission && <MissionPanel key={mission.id} mission={mission} onChange={onMission} onReturn={onReturn} />}
    </details>
    {error && <Notice notice={{ message: error }} />}{draft.value.pending && <Button busy={busy} onClick={() => void send(draft.value.pending!)}>Retry saved visual practice request</Button>}
  </section>;
}
