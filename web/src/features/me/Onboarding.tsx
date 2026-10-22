import { useState, type FormEvent } from "react";
import { ApiError, putProfile } from "../../api/client";
import type { Directness, Language, Profile, ProfileResponse, RoutineAnchor, Weekday } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { BrandMark } from "../../ui/Icon";
import { ChoiceCards, Field } from "../../ui/Form";
import { Notice, type NoticeState } from "../../ui/Notice";

export const WEEKDAYS: { id: Weekday; label: string }[] = [
  { id: "mon", label: "Mon" }, { id: "tue", label: "Tue" }, { id: "wed", label: "Wed" }, { id: "thu", label: "Thu" },
  { id: "fri", label: "Fri" }, { id: "sat", label: "Sat" }, { id: "sun", label: "Sun" },
];
const WORKDAYS: Weekday[] = ["mon", "tue", "wed", "thu", "fri"];
export const ROUTINE: { id: RoutineAnchor; label: string; hint: string }[] = [
  { id: "wake", label: "Wake", hint: "07:00" },
  { id: "morning", label: "Morning routine", hint: "07:15-08:00" },
  { id: "lunch", label: "Lunch", hint: "13:00" },
  { id: "evening", label: "Evening", hint: "walk after work" },
  { id: "night", label: "Night routine", hint: "22:30-23:00" },
  { id: "sleep", label: "Sleep", hint: "23:30" },
];
export const DIRECTNESS: { id: Directness; label: string; description: string }[] = [
  { id: "gentle", label: "Gentle", description: "Encouraging first, corrections softened." },
  { id: "direct", label: "Direct", description: "Plain feedback with the reason. The default." },
  { id: "blunt", label: "Blunt", description: "Short and unvarnished. Still never hostile." },
];
export const LANGUAGES: { id: Language; label: string; description: string }[] = [
  { id: "english", label: "English", description: "Replies in English." },
  { id: "hinglish", label: "Hinglish", description: "Hindi and English mixed, in English letters." },
];

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const lines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean);

interface Answers {
  workdays: Weekday[];
  workStart: string;
  workEnd: string;
  location: string;
  routine: Partial<Record<RoutineAnchor, string>>;
  weekdayMinutes: string;
  weekendMinutes: string;
  goals: string;
  motivators: string;
  avoid: string;
  directness: Directness;
  language: Language;
}

function initialAnswers(profile: Profile): Answers {
  const firstWorkday = WEEKDAYS.find((day) => profile.work_hours[day.id]);
  const hours = firstWorkday ? profile.work_hours[firstWorkday.id] : null;
  const workdays = WEEKDAYS.filter((day) => profile.work_hours[day.id]).map((day) => day.id);
  return {
    workdays: workdays.length ? workdays : WORKDAYS,
    workStart: hours?.start ?? "",
    workEnd: hours?.end ?? "",
    location: firstWorkday ? profile.work_location[firstWorkday.id] ?? "" : "",
    routine: { ...profile.routine },
    weekdayMinutes: String(profile.weekly_availability.mon ?? 60),
    weekendMinutes: String(profile.weekly_availability.sat ?? 90),
    goals: profile.goals.join("\n"),
    motivators: profile.motivators.join("\n"),
    avoid: profile.avoid_topics.join("\n"),
    directness: profile.directness,
    language: profile.language,
  };
}

/** Turns the answers into About me changes. Unanswered questions stay unset. */
function changesFrom(answers: Answers): Partial<Profile> {
  const changes: Partial<Profile> = {
    goals: lines(answers.goals),
    motivators: lines(answers.motivators),
    avoid_topics: lines(answers.avoid),
    directness: answers.directness,
    language: answers.language,
  };
  if (answers.workStart && answers.workEnd) {
    changes.work_hours = Object.fromEntries(WEEKDAYS.map((day) => [day.id, answers.workdays.includes(day.id) ? { start: answers.workStart, end: answers.workEnd } : null])
      .filter(([, hours]) => hours !== null));
    if (answers.location.trim()) changes.work_location = Object.fromEntries(answers.workdays.map((day) => [day, answers.location.trim()]));
  }
  const routine = Object.fromEntries(Object.entries(answers.routine).map(([key, value]) => [key, value?.trim()]).filter(([, value]) => value));
  if (Object.keys(routine).length) changes.routine = routine;
  const weekday = Number(answers.weekdayMinutes), weekend = Number(answers.weekendMinutes);
  changes.weekly_availability = Object.fromEntries(WEEKDAYS.map((day) => [day.id, day.id === "sat" || day.id === "sun" ? weekend : weekday]));
  return changes;
}

