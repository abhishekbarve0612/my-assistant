import { Fragment, createElement, memo, useMemo, useState, type ReactNode } from "react";
import { Lexer, type MarkedToken, type Token, type Tokens } from "marked";
import { Link, parseRoute } from "../../router";
import { Button } from "../../ui/Button";
import "./reply-content.css";

/** Decode Markdown entities as inert text. Markup itself never enters the app DOM. */
function decodeText(text: string): string {
  if (!text.includes("&")) return text;
  return new DOMParser().parseFromString(text.replace(/</g, "&lt;").replace(/>/g, "&gt;"), "text/html").body.textContent ?? text;
}

function destination(href: string, literal = false): URL | null {
  try {
    const value = (literal ? href : decodeText(href)).trim();
    if (!value) return null;
    const url = new URL(value, window.location.href);
    return ["https:", "http:", "mailto:"].includes(url.protocol) ? url : null;
  } catch { return null; }
}

function ReplyLink({ token, children }: { token: Tokens.Link; children: ReactNode }) {
  const url = destination(token.href, token.autolink);
  if (!url) return <>{children}</>;
  const title = token.title ? decodeText(token.title) : undefined;
  if (url.origin === window.location.origin && parseRoute(url.pathname).area !== "missing") {
    return <Link to={`${url.pathname}${url.search}${url.hash}`} title={title}>{children}</Link>;
  }
  return <a href={url.href} title={title} target="_blank" rel="noopener noreferrer">{children}</a>;
}

function CodeBlock({ token, streaming }: { token: Pick<Tokens.Code, "lang" | "text">; streaming: boolean }) {
  const language = token.lang?.trim().split(/\s+/)[0].slice(0, 40) ?? "";
  const label = language ? `${language} code` : "Code example";
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const copy = async () => {
    setBusy(true); setStatus("");
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(token.text);
      setStatus("Code copied.");
    } catch { setStatus("Copy is unavailable here. Select the code and copy it."); }
    finally { setBusy(false); }
  };
  return <div className="reply-code">
    <div className="reply-code-bar">
      <span>{language || "Code"}{streaming ? " · Writing…" : ""}</span>
      <Button type="button" aria-label={language ? `Copy ${language} code` : "Copy code"} disabled={streaming} busy={busy} onClick={() => void copy()}>Copy code</Button>
    </div>
    <pre tabIndex={0} role="region" aria-label={label}><code>{token.text}</code></pre>
    {status && <p className="code-copy-status" role="status">{status}</p>}
  </div>;
}

/** Recover a complete annotated Java declaration mistakenly emitted as a list item.
 * Use the item's source text: Markdown's inline tokens have already lost indentation.
 * Annotation mentions, incomplete streaming examples and surrounding prose stay Markdown.
 */
