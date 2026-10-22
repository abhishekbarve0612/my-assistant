import type { InterviewKind } from "../../api/contracts";

export const KIND_TITLES: Record<InterviewKind, string> = {
  dsa: "DSA", java_spring: "Java and Spring Boot", lld: "Low-level design", hld: "High-level design", hr: "HR round", screening: "Screening round",
};

/** The technical kinds offered now; HR and screening rounds come later. */
export const KINDS: InterviewKind[] = ["dsa", "java_spring", "lld", "hld"];

/** Default timebox in minutes, as the server sets it. */
export const TIMEBOX: Record<InterviewKind, number> = { dsa: 45, lld: 45, hld: 45, java_spring: 20, hr: 30, screening: 20 };

export const dimensionLabel = (dimension: string) => {
  const text = dimension.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};
