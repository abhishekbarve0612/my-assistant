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
  // Strip ranges using the full document's container context. Re-lexing a slice
  // without its preceding list item can otherwise turn lazy code continuation into prose.
  let cursor = from;
  let prose = "";
  for (const fence of fences) {
    if (fence.end <= from || fence.start >= end) continue;
    prose += markdown.slice(cursor, Math.max(cursor, fence.start)) + "\n";
    cursor = Math.min(end, fence.end);
  }
  prose += markdown.slice(cursor, end);
  return { speech: speechText(prose), next: end };
}

/** Markdown fences are line-based, with matching characters and a closing run at
 * least as long as the opener. Never slice a streaming piece inside one. */
function fenceRanges(markdown: string): { start: number; end: number; closed: boolean }[] {
  const ranges: { start: number; end: number; closed: boolean }[] = [];
  let open: { start: number; marker: string; quotes: number; indent: number; innerQuotes: number; blank: boolean } | null = null;
  let listIndents: number[] = [];
  let previousQuotes = 0;
  // Remove only the enclosing quote markers, preserving any > characters inside code.
  const unquote = (line: string, count = Infinity) => {
    let quotes = 0;
    while (quotes < count) {
      const prefix = /^ {0,3}>[ \t]?/.exec(line);
      if (!prefix) break;
      line = line.slice(prefix[0].length); quotes++;
    }
    return { body: line, quotes };
  };
  for (const line of markdown.matchAll(/[^\n]*(?:\n|$)/g)) {
    if (!line[0]) continue;
    if (open) {
      const nested = unquote(line[0], open.quotes);
      const indentation = /^ */.exec(nested.body)![0].length;
      const content = indentation >= open.indent ? nested.body.slice(open.indent) : nested.body;
      const inner = unquote(content, open.innerQuotes);
      if (nested.quotes < open.quotes || inner.quotes < open.innerQuotes || nested.body.trim() && indentation < open.indent && open.blank) {
        // Leaving a quote/list also closes its unfinished fenced block.
        ranges.push({ start: open.start, end: line.index!, closed: true }); open = null;
      } else {
        open.blank = !inner.body.trim();
        const closing = /^ {0,3}(`{3,}|~{3,})([^\n]*)/.exec(inner.body);
        if (closing && closing[1][0] === open.marker[0] && closing[1].length >= open.marker.length && !closing[2].trim()) {
          ranges.push({ start: open.start, end: line.index! + line[0].length, closed: true }); open = null;
        }
        continue;
      }
    }
    const nested = unquote(line[0]);
    if (nested.quotes !== previousQuotes) listIndents = [];
    previousQuotes = nested.quotes;
    const item = /^( *)(?:[-+*]|\d+[.)])[ \t]+/.exec(nested.body);
    const indentation = /^ */.exec(nested.body)![0].length;
    if (nested.body.trim()) {
      while (listIndents.length && indentation < listIndents.at(-1)!) listIndents.pop();
      if (item) listIndents.push(item[0].length);
    }
    const indent = listIndents.at(-1) ?? 0;
    const body = item ? nested.body.slice(item[0].length) : nested.body.slice(indent);
    const inner = unquote(body);
    const marker = /^ {0,3}(`{3,}|~{3,})([^\n]*)/.exec(inner.body);
    if (marker && !(marker[1][0] === "`" && marker[2].includes("`"))) {
      open = { start: line.index!, marker: marker[1], quotes: nested.quotes, indent, innerQuotes: inner.quotes, blank: false };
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
