import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  addStudyPracticeList,
  confirmStudyRecovery,
  connectStudyEmail,
  createStudySubscription,
  createStudyTrack,
  destroyStudyVault,
  deleteStudySource,
  deleteStudyPracticeList,
  deleteStudySubscription,
  deleteStudyTrack,
  disconnectStudyEmail,
  discussStudyPlan,
  extractStudyMilestones,
  getStudyCoachData,
  getStudyDeliveries,
  getStudyEmailStatus,
  getStudyJob,
  getStudyToday,
  getStudyVaultStatus,
  newStudyDiscussion,
  retryStudyDelivery,
  rotateStudyRecovery,
  setupStudyVault,
  sendHeldStudyNote,
  sendStudyNoteNow,
  startStudyCoaching,
  unlockStudyVault,
  updateStudySettings,
  updateStudySubscription,
  updateStudyTrack,
  type StudyPracticeInput,
} from "../../api/studyCoach";
import { ApiError, listWorkspaces, newRequestId } from "../../api/client";
import type {
  Job,
  StudyCoachData,
  StudyDelivery,
  StudyDiscussionMessage,
  StudyEmailStatus,
  StudyHeldNote,
  StudyPracticeList,
  StudySettings,
  StudySubscription,
  StudySubscriptionInput,
  StudyToday,
  StudyTrack,
  StudyTrackInput,
  StudyTrackChanges,
  StudyVaultStatus,
  Weekday,
  Workspace,
} from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { Link } from "../../router";
import { ReplyContent } from "../conversation/ReplyContent";
import { PracticeLists } from "./PracticeLists";
import "./study-coach.css";

const WEEKDAYS: { id: Weekday; label: string }[] = [
  { id: "mon", label: "Mon" }, { id: "tue", label: "Tue" },
  { id: "wed", label: "Wed" }, { id: "thu", label: "Thu" },
  { id: "fri", label: "Fri" }, { id: "sat", label: "Sat" },
  { id: "sun", label: "Sun" },
];

function messageOf(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : "The request did not complete.";
}

type NoteFeedback = { trackId: string | null; text: string; held?: StudyHeldNote };

function heldNoteOf(error: unknown): StudyHeldNote | undefined {
  if (!(error instanceof ApiError) || error.code !== "output_rejected") return undefined;
  const { held_request_id, subject, body, failed } = error.details;
  if (typeof held_request_id !== "string" || typeof body !== "string") return undefined;
  return {
    requestId: held_request_id, subject: typeof subject === "string" ? subject : "", body,
    failed: Array.isArray(failed) ? failed.map(String) : [],
  };
}

function deliveryText(delivery: StudyDelivery): string {
  if (delivery.state === "sent") return "A fresh study note was sent.";
  if (delivery.state === "dispatching") return "Your note is being sent. Check Email and delivery for its status.";
  return delivery.error ?? "Delivery could not be confirmed. Check Email and delivery.";
}

function authorshipText(models: Record<string, string>): string {
  const writer = models.study_teacher;
  const checker = models.study_note_review;
  return [writer && `Written by ${writer}`, checker && `checked by ${checker}`].filter(Boolean).join(" · ");
}

