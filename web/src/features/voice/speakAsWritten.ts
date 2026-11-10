import { Lexer } from "marked";
import { speechText } from "../conversation/speechText";
import { LEGACY_CODE_SPEECH, parseReplyMarkdown, type CodeRange } from "../conversation/replyMarkdown";

/** Longest piece sent to the speech server at once: long enough to sound natural, short
 * enough that the first words don't wait for a whole paragraph. */
const MAX_PIECE = 600;
// A sentence end (not "3." in a number or a list marker), a paragraph break, or a new list item.
const BOUNDARY = /(?<=[^\d\s])[.!?…]["'”’)]?(?:\s+|$)|\n\s*\n|\n(?=\s*(?:[-*+]|\d+\.)\s)/g;

/**
 * The next speakable piece of a reply that is still being written: everything from `from` up
 * to the last finished sentence (capped), as plain speech. Text inside a code block that hasn't
 * closed yet waits. With `final`, the rest is taken too.
 *
 * Returns the piece (empty when nothing is ready or it had no words) and where the next starts.
 */
export function nextPiece(markdown: string, from: number, final: boolean, first = false): { speech: string; next: number } {
  if (from >= markdown.length) return { speech: "", next: from };
  const parsed = parseReplyMarkdown(markdown);
  const inline = inlineSource(parsed.masked, final);
  let limit = inline.limit;
  // Preserve the container-aware fence scanner, adding shared recovered-code and
  // annotation ownership. One source range consumes one explanation exactly once.
  const fences: CodeRange[] = fenceRanges(parsed.masked).map(fence => {
    const code = parsed.codes.find(code => code.end > fence.start && code.start < fence.end);
    return { ...fence, start: Math.min(fence.start, code?.start ?? fence.start), speech: code?.speech ?? LEGACY_CODE_SPEECH };
  });
  for (const code of parsed.codes) {
    if (!fences.some(fence => code.end > fence.start && code.start < fence.end)) fences.push(code);
  }
  for (const hidden of parsed.hidden) {
    if (fences.some(fence => hidden.start >= fence.start && hidden.start < fence.end)) continue;
    const waitingForCode = !parsed.masked.slice(hidden.end).trim();
    fences.push({ ...hidden, closed: hidden.closed && !waitingForCode, speech: "" });
  }
  fences.sort((left, right) => left.start - right.start);
  const open = fences.find(fence => !fence.closed);
  if (open && !final) limit = Math.min(limit, open.start);
  let end = -1;
  if (!first && final && limit === markdown.length && markdown.length - from <= MAX_PIECE) end = markdown.length;
  else {
    BOUNDARY.lastIndex = from;
    for (let m = BOUNDARY.exec(markdown); m; m = BOUNDARY.exec(markdown)) {
      const at = m.index + m[0].length;
      if (at > limit) break;
      const prefix = markdown.slice(from, at).trimEnd();
      if (/(?:\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|etc|e\.g|i\.e)|\b[A-Z])\.$/i.test(prefix)) continue;
      if (fences.some(fence => at > fence.start && at < fence.end)) continue;
      if (at - from > MAX_PIECE && end > from) break;
      end = at;
      if (first || at - from >= MAX_PIECE) break;
    }
    // Advancing across an entire closed fence is safe even when it contains no prose.
    if (end < 0) {
      const closed = fences.find(fence => fence.closed && fence.start >= from);
      if (closed && !markdown.slice(from, closed.start).trim()) end = closed.end;
    }
    // Long prose without punctuation must not wait forever or exceed the API limit.
    if ((end < 0 || end - from > MAX_PIECE) && limit - from > MAX_PIECE) {
      let cut = from + MAX_PIECE;
      while (cut > from && !/\s/.test(markdown[cut])) cut--;
      if (cut === from) cut = from + MAX_PIECE;
      if (/[\uDC00-\uDFFF]/.test(markdown[cut])) cut--;
      const fence = fences.find(fence => cut > fence.start && cut < fence.end);
      if (fence) cut = fence.start;
      if (cut > from) end = cut;
    }
    if (end < 0 && final) end = Math.min(from + MAX_PIECE, markdown.length);
  }
  if (end <= from) return { speech: "", next: from };
  // Strip ranges using the full document's container context. Re-lexing a slice
  // without its preceding list item can otherwise turn lazy code continuation into prose.
  let cursor = from;
  let prose = "";
  for (const fence of fences) {
    if (fence.end <= from || fence.start >= end) continue;
    prose += inline.text.slice(cursor, Math.max(cursor, fence.start)) + "\n";
    if (fence.start >= from) prose += fence.speech + "\n";
    cursor = Math.min(end, fence.end);
  }
  prose += inline.text.slice(cursor, end);
  return { speech: speechText(prose.replace(/\u2060/g, "")), next: end };
}