const STEPS = ["work", "routine", "time", "goals", "style"] as const;
type Step = (typeof STEPS)[number];

/**
 * The first-run conversation that fills About me. Model-led onboarding arrives in wave 2; this
 * guided version asks the same questions and saves with one revision-checked write.
 */
export function Onboarding({ about, firstRun = false, onDone }: { about: ProfileResponse; firstRun?: boolean; onDone: () => void }) {
  const [answers, setAnswers] = useState(() => initialAnswers(about.profile));
  const [revision, setRevision] = useState(about.profile.revision);
  const [step, setStep] = useState<Step>("work");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<"finish" | "skip" | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const index = STEPS.indexOf(step);
  const set = <K extends keyof Answers>(key: K, value: Answers[K]) => setAnswers((previous) => ({ ...previous, [key]: value }));

  const validate = (): boolean => {
    const next: Record<string, string> = {};
    if (step === "work") {
      for (const [key, value] of [["workStart", answers.workStart], ["workEnd", answers.workEnd]] as const) {
        if (value && !TIME.test(value)) next[key] = "Use 24-hour time, like 09:30.";
      }
      if (!answers.workStart !== !answers.workEnd) next[answers.workStart ? "workEnd" : "workStart"] = "Add both times, or leave both empty.";
    }
    if (step === "routine") {
      for (const anchor of ROUTINE) if ((answers.routine[anchor.id] ?? "").length > 60) next[anchor.id] = "Keep it under 60 characters.";
    }
    if (step === "time") {
      for (const key of ["weekdayMinutes", "weekendMinutes"] as const) {
        const value = Number(answers[key]);
        if (answers[key] === "" || !Number.isInteger(value) || value < 0 || value > 720) next[key] = "Minutes from 0 to 720.";
      }
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const save = async (kind: "finish" | "skip") => {
    setBusy(kind); setNotice(null);
    try {
      await putProfile(kind === "finish" ? changesFrom(answers) : {}, revision, { completeOnboarding: true });
      onDone();
    } catch (error) {
      setBusy(null);
      if (error instanceof ApiError && error.code === "stale_revision") {
        setRevision(String(error.details.current_revision ?? revision));
        setNotice({ message: "About me changed in another tab. Your answers are still here; save again to apply them." });
      } else {
        setNotice({ message: error instanceof ApiError ? error.message : "Couldn't save. Your answers are still here; try again." });
      }
    }
  };

  const next = (event: FormEvent) => {
    event.preventDefault();
    if (busy || !validate()) return;
    if (index === STEPS.length - 1) void save("finish");
    else setStep(STEPS[index + 1]);
  };

  const Wrapper = firstRun ? "main" : "div";
  return <Wrapper className={`onboarding${firstRun ? " is-first-run" : ""}`}>
    <form className="onboarding-card" onSubmit={next} noValidate>
      <header className="onboarding-header">
        <BrandMark />
        <div>
          <h1>{firstRun ? "Let's get to know you" : "Update About me"}</h1>
          <p>A few questions so suggestions fit your real day. Everything lands in About me, where you can change it later.</p>
        </div>
      </header>
      <ol className="onboarding-steps" aria-label="Steps">
        {STEPS.map((id, i) => <li key={id} aria-current={id === step ? "step" : undefined} className={i < index ? "is-done" : ""}>{stepTitle[id]}</li>)}
      </ol>
      <section className="onboarding-question" aria-labelledby="onboarding-question">
        <p className="assistant-line" id="onboarding-question">{stepQuestion[step]}</p>
        {step === "work" && <>
          <fieldset className="choice-row">
            <legend>Work days</legend>
            {WEEKDAYS.map((day) => <label key={day.id} className="chip-check">
              <input type="checkbox" checked={answers.workdays.includes(day.id)}
                onChange={(event) => set("workdays", event.target.checked ? [...answers.workdays, day.id] : answers.workdays.filter((d) => d !== day.id))} />
              <span>{day.label}</span>
            </label>)}
          </fieldset>
          <div className="field-row">
            <Field label="Work starts" error={errors.workStart}><input inputMode="numeric" placeholder="09:30" value={answers.workStart} onChange={(e) => set("workStart", e.target.value.trim())} /></Field>
            <Field label="Work ends" error={errors.workEnd}><input inputMode="numeric" placeholder="18:30" value={answers.workEnd} onChange={(e) => set("workEnd", e.target.value.trim())} /></Field>
          </div>
          <Field label="Where you usually work" hint="Optional, like “office” or “home”."><input maxLength={60} value={answers.location} onChange={(e) => set("location", e.target.value)} /></Field>
        </>}
        {step === "routine" && <div className="field-grid">
          {ROUTINE.map((anchor) => <Field key={anchor.id} label={anchor.label} error={errors[anchor.id]}>
            <input maxLength={60} placeholder={anchor.hint} value={answers.routine[anchor.id] ?? ""} onChange={(e) => set("routine", { ...answers.routine, [anchor.id]: e.target.value })} />
          </Field>)}
        </div>}
        {step === "time" && <div className="field-row">
          <Field label="Weekdays" hint="Minutes a day for study." error={errors.weekdayMinutes}><input type="number" min={0} max={720} step={5} value={answers.weekdayMinutes} onChange={(e) => set("weekdayMinutes", e.target.value)} /></Field>
          <Field label="Weekends" hint="Minutes a day for study." error={errors.weekendMinutes}><input type="number" min={0} max={720} step={5} value={answers.weekendMinutes} onChange={(e) => set("weekendMinutes", e.target.value)} /></Field>
        </div>}
        {step === "goals" && <>
          <Field label="Goals, one per line" hint="Learning or personal, like “Finish the Raft paper” or “Walk after lunch”."><textarea rows={4} value={answers.goals} onChange={(e) => set("goals", e.target.value)} /></Field>
          <Field label="What motivates you, one per line"><textarea rows={2} value={answers.motivators} onChange={(e) => set("motivators", e.target.value)} /></Field>
          <Field label="Topics to avoid, one per line"><textarea rows={2} value={answers.avoid} onChange={(e) => set("avoid", e.target.value)} /></Field>
        </>}
        {step === "style" && <>
          <ChoiceCards legend="How direct should I be?" name="directness" options={DIRECTNESS} value={answers.directness} onChange={(value) => set("directness", value)} />
          <ChoiceCards legend="Language" name="language" options={LANGUAGES} value={answers.language} onChange={(value) => set("language", value)} />
        </>}
      </section>
      <Notice notice={notice} />
      <footer className="onboarding-actions">
        {firstRun
          ? <Button type="button" onClick={() => void save("skip")} busy={busy === "skip"} disabled={busy !== null}>Skip for now</Button>
          : <Button type="button" onClick={onDone} disabled={busy !== null}>Cancel</Button>}
        <span className="spacer" />
        {index > 0 && <Button type="button" variant="outline" onClick={() => { setErrors({}); setStep(STEPS[index - 1]); }} disabled={busy !== null}>Back</Button>}
        <Button type="submit" variant="primary" busy={busy === "finish"} disabled={busy !== null}>{index === STEPS.length - 1 ? "Finish" : "Next"}</Button>
      </footer>
    </form>
  </Wrapper>;
}

const stepTitle: Record<Step, string> = { work: "Work", routine: "Routine", time: "Study time", goals: "Goals", style: "Style" };
const stepQuestion: Record<Step, string> = {
  work: "When do you usually work? I'll keep nudges out of the way of it.",
  routine: "What does a normal day look like? Rough times or a few words are fine; skip anything that varies.",
  time: "How much time can you usually give to study? I'll ask on days that differ.",
  goals: "What are you working towards right now?",
  style: "Last one: how should I talk to you?",
};
