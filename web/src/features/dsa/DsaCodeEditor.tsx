import { useRef, useState } from "react";
import type { DsaLanguage } from "../../api/dsa";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";

const JAVA = [
  "ArrayDeque", "ArrayList", "Arrays.binarySearch(", "Arrays.copyOfRange(", "Arrays.fill(",
  "Arrays.sort(", "Deque", "HashMap", "HashSet", "Integer.MAX_VALUE", "Integer.MIN_VALUE",
  "List", "Map", "Math.max(", "Math.min(", "Math.abs(", "PriorityQueue", "Set", "StringBuilder",
  "String", "System.out.println(", "boolean", "char", "class Solution", "for (", "int[]",
  "long", "new ", "return ", "while (",
];
const TYPESCRIPT = [
  "Array.from(", "Array.isArray(", "Map<", "Set<", "Math.max(", "Math.min(",
  "Number.MAX_SAFE_INTEGER", "const ", "for (", "function ", "let ", "number[]", "return ", "string",
];
const JAVA_MEMBERS = ["charAt(", "contains(", "getOrDefault(", "indexOf(", "length", "length()", "substring(", "toCharArray("];
const TS_MEMBERS = ["entries(", "get(", "has(", "includes(", "length", "push(", "set(", "slice(", "sort("];

function suggestions(code: string, cursor: number, language: DsaLanguage) {
  const token = code.slice(0, cursor).match(/[\w$]+(?:\.[\w$]*)?$/)?.[0] ?? "";
  const tail = code.slice(cursor).match(/^[\w$]*/)?.[0] ?? "";
  const dot = token.lastIndexOf(".");
  const global = language === "java" ? JAVA : TYPESCRIPT;
  const members = language === "java" ? JAVA_MEMBERS : TS_MEMBERS;
  const fixed = global.filter((text) => text.startsWith(token) && text !== token);
  const options = dot < 0 || fixed.length ? fixed : members
    .map((text) => token.slice(0, dot + 1) + text)
    .filter((text) => text.startsWith(token) && text !== token);
  return { options: options.slice(0, 7), start: cursor - token.length, end: cursor + tail.length };
}

export function DsaCodeEditor({ language, code, onChange, readOnly }: {
  language: DsaLanguage; code: string; onChange: (text: string) => void; readOnly: boolean;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  const [list, setList] = useState<ReturnType<typeof suggestions> | null>(null);
  const [selected, setSelected] = useState(0);
  const supportsCompletion = language === "java" || language === "typescript" || language === "javascript";
  const show = (text: string, offset: number, explicit = false) => {
    const next = supportsCompletion && !readOnly ? suggestions(text, offset, language) : null;
    setList(next?.options.length && (explicit || next.end - next.start >= 2) ? next : null);
    setSelected(0);
  };
  const insert = (text: string) => {
    if (!list || !area.current || readOnly) return;
    onChange(code.slice(0, list.start) + text + code.slice(list.end));
    const offset = list.start + text.length;
    setList(null);
    area.current.focus();
    requestAnimationFrame(() => area.current?.setSelectionRange(offset, offset));
  };

  return <div className="dsa-code-entry">
    <Field label="Solution code" error={Array.from(code).length > 12000 ? "Use 12,000 characters or fewer. Your full draft is kept." : undefined}>
      <textarea ref={area} className="dsa-textarea dsa-code" rows={15} value={code} readOnly={readOnly}
        spellCheck={false} autoCapitalize="off" autoCorrect="off" wrap="off"
        onClick={() => setList(null)} onBlur={() => setList(null)}
        onChange={(event) => { const field = event.currentTarget; onChange(field.value); show(field.value, field.selectionStart); }}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return;
          if ((event.ctrlKey || event.metaKey) && event.code === "Space" && supportsCompletion && !readOnly) {
            event.preventDefault(); show(code, event.currentTarget.selectionStart, true); return;
          }
          if (!list) return;
          if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); setList(null); }
          else if (event.key === "Enter") { event.preventDefault(); insert(list.options[selected]); }
          else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault(); setSelected((index) => (index + list.options.length + (event.key === "ArrowDown" ? 1 : -1)) % list.options.length);
          } else if (["ArrowLeft", "ArrowRight", "Home", "End", "Tab"].includes(event.key)) setList(null);
        }} />
    </Field>
    {list && <div className="dsa-completions" aria-label="Code completions">
      <span className="sr-only" role="status">{list.options[selected]} selected. Enter to insert, escape to dismiss.</span>
      {list.options.map((option, index) => <Button key={option} tabIndex={-1} aria-pressed={index === selected}
        onPointerDown={(event) => event.preventDefault()} onClick={() => insert(option)}>{option}</Button>)}
    </div>}
    {supportsCompletion && <small className="muted">Type for suggestions or press Ctrl+Space. Use the arrow keys and Enter to insert.</small>}
  </div>;
}
