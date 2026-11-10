import { Lexer, type Token, type Tokens } from "marked";

export const LEGACY_CODE_SPEECH = "A code example is shown on screen.";
export type ReplyCode = Tokens.Code & { spokenSummary?: string };
export interface CodeRange { start: number; end: number; closed: boolean; speech: string }
interface HiddenRange { start: number; end: number; closed: boolean; summary?: string }

// Marked removes enclosing quote/list indentation. Locate each raw line in its
// parent's source interval rather than assuming children are contiguous substrings.
function location(source: string, raw: string, start: number, stop: number) {
  const direct = source.indexOf(raw, start);
  if (direct >= start && direct + raw.length <= stop) return { start: direct, end: direct + raw.length };
  let cursor = start;
  let first = -1;
  for (const line of raw.matchAll(/[^\n]*(?:\n|$)/g)) {
    if (!line[0]) continue;
    const body = line[0].replace(/\n$/, "");
    const at = body ? source.indexOf(body, cursor) : cursor;
    if (at < cursor || at + body.length > stop) return null;
    if (first < 0) first = at;
    cursor = at + body.length;
    if (line[0].endsWith("\n")) {
      const newline = source.indexOf("\n", cursor);
      if (newline < 0 || newline >= stop) return null;
      cursor = newline + 1;
    }
  }
  return first < 0 ? null : { start: first, end: cursor };
}

function walk(source: string, tokens: readonly Token[], start: number, stop: number,
  visit: (token: Token, span: { start: number; end: number }) => boolean | void) {
  let cursor = start;
  for (const token of tokens) {
    const span = location(source, token.raw, cursor, stop);
    if (!span) continue;
    cursor = span.end;
    if (visit(token, span) === false) continue;
    if ("items" in token && Array.isArray(token.items)) walk(source, token.items, span.start, span.end, visit);
    if ("tokens" in token && Array.isArray(token.tokens)) walk(source, token.tokens, span.start, span.end, visit);
  }
}

function javaSketch(text: string): { text: string; closed: boolean } | null {
  text = text.trim();
  const declaration = /^(?:@[A-Z][\w.]*(?:\([^\n]*\))?[ \t]*\n)+(?:(?:public|protected|private|abstract|final|static)\s+)*(?:class|interface|enum|record)\s+[A-Za-z_$][\w$]*[^\n{]*\{/;
  if (!declaration.test(text)) return null;
  let depth = 0;
  for (let index = 0; index < text.length; index++) {
    if (text[index] === "{") depth++;
    if (text[index] === "}" && (--depth < 0 || (depth === 0 && index !== text.length - 1))) return null;
  }
  return { text, closed: depth === 0 && /\n\}$/.test(text) };
}

function summaryFrom(comment: string): string | undefined {
  const match = /^<!--\s*assistant-code-speech:\s*(\{[^\n]*\})\s*-->$/.exec(comment);
  if (!match) return;
  try {
    const record: unknown = JSON.parse(match[1]);
    if (!record || typeof record !== "object" || !("summary" in record) || typeof record.summary !== "string") return;
    const text = record.summary.trim();
    // This is spoken prose, not an executable payload or a second Markdown document.
    if (text && text.length <= 600 && !/[<>`\r\n{};]/.test(text) && !/=>|@[A-Z]/.test(text)) return text;
  } catch { /* Malformed hidden notes supply no explanation. */ }
}

/** One inert parse shared by rendering, replay, and streaming source-range ownership. */
export function parseReplyMarkdown(source: string): { tokens: Token[]; codes: CodeRange[]; hidden: HiddenRange[]; masked: string } {
  const protectedRanges: { start: number; end: number }[] = [];
  walk(source, Lexer.lex(source, { gfm: true }), 0, source.length, (token, span) => {
    if (token.type === "code" || token.type === "codespan" ||
        (token.type === "list_item" && !token.task && javaSketch(token.text))) {
      protectedRanges.push(span); return false;
    }
  });
  const hidden: HiddenRange[] = [];
  const chars = source.split("");
  const starts = /<!--/g;
  for (let match = starts.exec(source); match; match = starts.exec(source)) {
    const start = match.index;
    if (protectedRanges.some(range => start >= range.start && start < range.end)) continue;
    const closing = source.indexOf("-->", start + 4);
    const newline = source.indexOf("\n", start);
    const firstLine = source.slice(start, newline < 0 ? source.length : newline).trimEnd();
    const reserved = /^<!--\s*assistant-code-speech\b/.test(firstLine) || "<!-- assistant-code-speech:".startsWith(firstLine);
    const nextFence = /^(?:[ \t>]*)(?:[-+*]\s+|\d+[.)]\s+)?(?:`{3,}|~{3,})[^\n]*/gm;
    nextFence.lastIndex = start + 4;
    const fenceStart = nextFence.exec(source)?.index ?? source.length;
    const closed = closing >= 0 && (!reserved || closing < fenceStart);
    // A malformed reserved record owns its continuation until the next code fence.
    // This hides JSON spread across lines without swallowing that code or later prose.
    const end = closed ? closing + 3 : reserved ? fenceStart : source.length;
    hidden.push({ start, end, closed, summary: summaryFrom(source.slice(start, end)) });
    for (let index = start; index < end; index++) if (chars[index] !== "\n") chars[index] = " ";
    if (reserved && !closed) {
      // The original malformed comment may have hidden later code from the lexer.
      const current = chars.join("");
      walk(current, Lexer.lex(current, { gfm: true }), 0, current.length, (token, span) => {
        if (token.type === "code" || token.type === "codespan") { protectedRanges.push(span); return false; }
      });
    }
    starts.lastIndex = end;
  }
  const masked = chars.join("");
  const tokens = Lexer.lex(masked, { gfm: true });
  const codes: CodeRange[] = [];
  walk(masked, tokens, 0, masked.length, (token, span) => {
    const item = token.type === "list_item" ? token as Tokens.ListItem : null;
    const sketch = item && !item.task ? javaSketch(item.text) : null;
    if (sketch) {
      if (sketch.closed) item!.tokens = [{ type: "code", raw: item!.raw, lang: "java", text: sketch.text }];
      codes.push({ ...span, closed: sketch.closed, speech: LEGACY_CODE_SPEECH });
      return false;
    }
    if (token.type !== "code") return;
    const code = token as ReplyCode;
    const preceding = hidden.filter(range => range.end <= span.start).at(-1);
    const gap = preceding ? masked.slice(preceding.end, span.start).replace(/^[ \t>]*(?:[-+*]\s+|\d+[.)]\s+)?/gm, "").trim() : "x";
    if (preceding && !gap) code.spokenSummary = preceding.summary;
    const marker = /^ {0,3}(`{3,}|~{3,})[^\n]*\n/.exec(code.raw);
    const last = code.raw.trimEnd().split("\n").at(-1) ?? "";
    const close = marker ? new RegExp(`^ {0,3}${marker[1][0]}{${marker[1].length},}[ \\t]*$`).test(last) : true;
    codes.push({ start: preceding && !gap ? preceding.start : span.start, end: span.end, closed: close, speech: code.spokenSummary ?? LEGACY_CODE_SPEECH });
    return false;
  });
  return { tokens, codes, hidden, masked };
}

export function replyTokens(markdown: string): Token[] { return parseReplyMarkdown(markdown).tokens; }
