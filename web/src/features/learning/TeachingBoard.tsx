import { useEffect, useRef, useState } from "react";
import { rejectedMutation } from "../../api/errors";
import { ApiError, newRequestId } from "../../api/client";
import { actOnBoard, getBoard, type BoardAction, type TeachingBoardData } from "../../api/teachingBoards";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import { TeachingBoardText } from "./TeachingBoardText";

type Command = Parameters<typeof actOnBoard>[1];
interface Draft { node: string; text: string; from: string; to: string; pending: Command | null }
const valid = (v: unknown): v is Draft => !!v && typeof v === "object" && "node" in v && "text" in v && "pending" in v;
const lines = (text: string) => text.match(/.{1,24}(?:\s|$)|.{1,24}/g)?.slice(0, 5) ?? [text];

export function TeachingBoard({ board, onChange }: { board: TeachingBoardData; onChange: (next: TeachingBoardData) => void }) {
  const draft = useStoredDraft<Draft>(`board:${board.id}`, { node: board.nodes[0]?.id ?? "", text: "", from: board.nodes[0]?.id ?? "", to: "", pending: null }, valid);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null); const [conflict, setConflict] = useState(false);
  const live = useRef(true); useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const send = async (command: Command) => { setBusy(true); setError(null); draft.setValue(p => ({ ...p, pending: command }));
    try { const next = await actOnBoard(board.id, command); if (live.current) { onChange(next); draft.setValue(p => ({ ...p, pending: null })); } }
    catch (e) { if (live.current) { if (rejectedMutation(e)) draft.setValue(p => ({ ...p, pending: null })); setConflict(e instanceof ApiError && e.code === "stale_revision"); setError(e instanceof Error ? e.message : "Couldn't save the board. Your draft is kept here."); } }
    finally { if (live.current) setBusy(false); }
  };
  const act = (action: BoardAction) => void send({ action, expected_revision: board.revision, request_id: newRequestId() });
  const reload = async () => { setBusy(true); try { const next = await getBoard(board.id); if (live.current) { onChange(next); draft.setValue(p => ({ ...p, pending: null })); setError(null); setConflict(false); } } catch { if (live.current) setError("Couldn't reload the board. Your marks are kept here."); } finally { if (live.current) setBusy(false); } };
  const locked = busy || !!draft.value.pending;
  const visible = new Set(board.steps[board.step]?.visible ?? []);
  const nodes = board.nodes.filter(n => visible.has(n.id));
  const node = (id: string) => nodes.find(n => n.id === id);
  const left = Math.min(...nodes.map(n => n.x), 1000) - 130;
  const top = Math.min(...nodes.map(n => n.y), 700) - 90;
  const width = Math.max(260, ...nodes.map(n => n.x - left + 130));
  const height = Math.max(180, ...nodes.map(n => n.y - top + 90));
  if (board.unavailable) return <Notice notice={{ message: "This drawing's supporting material was removed. Open another board to continue." }} />;
  return <section className="companion-board companion-activity" aria-label="Teaching board" aria-busy={busy}>
    <p className="eyebrow">Step {board.step + 1} of {board.step_count} · saved drawing</p><h3>{board.title}</h3>
    <p className="callout" role="status">{board.steps[board.step]?.caption}</p>
    <p id={`board-pan-${board.id}`} className="muted">The drawing keeps readable labels. Scroll inside it to explore; focus it and use arrow keys, or use the text description below.</p>
    <div className="companion-scene-viewport" tabIndex={0} role="region" aria-label="Scrollable teaching drawing" aria-describedby={`board-pan-${board.id}`}>
    <svg viewBox={`${left} ${top} ${width} ${height}`} width={width} height={height} role="img" aria-label={`${board.title}. Equivalent drawing description follows.`} className="companion-scene">
      {board.edges.filter(edge => visible.has(edge.id)).map(edge => { const from = node(edge.from_id), to = node(edge.to_id); return from && to ? <g key={edge.id}><line x1={from.x} y1={from.y} x2={to.x} y2={to.y} stroke="currentColor" strokeWidth="3" /><text x={(from.x + to.x) / 2} y={(from.y + to.y) / 2 - 12} textAnchor="middle">{edge.label}</text></g> : null; })}
      {board.marks.connections.map((edge, i) => { const from = node(edge.from_id), to = node(edge.to_id); return from && to ? <line key={i} x1={from.x} y1={from.y} x2={to.x} y2={to.y} stroke="currentColor" strokeWidth="4" strokeDasharray="12 8" /> : null; })}
      {nodes.map(n => <g key={n.id} transform={`translate(${n.x} ${n.y})`}><rect x="-105" y="-55" width="210" height="110" rx="10" /><text textAnchor="middle">{lines(n.label).map((line, i) => <tspan key={i} x="0" dy={i ? 22 : -38}>{line.trim()}</tspan>)}</text></g>)}
    </svg>
    </div>
    <div className="form-actions"><Button disabled={locked || board.step === 0} onClick={() => act({ type: "previous" })}>Previous drawing step</Button><Button variant="primary" disabled={locked || board.step + 1 >= board.step_count} onClick={() => act({ type: "next" })}>Next drawing step</Button><Button disabled={locked || board.step === 0} onClick={() => act({ type: "restart" })}>Replay drawing</Button></div>
    <TeachingBoardText board={board} />
    <details><summary>Add my labels and connections</summary><p className="muted">Your marks stay separate from the teacher's drawing. All controls work with a keyboard.</p>
      <Field label="Node to label"><select value={draft.value.node} disabled={locked} onChange={e => draft.setValue(p => ({ ...p, node: e.target.value }))}>{board.nodes.map(n => <option value={n.id} key={n.id}>{n.label}</option>)}</select></Field>
      <Field label="My label"><input maxLength={120} disabled={locked} value={draft.value.text} onChange={e => draft.setValue(p => ({ ...p, text: e.target.value }))} /></Field>
      <Button disabled={locked || !draft.value.node || !draft.value.text.trim()} onClick={() => act({ type: "label", node_id: draft.value.node, text: draft.value.text })}>Save my label</Button>
      <Field label="Connect from"><select value={draft.value.from} disabled={locked} onChange={e => draft.setValue(p => ({ ...p, from: e.target.value }))}>{board.nodes.map(n => <option value={n.id} key={n.id}>{n.label}</option>)}</select></Field>
      <Field label="Connect to"><select value={draft.value.to} disabled={locked} onChange={e => draft.setValue(p => ({ ...p, to: e.target.value }))}><option value="">Choose another node</option>{board.nodes.filter(n => n.id !== draft.value.from).map(n => <option value={n.id} key={n.id}>{n.label}</option>)}</select></Field>
      <div className="form-actions"><Button disabled={locked || !draft.value.to || draft.value.to === draft.value.from} onClick={() => act({ type: "connect", from_id: draft.value.from, to_id: draft.value.to })}>Save my connection</Button><Button disabled={locked} onClick={() => act({ type: "clear_marks" })}>Clear my marks</Button></div>
    </details>
    {error && <Notice notice={{ message: error, ...(conflict ? { action: { label: "Reload saved board", run: () => void reload() } } : {}) }} />}
    {draft.value.pending && !conflict && <Button busy={busy} onClick={() => void send(draft.value.pending!)}>Retry saved board action</Button>}
    <p className="muted">Drawing steps and saved marks use no additional AI calls. Replay keeps the record of what has already been shown.</p>
  </section>;
}
