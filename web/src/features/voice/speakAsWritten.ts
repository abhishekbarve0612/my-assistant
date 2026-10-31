import { speechText } from "../conversation/speechText";

/** Longest piece sent to the speech server at once: long enough to sound natural, short
 * enough that the first words don't wait for a whole paragraph. */
const MAX_PIECE = 600;
// A sentence end (not "3." in a number or a list marker), a paragraph break, or a new list item.
const BOUNDARY = /(?<=[^\d\s][.!?…]["'”’)]?)\s+|\n\s*\n|\n(?=\s*(?:[-*+]|\d+\.)\s)/g;

/**
 * The next speakable piece of a reply that is still being written: everything from `from` up
 * to the last finished sentence (capped), as plain speech. Text inside a code block that hasn't
 * closed yet waits. With `final`, the rest is taken too.
 *
 * Returns the piece (empty when nothing is ready or it had no words) and where the next starts.
 */
export function nextPiece(markdown: string, from: number, final: boolean): { speech: string; next: number } {
  if (from >= markdown.length) return { speech: "", next: from };
  let limit = markdown.length;
  const fences = fenceRanges(markdown);
  const open = fences.find(fence => !fence.closed);
  if (open && !final) limit = open.start;
  let end = -1;
  if (final && limit === markdown.length && markdown.length - from <= MAX_PIECE) end = markdown.length;
  else {
    BOUNDARY.lastIndex = from;
    for (let m = BOUNDARY.exec(markdown); m; m = BOUNDARY.exec(markdown)) {
      const at = m.index + m[0].length;
      if (m.index > limit) break;
      if (fences.some(fence => at > fence.start && at < fence.end)) continue;
      if (at - from > MAX_PIECE && end > from) break;
      end = at;
      if (at - from >= MAX_PIECE) break;
    }
    // Advancing across an entire closed fence is safe even when it contains no prose.
    if (end < 0) {
      const closed = fences.find(fence => fence.closed && fence.start >= from);
      if (closed && !markdown.slice(from, closed.start).trim()) end = closed.end;
    }
    if (end < 0 && final) end = markdown.length;
  }
  if (end <= from) return { speech: "", next: from };
  return { speech: speechText(markdown.slice(from, end)), next: end };
}

/** Markdown fences are line-based, with matching characters and a closing run at
 * least as long as the opener. Never slice a streaming piece inside one. */
function fenceRanges(markdown: string): { start: number; end: number; closed: boolean }[] {
  const ranges: { start: number; end: number; closed: boolean }[] = [];
  let open: { start: number; marker: string } | null = null;
  const lines = markdown.matchAll(/[^\n]*(?:\n|$)/g);
  for (const line of lines) {
    if (!line[0]) continue;
    const match = /^ {0,3}(`{3,}|~{3,})([^\n]*)/.exec(line[0]);
    if (!match) continue;
    if (!open) {
      if (match[1][0] === "`" && match[2].includes("`")) continue;
      open = { start: line.index!, marker: match[1] };
    } else if (match[1][0] === open.marker[0] && match[1].length >= open.marker.length && !match[2].trim()) {
      ranges.push({ start: open.start, end: line.index! + line[0].length, closed: true });
      open = null;
    }
  }
  if (open) ranges.push({ start: open.start, end: markdown.length, closed: false });
  return ranges;
}

/** What a transcript says when it is one of live mode's spoken commands. */
export type LiveCommand = "stop" | "next" | "hint" | "pause" | "repeat" | "repeat_question";
const COMMANDS: [LiveCommand, RegExp][] = [
  ["stop", /^(?:ok(?:ay)? )?(?:stop listening|end (?:live|voice)(?: mode)?|turn off (?:live|voice)(?: mode)?|exit (?:live|voice)(?: mode)?)$/],
  ["next", /^(?:(?:let'?s )?(?:go to |move (?:on )?to )?(?:the )?next question|skip (?:this )?question)(?: please)?$/],
  ["hint", /^(?:(?:can i (?:get|have) |give me |i(?:'d| would) like )?a hint|hint)(?: please)?$/],
  ["pause", /^pause(?: the)?(?: interview| timer| clock)?(?: please)?$/],
  ["repeat_question", /^(?:(?:can you |could you )?repeat the question|what was the question(?: again)?)(?: please)?$/],
  ["repeat", /^(?:(?:can you |could you )?repeat(?: that)?|say (?:that|it) again)(?: please)?$/],
];
export function liveCommand(transcript: string): LiveCommand | null {
  const said = transcript.toLowerCase().replace(/[.,!?…“”"]+/g, "").replace(/\s+/g, " ").trim();
  return COMMANDS.find(([, pattern]) => pattern.test(said))?.[0] ?? null;
}