/** Remove only parsed inline delimiters while retaining original source offsets. This
 * lets each sentence be lexed independently without speaking half an emphasis/link. */
function inlineSource(markdown: string, final: boolean): { text: string; limit: number } {
  const chars = markdown.split("");
  let limit = markdown.length;
  const erase = (start: number, end: number) => { for (let i = start; i < end; i++) if (chars[i] !== "\n") chars[i] = "\u2060"; };
  interface Inline { type: string; raw: string; tokens?: Inline[]; items?: Inline[] }
  // Container tokens omit quote markers/list indentation from their children. Map
  // each raw line back to source rather than requiring one contiguous substring.
  const positions = (raw: string, start: number, stop: number): number[] | null => {
    const direct = markdown.indexOf(raw, start);
    if (direct >= start && direct + raw.length <= stop) return Array.from({ length: raw.length }, (_, i) => direct + i);
    let cursor = start;
    const result: number[] = [];
    for (const line of raw.matchAll(/[^\n]*(?:\n|$)/g)) {
      if (!line[0]) continue;
      const body = line[0].replace(/\n$/, "");
      const at = body ? markdown.indexOf(body, cursor) : cursor;
      if (at < cursor || at + body.length > stop) return null;
      for (let i = 0; i < body.length; i++) result.push(at + i);
      cursor = at + body.length;
      if (line[0].endsWith("\n")) {
        const newline = markdown.indexOf("\n", cursor);
        if (newline < 0 || newline >= stop) return null;
        result.push(newline); cursor = newline + 1;
      }
    }
    return result;
  };
  const visit = (tokens: Inline[], start: number, stop: number) => {
    let cursor = start;
    for (const token of tokens) {
      const map = positions(token.raw, cursor, stop);
      if (!map?.length) continue;
      const at = map[0]; const end = map[map.length - 1] + 1; cursor = end;
      const remove = (from: number, to: number) => { for (let i = from; i < to; i++) erase(map[i], map[i] + 1); };
      if (["strong", "em", "del", "codespan"].includes(token.type)) {
        const marker = /^(\*+|_+|~+|`+)/.exec(token.raw)?.[0] ?? "";
        remove(0, marker.length); remove(map.length - marker.length, map.length);
      } else if (token.type === "image" || token.type === "html" || token.type === "def") {
        remove(0, map.length);
      } else if (token.type === "link" && token.raw.startsWith("[")) {
        let depth = 1; let close = 1;
        for (; close < token.raw.length; close++) {
          if (token.raw[close] === "\\") { close++; continue; }
          if (token.raw[close] === "[") depth++;
          if (token.raw[close] === "]" && --depth === 0) break;
        }
        remove(0, 1); remove(close, map.length);
      } else if (token.type === "text" && !token.tokens) {
        const unfinished = /(?:^|\s)(\*{1,3}|_{1,3}|~~|`+|\[)(?=\S)/g;
        for (const match of token.raw.matchAll(unfinished)) {
          const offset = match.index! + match[0].length - match[1].length;
          if (!final) limit = Math.min(limit, map[offset]);
          else remove(offset, offset + match[1].length);
        }
      }
      if (token.tokens) visit(token.tokens, at, end);
      if (token.items) visit(token.items, at, end);
    }
  };
  visit(Lexer.lex(markdown) as Inline[], 0, markdown.length);
  return { text: chars.join(""), limit };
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
