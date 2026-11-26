import { useEffect, useRef, useState, type FormEvent } from "react";
import { getVoiceStatus, type VoiceStatus } from "../../api/voice";
import type { DsaCase, DsaSession, DsaVerdict } from "../../api/dsa";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import { useSpeechInput } from "../conversation/useSpeechInput";
import { useRecordedInput } from "../conversation/useRecordedInput";
import { useMicrophoneOwner } from "../conversation/useMicrophoneOwner";
import { DsaCodeWorkbench } from "./DsaCodeWorkbench";
import type { DsaController } from "./useDsaSession";
import { VERDICT } from "./DsaLog";

const count = (s: string) => Array.from(s).length;
interface CodeDraft { code: string; verdict: DsaVerdict | ""; failing: string }
const isCode = (v: unknown): v is CodeDraft => !!v && typeof v === "object" && "code" in v && typeof v.code === "string" && "failing" in v && typeof v.failing === "string" && "verdict" in v && ["", ...Object.keys(VERDICT)].includes(String(v.verdict));

export function DsaEvidence({ session, control, writable, active, editorOpen, setEditorOpen, editorPanel, chatPanel, onChatChanged }: {
  session: DsaSession; control: DsaController; writable: boolean; active: boolean; editorOpen: boolean;
  setEditorOpen: (open: boolean) => void; editorPanel: HTMLElement | null; chatPanel: HTMLElement | null; onChatChanged: () => void;
}) {
  const notes = useStoredDraft(`dsa:notes:${session.id}`, "", (v): v is string => typeof v === "string");
  const code = useStoredDraft<CodeDraft>(`dsa:code:${session.id}`, { code: "", verdict: "", failing: "" }, isCode);
  const currentNotes = useRef(notes); currentNotes.current = notes;
  const currentCode = useRef(code); currentCode.current = code;
  const [open, setOpen] = useState(false); const [room, setRoom] = useState(false);
  const workbenchOpen = useRef(false); workbenchOpen.current = editorOpen;
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    getVoiceStatus(controller.signal).then((v) => { if (!controller.signal.aborted) setVoice(v); }, () => {});
    return () => controller.abort();
  }, [open]);
  const append = (text: string) => notes.setValue((s) => s ? `${s.trimEnd()} ${text}` : text);
  const speech = useSpeechInput(append);
  const recording = useRecordedInput(!!voice?.settings.enabled && !!voice.server.configured && voice.server.reachable && !voice.server.fallback, voice?.settings.language ?? null, append);
  const claim = useMicrophoneOwner(`notes:${session.id}`, () => { speech.cancel(); recording.cancel(); });
  useEffect(() => { if (!active || !open || !writable || control.turnRunning) { speech.cancel(); recording.cancel(); } }, [active, open, writable, control.turnRunning, speech.cancel, recording.cancel]);
  useEffect(() => { if (recording.supported) speech.cancel(); }, [recording.supported, speech.cancel]);
  const locked = !writable || control.locked || control.turnRunning;
  const savedNotes = session.events.filter((e) => e.kind === "note").slice(-5);
  const savedCode = session.events.filter((e) => e.kind === "code").at(-1);
  const savedVerdict = session.events.filter((e) => e.kind === "verdict").at(-1);
  useEffect(() => {
    if (!editorOpen || code.status !== "empty") return;
    const initialCode = savedCode?.detail ?? (writable ? session.problem.starter[session.language] : undefined);
    if (initialCode) code.setValue((draft) => ({ ...draft, code: initialCode }));
  }, [editorOpen, code.status, code.setValue, savedCode, session.problem.starter, session.language, writable]);
  useEffect(() => {
    const confirmed = control.lastConfirmed;
    if (confirmed?.action === "notes" && currentNotes.current.value.trim() === String(confirmed.body.text).trim()) currentNotes.current.clear();
    if (confirmed?.action === "code" && !workbenchOpen.current) {
      const current = currentCode.current.value;
      if (current.code.trim() === String(confirmed.body.code ?? "").trim() && (session.pen_paper || current.verdict === (confirmed.body.verdict ?? "")) && current.failing === (confirmed.body.failing_input ?? "")) currentCode.current.clear();
    }
  }, [control.lastConfirmed, session.pen_paper]);
  const saveNotes = async (e: FormEvent) => {
    e.preventDefault(); if (locked || !notes.value.trim() || count(notes.value) > 4000) return;
    speech.cancel(); recording.cancel(); const snapshot = notes.value;
    if (await control.write("notes", { text: snapshot }) && currentNotes.current.value === snapshot) currentNotes.current.clear();
  };
  const saveCode = async (e: FormEvent) => {
    e.preventDefault(); const snapshot = code.value;
    if (locked || count(snapshot.code) > 12000 || count(snapshot.failing) > 500 || !snapshot.code.trim() && (session.pen_paper || !snapshot.verdict)) return;
    const body = { code: snapshot.code, ...(!session.pen_paper && snapshot.verdict ? { verdict: snapshot.verdict, failing_input: snapshot.failing } : {}) };
    if (await control.write("code", body) && currentCode.current.value === snapshot) currentCode.current.clear();
  };
  return <>
    {session.mode === "tutor" && !session.pen_paper && <DsaCodeWorkbench session={session}
      code={code.value.code} onCodeChange={(text) => code.setValue((draft) => ({ ...draft, code: text }))}
      editable={writable} writesLocked={locked} save={() => control.write("code", { code: code.value.code })}
      editorPanel={editorPanel} chatPanel={chatPanel} onChatChanged={onChatChanged}
      onClose={() => { setEditorOpen(false); void control.refresh(); }} />}
    <details className="dsa-disclosure" onToggle={(e) => setOpen(e.currentTarget.open)}><summary>My notes</summary>
      <form noValidate onSubmit={(e) => void saveNotes(e)} className="dsa-panel">
        <Field label="Notes for this problem" error={count(notes.value) > 4000 ? "Use 4,000 characters or fewer. Your full draft is kept." : undefined} hint="Saved notes are available to the tutor. Dictation only adds to this draft."><textarea className="dsa-textarea" rows={room ? 18 : 6} value={notes.value} onChange={(e) => notes.setValue(e.target.value)} readOnly={session.state === "ended"} /></Field>
        <div className="form-actions"><Button type="submit" variant="primary" disabled={locked || !notes.value.trim() || count(notes.value) > 4000} busy={control.busy === "notes"}>Save notes</Button>
          <Button onClick={() => setRoom((v) => !v)}>{room ? "Less writing room" : "More writing room"}</Button>
          {recording.supported ? <Button disabled={locked || !active} aria-pressed={recording.active} onClick={() => { claim(); void recording.toggle(); }}>{recording.active ? "Finish notes recording" : "Record notes"}</Button>
            : speech.supported && <Button disabled={locked || !active} aria-pressed={speech.active} onClick={() => { claim(); speech.toggle(); }}>{speech.active ? "Stop notes dictation" : "Dictate notes"}</Button>}
        </div>
        {(speech.active || recording.active) && <p role="status">{recording.status === "transcribing" ? "Transcribing into your notes draft…" : "Listening for notes. Review the draft before saving."}</p>}
        {(recording.error || speech.error) && <Notice notice={{ message: recording.error ?? speech.error! }} />}
        {notes.status === "unavailable" && notes.value && <p role="status">Notes could not be stored on this device. Keep this page open.</p>}
      </form>
      {!!savedNotes.length && <section><h4>Recently saved notes</h4>{savedNotes.map((e) => <p key={e.id} className="dsa-statement">{e.detail}</p>)}</section>}
    </details>
    <details className="dsa-disclosure"><summary>{session.pen_paper ? "Written solution and trace" : "Code and reported verdict"}</summary><p className="muted">Submitted · not run here</p>
      <form noValidate className="dsa-panel" onSubmit={(e) => void saveCode(e)}>
        <Field label={session.pen_paper ? "Written solution or pseudocode" : "Your code"} error={count(code.value.code) > 12000 ? "Use 12,000 characters or fewer. Your full draft is kept." : undefined}><textarea className="dsa-textarea dsa-code" rows={12} readOnly={session.state === "ended"} spellCheck={false} value={code.value.code} onChange={(e) => code.setValue((s) => ({ ...s, code: e.target.value }))} /></Field>
        {!session.pen_paper && <><Field label="LeetCode verdict you reported"><select disabled={session.state === "ended" || control.busy !== null} value={code.value.verdict} onChange={(e) => code.setValue((s) => ({ ...s, verdict: e.target.value as CodeDraft["verdict"] }))}><option value="">No verdict selected</option>{Object.entries(VERDICT).map(([id, title]) => <option key={id} value={id}>{title}</option>)}</select></Field>
          <Field label="Failing input, if any" error={count(code.value.failing) > 500 ? "Use 500 characters or fewer." : undefined}><textarea className="dsa-textarea" rows={3} readOnly={session.state === "ended"} value={code.value.failing} onChange={(e) => code.setValue((s) => ({ ...s, failing: e.target.value }))} /></Field></>}
        <Button type="submit" variant="primary" disabled={locked || count(code.value.code) > 12000 || count(code.value.failing) > 500 || !code.value.code.trim() && (session.pen_paper || !code.value.verdict)} busy={control.busy === "code"}>Save submission</Button>
        {code.status === "unavailable" && (code.value.code || code.value.verdict) && <p role="status">This submission draft could not be stored on this device. Keep this page open.</p>}
      </form>
      {savedCode && <details className="dsa-disclosure"><summary>Last saved submission</summary><pre tabIndex={0} aria-label="Last saved code">{savedCode.detail}</pre></details>}
      {savedVerdict && <p>Self-reported: {VERDICT[savedVerdict.category as DsaVerdict] ?? savedVerdict.category}</p>}
    </details>
    {!!session.cases.length && <section><h4>Suggested test cases</h4><p className="muted">The assistant predicts these outputs and may be wrong. {session.pen_paper ? "Trace the case by hand." : "Try the input in LeetCode's custom testcase box."}</p>
      {session.cases.map((item) => <CaseCard key={item.id} item={item} sessionId={session.id} control={control} writable={writable} />)}
    </section>}
  </>;
}

