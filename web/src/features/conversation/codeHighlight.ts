import hljs from "highlight.js/lib/common";

export interface CodePart { text: string; kind?: "keyword" | "string" | "number" | "comment" | "type" | "meta" | "function" | "attribute" }

function kindFor(classes: string, inherited: CodePart["kind"]): CodePart["kind"] {
  if (/hljs-(comment|doctag)\b/.test(classes)) return "comment";
  if (/hljs-(string|regexp|template-tag|template-variable)\b/.test(classes)) return "string";
  if (/hljs-number\b/.test(classes)) return "number";
  if (/hljs-meta\b/.test(classes)) return "meta";
  if (/hljs-title\b/.test(classes) && /function_/.test(classes)) return "function";
  if (/hljs-(type|title|built_in)\b/.test(classes)) return "type";
  if (/hljs-(attr|attribute|property|selector-attr)\b/.test(classes)) return "attribute";
  if (/hljs-(keyword|literal|selector-tag|name)\b/.test(classes)) return "keyword";
  return inherited;
}

/** Highlight with maintained grammars, then reduce their markup to inert React text segments. */
export function codeParts(text: string, language: string): CodePart[] {
  const lang = language.toLowerCase();
  if (!hljs.getLanguage(lang)) return [{ text }];
  try {
    const highlighted = hljs.highlight(text, { language: lang, ignoreIllegals: true }).value;
    const document = new DOMParser().parseFromString(highlighted, "text/html");
    const parts: CodePart[] = [];
    const visit = (node: Node, inherited?: CodePart["kind"]) => {
      if (node.nodeType === Node.TEXT_NODE) { parts.push({ text: node.textContent ?? "", kind: inherited }); return; }
      const kind = node instanceof Element ? kindFor(node.className, inherited) : inherited;
      node.childNodes.forEach(child => visit(child, kind));
    };
    document.body.childNodes.forEach(node => visit(node));
    // Highlighting is presentation only. Never drop or rewrite a byte of the editable example.
    return parts.map(part => part.text).join("") === text ? parts : [{ text }];
  } catch { return [{ text }]; }
}
