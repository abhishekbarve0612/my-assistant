import { useId, type ReactNode } from "react";
import type { MarkKind, ReviewMark } from "../../api/contracts";
import { Icon, type IconName } from "../../ui/Icon";

/** Colour is never the only signal: every kind has its own icon and label too. */
export const MARK_KINDS: Record<MarkKind, { label: string; icon: IconName; hint: string }> = {
  mistake: { label: "Mistake", icon: "close", hint: "A misunderstanding, with a short correction." },
  missed: { label: "Missed point", icon: "plus", hint: "Something important that's left out." },
  clarity: { label: "Clearer wording", icon: "pen", hint: "Correct, but could be said more clearly." },
  good: { label: "Good", icon: "check", hint: "Well put." },
};

// Where marks overlap, the more urgent kind is drawn; every mark is still listed below the text.
const PRIORITY: MarkKind[] = ["mistake", "missed", "clarity", "good"];

interface Segment { start: number; end: number; mark: ReviewMark | null }

function segments(text: string, marks: ReviewMark[]): { segments: Segment[]; inserts: Map<number, ReviewMark[]> } {
  const spans = marks.filter((m) => m.end > m.start).map((m) => ({ ...m, start: clamp(m.start, text.length), end: clamp(m.end, text.length) }));
  const inserts = new Map<number, ReviewMark[]>();
  for (const mark of marks.filter((m) => m.end <= m.start)) {
    const at = clamp(mark.start, text.length);
    inserts.set(at, [...(inserts.get(at) ?? []), mark]);
  }
  const cuts = [...new Set([0, text.length, ...spans.flatMap((m) => [m.start, m.end]), ...inserts.keys()])].sort((a, b) => a - b);
  const result: Segment[] = [];
  for (let i = 0; i < cuts.length - 1; i++) {
    const [start, end] = [cuts[i], cuts[i + 1]];
    const covering = spans.filter((m) => m.start <= start && m.end >= end)
      .sort((a, b) => PRIORITY.indexOf(a.kind) - PRIORITY.indexOf(b.kind));
    const mark = covering.length ? marks.find((m) => m.id === covering[0].id)! : null;
    const previous = result.at(-1);
    if (previous && previous.mark === mark && mark && !inserts.has(start)) previous.end = end;
    else result.push({ start, end, mark });
  }
  return { segments: result, inserts };
}

const clamp = (value: number, max: number) => Math.max(0, Math.min(value, max));

/**
 * The owner's text with review marks drawn on it. The text itself is never changed: marks are
 * annotations, and each one's message shows on hover or keyboard focus.
 */
export function ReviewMarks({ text, marks }: { text: string; marks: ReviewMark[] }) {
  const id = useId();
  const { segments: parts, inserts } = segments(text, marks);
  const out: ReactNode[] = [];
  const markEl = (mark: ReviewMark, key: string, content: string) => {
    const kind = MARK_KINDS[mark.kind];
    const tipId = `${id}-${mark.id}-${key}`;
    return <mark key={key} data-kind={mark.kind} data-disputed={mark.disputed ? "true" : undefined} className={`mark mark-${mark.kind}${content ? "" : " mark-insert"}`}
      tabIndex={0} aria-describedby={tipId}>
      <Icon name={kind.icon} size={12} />
      {!content && <span className="sr-only">{kind.label} here</span>}
      <span className="mark-text">{content}</span>
      <span role="tooltip" id={tipId} className="mark-tip">
        <strong>{kind.label}{mark.disputed ? " (disputed)" : ""}:</strong> {mark.message}
        {mark.suggestion && <> Suggested: “{mark.suggestion}”</>}
      </span>
    </mark>;
  };
  for (const part of parts) {
    for (const mark of inserts.get(part.start) ?? []) out.push(markEl(mark, `i${mark.id}`, ""));
    const content = text.slice(part.start, part.end);
    out.push(part.mark ? markEl(part.mark, `s${part.start}`, content) : <span key={`t${part.start}`}>{content}</span>);
  }
  for (const mark of inserts.get(text.length) ?? []) out.push(markEl(mark, `e${mark.id}`, ""));
  return <div className="marked-text">{out}</div>;
}

export function MarkLegend() {
  return <ul className="mark-legend" aria-label="What the marks mean">
    {(Object.keys(MARK_KINDS) as MarkKind[]).map((kind) => <li key={kind}>
      <span className={`mark mark-${kind}`}><Icon name={MARK_KINDS[kind].icon} size={12} /></span>
      <span><strong>{MARK_KINDS[kind].label}</strong> {MARK_KINDS[kind].hint}</span>
    </li>)}
  </ul>;
}