export function StudyCoachView() {
  const [vault, setVault] = useState<StudyVaultStatus | null>(null);
  const [data, setData] = useState<StudyCoachData | null>(null);
  const [today, setToday] = useState<StudyToday | null>(null);
  const [email, setEmail] = useState<StudyEmailStatus | null>(null);
  const [deliveries, setDeliveries] = useState<StudyDelivery[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [noticeTone, setNoticeTone] = useState<"info" | "error">("info");
  const [noteFeedback, setNoteFeedback] = useState<NoteFeedback | null>(null);
  const [writingNote, setWritingNote] = useState(false);
  const pendingNotes = useRef(new Map<string, string>());
  const [recoveryKey, setRecoveryKey] = useState("");
  const [recoveryInput, setRecoveryInput] = useState("");
  const [authUrl, setAuthUrl] = useState<string | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [job, setJob] = useState<Job | null>(null);

  const refresh = useCallback(async (showLoading = false) => {
    if (showLoading) setLoading(true);
    try {
      const current = await getStudyVaultStatus();
      setVault(current);
      if (!current.initialized || !current.unlocked || !current.recovery_confirmed) {
        setData(null);
        setToday(null);
        setEmail(null);
        setDeliveries([]);
        return;
      }
      const [nextData, nextToday, nextEmail, nextDeliveries, nextWorkspaces] = await Promise.all([
        getStudyCoachData(), getStudyToday(), getStudyEmailStatus(), getStudyDeliveries(),
        listWorkspaces().catch(() => []),
      ]);
      setData(nextData);
      setToday(nextToday);
      setEmail(nextEmail);
      setDeliveries(nextDeliveries);
      setWorkspaces(nextWorkspaces);
    } catch (error) {
      setNoticeTone("error");
      setNotice({ message: messageOf(error) });
    } finally {
      if (showLoading) setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(true); }, [refresh]);

  useEffect(() => {
    if (!authUrl && email?.state !== "pending") return;
    const updateConnection = () => {
      void getStudyEmailStatus().then(status => {
        setEmail(status);
        if (status.state === "connected") setAuthUrl(null);
      }).catch(() => {});
    };
    window.addEventListener("focus", updateConnection);
    return () => window.removeEventListener("focus", updateConnection);
  }, [authUrl, email?.state]);

  useEffect(() => {
    if (!job) return;
    if (job.state === "succeeded") {
      if (job.result?.skipped === "no_live_model") {
        setNoticeTone("error");
        setNotice({
          message: "The coach can link to this page. Configure a live model to extract individual study topics.",
        });
      } else {
        setNoticeTone("info");
        setNotice({ message: "Milestone suggestions are ready for your review." });
      }
      void refresh();
      return;
    }
    if (job.state === "failed" || job.state === "cancelled" || job.state === "needs_reconciliation") {
      setNoticeTone("error");
      setNotice({
        message: job.error?.message ?? "The coach could not extract topics from this page. You can try again.",
      });
      void refresh();
      return;
    }
    if (!["queued", "running"].includes(job.state)) return;
    const timer = window.setTimeout(async () => {
      try {
        const current = await getStudyJob(job.id);
        setJob(current);
      } catch (error) {
        setNoticeTone("error");
        setNotice({ message: messageOf(error) });
      }
    }, 1400);
    return () => window.clearTimeout(timer);
  }, [job, refresh]);

  async function run(action: () => Promise<void>, success?: string) {
    setBusy(true);
    setNotice(null);
    try {
      await action();
      if (success) {
        setNoticeTone("info");
        setNotice({ message: success });
      }
      await refresh();
      return true;
    } catch (error) {
      setNoticeTone("error");
      setNotice({ message: messageOf(error) });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function createVault() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await setupStudyVault();
      setVault(result.vault);
      setRecoveryKey(result.recovery_key);
    } catch (error) {
      setNoticeTone("error");
      setNotice({ message: messageOf(error) });
    } finally {
      setBusy(false);
    }
  }

  async function confirmKey(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setNotice(null);
    try {
      const currentKey = recoveryKey || recoveryInput;
      const result = vault?.unlocked
        ? await confirmStudyRecovery(currentKey)
        : await unlockStudyVault(currentKey);
      setVault(result);
      setRecoveryKey("");
      setRecoveryInput("");
      await refresh(true);
    } catch (error) {
      setNoticeTone("error");
      setNotice({ message: messageOf(error) });
    } finally {
      setBusy(false);
    }
  }

  async function rotateKey() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await rotateStudyRecovery();
      setVault(result.vault);
      setRecoveryKey(result.recovery_key);
      setData(null);
    } catch (error) {
      setNoticeTone("error");
      setNotice({ message: messageOf(error) });
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <section className="page"><Loading label="Opening your encrypted study vault…" /></section>;

  const workspaceOpen = Boolean(data && vault?.unlocked && vault.recovery_confirmed);
  return <section className={workspaceOpen ? "page study-coach study-coach-workspace" : "page study-coach"}>
    <header className="page-header">
      <h1>Study Coach</h1>
      {workspaceOpen && <nav className="study-page-links" aria-label="On this page">
        <a href="#study-fresh-note">Fresh email</a>
        <a href="#study-today">Today’s study</a>
        <a href="#study-tracks">Tracks and subscriptions</a>
        <a href="#study-settings">Study Coach settings</a>
      </nav>}
    </header>
    <Notice notice={notice} tone={noticeTone} />
    {!vault?.initialized
      ? <VaultWelcome busy={busy} onCreate={() => void createVault()} />
      : (!vault.unlocked || !vault.recovery_confirmed)
        ? <RecoveryPanel
          busy={busy}
          keyShown={recoveryKey}
          keyInput={recoveryInput}
          onKeyInput={setRecoveryInput}
          onSubmit={confirmKey}
        />
        : !data
          ? <section className="study-card">
            <p>Your vault is unlocked, but its contents could not be loaded.</p>
            <Button onClick={() => void refresh(true)}>Try again</Button>
          </section>
        : <div className="study-coach-layout">
          <div className="study-coach-main">
            <DiscussionSection
              key={data.discussion_id ?? "legacy"}
              isNewDiscussion={Boolean(data.discussion_id)}
              messages={data.discussion.slice(-40)}
              tracks={data.tracks}
              practiceLists={data.practice_lists ?? []}
              emailConnected={email?.state === "connected"}
              remindersEnabled={data.settings.enabled}
              noteFeedback={noteFeedback}
              writingNote={writingNote}
              busy={busy}
              onNew={() => run(async () => {
                const { discussion_id } = await newStudyDiscussion();
                setNoteFeedback(null);
                setData(current => current && { ...current, discussion_id, discussion: [] });
              }, "New discussion started.")}
              onSend={(text, trackId) => run(async () => {
                try {
                  await discussStudyPlan(text, trackId, data.discussion_id ?? null);
                } catch (error) {
                  if (error instanceof ApiError && error.status === 409) await refresh();
                  throw error;
                }
              })}
              onStart={(direction, selectTrack) => run(async () => {
                const track = await startStudyCoaching(direction);
                selectTrack(track.id);
              }, "Study coaching started.")}
              onAddPracticeList={(input, trackId, requestId) => run(async () => {
                await addStudyPracticeList(input, trackId, data.discussion_id, requestId);
              }, "Practice list added.")}
              onRemovePracticeList={id => run(async () => { await deleteStudyPracticeList(id); }, "Practice list removed.")}
              onAddSubscription={async (values, requestId) => {
                await createStudySubscription(values, requestId);
                await refresh();
              }}
              onSendNote={trackId => run(async () => {
                const discussionId = data.discussion_id ?? null;
                const key = trackId ? `track:${trackId}` : `discussion:${discussionId ?? "initial"}`;
                const requestId = pendingNotes.current.get(key) ?? newRequestId();
                pendingNotes.current.set(key, requestId);
                setWritingNote(true);
                setNoteFeedback({ trackId, text: "Writing and sending your note…" });
                try {
                  const delivery = await sendStudyNoteNow(trackId, discussionId, requestId);
                  if (delivery.state !== "dispatching") pendingNotes.current.delete(key);
                  setNoteFeedback({ trackId, text: deliveryText(delivery) });
                } catch (error) {
                  if (error instanceof ApiError && error.code !== "offline") pendingNotes.current.delete(key);
                  setNoteFeedback({ trackId, text: messageOf(error), held: heldNoteOf(error) });
                } finally {
                  setWritingNote(false);
                }
              })}
              onSendHeld={(held, trackId) => run(async () => {
                setWritingNote(true);
                try {
                  setNoteFeedback({ trackId, text: deliveryText(await sendHeldStudyNote(held.requestId)) });
                } catch (error) {
                  setNoteFeedback({ trackId, text: messageOf(error), held });
                } finally {
                  setWritingNote(false);
                }
              })}
            />
            <TodaySection
              today={today}
              sourceUrl={data?.sources.find(source => source.id === today?.milestone?.source_id)?.url ?? today?.milestone?.source_url}
              tracks={data?.tracks ?? []}
            />
            <TracksSection
              workspaces={workspaces}
              data={data}
              busy={busy}
              onCreate={values => run(async () => { await createStudyTrack(values); }, "Study track created.")}
              onUpdate={(id, changes) => run(async () => { await updateStudyTrack(id, changes); }, "Track updated.")}
              onDelete={id => run(async () => { await deleteStudyTrack(id); }, "Track deleted.")}
              onSubscriptionCreate={values => run(async () => { await createStudySubscription(values); }, "Subscription saved.")}
              onSubscriptionUpdate={(id, values) => run(async () => { await updateStudySubscription(id, values); }, "Subscription updated.")}
              onSubscriptionDelete={id => run(async () => { await deleteStudySubscription(id); }, "Subscription removed.")}
              onSourceDelete={(trackId, sourceId) => run(async () => { await deleteStudySource(trackId, sourceId); }, "Captured page deleted.")}
              onExtract={async (trackId, sourceId) => {
                setBusy(true);
                setNotice(null);
                try {
                  setJob(await extractStudyMilestones(trackId, sourceId));
                  setNoticeTone("info");
                  setNotice({ message: "The coach is finding useful study material for your goal." });
                } catch (error) {
                  setNoticeTone("error");
                  setNotice({ message: messageOf(error) });
                } finally {
                  setBusy(false);
                }
              }}
            />

          </div>
          <aside id="study-settings" className="study-coach-side" aria-label="Study Coach settings" tabIndex={-1}>
            <SettingsSection settings={data!.settings} busy={busy} onSave={values => run(async () => {
              await updateStudySettings(values);
            }, "Study reminders saved.")} />
            <EmailSection
              status={email}
              authUrl={authUrl}
              deliveries={deliveries}
              busy={busy}
              onConnect={() => void (async () => {
                setBusy(true);
                try {
                  const result = await connectStudyEmail();
                  setAuthUrl(result.auth_url);
                  window.open(result.auth_url, "_blank", "noopener,noreferrer");
                } catch (error) {
                  setNoticeTone("error");
                  setNotice({ message: messageOf(error) });
                } finally {
                  setBusy(false);
                }
              })()}
              onDisconnect={() => run(async () => { await disconnectStudyEmail(); setAuthUrl(null); }, "Gmail was disconnected.")}
              onRetry={id => run(async () => { await retryStudyDelivery(id); }, "Delivery retry queued.")}
              onRefresh={() => void refresh()}
            />
            <RecoveryActions busy={busy} onRotate={() => void rotateKey()} onDestroy={() => {
              if (window.confirm("Permanently delete your encrypted Study Coach data? This cannot be undone.")) {
                void run(async () => { await destroyStudyVault(); setVault(null); setData(null); }, "Study Coach data deleted.");
              }
            }} />
          </aside>
        </div>}
  </section>;
}

function VaultWelcome({ busy, onCreate }: { busy: boolean; onCreate: () => void }) {
  return <section className="study-card">
    <h2>Start your private study vault</h2>
    <p>Your subscriptions, study plans, captured page text, discussion, and delivery content are encrypted before storage. You’ll receive a recovery key once; save it somewhere separate from this device.</p>
    <p>Browser captures are kept private to Study Coach and are not added to the assistant’s general search or memory.</p>
    <Button variant="primary" busy={busy} onClick={onCreate}>Create encrypted vault</Button>
  </section>;
}

function RecoveryPanel({ busy, keyShown, keyInput, onKeyInput, onSubmit }: {
  busy: boolean; keyShown: string; keyInput: string; onKeyInput: (value: string) => void; onSubmit: (event: FormEvent) => void;
}) {
  return <section className="study-card">
    <h2>{keyShown ? "Save and confirm your recovery key" : "Unlock your study vault"}</h2>
    <p>{keyShown
      ? "This is the only time the new key is shown. Store it in a password manager or another safe place, then confirm it below."
      : "Enter the recovery key you saved when creating the vault. The assistant cannot recover it for you."}</p>
    {keyShown && <p className="study-recovery-key"><code>{keyShown}</code></p>}
    <form onSubmit={onSubmit}>
      <Field label="Recovery key"><input autoComplete="off" readOnly={Boolean(keyShown)} value={keyShown ? keyShown : keyInput} onChange={event => onKeyInput(event.target.value)} required /></Field>
      <Button type="submit" variant="primary" busy={busy}>{keyShown ? "Confirm recovery key" : "Unlock vault"}</Button>
    </form>
  </section>;
}

function TodaySection({ today, tracks, sourceUrl }: {
  today: StudyToday | null; tracks: StudyTrack[]; sourceUrl?: string | null;
}) {
  const track = today?.track;
  if (!today) return <section id="study-today" className="study-card" tabIndex={-1}><h2>Today</h2><p>Your plan is not available yet.</p></section>;
  const assignment = today.assignment;
  return <section id="study-today" className="study-card study-today" tabIndex={-1}>
    <header><div><p className="study-kicker">{today.local_date}</p><h2>Today’s study</h2></div><span className="study-time">{today.available_minutes} min available</span></header>
    {!track ? <p>{today.reason ?? "Create a track to begin planning study sessions."}</p> : <>
      <h3>{track.title}</h3>
      {assignment ? <>
        <p>{assignment.title}</p>
        <p>{assignment.what}</p>
        {!!assignment.problems.length && <ul aria-label="Practice problems">
          {assignment.problems.map(problem => <li key={problem.url ?? problem.title}>
            {problem.url ? <a href={problem.url} target="_blank" rel="noreferrer">{problem.title}</a> : problem.title}
            {problem.difficulty && ` · ${problem.difficulty}`}
          </li>)}
        </ul>}
        <p className="study-finish"><strong>Done means:</strong> {assignment.finish_condition}</p>
        <p>About {assignment.minutes} min.</p>
      </> : <>
        <p>{today.milestone?.title ?? today.reason ?? track.goal}</p>
        {today.why_now && <p>{today.why_now}</p>}
        {sourceUrl && <p><a href={sourceUrl} target="_blank" rel="noreferrer">Open study resource</a></p>}
        {!!today.milestone?.problems?.length && <ul aria-label="Practice problems">
          {today.milestone.problems.map(problem => <li key={problem.url ?? problem.title}>
            {problem.url ? <a href={problem.url} target="_blank" rel="noreferrer">{problem.title}</a> : problem.title}
            {problem.difficulty && ` · ${problem.difficulty}`}{problem.minutes ? ` · ${problem.minutes} min` : ""}
          </li>)}
        </ul>}
        {today.milestone && <p className="study-finish"><strong>Done means:</strong> {today.milestone.finish_condition}</p>}
      </>}
      {today.checkin && <p role="status">You told your coach today: {today.checkin.state.replaceAll("_", " ")}.</p>}
      <p className="study-quiet">Tell your coach how it went in the discussion, or reply to its email.</p>
      {!tracks.some(item => item.status === "active") && <p>All tracks are paused or complete.</p>}
    </>}
  </section>;
}

function TracksSection({ data, workspaces, busy, onCreate, onUpdate, onDelete, onSubscriptionCreate, onSubscriptionUpdate, onSubscriptionDelete, onSourceDelete, onExtract }: {
  data: StudyCoachData | null; workspaces: Workspace[]; busy: boolean;
  onCreate: (values: StudyTrackInput) => void;
  onUpdate: (id: string, changes: StudyTrackChanges) => void;
  onDelete: (id: string) => void;
  onSubscriptionCreate: (values: { name: string; provider: string; subject: string; expires_on?: string | null; url?: string | null; notes?: string | null }) => void;
  onSubscriptionUpdate: (id: string, values: Partial<Omit<StudySubscription, "id" | "created_at" | "updated_at">>) => void;
  onSubscriptionDelete: (id: string) => void;
  onSourceDelete: (trackId: string, sourceId: string) => void;
  onExtract: (trackId: string, sourceId: string) => void;
}) {
  const [subscriptionEditor, setSubscriptionEditor] = useState<StudySubscription | "new" | null>(null);
  const [trackEditor, setTrackEditor] = useState(false);
  const [selectedTrack, setSelectedTrack] = useState("");
  if (!data) return null;
  const tracks = data.tracks;
  const activeId = tracks.find(track => track.id === selectedTrack)?.id ?? tracks.find(track => track.status === "active")?.id ?? tracks[0]?.id ?? "";
  const activeTrack = tracks.find(track => track.id === activeId);
  const sources = data.sources.filter(source => source.track_id === activeId);
  return <section id="study-tracks" className="study-card" tabIndex={-1}>
    <header className="study-section-heading"><h2>Tracks and subscriptions</h2></header>
    <div className="study-subscriptions">
      <h3>Subscriptions</h3>
      {data.subscriptions.length === 0 ? <p>No subscriptions recorded yet.</p> : <ul className="study-list">{data.subscriptions.map(subscription => <li key={subscription.id}>
        <div><strong>{subscription.name}</strong><span>{subscription.provider} · {subscription.subject}{subscription.expires_on ? ` · until ${subscription.expires_on}` : ""}</span></div>
        <div className="study-actions"><Button onClick={() => setSubscriptionEditor(subscription)}>Edit</Button><Button disabled={busy} onClick={() => onSubscriptionDelete(subscription.id)}>Remove</Button></div>
      </li>)}</ul>}
      {subscriptionEditor === "new" || (subscriptionEditor && typeof subscriptionEditor === "object")
        ? <SubscriptionForm key={subscriptionEditor === "new" ? "new" : subscriptionEditor.id} initial={subscriptionEditor === "new" ? undefined : subscriptionEditor} busy={busy} onCancel={() => setSubscriptionEditor(null)} onSave={values => {
          if (subscriptionEditor === "new") onSubscriptionCreate(values);
          else onSubscriptionUpdate(subscriptionEditor.id, values);
          setSubscriptionEditor(null);
        }} />
        : <Button onClick={() => setSubscriptionEditor("new")}>Add subscription</Button>}
    </div>
    <hr />
    <div className="study-tracks">
      <div className="study-row"><h3>Study tracks</h3><Button onClick={() => setTrackEditor(value => !value)}>{trackEditor ? "Close form" : "Add track"}</Button></div>
      {trackEditor && <TrackForm workspaces={workspaces} subscriptions={data.subscriptions} busy={busy} onCancel={() => setTrackEditor(false)} onSave={values => { onCreate(values); setTrackEditor(false); }} />}
      {tracks.length === 0 ? <p>Tell your coach what you want to study, or set your direction here.</p> : <>
        <Field label="Choose a track"><select value={activeId} onChange={event => setSelectedTrack(event.target.value)}>{tracks.map(track => <option key={track.id} value={track.id}>{track.title} · {track.status}</option>)}</select></Field>
        {activeTrack && <TrackDetail
          track={activeTrack} sources={sources} workspaces={workspaces} busy={busy} subscriptions={data.subscriptions}
          onUpdate={changes => onUpdate(activeTrack.id, changes)}
          onDelete={() => { onDelete(activeTrack.id); setSelectedTrack(""); }}
          onSourceDelete={id => onSourceDelete(activeTrack.id, id)}
          onExtract={id => onExtract(activeTrack.id, id)}
        />}
      </>}
    </div>
  </section>;
}

function SubscriptionForm({ initial, busy, onCancel, onSave }: {
  initial?: Partial<StudySubscriptionInput>; busy: boolean; onCancel: () => void;
  onSave: (values: StudySubscriptionInput) => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [provider, setProvider] = useState(initial?.provider ?? "");
  const [subject, setSubject] = useState(initial?.subject ?? "");
  const [expires, setExpires] = useState(initial?.expires_on ?? "");
  const [url, setUrl] = useState(initial?.url ?? "");
  const [notes, setNotes] = useState(initial?.notes ?? "");
  return <form className="study-form" onSubmit={event => { event.preventDefault(); onSave({ name, provider, subject, expires_on: expires || null, url: url || null, notes: notes || null }); }}>
    <Field label="Subscription name"><input maxLength={120} value={name} onChange={event => setName(event.target.value)} required /></Field>
    <Field label="Provider"><input maxLength={120} value={provider} onChange={event => setProvider(event.target.value)} required /></Field>
    <Field label="Subject or use"><input maxLength={160} value={subject} onChange={event => setSubject(event.target.value)} required /></Field>
    <Field label="Renewal / expiry date"><input type="date" value={expires} onChange={event => setExpires(event.target.value)} /></Field>
    <Field label="Course URL"><input type="url" maxLength={4000} value={url} onChange={event => setUrl(event.target.value)} /></Field>
    <Field label="Notes"><textarea maxLength={1000} value={notes} onChange={event => setNotes(event.target.value)} rows={2} /></Field>
    <div className="form-actions"><Button type="submit" variant="primary" busy={busy}>Save subscription</Button><Button onClick={onCancel}>Cancel</Button></div>
  </form>;
}

function TrackForm({ subscriptions, workspaces, busy, onCancel, onSave }: {
  subscriptions: StudySubscription[]; workspaces: Workspace[]; busy: boolean; onCancel: () => void;
  onSave: (values: StudyTrackInput) => void;
}) {
  const [title, setTitle] = useState("");
  const [goal, setGoal] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [pace, setPace] = useState<StudyTrack["pace"]>("balanced");
  const [tone, setTone] = useState<StudyTrack["tone"]>("warm");
  const [preferences, setPreferences] = useState("");
  const [workspace, setWorkspace] = useState("");
  const [weekly, setWeekly] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  return <form className="study-form" onSubmit={event => { event.preventDefault(); onSave({ title, goal, target_date: targetDate || null, pace, tone, study_preferences: preferences || null, workspace_id: workspace || null, weekly_minutes: weekly ? Number(weekly) : null, subscription_ids: selected }); }}>
    <Field label="Track name"><input maxLength={160} value={title} onChange={event => setTitle(event.target.value)} required placeholder="System design interview prep" /></Field>
    <Field label="What are you aiming for?"><textarea maxLength={1000} value={goal} onChange={event => setGoal(event.target.value)} required rows={2} /></Field>
    <Field label="Deadline (optional)"><input type="date" value={targetDate} onChange={event => setTargetDate(event.target.value)} /></Field>
    <Field label="Pace"><select value={pace} onChange={event => setPace(event.target.value as StudyTrack["pace"])}><option value="sustainable">Start slow</option><option value="balanced">Balanced</option><option value="intensive">Intensive</option></select></Field>
    <Field label="Tone"><select value={tone} onChange={event => setTone(event.target.value as StudyTrack["tone"])}><option value="warm">Warm</option><option value="direct">Direct</option></select></Field>
    {workspaces.length > 0 && <Field label="Learning workspace" hint="Optional. Link only a workspace for this goal."><select value={workspace} onChange={event => setWorkspace(event.target.value)}><option value="">None</option>{workspaces.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></Field>}
    <Field label="What helps you study?" hint="Optional. Mention things like short sessions, variety, or a slow start."><textarea rows={2} maxLength={1000} value={preferences} onChange={event => setPreferences(event.target.value)} /></Field>
    <Field label="Weekly study time in minutes" hint="Optional. Leave blank if you want to decide week by week."><input type="number" min={1} max={4200} value={weekly} onChange={event => setWeekly(event.target.value)} /></Field>
    {subscriptions.length > 0 && <fieldset className="study-check-list"><legend>Use these subscriptions</legend>{subscriptions.map(subscription => <label key={subscription.id}><input type="checkbox" checked={selected.includes(subscription.id)} onChange={event => setSelected(event.target.checked ? [...selected, subscription.id] : selected.filter(id => id !== subscription.id))} /> {subscription.name}</label>)}</fieldset>}
    <div className="form-actions"><Button type="submit" variant="primary" busy={busy}>Create track</Button><Button onClick={onCancel}>Cancel</Button></div>
  </form>;
}

function TrackDetail({ track, sources, workspaces, busy, subscriptions, onUpdate, onDelete, onSourceDelete, onExtract }: {
  track: StudyTrack; sources: StudyCoachData["sources"]; workspaces: Workspace[]; busy: boolean; subscriptions: StudySubscription[];
  onUpdate: (changes: StudyTrackChanges) => void;
  onDelete: () => void; onSourceDelete: (id: string) => void; onExtract: (id: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  return <div className="study-track-detail">
    <div className="study-row"><div><h4>{track.title}</h4><span className={`study-status study-status-${track.status}`}>{track.status}</span></div><div className="study-actions">
      <Button onClick={() => setEditing(value => !value)}>{editing ? "Close edit" : "Edit"}</Button>
      {track.status !== "completed" && <Button disabled={busy} onClick={() => onUpdate({ status: track.status === "active" ? "paused" : "active" })}>{track.status === "active" ? "Pause" : "Resume"}</Button>}
      {track.status !== "completed" && <Button disabled={busy} onClick={() => onUpdate({ status: "completed" })}>Complete</Button>}
      <Button disabled={busy} onClick={onDelete}>Delete</Button>
    </div></div>
    {editing && <TrackEditForm key={track.id + track.updated_at} track={track} subscriptions={subscriptions} workspaces={workspaces} busy={busy} onSave={values => { onUpdate(values); setEditing(false); }} />}
    <p>{track.goal}</p><p className="study-quiet">{track.target_date ? `Deadline ${track.target_date}` : "No deadline"}{track.weekly_minutes ? ` · ${track.weekly_minutes} min/week` : " · flexible weekly time"}</p>
    {track.status === "replan_needed" && <p>Daily notes are on hold. <a href="#study-discussion">Talk through what changed</a> before you resume.</p>}
    <h4>Captured pages</h4>
    {sources.length === 0
      ? <p>No pages captured for this track. Set up browser capture in <Link to="/settings">Settings</Link>, then save a course page to this track.</p>
      : <ul className="study-list">{sources.map(source => <li key={source.id}>
        <div><strong>{source.title}</strong><span><a href={source.url} target="_blank" rel="noreferrer">{source.url}</a> · {source.characters.toLocaleString()} characters</span></div>
        <div className="study-actions"><Button disabled={busy} onClick={() => onExtract(source.id)}>Find study topics</Button><Button disabled={busy} onClick={() => onSourceDelete(source.id)}>Delete</Button></div>
      </li>)}</ul>}
  </div>;
}

function TrackEditForm({ track, subscriptions, workspaces, busy, onSave }: {
  track: StudyTrack; subscriptions: StudySubscription[]; workspaces: Workspace[]; busy: boolean;
  onSave: (values: StudyTrackChanges) => void;
}) {
  const [title, setTitle] = useState(track.title);
  const [goal, setGoal] = useState(track.goal);
  const [targetDate, setTargetDate] = useState(track.target_date ?? "");
  const [pace, setPace] = useState<StudyTrack["pace"]>(track.pace ?? "balanced");
  const [tone, setTone] = useState<StudyTrack["tone"]>(track.tone ?? "warm");
  const [preferences, setPreferences] = useState(track.study_preferences ?? "");
  const [workspace, setWorkspace] = useState(track.workspace_id ?? "");
  const [weekly, setWeekly] = useState(track.weekly_minutes?.toString() ?? "");
  const [selected, setSelected] = useState(track.subscription_ids);
  return <form className="study-form" onSubmit={event => { event.preventDefault(); onSave({ title, goal, target_date: targetDate || null, pace, tone, study_preferences: preferences || null, workspace_id: workspace || null, weekly_minutes: weekly ? Number(weekly) : null, subscription_ids: selected }); }}>
    <Field label="Track name"><input value={title} onChange={event => setTitle(event.target.value)} required /></Field>
    <Field label="Goal"><textarea value={goal} onChange={event => setGoal(event.target.value)} required rows={2} /></Field>
    <Field label="Deadline (optional)"><input type="date" value={targetDate} onChange={event => setTargetDate(event.target.value)} /></Field>
    <Field label="Pace"><select value={pace} onChange={event => setPace(event.target.value as StudyTrack["pace"])}><option value="sustainable">Start slow</option><option value="balanced">Balanced</option><option value="intensive">Intensive</option></select></Field>
    <Field label="Tone"><select value={tone} onChange={event => setTone(event.target.value as StudyTrack["tone"])}><option value="warm">Warm</option><option value="direct">Direct</option></select></Field>
    {workspaces.length > 0 && <Field label="Learning workspace" hint="Optional. Link only a workspace for this goal."><select value={workspace} onChange={event => setWorkspace(event.target.value)}><option value="">None</option>{workspaces.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></Field>}
    <Field label="What helps you study?" hint="Optional. Mention things like short sessions, variety, or a slow start."><textarea rows={2} maxLength={1000} value={preferences} onChange={event => setPreferences(event.target.value)} /></Field>
    <Field label="Weekly minutes"><input type="number" min={1} max={4200} value={weekly} onChange={event => setWeekly(event.target.value)} /></Field>
    {subscriptions.map(subscription => <label className="study-inline-check" key={subscription.id}><input type="checkbox" checked={selected.includes(subscription.id)} onChange={event => setSelected(event.target.checked ? [...selected, subscription.id] : selected.filter(id => id !== subscription.id))} />{subscription.name}</label>)}
    <Button type="submit" variant="primary" busy={busy}>Save track</Button>
  </form>;
}

function coachMarkdown(text: string): string {
  // Older replies sometimes packed a whole numbered list into a single paragraph.
  if (text.includes("\n") || text.includes("`")) return text;
  const items = [...text.matchAll(/(?:^|\s)([1-9])\)\s+/g)];
  if (items.length < 2 || items.some((item, index) => Number(item[1]) !== index + 1)) return text;
  return text.replace(/(^|\s)([1-9])\)\s+/g,
    (_match, _space, index, offset) => `${offset === 0 ? "" : index === "1" ? "\n\n" : "\n"}${index}. `);
}

function DiscussionSection({ messages, tracks, practiceLists, isNewDiscussion, emailConnected, remindersEnabled, noteFeedback, writingNote, busy, onNew, onSend, onStart, onSendNote, onSendHeld, onAddSubscription, onAddPracticeList, onRemovePracticeList }: {
  messages: StudyDiscussionMessage[]; tracks: StudyTrack[]; busy: boolean;
  practiceLists: StudyPracticeList[];
  isNewDiscussion: boolean; emailConnected: boolean; remindersEnabled: boolean;
  noteFeedback: NoteFeedback | null;
  writingNote: boolean;
  onNew: () => void;
  onSend: (text: string, trackId?: string | null) => Promise<boolean>;
  onStart: (direction: { track_id: string } | { proposal_id: string }, selectTrack: (id: string) => void) => void;
  onSendNote: (trackId: string | null) => void;
  onSendHeld: (held: StudyHeldNote, trackId: string | null) => void;
  onAddSubscription: (values: StudySubscriptionInput, requestId: string) => Promise<void>;
  onAddPracticeList: (input: StudyPracticeInput, trackId: string | undefined, requestId: string) => Promise<boolean>;
  onRemovePracticeList: (id: string) => void;
}) {
  const [text, setText] = useState("");
  const [selection, setSelection] = useState(() =>
    isNewDiscussion ? messages.at(-1)?.track_id ?? "" : "",
  );
  const active = tracks.filter(track => track.status !== "completed");
  const selected = active.find(item => item.id === selection)
    ?? (isNewDiscussion ? undefined : active.find(item => item.status === "replan_needed") ?? active[0]);
  const trackId = selected?.id ?? (isNewDiscussion ? null : undefined);
  const noteTrackId = selected?.id ?? null;
  const visible = messages.filter(message =>
    (message.track_id ?? null) === (trackId ?? null) || (!isNewDiscussion && !message.track_id),
  );
  const latest = visible.at(-1);
  const mailAction = latest?.actions?.some(action => action.kind === "send_note");
  const subscriptionMessage = [...visible].reverse().find(message =>
    message.actions?.some(action => action.kind === "add_subscription"),
  );
  const subscriptionAction = subscriptionMessage?.actions?.find(action => action.kind === "add_subscription");
  const proposed = latest?.direction_draft;
  const draft = proposed && (selected ? proposed.track_id === selected.id && proposed.revision === selected.revision
    : !proposed.track_id) ? proposed : undefined;
  const readyTrack = selected && (selected.status === "paused" || selected.status === "replan_needed")
    ? selected : undefined;
  const readyDirection = draft ?? readyTrack;
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    const sent = text;
    if (await onSend(sent.trim(), trackId)) {
      setText(current => current === sent ? "" : current);
    }
  }
  return <section id="study-discussion" className="study-card study-conversation" aria-labelledby="study-discussion-title">
    <header>
      <h2 id="study-discussion-title">Discuss your plan</h2>
      <div className="study-actions">
        {visible.length > 3 && <a href="#study-coach-message">Jump to reply</a>}
        <Button disabled={busy} onClick={onNew}>New discussion</Button>
        <Button id="study-fresh-note" variant="primary" busy={writingNote} disabled={busy || !emailConnected}
          onClick={() => onSendNote(noteTrackId)}>Email me a fresh note</Button>
      </div>
    </header>
    {!emailConnected && <p className="study-quiet"><a href="#study-email-delivery" onClick={() => {
      const emailSettings = document.getElementById("study-email-delivery");
      if (emailSettings instanceof HTMLDetailsElement) emailSettings.open = true;
    }}>Connect Gmail to send a note.</a></p>}
    {noteFeedback?.trackId === noteTrackId && <p role="status">{noteFeedback.text}</p>}
    {noteFeedback?.trackId === noteTrackId && noteFeedback.held && <div className="study-held-note">
      <h3>The draft that was held back</h3>
      {noteFeedback.held.failed.length > 0 && <ul aria-label="What the check found">
        {noteFeedback.held.failed.map(reason => <li key={reason}>{reason}</li>)}
      </ul>}
      <article aria-label="Held draft">
        {noteFeedback.held.subject && <strong>{noteFeedback.held.subject}</strong>}
        <p>{noteFeedback.held.body}</p>
      </article>
      <div className="study-actions">
        <Button busy={writingNote} disabled={busy} onClick={() => onSendHeld(noteFeedback.held!, noteTrackId)}>Send anyway</Button>
        <Button variant="primary" disabled={busy || writingNote} onClick={() => onSendNote(noteTrackId)}>Try again</Button>
      </div>
    </div>}
    <p>Explain what you’re aiming for, what changed, or what feels unrealistic. You can set a new direction or ask for a short overview of what comes next.</p>
    {(active.length > 1 || (isNewDiscussion && active.length > 0)) &&
      <Field label="Discuss a track">
        <select value={selected?.id ?? ""} disabled={busy} onChange={event => setSelection(event.target.value)}>
          {isNewDiscussion && <option value="">No track selected</option>}
          {active.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </Field>}
    <div className="study-discussion" aria-live="polite">
      {visible.map((message, index) => <article key={`${message.created_at}-${index}`} className={`study-message study-message-${message.role}`}>
        <strong>{message.role === "user" ? "You" : "Coach"}</strong>
        {message.role === "assistant" ? <ReplyContent text={coachMarkdown(message.text)} /> : <p>{message.text}</p>}
        {message.role === "assistant" && message.wording === "template" && <small>Earlier template reply</small>}
        {message.role === "assistant" && message === latest && mailAction && <div className="study-actions">
          {emailConnected && <Button disabled={busy} onClick={() => onSendNote(noteTrackId)}>Send a fresh study email</Button>}
        </div>}
        {message.role === "assistant" && message === subscriptionMessage && subscriptionAction &&
          <ChatSubscription proposalId={subscriptionAction.id} draft={subscriptionAction.draft} busy={busy}
            alreadySaved={subscriptionAction.saved}
            onAdd={onAddSubscription}
            onRecover={() => void onSend("Add this subscription", message.track_id ?? (isNewDiscussion ? null : undefined))} />}
      </article>)}
    </div>
    {readyDirection && <section className="study-start-direction" aria-label="Study direction ready to start">
      <strong>{readyDirection.title}</strong>
      <p>{readyDirection.goal}</p>
      <p className="study-quiet">{readyDirection.pace ?? "balanced"} pace
        {readyDirection.weekly_minutes ? ` · ${readyDirection.weekly_minutes} min/week` : ""}
        {readyDirection.target_date ? ` · deadline ${readyDirection.target_date}` : ""}
      </p>
      {readyDirection.study_preferences && <p>{readyDirection.study_preferences}</p>}
      <Button busy={busy} disabled={busy} onClick={() => {
        if (draft) onStart({ proposal_id: draft.id }, setSelection);
        else if (readyTrack) onStart({ track_id: readyTrack.id }, setSelection);
      }}>{draft?.track_id ? "Use this direction" : readyTrack && !readyTrack.awaiting_start
          ? "Resume coaching" : "Start coaching"}</Button>
      {!remindersEnabled && <p className="study-quiet">Set your schedule under <a href="#study-settings">Daily reminders</a> for regular delivery.</p>}
    </section>}
    <PracticeLists key={selected?.id ?? "setup"} trackName={selected?.title} busy={busy}
      lists={practiceLists.filter(list => list.track_id === (selected?.id ?? null))}
      onAdd={(input, requestId) => onAddPracticeList(input, selected?.id, requestId)}
      onRemove={onRemovePracticeList} />
    <form id="study-coach-message" tabIndex={-1} className="study-composer" onSubmit={submit}>
      <Field label="Message your Study Coach"><textarea maxLength={4000} rows={5} value={text} onChange={event => setText(event.target.value)} required /></Field>
      <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}>Send</Button>
    </form>
    <Button disabled={busy} onClick={() => {
      void onSend(subscriptionAction ? "Set up a new subscription" : "Set up a subscription", trackId);
    }}>{subscriptionAction && !subscriptionAction.saved ? "New subscription" : "Set up a subscription"}</Button>
    <p className="study-quiet">Your discussion and lists are encrypted in the study vault. The coach uses the problem names, topics and links from your lists.</p>
  </section>;
}

function ChatSubscription({ proposalId, draft, busy, alreadySaved, onAdd, onRecover }: {
  proposalId?: string; draft?: Partial<StudySubscriptionInput>; busy: boolean; alreadySaved?: boolean;
  onAdd: (values: StudySubscriptionInput, requestId: string) => Promise<void>;
  onRecover: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pending = useRef<{ id: string; payload: string } | null>(null);
  const ready = draft?.name && draft.provider && draft.subject
    ? { ...draft, name: draft.name, provider: draft.provider, subject: draft.subject }
    : null;

  async function add(values: StudySubscriptionInput) {
    if (saving) return;
    const payload = JSON.stringify(values);
    const id = proposalId ? `chat-subscription:${proposalId}`
      : pending.current?.payload === payload ? pending.current.id : newRequestId();
    pending.current = { id, payload };
    setSaving(true);
    setError(null);
    try {
      await onAdd(values, id);
      setSaved(true);
    } catch (error) {
      setError(messageOf(error));
    } finally {
      setSaving(false);
    }
  }

  if (saved || alreadySaved) return <p role="status">Subscription saved.</p>;
  if (!draft && !proposalId) return <Button onClick={onRecover} disabled={busy}>Use details from this chat</Button>;
  const summary = draft && [draft.name, draft.provider !== draft.name ? draft.provider : null, draft.subject, draft.url].filter(Boolean).join(" · ");
  return <div>
    {editing ? <SubscriptionForm initial={draft} busy={busy || saving} onCancel={() => setEditing(false)} onSave={values => void add(values)} />
      : <>
        {summary && <p>{summary}</p>}
        {draft?.expires_on && <p>Expires {draft.expires_on}</p>}
        {draft?.notes && <p>{draft.notes}</p>}
        <div className="study-actions">
          {ready && <Button disabled={busy} busy={saving} onClick={() => void add(ready)}>Add this subscription</Button>}
          <Button disabled={busy || saving} onClick={() => setEditing(true)}>{ready ? "Edit details" : "Review details"}</Button>
        </div>
      </>}
    {error && <p role="alert">{error}</p>}
  </div>;
}

function SettingsSection({ settings, busy, onSave }: {
  settings: StudySettings; busy: boolean; onSave: (values: Partial<Omit<StudySettings, "email_address">>) => void;
}) {
  const [enabled, setEnabled] = useState(settings.enabled);
  const [morning, setMorning] = useState(settings.morning_time);
  const [evening, setEvening] = useState(settings.evening_time);
  const [channels, setChannels] = useState(settings.channels);
  const [availability, setAvailability] = useState(settings.availability);
  const [recoveryEnabled, setRecoveryEnabled] = useState(settings.recovery.enabled);
  const [allowed, setAllowed] = useState(settings.recovery.allowed.join("\n"));
  const [excluded, setExcluded] = useState(settings.recovery.excluded.join("\n"));
  return <details className="study-utility">
    <summary><span>Daily reminders</span><span className="study-utility-status">{settings.enabled ? "On" : "Off"}</span></summary>
    <div className="study-utility-body">
    <p>One current catch-up per day, in your app’s time zone. Missed reminder windows are not replayed.</p>
    <form className="study-form" onSubmit={event => {
      event.preventDefault();
      onSave({
        enabled, morning_time: morning, evening_time: evening, channels, availability,
        recovery: { enabled: recoveryEnabled, allowed: allowed.split("\n").map(v => v.trim()).filter(Boolean), excluded: excluded.split("\n").map(v => v.trim()).filter(Boolean) },
      });
    }}>
      <label className="study-inline-check"><input type="checkbox" checked={enabled} onChange={event => setEnabled(event.target.checked)} /> Enable Study Coach reminders</label>
      <Field label="Morning plan"><input type="time" value={morning} onChange={event => setMorning(event.target.value)} /></Field>
      <Field label="Evening check-in"><input type="time" value={evening} onChange={event => setEvening(event.target.value)} /></Field>
      <fieldset className="study-check-list"><legend>Send reminders to</legend>
        <label><input type="checkbox" checked={channels.telegram} onChange={event => setChannels({ ...channels, telegram: event.target.checked })} /> Telegram bot</label>
        <label><input type="checkbox" checked={channels.email} onChange={event => setChannels({ ...channels, email: event.target.checked })} /> Gmail</label>
      </fieldset>
      <fieldset className="study-check-list"><legend>Time available per day</legend>
        {WEEKDAYS.map(day => <label key={day.id}>{day.label}<input aria-label={`${day.label} minutes`} type="number" min={0} max={1440} value={availability[day.id]} onChange={event => setAvailability({ ...availability, [day.id]: Number(event.target.value) })} /></label>)}
      </fieldset>
      <details className="study-recovery-settings"><summary>Plan recovery suggestions (optional)</summary>
        <p>When enabled, the assistant can propose a smaller next step after an off-day. Nothing is changed without your review.</p>
        <label className="study-inline-check"><input type="checkbox" checked={recoveryEnabled} onChange={event => setRecoveryEnabled(event.target.checked)} /> Allow recovery suggestions</label>
        <Field label="Things I’m willing to reduce (one per line)"><textarea value={allowed} onChange={event => setAllowed(event.target.value)} rows={2} /></Field>
        <Field label="Things I want to protect (one per line)"><textarea value={excluded} onChange={event => setExcluded(event.target.value)} rows={2} /></Field>
      </details>
      <Button type="submit" variant="primary" busy={busy}>Save reminder settings</Button>
    </form>
    </div>
  </details>;
}

function EmailSection({ status, authUrl, deliveries, busy, onConnect, onDisconnect, onRetry, onRefresh }: {
  status: StudyEmailStatus | null; authUrl: string | null; deliveries: StudyDelivery[]; busy: boolean;
  onConnect: () => void; onDisconnect: () => void; onRetry: (id: string) => void; onRefresh: () => void;
}) {
  const connection = status?.state === "connected" ? "Connected"
    : status?.state === "needs_reconnect" ? "Reconnect" : null;
  return <details id="study-email-delivery" className="study-utility">
    <summary><span>Email and delivery</span>{connection && <span className="study-utility-status">{connection}</span>}</summary>
    <div className="study-utility-body">
    <p>Google asks for permission to send and read mail. Study Coach sends to your verified address and checks replies in its own study threads.</p>
    {!status?.configured && <p role="status">Gmail sending is not configured on this server yet.</p>}
    {status?.state === "connected"
      ? <><p className="study-email-connected">Connected to <strong>{status.address}</strong>.</p><Button disabled={busy} onClick={onDisconnect}>Disconnect Gmail</Button></>
      : status?.configured && <Button variant="primary" disabled={busy} onClick={onConnect}>{status.state === "needs_reconnect" ? "Reconnect Gmail" : "Connect Gmail"}</Button>}
    {authUrl && <p><a href={authUrl} target="_blank" rel="noreferrer">Continue Google authorization</a></p>}
    <header className="study-row"><h3>Recent deliveries</h3><Button onClick={onRefresh}>Refresh</Button></header>
    {deliveries.length === 0 ? <p>No study emails or reminders have been sent yet.</p> : <ul className="study-delivery-list">{deliveries.slice(0, 8).map(delivery => <li key={delivery.id}>
      <div><strong>{delivery.kind === "on_demand" ? "Requested note" : delivery.kind} · {delivery.channel}</strong><span>{delivery.local_date} · {delivery.state}</span>
        {delivery.kind === "on_demand" && delivery.subject && <span>{delivery.subject}</span>}</div>
      {delivery.state === "failed" && <Button disabled={busy} onClick={() => onRetry(delivery.id)}>Retry known failure</Button>}
      {delivery.authorship && authorshipText(delivery.authorship.models) && <small>{authorshipText(delivery.authorship.models)}</small>}
      {delivery.authorship?.sent_despite && <small>Sent despite: {delivery.authorship.sent_despite.join("; ")}</small>}
      {delivery.state === "unknown" && <p>This delivery may have reached its destination; it will not be retried automatically. Check the channel before sending again.</p>}
      {delivery.error && <p>{delivery.error}</p>}
    </li>)}</ul>}
    </div>
  </details>;
}

function RecoveryActions({ busy, onRotate, onDestroy }: { busy: boolean; onRotate: () => void; onDestroy: () => void }) {
  return <details className="study-utility">
    <summary><span>Vault and recovery</span></summary>
    <div className="study-utility-body">
    <p>Save a new recovery key before replacing the one you have. If both the OS key store and recovery key are lost, encrypted data cannot be recovered.</p>
    <Button disabled={busy} onClick={onRotate}>Rotate recovery key</Button>
    <Button disabled={busy} onClick={onDestroy}>Delete Study Coach data</Button>
    </div>
  </details>;
}

