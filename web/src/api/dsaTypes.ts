import type { InterviewSession } from "./contracts";

export type DsaMode = "tutor" | "interview";
export type DsaLanguage = "java" | "python3" | "cpp" | "javascript" | "typescript";
export interface DsaCodeReport {
  verdict: "looks_correct" | "issues_found" | "uncertain";
  summary: string;
  clue?: string;
  time: string;
  space: string;
  issues: { line: number; kind: "logic" | "syntax" | "complexity"; detail: string }[];
  cases: { example: number; input: string; expected: string; predicted: string; outcome: "match" | "mismatch" | "uncertain"; why: string }[];
}
export interface DsaCodeReview {
  id: string;
  state: "queued" | "running" | "succeeded" | "failed" | "cancelled" | "needs_reconciliation";
  code: string;
  report: DsaCodeReport | null;
  message: string | null;
  guided?: {
    verdict: DsaCodeReport["verdict"]; has_case: boolean; level: number; clue: string | null;
    input: string | null; trace: { expected: string; predicted: string; why: string } | null;
    earlier_help: boolean; guesses: DsaCodeGuess[];
  } | null;
}
export interface DsaCodeGuess {
  id: string; answer: string; level: number; earlier_help: boolean; state: DsaCodeReview["state"];
  verdict: "counterexample" | "appears_to_pass" | "invalid_input" | "uncertain" | "unassessed" | null;
  feedback?: string;
}
export interface DsaStarter {
  id: string; state: DsaCodeReview["state"]; code?: string; origin?: "generated" | "problem"; message?: string;
}
export type PreparationState = "pending" | "ready" | "no_model" | "rejected";
export type DsaVerdict = "accepted" | "wrong_answer" | "time_limit" | "runtime_error" | "not_submitted";
export type CaseResult = "failed" | "passed" | "not_tried";
export interface DsaProblem {
  id: string; origin: "leetcode" | "capture" | "paste" | "memory";
  number: number | null; slug: string | null; title: string; label: string;
  difficulty: string | null; premium: boolean; url: string | null; brief_state: PreparationState;
  statement: string; examples: { input: string; output: string; explanation?: string }[];
  constraints: string[]; tags: string[]; hints: string[];
  similar: { title: string; slug: string; difficulty: string }[]; starter: Record<string, string>;
  budget: {
    size: { n: number; label: string; line: string } | null;
    fits: string | null; fits_steps: string | null; too_slow: string | null; too_slow_steps: string | null;
    usually: string | null; notes: string[]; assumed: string[];
  };
}
export type DsaProblemSummary = Pick<DsaProblem, "id" | "origin" | "number" | "slug" | "title" | "label" | "difficulty" | "premium" | "url" | "brief_state">;
export interface DsaFailure {
  reason: "unreachable" | "not_found" | "premium" | "blocked" | "changed" | "too_large" | "limit" | "off";
  message: string; ways: { way: "capture" | "paste" | "memory" | "retry"; text: string }[];
  url: string | null; memory: { title: string; number?: number | null } | null;
  suggestions: { title: string; slug?: string; number?: number }[];
}
export type DsaOpenResult = { found: true; cached: boolean; problem: DsaProblem } | { found: false; failure: DsaFailure };
export interface DsaStart {
  workspace_id: string; problem_id: string; mode: DsaMode; style: "live" | "real";
  guidance: "ask_first" | "direct"; pen_paper: boolean; language: DsaLanguage;
  timebox_minutes?: number; request_id: string;
}
export interface DsaStep { number: number; key: string; title: string; state: "current" | "done" | "skipped" | "open" }
export interface DsaEvent {
  id: number; kind: string; step: number | null; category: string | null; detail: string;
  data: Record<string, unknown>; after_ordinal: number; at: string;
}
export interface DsaCase {
  id: string; input: string; code_output: string; correct_output: string; why: string;
  result: CaseResult | null; actual?: string;
}
export interface DsaFlag { category: string; note: string; at: string; after_ordinal: number }
export interface DsaMark { verdict: "good" | "shaky" | "wrong" | "not_reached"; note: string; quote: string }
export type DsaMarks = Record<"solution" | "reasoning" | "explanation", DsaMark>;
export interface DsaHabit { key: string; count: number; of: number; text: string }
export interface DsaRecapData {
  marks: DsaMarks; marks_from: "model" | "events"; summary: string;
  found_alone: string[]; needed_help: string[]; next_time: string; recall_ids: string[];
  habits: DsaHabit[]; problem: string | null;
  facts: {
    steps: DsaStep[]; help: { strongest: Record<string, string>; hints: number; flags: number; needed_help: boolean };
    hints: string[]; flags: Record<string, string[]>; cases: DsaCase[];
    checks: Record<string, { verdict: string; quote: string; note: string }>;
    marks: DsaMarks; missed_key_points: string[]; verdict: DsaVerdict | null; minutes: number | null;
  };
}
export interface DsaBrief {
  restatement: string; key_points: { id: string; text: string }[];
  constraints: { quote: string; meaning: string }[]; edge_cases: { input: string; why: string }[];
  brute_force: { idea: string; time: string; space: string };
  approaches: { name: string; idea: string; time: string; space: string; insight: string }[];
  complexity_reasoning: string; pattern: string; pitfalls: string[];
}
export interface DsaSession {
  id: string; workspace_id: string; thread_id: string; problem: DsaProblem;
  mode: DsaMode; style: "live" | "real" | null; guidance: "ask_first" | "direct";
  pen_paper: boolean; language: DsaLanguage; state: "active" | "ended";
  controls?: { guarded_skip?: boolean; skip_available?: boolean; owner_receipts?: boolean; coordinated_tutoring?: boolean };
  step: number | null; steps: DsaStep[]; events: DsaEvent[]; cases: DsaCase[]; flags: DsaFlag[];
  brief_state: PreparationState; brief: DsaBrief | null; recap_state: PreparationState | "none";
  recap: DsaRecapData | null; interview_session_id: string | null;
  interview?: InterviewSession | null;
  interview_marks?: Partial<Record<"solution" | "reasoning" | "explanation", { score: number; verdict: string; scores: { dimension: string; score: number; quote: string; note: string }[] }>> | null;
  created_at: string; ended_at: string | null;
}
export interface DsaLogEntry {
  session_id: string; thread_id: string; problem_id: string; label: string; difficulty: string | null;
  tags: string[]; mode: DsaMode; style: "live" | "real" | null; pen_paper: boolean; state: "active" | "ended";
  steps_reached: number | null; hints: number; strongest_hint: Record<string, string>; flags: number;
  verdict: DsaVerdict | null; marks: Record<keyof DsaMarks, DsaMark["verdict"]>; minutes: number | null; created_at: string;
}
export interface DsaRevisitData { id: string; problem_id: string; workspace_id: string; label: string; difficulty: string | null; due_on: string; interval_days: number; text: string }