function CaseCard({ item, sessionId, control, writable }: { item: DsaCase; sessionId: string; control: DsaController; writable: boolean }) {
  const actual = useStoredDraft(`dsa:case:${sessionId}:${item.id}`, "", (v): v is string => typeof v === "string");
  const current = useRef(actual); current.current = actual;
  const [copy, setCopy] = useState<string | null>(null);
  const report = async (result: "failed" | "passed" | "not_tried") => {
    const snapshot = actual.value;
    if (await control.write("case", { result, actual: snapshot }, item.id) && current.current.value === snapshot) current.current.clear();
  };
  return <article className="dsa-case" aria-label={`Suggested case ${item.id}`}><pre tabIndex={0} aria-label="Suggested case input">{item.input}</pre>
    <Button onClick={async () => { try { await navigator.clipboard.writeText(item.input); setCopy("Input copied."); } catch { setCopy("Couldn't copy. Select the input above to copy it."); } }}>Copy input</Button>
    {copy && <p role="status">{copy}</p>}<p>Predicted code output: <code>{item.code_output}</code></p><p>Expected correct output: <code>{item.correct_output}</code></p><p>{item.why}</p>
    {item.result && <p>Self-reported: {item.result === "failed" ? "It failed" : item.result === "passed" ? "It passed" : "Didn't try"}{item.actual ? ` · Actual output: ${item.actual}` : ""}</p>}
    {writable && <><Field label={`Actual output for ${item.id}`} error={count(actual.value) > 500 ? "Use 500 characters or fewer." : undefined}><textarea className="dsa-textarea" rows={3} value={actual.value} onChange={(e) => actual.setValue(e.target.value)} /></Field>
      <div className="form-actions">{[["failed", "It failed"], ["passed", "It passed"], ["not_tried", "Didn't try"]].map(([result, title]) => <Button key={result} disabled={control.locked || control.turnRunning || count(actual.value) > 500} onClick={() => void report(result as "failed" | "passed" | "not_tried")}>{title}</Button>)}</div></>}
    {actual.status === "unavailable" && actual.value && <p role="status">This case-report draft could not be stored on this device.</p>}
  </article>;
}
