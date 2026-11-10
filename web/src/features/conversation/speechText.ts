import { type MarkedToken, type Token } from "marked";
import { LEGACY_CODE_SPEECH, replyTokens, type ReplyCode } from "./replyMarkdown";

/** Plain speech for both transports; code is replaced by its grounded spoken note. */
export function speechText(markdown: string): string {
  function words(tokens: Token[]): string {
    return tokens.map((value) => {
      const token = value as MarkedToken;
      switch (token.type) {
        case "code": return `\n${(token as ReplyCode).spokenSummary ?? LEGACY_CODE_SPEECH}\n`;
        case "space": case "br": case "hr": return "\n";
        case "html": case "image": case "def": return "";
        case "heading": case "paragraph": case "blockquote": return `${words(token.tokens)}\n`;
        case "list": return token.items.map((item) => words(item.tokens)).join("\n");
        case "table": return [token.header, ...token.rows].map((row) => row.map((cell) => words(cell.tokens)).join(", ")).join("\n");
        case "link": return token.autolink && /^https?:/i.test(token.href) ? "" : words(token.tokens);
        case "strong": case "em": case "del": case "list_item": return words(token.tokens);
        case "text": return token.tokens ? words(token.tokens) : token.text;
        case "codespan": case "escape": return token.text;
        case "checkbox": return "";
        default: return "";
      }
    }).join("");
  }
  const text = words(replyTokens(markdown)).replace(/\[\^?\d+\]/g, "").replace(/https?:\/\/\S+/g, "");
  return new DOMParser().parseFromString(text.replace(/</g, "&lt;").replace(/>/g, "&gt;"), "text/html").body.textContent?.replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim() ?? "";
}

/** Stay below the server's 6,000-character limit, including non-BMP characters. */
export function speechParts(text: string): string[] {
  const letters = Array.from(text);
  const result: string[] = [];
  for (let start = 0; start < letters.length;) {
    let end = Math.min(start + 4000, letters.length);
    if (end < letters.length) {
      for (let split = end; split > start + 2000; split--) {
        if (/\s/.test(letters[split])) { end = split; break; }
      }
    }
    const part = letters.slice(start, end).join("").trim();
    if (part) result.push(part);
    start = end;
  }
  return result;
}