function unfencedJavaSketch(item: Tokens.ListItem): Pick<Tokens.Code, "lang" | "text"> | null {
  if (item.task) return null;
  const text = item.text.trim();
  const declaration = /^(?:@[A-Z][\w.]*(?:\([^\n]*\))?[ \t]*\n)+(?:(?:public|protected|private|abstract|final|static)\s+)*(?:class|interface|enum|record)\s+[A-Za-z_$][\w$]*[^\n{]*\{[ \t]*\n/;
  if (!declaration.test(text) || !/\n\}$/.test(text)) return null;
  let depth = 0;
  for (let index = 0; index < text.length; index++) {
    if (text[index] === "{") depth++;
    if (text[index] === "}" && (--depth < 0 || (depth === 0 && index !== text.length - 1))) return null;
  }
  return depth === 0 ? { lang: "java", text } : null;
}

/** Presentation only: recognize unambiguous technical notation without altering source text. */
function decoratedText(text: string, label = false): ReactNode {
  const prefix = label ? text.match(/^([^:\n]{2,55}:)(?=\s|$)/)?.[0] : undefined;
  const rest = prefix ? text.slice(prefix.length) : text;
  const pieces: ReactNode[] = [];
  // Capitalized Java annotations and exception names; emails and ordinary words stay literal.
  const pattern = /(?<![\w@])(@[A-Z][A-Za-z0-9_]*(?:\([^()\n]{0,120}\))?|[A-Z][A-Za-z0-9_]*(?:Exception|Error)\b)/g;
  let offset = 0;
  for (const match of rest.matchAll(pattern)) {
    pieces.push(decodeText(rest.slice(offset, match.index)), <code key={match.index}>{decodeText(match[0])}</code>);
    offset = match.index! + match[0].length;
  }
  pieces.push(decodeText(rest.slice(offset)));
  return <>{prefix && <strong>{decodeText(prefix)}</strong>}{pieces}</>;
}

function renderTokens(tokens: readonly Token[], streaming: boolean, listItem = false): ReactNode {
  // No lexer extensions are registered: the parser emits its documented built-in tokens.
  return tokens.map((value, index) => {
    const token = value as MarkedToken;
    let node: ReactNode;
    switch (token.type) {
      case "space": case "def": node = null; break;
      case "heading": node = createElement(`h${Math.min(6, token.depth + 2)}`, null, renderTokens(token.tokens, streaming)); break;
      case "paragraph": {
        const next = tokens.slice(index + 1).find(candidate => candidate.type !== "space");
        const title = token.text.trim();
        const section = !listItem && next?.type === "list" && title.length >= 4 && title.length <= 110
          && !/[\n.!?;{}<>]/.test(title) && !title.startsWith("@");
        node = section
          ? <h3 className="reply-inferred-heading">{renderTokens(token.tokens, streaming)}</h3>
          : <p>{renderTokens(token.tokens, streaming, listItem)}</p>;
        break;
      }
      case "text": node = token.tokens ? renderTokens(token.tokens, streaming, listItem) : decoratedText(token.text, listItem && index === 0); break;
      case "escape": node = decodeText(token.text); break;
      case "strong": node = <strong>{renderTokens(token.tokens, streaming)}</strong>; break;
      case "em": node = <em>{renderTokens(token.tokens, streaming)}</em>; break;
      case "del": node = <del>{renderTokens(token.tokens, streaming)}</del>; break;
      case "codespan": node = <code>{token.text}</code>; break;
      case "br": node = <br />; break;
      case "hr": node = <hr />; break;
      case "blockquote": node = <blockquote>{renderTokens(token.tokens, streaming)}</blockquote>; break;
      case "code": node = <CodeBlock token={token} streaming={streaming} />; break;
      case "link": node = <ReplyLink token={token}>{renderTokens(token.tokens, streaming)}</ReplyLink>; break;
      case "image": {
        const url = destination(token.href);
        const label = `Open image: ${decodeText(token.text) || "Image"}`;
        node = url && ["https:", "http:"].includes(url.protocol)
          ? <a href={url.href} target="_blank" rel="noopener noreferrer">{label}</a>
          : <span>{decodeText(token.text) || "Image"}</span>;
        break;
      }
      case "html": node = <span className="reply-literal">{token.raw}</span>; break;
      case "list": {
        const items = token.items.map((item, itemIndex) => {
          const sketch = unfencedJavaSketch(item);
          return <li key={itemIndex}>
            {item.task && <input type="checkbox" checked={item.checked ?? false} disabled readOnly aria-label={item.checked ? "Checked task" : "Unchecked task"} />}
            {sketch ? <CodeBlock token={sketch} streaming={streaming} /> : renderTokens(item.tokens, streaming, true)}
          </li>;
        });
        node = token.ordered ? <ol start={Number(token.start) || 1}>{items}</ol> : <ul>{items}</ul>;
        break;
      }
      case "list_item": node = <li>{renderTokens(token.tokens, streaming)}</li>; break;
      case "checkbox": node = <input type="checkbox" checked={token.checked} disabled readOnly aria-label={token.checked ? "Checked task" : "Unchecked task"} />; break;
      case "table": node = <div className="reply-table" role="region" tabIndex={0} aria-label="Scrollable reply table">
        <table>
          <thead><tr>{token.header.map((cell, cellIndex) => <th key={cellIndex} scope="col" style={{ textAlign: cell.align ?? undefined }}>{renderTokens(cell.tokens, streaming)}</th>)}</tr></thead>
          <tbody>{token.rows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex} style={{ textAlign: cell.align ?? undefined }}>{renderTokens(cell.tokens, streaming)}</td>)}</tr>)}</tbody>
        </table>
      </div>; break;
      default: node = value.raw;
    }
    return <Fragment key={index}>{node}</Fragment>;
  });
}

/** Markdown is lexed into React elements; raw HTML and automatic remote media are never mounted. */
export const ReplyContent = memo(function ReplyContent({ text, streaming = false }: { text: string; streaming?: boolean }) {
  const tokens = useMemo(() => Lexer.lex(text, { gfm: true }), [text]);
  return <div className="reply-content">{renderTokens(tokens, streaming)}</div>;
});
