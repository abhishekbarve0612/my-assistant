import { useState } from "react";
import { newRequestId } from "../../api/client";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Notice } from "../../ui/Notice";
import { Link, paths } from "../../router";
import { formatClock } from "../interview/useCountdown";
import { DsaEvidence } from "./DsaEvidence";
import { DsaRecap } from "./DsaRecap";
import { ProblemDetails } from "./ProblemDetails";
import type { DsaController } from "./useDsaSession";
import type { DsaFlag } from "../../api/dsa";

export function DsaPanel({ control, active, remaining, unanchoredFlags = [], ...workspace }: {
  control: DsaController; active: boolean; remaining: number; unanchoredFlags?: DsaFlag[];
  editorOpen: boolean; setEditorOpen: (open: boolean) => void; editorPanel: HTMLElement | null;
  chatPanel: HTMLDivElement | null; onChatChanged: () => void;
}) {
  const session = control.session!; const interview = session.interview;
  const [confirm, setConfirm] = useState(false);
  const [confirmSwitch, setConfirmSwitch] = useState(false);
  const writable = session.state === "active" && (session.mode === "tutor" || interview?.state === "running" && remaining > 0 && !control.clockExpired);
  const current = session.steps.find((s) => s.state === "current");
  const endedInterview = session.mode === "interview" && interview && !["running", "paused"].includes(interview.state);
  const finishLabel = endedInterview || session.mode === "interview" && remaining === 0 ? "Finish practice" : "End practice";
  return <section className="dsa-context" aria-label="DSA practice controls">
    <div className="dsa-context-header"><div><Link to={paths.dsa}>DSA practice</Link><h3>{session.problem.label}</h3><p className="muted">{session.mode === "tutor" ? "Tutor" : session.style === "real" ? "Real interview · feedback at the end" : "Interview · live flags"}{session.pen_paper ? " · Pen and paper" : ""}</p></div><Button onClick={() => void control.refresh()} disabled={control.busy !== null}>Refresh practice</Button></div>
    {control.error && <Notice notice={{ message: control.error }} />}
    {control.notice && <p role="status" className="muted">{control.notice}</p>}
    {control.draftStorageUnavailable && <p role="status">This pending action could not be stored on your device. Keep practice open until it is resolved.</p>}
    {control.uncertain && <div className="dsa-caution"><p>Review the recorded notes, submission or case result below. Nothing will be resent automatically.</p><Button disabled={control.busy !== null} onClick={() => void control.acknowledge()}>I've checked the saved record</Button></div>}
    {session.state === "active" && <>
      {session.mode === "tutor" && <><p className="dsa-current-step">Step {session.step} of 11 · {current?.title ?? "Review progress"}</p><details className="dsa-disclosure"><summary>All tutor steps</summary><ol className="dsa-steps">{session.steps.map((s) => <li key={s.number} aria-current={s.state === "current" ? "step" : undefined}>{s.number}. {s.title} <small>{s.state === "done" ? "Done" : s.state === "skipped" ? "Skipped" : s.state === "current" ? "Current" : "Open"}</small>{s.number < (session.step ?? 0) && <Button disabled={control.locked || control.turnRunning} onClick={() => void control.write("step", { action: "back", step: s.number })}>Go back to {s.title}</Button>}</li>)}</ol></details>
        <div><Button disabled={!session.controls?.guarded_skip || session.controls.skip_available === false || control.locked || control.turnRunning} aria-describedby={`skip-reason-${session.id}`} onClick={() => void control.write("step", { action: "skip", expected_step: session.step, expected_event_id: session.events.at(-1)?.id ?? 0, request_id: newRequestId() })}>Skip current step</Button><small id={`skip-reason-${session.id}`} className="muted">{session.controls?.guarded_skip && session.controls.skip_available === false ? "This step is already recorded. Review progress or finish practice." : session.controls?.guarded_skip ? "Marks only the step shown here as skipped. Nothing is completed for you." : "Skipping will be available when the server can check that the step hasn't changed on another device."}</small></div>
      </>}
      {session.mode === "interview" && <>
        {interview && <p role="timer" aria-label="Time left">{formatClock(remaining)}{interview.state === "paused" ? " · Paused" : ""}</p>}
        {!interview && <p className="dsa-caution">The linked interview couldn't be read. Refresh practice before continuing.</p>}
        {interview?.state === "paused" && <p>Practice is paused. Your local writing is kept; resume before saving or answering.</p>}
        {(endedInterview || interview?.state === "running" && remaining === 0) && <p>The timed interview has stopped. Finish practice to reveal the answer key and prepare its recap.</p>}
        <div className="form-actions">{interview?.state === "running" && remaining > 0 && <><Button disabled={control.locked || control.turnRunning} onClick={() => void control.write("pause")}>Pause</Button>{interview.hint_policy !== "none" && <Button disabled={control.locked || control.turnRunning} onClick={() => void control.write("hint")}>Ask for a hint</Button>}</>}{interview?.state === "paused" && <Button disabled={control.locked || control.turnRunning} variant="primary" onClick={() => void control.write("resume")}>Resume</Button>}</div>
        {session.controls?.coordinated_tutoring && interview && ["running", "paused"].includes(interview.state) && <Button variant="outline" disabled={control.locked || control.turnRunning || interview.state === "running" && remaining === 0} onClick={() => setConfirmSwitch(true)}>Switch to tutoring</Button>}
        {session.style === "live" && unanchoredFlags.length > 0 && <section aria-label="Live interview feedback"><h4>Live feedback</h4><p className="muted">Feedback without a loaded message position</p>{unanchoredFlags.map((flag, i) => <div className="dsa-flag" key={`${flag.at}:${i}`}><strong>{flag.category === "good_move" ? "Good move" : "Flag"}</strong> · <span>{flag.note}</span></div>)}</section>}
      </>}
      <Button variant="outline" disabled={control.locked || control.turnRunning} onClick={() => setConfirm(true)}>{finishLabel}</Button>
    </>}
    <details className="dsa-disclosure"><summary>Problem statement and constraints</summary><ProblemDetails problem={session.problem} ended={session.state === "ended"} /></details>
    <DsaEvidence key={session.id} session={session} control={control} writable={writable} active={active} {...workspace} />
    {session.state === "ended" && <DsaRecap session={session} control={control} />}
    {confirmSwitch && <Dialog title="Switch this DSA interview to tutoring?" onClose={() => setConfirmSwitch(false)}><p>The timed interview stops. This problem continues in the same conversation as guided tutoring. Your recorded answers and unsent message are kept.</p><div className="dialog-actions"><Button onClick={() => setConfirmSwitch(false)}>Keep interviewing</Button><Button variant="primary" onClick={() => { setConfirmSwitch(false); void control.write("switch", {request_id: newRequestId()}); }}>Stop interview and continue tutoring</Button></div></Dialog>}
    {confirm && <Dialog title={`Finish ${session.problem.label}?`} onClose={() => setConfirm(false)}><p>This ends practice, reveals the answer key when available, and prepares a recap using the configured model and spending limits. Your recorded work is kept.</p><div className="dialog-actions"><Button onClick={() => setConfirm(false)} autoFocus>Keep practising</Button><Button variant="primary" onClick={() => { setConfirm(false); void control.write("end", { request_id: newRequestId() }); }}>Finish and prepare recap</Button></div></Dialog>}
  </section>;
}
