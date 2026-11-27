import type {
  Job,
  StudyCoachData,
  StudyDelivery,
  StudyEmailStatus,
  StudyMilestone,
  StudySettings,
  StudySubscription,
  StudyToday,
  StudyTrack,
  StudyVaultStatus,
} from "./contracts";
import { newRequestId, request } from "./client";

const root = "/study-coach";
const enc = (value: string) => encodeURIComponent(value);
const mutation = <T>(method: "POST" | "PATCH" | "DELETE", path: string, values: object = {}) =>
  request<T>(method, `${root}${path}`, { ...values, request_id: newRequestId() });

export const getStudyVaultStatus = (signal?: AbortSignal) =>
  request<StudyVaultStatus>("GET", root, undefined, signal);
export const setupStudyVault = () =>
  mutation<{ vault: StudyVaultStatus; recovery_key: string }>("POST", "/vault");
export const confirmStudyRecovery = (recovery_key: string) =>
  request<StudyVaultStatus>("POST", `${root}/vault/confirm-recovery`, { recovery_key });
export const unlockStudyVault = (recovery_key: string) =>
  request<StudyVaultStatus>("POST", `${root}/vault/unlock`, { recovery_key });
export const rotateStudyRecovery = () =>
  mutation<{ vault: StudyVaultStatus; recovery_key: string }>("POST", "/vault/rotate-recovery");
export const destroyStudyVault = () => mutation<{ deleted: true }>("DELETE", "/vault");
export const getStudyCoachData = (signal?: AbortSignal) =>
  request<StudyCoachData>("GET", `${root}/data`, undefined, signal);
export const getStudyToday = (signal?: AbortSignal) =>
  request<StudyToday>("GET", `${root}/today`, undefined, signal);
export const getStudySettings = (signal?: AbortSignal) =>
  request<StudySettings>("GET", `${root}/settings`, undefined, signal);
export const updateStudySettings = (
  changes: Partial<Omit<StudySettings, "email_address">>,
) => mutation<StudySettings>("PATCH", "/settings", changes);

export const createStudySubscription = (values: {
  name: string;
  provider: string;
  subject: string;
  expires_on?: string | null;
  url?: string | null;
  notes?: string | null;
}) => mutation<StudySubscription>("POST", "/subscriptions", values);
export const updateStudySubscription = (
  id: string,
  values: Partial<Omit<StudySubscription, "id" | "created_at" | "updated_at">>,
) => mutation<StudySubscription>("PATCH", `/subscriptions/${enc(id)}`, values);
export const deleteStudySubscription = (id: string) =>
  mutation<{ deleted: string }>("DELETE", `/subscriptions/${enc(id)}`);

export const createStudyTrack = (values: {
  title: string;
  goal: string;
  target_date: string;
  weekly_minutes?: number | null;
  subscription_ids?: string[];
}) => mutation<StudyTrack>("POST", "/tracks", values);
export const updateStudyTrack = (
  id: string,
  values: Partial<Pick<
    StudyTrack,
    "title" | "goal" | "target_date" | "weekly_minutes" | "subscription_ids" | "status"
  >>,
) => mutation<StudyTrack>("PATCH", `/tracks/${enc(id)}`, values);
export const deleteStudyTrack = (id: string) =>
  mutation<{ deleted: string }>("DELETE", `/tracks/${enc(id)}`);

export const deleteStudySource = (trackId: string, sourceId: string) =>
  mutation<{ deleted: string }>(
    "DELETE",
    `/tracks/${enc(trackId)}/sources/${enc(sourceId)}`,
  );
export const extractStudyMilestones = (trackId: string, sourceId: string) =>
  mutation<Job>(
    "POST",
    `/tracks/${enc(trackId)}/sources/${enc(sourceId)}/extract`,
  );
export const createStudyMilestone = (
  trackId: string,
  values: Pick<StudyMilestone, "title" | "finish_condition" | "smaller_version" | "minutes" | "target_date"> &
    Partial<Pick<StudyMilestone, "source_id" | "quote">>,
) => mutation<StudyMilestone>("POST", `/tracks/${enc(trackId)}/milestones`, values);
export const reviewStudyMilestone = (
  id: string,
  values: {
    state: "accepted" | "dismissed";
    title?: string;
    finish_condition?: string;
    smaller_version?: string | null;
    minutes?: number;
    target_date?: string | null;
  },
) => mutation<StudyMilestone>("PATCH", `/milestones/${enc(id)}`, values);

export const recordStudyCheckin = (values: {
  local_date: string;
  track_id: string;
  milestone_id?: string | null;
  state: "completed" | "partial" | "too_much" | "blocked" | "not_today";
  note?: string | null;
  adjustment?: "shrink" | "defer" | "replace" | "pause" | "drop" | null;
}) => mutation<StudyCoachData["checkins"][number]>("POST", "/checkins", values);

export const getStudyDiscussion = (signal?: AbortSignal) =>
  request<StudyCoachData["discussion"]>("GET", `${root}/discussion`, undefined, signal);
export const discussStudyPlan = (text: string) =>
  mutation<{ reply: string; wording: "model" | "template" }>("POST", "/discuss", { text });

export const getStudyEmailStatus = (signal?: AbortSignal) =>
  request<StudyEmailStatus>("GET", `${root}/email`, undefined, signal);
export const connectStudyEmail = () =>
  mutation<{ auth_url: string }>("POST", "/email/connect");
export const disconnectStudyEmail = () =>
  mutation<StudyEmailStatus>("DELETE", "/email");

export const getStudyDeliveries = (signal?: AbortSignal) =>
  request<StudyDelivery[]>("GET", `${root}/deliveries`, undefined, signal);
export const retryStudyDelivery = (id: string) =>
  mutation<StudyDelivery>("POST", `/deliveries/${enc(id)}/retry`);
export const getStudyJob = (id: string, signal?: AbortSignal) =>
  request<Job>("GET", `/jobs/${enc(id)}`, undefined, signal);
