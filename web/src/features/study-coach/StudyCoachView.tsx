import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  confirmStudyRecovery,
  connectStudyEmail,
  createStudyMilestone,
  createStudySubscription,
  createStudyTrack,
  destroyStudyVault,
  deleteStudySource,
  deleteStudySubscription,
  deleteStudyTrack,
  disconnectStudyEmail,
  discussStudyPlan,
  extractStudyMilestones,
  getStudyCoachData,
  getStudyDeliveries,
  getStudyDiscussion,
  getStudyEmailStatus,
  getStudyJob,
  getStudyToday,
  getStudyVaultStatus,
  recordStudyCheckin,
  retryStudyDelivery,
  reviewStudyMilestone,
  rotateStudyRecovery,
  setupStudyVault,
  unlockStudyVault,
  updateStudySettings,
  updateStudySubscription,
  updateStudyTrack,
} from "../../api/studyCoach";
import { ApiError } from "../../api/client";
import type {
  Job,
  StudyCoachData,
  StudyDelivery,
  StudyDiscussionMessage,
  StudyEmailStatus,
  StudyMilestone,
  StudySettings,
  StudySubscription,
  StudyToday,
  StudyTrack,
  StudyVaultStatus,
  Weekday,
} from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { Link } from "../../router";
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

export function StudyCoachView() {
  const [vault, setVault] = useState<StudyVaultStatus | null>(null);
  const [data, setData] = useState<StudyCoachData | null>(null);
  const [today, setToday] = useState<StudyToday | null>(null);
  const [email, setEmail] = useState<StudyEmailStatus | null>(null);
  const [deliveries, setDeliveries] = useState<StudyDelivery[]>([]);
  const [discussion, setDiscussion] = useState<StudyDiscussionMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [noticeTone, setNoticeTone] = useState<"info" | "error">("info");
  const [recoveryKey, setRecoveryKey] = useState("");
  const [recoveryInput, setRecoveryInput] = useState("");
  const [authUrl, setAuthUrl] = useState<string | null>(null);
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
        setDiscussion([]);
        return;
      }
      const [nextData, nextToday, nextEmail, nextDeliveries, nextDiscussion] = await Promise.all([
        getStudyCoachData(), getStudyToday(), getStudyEmailStatus(), getStudyDeliveries(), getStudyDiscussion(),
      ]);
      setData(nextData);
      setToday(nextToday);
      setEmail(nextEmail);
      setDeliveries(nextDeliveries);
      setDiscussion(nextDiscussion);
    } catch (error) {
      setNoticeTone("error");
      setNotice({ message: messageOf(error) });
    } finally {
      if (showLoading) setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(true); }, [refresh]);

  useEffect(() => {
    if (!job) return;
    if (job.state === "succeeded") {
      if (job.result?.skipped === "no_live_model") {
        setNoticeTone("error");
        setNotice({
          message: "No live model is configured for course-plan extraction. Add milestones manually or configure a live model; no suggestions were saved.",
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
        message: job.error?.message ?? "Course-plan extraction did not complete. You can add milestones manually or try again.",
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
    } catch (error) {
      setNoticeTone("error");
      setNotice({ message: messageOf(error) });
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

  return <section className="page study-coach">
    <header className="page-header">
      <h1>Study Coach</h1>
      <p>A flexible study plan shaped around your goals, time, and subscriptions—not a fixed checklist.</p>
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
            <TodaySection
              today={today}
              tracks={data?.tracks ?? []}
              onSubmit={values => run(async () => {
                if (!today?.track) return;
                await recordStudyCheckin({
                  local_date: today.local_date,
                  track_id: today.track.id,
                  milestone_id: today.milestone?.id ?? null,
                  ...values,
                });
              }, "Recorded your check-in.")}
              busy={busy}
            />
            <TracksSection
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
                  setNotice({ message: "Milestone suggestions are being prepared. Review each one before it enters your plan." });
                } catch (error) {
                  setNoticeTone("error");
                  setNotice({ message: messageOf(error) });
                } finally {
                  setBusy(false);
                }
              }}
              onMilestoneCreate={(trackId, values) => run(async () => { await createStudyMilestone(trackId, values); }, "Milestone added.")}
              onMilestoneReview={(id, values) => run(async () => { await reviewStudyMilestone(id, values); }, "Milestone review saved.")}
            />
            <DiscussionSection
              messages={discussion}
              busy={busy}
              onSend={text => run(async () => { await discussStudyPlan(text); }, "Your message was added to the encrypted study discussion.")}
            />
          </div>
          <aside className="study-coach-side">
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

function TodaySection({ today, tracks, busy, onSubmit }: {
  today: StudyToday | null; tracks: StudyTrack[]; busy: boolean;
  onSubmit: (values: { state: "completed" | "partial" | "too_much" | "blocked" | "not_today"; note?: string; adjustment?: "shrink" | "defer" | "replace" | "pause" | "drop" | null }) => void;
}) {
  const [state, setState] = useState<"completed" | "partial" | "too_much" | "blocked" | "not_today">("completed");
  const [adjustment, setAdjustment] = useState<"shrink" | "defer" | "replace" | "pause" | "drop" | "">("");
  const [note, setNote] = useState("");
  useEffect(() => {
    if (today?.checkin) setState(today.checkin.state);
    setAdjustment("");
  }, [today?.checkin?.id]);
  const track = today?.track;
  if (!today) return <section className="study-card"><h2>Today</h2><p>Your plan is not available yet.</p></section>;
  return <section className="study-card study-today">
    <header><div><p className="study-kicker">{today.local_date}</p><h2>Today’s study</h2></div><span className="study-time">{today.available_minutes} min available</span></header>
    {!track ? <p>{today.reason ?? "Create a track to begin planning study sessions."}</p> : <>
      <h3>{track.title}</h3>
      <p>{today.milestone?.title ?? track.goal}</p>
      {today.milestone && <p className="study-finish"><strong>Done means:</strong> {today.milestone.finish_condition}</p>}
      {today.milestone && <p>Suggested session: {today.milestone.suggested_minutes} min{today.milestone.suggested_smaller_version ? `, or ${today.milestone.suggested_smaller_version}` : ""}.</p>}
      {today.checkin && <p role="status">You checked in today: {today.checkin.state.replaceAll("_", " ")}. You can add an update if your plan changed.</p>}
      <form onSubmit={event => { event.preventDefault(); onSubmit({ state, note: note || undefined, adjustment: adjustment || undefined }); }}>
          <Field label="How did it go?">
            <select value={state} onChange={event => setState(event.target.value as typeof state)}>
              <option value="completed">Completed</option><option value="partial">Partly completed</option>
              <option value="too_much">Too much for today</option><option value="blocked">Blocked</option><option value="not_today">Not today</option>
            </select>
          </Field>
          {["too_much", "blocked", "not_today"].includes(state) && <Field label="What should change?">
            <select value={adjustment} onChange={event => setAdjustment(event.target.value as typeof adjustment)}>
              <option value="">Leave this step for my review</option><option value="shrink">Make it smaller</option>
              <option value="defer">Choose a later day</option><option value="replace">Replace it</option>
              <option value="pause">Pause this track</option><option value="drop">Remove this step</option>
            </select>
          </Field>}
          <Field label="Optional note"><textarea maxLength={1000} value={note} onChange={event => setNote(event.target.value)} rows={2} /></Field>
          <Button type="submit" variant="primary" busy={busy}>{today.checkin ? "Add check-in update" : "Save check-in"}</Button>
      </form>
      {!tracks.some(item => item.status === "active") && <p>All tracks are paused or complete.</p>}
    </>}
    <p className="study-quiet">A check-in is your self-report; it doesn’t claim mastery or automatically carry missed work forward.</p>
  </section>;
}

function TracksSection({ data, busy, onCreate, onUpdate, onDelete, onSubscriptionCreate, onSubscriptionUpdate, onSubscriptionDelete, onSourceDelete, onExtract, onMilestoneCreate, onMilestoneReview }: {
  data: StudyCoachData | null; busy: boolean;
  onCreate: (values: { title: string; goal: string; target_date: string; weekly_minutes?: number | null; subscription_ids?: string[] }) => void;
  onUpdate: (id: string, changes: Partial<Pick<StudyTrack, "title" | "goal" | "target_date" | "weekly_minutes" | "subscription_ids" | "status">>) => void;
  onDelete: (id: string) => void;
  onSubscriptionCreate: (values: { name: string; provider: string; subject: string; expires_on?: string | null; url?: string | null; notes?: string | null }) => void;
  onSubscriptionUpdate: (id: string, values: Partial<Omit<StudySubscription, "id" | "created_at" | "updated_at">>) => void;
  onSubscriptionDelete: (id: string) => void;
  onSourceDelete: (trackId: string, sourceId: string) => void;
  onExtract: (trackId: string, sourceId: string) => void;
  onMilestoneCreate: (trackId: string, values: Pick<StudyMilestone, "title" | "finish_condition" | "smaller_version" | "minutes" | "target_date"> & Partial<Pick<StudyMilestone, "source_id" | "quote">>) => void;
  onMilestoneReview: (id: string, values: { state: "accepted" | "dismissed"; title?: string; finish_condition?: string; smaller_version?: string | null; minutes?: number; target_date?: string | null }) => void;
}) {
  const [subscriptionEditor, setSubscriptionEditor] = useState<StudySubscription | "new" | null>(null);
  const [trackEditor, setTrackEditor] = useState(false);
  const [selectedTrack, setSelectedTrack] = useState("");
  if (!data) return null;
  const tracks = data.tracks;
  const activeId = tracks.find(track => track.id === selectedTrack)?.id ?? tracks.find(track => track.status === "active")?.id ?? tracks[0]?.id ?? "";
  const activeTrack = tracks.find(track => track.id === activeId);
  const sources = data.sources.filter(source => source.track_id === activeId);
  const milestones = data.milestones.filter(item => item.track_id === activeId);
  return <section className="study-card">
    <header className="study-section-heading"><div><p className="study-kicker">Your learning plan</p><h2>Tracks and subscriptions</h2></div></header>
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
      {trackEditor && <TrackForm subscriptions={data.subscriptions} busy={busy} onCancel={() => setTrackEditor(false)} onSave={values => { onCreate(values); setTrackEditor(false); }} />}
      {tracks.length === 0 ? <p>Create a track with a goal and target date; weekly availability can remain flexible.</p> : <>
        <Field label="Choose a track"><select value={activeId} onChange={event => setSelectedTrack(event.target.value)}>{tracks.map(track => <option key={track.id} value={track.id}>{track.title} · {track.status}</option>)}</select></Field>
        {activeTrack && <TrackDetail
          track={activeTrack} sources={sources} milestones={milestones} busy={busy} subscriptions={data.subscriptions}
          onUpdate={changes => onUpdate(activeTrack.id, changes)}
          onDelete={() => { onDelete(activeTrack.id); setSelectedTrack(""); }}
          onSourceDelete={id => onSourceDelete(activeTrack.id, id)}
          onExtract={id => onExtract(activeTrack.id, id)}
          onMilestoneCreate={values => onMilestoneCreate(activeTrack.id, values)}
          onMilestoneReview={onMilestoneReview}
        />}
      </>}
    </div>
  </section>;
}

function SubscriptionForm({ initial, busy, onCancel, onSave }: {
  initial?: StudySubscription; busy: boolean; onCancel: () => void;
  onSave: (values: { name: string; provider: string; subject: string; expires_on?: string | null; url?: string | null; notes?: string | null }) => void;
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

function TrackForm({ subscriptions, busy, onCancel, onSave }: {
  subscriptions: StudySubscription[]; busy: boolean; onCancel: () => void;
  onSave: (values: { title: string; goal: string; target_date: string; weekly_minutes?: number | null; subscription_ids?: string[] }) => void;
}) {
  const [title, setTitle] = useState("");
  const [goal, setGoal] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [weekly, setWeekly] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  return <form className="study-form" onSubmit={event => { event.preventDefault(); onSave({ title, goal, target_date: targetDate, weekly_minutes: weekly ? Number(weekly) : null, subscription_ids: selected }); }}>
    <Field label="Track name"><input maxLength={160} value={title} onChange={event => setTitle(event.target.value)} required placeholder="System design interview prep" /></Field>
    <Field label="What are you aiming for?"><textarea maxLength={1000} value={goal} onChange={event => setGoal(event.target.value)} required rows={2} /></Field>
    <Field label="Target date"><input type="date" value={targetDate} onChange={event => setTargetDate(event.target.value)} required /></Field>
    <Field label="Weekly study time in minutes" hint="Optional. Leave blank if you want to decide week by week."><input type="number" min={1} max={4200} value={weekly} onChange={event => setWeekly(event.target.value)} /></Field>
    {subscriptions.length > 0 && <fieldset className="study-check-list"><legend>Use these subscriptions</legend>{subscriptions.map(subscription => <label key={subscription.id}><input type="checkbox" checked={selected.includes(subscription.id)} onChange={event => setSelected(event.target.checked ? [...selected, subscription.id] : selected.filter(id => id !== subscription.id))} /> {subscription.name}</label>)}</fieldset>}
    <div className="form-actions"><Button type="submit" variant="primary" busy={busy}>Create track</Button><Button onClick={onCancel}>Cancel</Button></div>
  </form>;
}

function TrackDetail({ track, sources, milestones, busy, subscriptions, onUpdate, onDelete, onSourceDelete, onExtract, onMilestoneCreate, onMilestoneReview }: {
  track: StudyTrack; sources: StudyCoachData["sources"]; milestones: StudyMilestone[]; busy: boolean; subscriptions: StudySubscription[];
  onUpdate: (changes: Partial<Pick<StudyTrack, "title" | "goal" | "target_date" | "weekly_minutes" | "subscription_ids" | "status">>) => void;
  onDelete: () => void; onSourceDelete: (id: string) => void; onExtract: (id: string) => void;
  onMilestoneCreate: (values: Pick<StudyMilestone, "title" | "finish_condition" | "smaller_version" | "minutes" | "target_date"> & Partial<Pick<StudyMilestone, "source_id" | "quote">>) => void;
  onMilestoneReview: (id: string, values: { state: "accepted" | "dismissed"; title?: string; finish_condition?: string; smaller_version?: string | null; minutes?: number; target_date?: string | null }) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [addingMilestone, setAddingMilestone] = useState(false);
  return <div className="study-track-detail">
    <div className="study-row"><div><h4>{track.title}</h4><span className={`study-status study-status-${track.status}`}>{track.status}</span></div><div className="study-actions">
      <Button onClick={() => setEditing(value => !value)}>{editing ? "Close edit" : "Edit"}</Button>
      {track.status !== "completed" && <Button disabled={busy} onClick={() => onUpdate({ status: track.status === "active" ? "paused" : "active" })}>{track.status === "active" ? "Pause" : "Resume"}</Button>}
      {track.status !== "completed" && <Button disabled={busy} onClick={() => onUpdate({ status: "completed" })}>Complete</Button>}
      <Button disabled={busy} onClick={onDelete}>Delete</Button>
    </div></div>
    {editing && <TrackEditForm key={track.id + track.updated_at} track={track} subscriptions={subscriptions} busy={busy} onSave={values => { onUpdate(values); setEditing(false); }} />}
    <p>{track.goal}</p><p className="study-quiet">Target: {track.target_date}{track.weekly_minutes ? ` · ${track.weekly_minutes} min/week` : " · flexible weekly time"}</p>
    <h4>Captured pages</h4>
    {sources.length === 0
      ? <p>No pages captured for this track. Set up browser capture in <Link to="/settings">Settings</Link>, then save a course page to this track.</p>
      : <ul className="study-list">{sources.map(source => <li key={source.id}>
        <div><strong>{source.title}</strong><span><a href={source.url} target="_blank" rel="noreferrer">{source.url}</a> · {source.characters.toLocaleString()} characters</span></div>
        <div className="study-actions"><Button disabled={busy} onClick={() => onExtract(source.id)}>Suggest milestones</Button><Button disabled={busy} onClick={() => onSourceDelete(source.id)}>Delete</Button></div>
      </li>)}</ul>}
    <h4>Milestones</h4>
    {milestones.length === 0 ? <p>No milestones yet. Add one yourself or review suggestions from a captured page.</p>
      : <ul className="study-list study-milestones">{milestones.map(milestone => <li key={milestone.id}>
        <MilestoneCard milestone={milestone} busy={busy} onReview={values => onMilestoneReview(milestone.id, values)} />
      </li>)}</ul>}
    {addingMilestone
      ? <MilestoneForm sources={sources} busy={busy} onCancel={() => setAddingMilestone(false)} onSave={values => { onMilestoneCreate(values); setAddingMilestone(false); }} />
      : <Button onClick={() => setAddingMilestone(true)}>Add milestone</Button>}
  </div>;
}

function TrackEditForm({ track, subscriptions, busy, onSave }: {
  track: StudyTrack; subscriptions: StudySubscription[]; busy: boolean;
  onSave: (values: Partial<Pick<StudyTrack, "title" | "goal" | "target_date" | "weekly_minutes" | "subscription_ids">>) => void;
}) {
  const [title, setTitle] = useState(track.title);
  const [goal, setGoal] = useState(track.goal);
  const [targetDate, setTargetDate] = useState(track.target_date);
  const [weekly, setWeekly] = useState(track.weekly_minutes?.toString() ?? "");
  const [selected, setSelected] = useState(track.subscription_ids);
  return <form className="study-form" onSubmit={event => { event.preventDefault(); onSave({ title, goal, target_date: targetDate, weekly_minutes: weekly ? Number(weekly) : null, subscription_ids: selected }); }}>
    <Field label="Track name"><input value={title} onChange={event => setTitle(event.target.value)} required /></Field>
    <Field label="Goal"><textarea value={goal} onChange={event => setGoal(event.target.value)} required rows={2} /></Field>
    <Field label="Target date"><input type="date" value={targetDate} onChange={event => setTargetDate(event.target.value)} required /></Field>
    <Field label="Weekly minutes"><input type="number" min={1} max={4200} value={weekly} onChange={event => setWeekly(event.target.value)} /></Field>
    {subscriptions.map(subscription => <label className="study-inline-check" key={subscription.id}><input type="checkbox" checked={selected.includes(subscription.id)} onChange={event => setSelected(event.target.checked ? [...selected, subscription.id] : selected.filter(id => id !== subscription.id))} />{subscription.name}</label>)}
    <Button type="submit" variant="primary" busy={busy}>Save track</Button>
  </form>;
}

function MilestoneCard({ milestone, busy, onReview }: {
  milestone: StudyMilestone; busy: boolean;
  onReview: (values: { state: "accepted" | "dismissed"; title?: string; finish_condition?: string; smaller_version?: string | null; minutes?: number; target_date?: string | null }) => void;
}) {
  const [editing, setEditing] = useState(false);
  return <article className="study-milestone">
    <div className="study-row"><div><strong>{milestone.title}</strong><span className={`study-status study-status-${milestone.state}`}>{milestone.state.replaceAll("_", " ")}</span></div>
      {["proposed", "needs_review"].includes(milestone.state) && <div className="study-actions"><Button onClick={() => setEditing(value => !value)}>{editing ? "Close review" : "Review"}</Button><Button disabled={busy} onClick={() => onReview({ state: "dismissed" })}>Dismiss</Button></div>}
    </div>
    <p>{milestone.finish_condition}</p>
    {milestone.quote && <blockquote>{milestone.quote}</blockquote>}
    {milestone.state === "stale" && <div><p>The captured source was removed. This proposal is not scheduled.</p><Button disabled={busy} onClick={() => onReview({ state: "dismissed" })}>Dismiss stale proposal</Button></div>}
    {milestone.state === "accepted" && <p>{milestone.minutes} min{milestone.target_date ? ` · target ${milestone.target_date}` : ""}</p>}
    {editing && <MilestoneReviewForm key={milestone.updated_at} milestone={milestone} busy={busy} onSave={values => { onReview({ state: "accepted", ...values }); setEditing(false); }} />}
  </article>;
}

function MilestoneReviewForm({ milestone, busy, onSave }: {
  milestone: StudyMilestone; busy: boolean; onSave: (values: { title?: string; finish_condition?: string; smaller_version?: string | null; minutes?: number; target_date?: string | null }) => void;
}) {
  const [title, setTitle] = useState(milestone.title);
  const [finish, setFinish] = useState(milestone.finish_condition);
  const [smaller, setSmaller] = useState(milestone.smaller_version ?? "");
  const [minutes, setMinutes] = useState(String(milestone.minutes));
  const [date, setDate] = useState(milestone.target_date ?? "");
  return <form className="study-form" onSubmit={event => { event.preventDefault(); onSave({ title, finish_condition: finish, smaller_version: smaller || null, minutes: Number(minutes), target_date: date || null }); }}>
    <Field label="Milestone"><input value={title} onChange={event => setTitle(event.target.value)} required /></Field>
    <Field label="Finish condition"><textarea value={finish} onChange={event => setFinish(event.target.value)} required rows={2} /></Field>
    <Field label="Smaller version"><input value={smaller} onChange={event => setSmaller(event.target.value)} /></Field>
    <Field label="Minutes"><input type="number" min={1} max={4200} value={minutes} onChange={event => setMinutes(event.target.value)} required /></Field>
    <Field label="Suggested date"><input type="date" value={date} onChange={event => setDate(event.target.value)} /></Field>
    <Button type="submit" variant="primary" busy={busy}>Accept milestone</Button>
  </form>;
}

function MilestoneForm({ sources, busy, onCancel, onSave }: {
  sources: StudyCoachData["sources"]; busy: boolean; onCancel: () => void;
  onSave: (values: Pick<StudyMilestone, "title" | "finish_condition" | "smaller_version" | "minutes" | "target_date"> & Partial<Pick<StudyMilestone, "source_id" | "quote">>) => void;
}) {
  const [title, setTitle] = useState("");
  const [finish, setFinish] = useState("");
  const [smaller, setSmaller] = useState("");
  const [minutes, setMinutes] = useState("30");
  const [date, setDate] = useState("");
  const [sourceId, setSourceId] = useState("");
  return <form className="study-form" onSubmit={event => { event.preventDefault(); onSave({ title, finish_condition: finish, smaller_version: smaller || null, minutes: Number(minutes), target_date: date || null, source_id: sourceId || null }); }}>
    <Field label="Milestone"><input maxLength={200} value={title} onChange={event => setTitle(event.target.value)} required /></Field>
    <Field label="What counts as done?"><textarea maxLength={500} value={finish} onChange={event => setFinish(event.target.value)} required rows={2} /></Field>
    <Field label="Smaller version"><input maxLength={300} value={smaller} onChange={event => setSmaller(event.target.value)} /></Field>
    <Field label="Minutes"><input type="number" min={1} max={4200} value={minutes} onChange={event => setMinutes(event.target.value)} required /></Field>
    <Field label="Target date"><input type="date" value={date} onChange={event => setDate(event.target.value)} /></Field>
    {sources.length > 0 && <Field label="Related captured page"><select value={sourceId} onChange={event => setSourceId(event.target.value)}><option value="">None</option>{sources.map(source => <option key={source.id} value={source.id}>{source.title}</option>)}</select></Field>}
    <div className="form-actions"><Button type="submit" variant="primary" busy={busy}>Add milestone</Button><Button onClick={onCancel}>Cancel</Button></div>
  </form>;
}

function DiscussionSection({ messages, busy, onSend }: {
  messages: StudyDiscussionMessage[]; busy: boolean; onSend: (text: string) => void;
}) {
  const [text, setText] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    onSend(text.trim());
    setText("");
  }
  return <section className="study-card">
    <h2>Discuss your plan</h2>
    <p>Explain what you’re aiming for, what changed, or what feels unrealistic. You can revise the plan together; it won’t silently change accepted milestones.</p>
    <div className="study-discussion" aria-live="polite">
      {messages.length === 0 ? <p>No discussion yet. Tell your coach what you’re preparing for and how much time you have.</p> : messages.map((message, index) => <article key={`${message.created_at}-${index}`} className={`study-message study-message-${message.role}`}>
        <strong>{message.role === "user" ? "You" : "Coach"}</strong>
        <p>{message.text}</p>
        {message.role === "assistant" && message.wording === "template" && <small>Template reply — no live model was used for this response.</small>}
      </article>)}
    </div>
    <form onSubmit={submit}>
      <Field label="Message your Study Coach"><textarea maxLength={4000} rows={3} value={text} onChange={event => setText(event.target.value)} required /></Field>
      <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}>Send</Button>
    </form>
    <p className="study-quiet">This conversation is encrypted with your study data. Captured page text is not sent to this discussion model.</p>
  </section>;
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
  return <section className="study-card">
    <h2>Daily reminders</h2>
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
  </section>;
}

function EmailSection({ status, authUrl, deliveries, busy, onConnect, onDisconnect, onRetry, onRefresh }: {
  status: StudyEmailStatus | null; authUrl: string | null; deliveries: StudyDelivery[]; busy: boolean;
  onConnect: () => void; onDisconnect: () => void; onRetry: (id: string) => void; onRefresh: () => void;
}) {
  return <section className="study-card">
    <header className="study-row"><h2>Email and delivery</h2><Button onClick={onRefresh}>Refresh</Button></header>
    <p>Gmail delivery is optional and restricted to the verified account owner address.</p>
    {!status?.configured && <p role="status">Gmail sending is not configured on this server yet.</p>}
    {status?.state === "connected"
      ? <><p className="study-email-connected">Connected to <strong>{status.address}</strong>.</p><Button disabled={busy} onClick={onDisconnect}>Disconnect Gmail</Button></>
      : status?.configured && <Button variant="primary" disabled={busy} onClick={onConnect}>{status.state === "needs_reconnect" ? "Reconnect Gmail" : "Connect Gmail"}</Button>}
    {authUrl && <p><a href={authUrl} target="_blank" rel="noreferrer">Continue Google authorization</a></p>}
    <h3>Recent reminders</h3>
    {deliveries.length === 0 ? <p>No reminders have been sent yet.</p> : <ul className="study-delivery-list">{deliveries.slice(0, 8).map(delivery => <li key={delivery.id}>
      <div><strong>{delivery.kind} · {delivery.channel}</strong><span>{delivery.local_date} · {delivery.state}</span></div>
      {delivery.state === "failed" && <Button disabled={busy} onClick={() => onRetry(delivery.id)}>Retry known failure</Button>}
      {delivery.state === "unknown" && <p>This delivery may have reached its destination; it will not be retried automatically. Check the channel before sending again.</p>}
      {delivery.error && <p>{delivery.error}</p>}
    </li>)}</ul>}
  </section>;
}

function RecoveryActions({ busy, onRotate, onDestroy }: { busy: boolean; onRotate: () => void; onDestroy: () => void }) {
  return <section className="study-card study-danger-zone">
    <h2>Vault and recovery</h2>
    <p>Save a new recovery key before replacing the one you have. If both the OS key store and recovery key are lost, encrypted data cannot be recovered.</p>
    <Button disabled={busy} onClick={onRotate}>Rotate recovery key</Button>
    <Button disabled={busy} onClick={onDestroy}>Delete Study Coach data</Button>
  </section>;
}

