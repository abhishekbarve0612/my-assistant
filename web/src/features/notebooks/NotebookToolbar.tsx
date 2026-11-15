import type { Editor } from "@tiptap/react";
import { Button } from "../../ui/Button";
export function NotebookToolbar({ editor }: { editor: Editor | null }) {
  if (!editor) return null;
  const action = (label: string, run: () => void, active = false) => (
    <Button
      type="button"
      key={label}
      variant="outline"
      aria-pressed={active}
      onClick={run}
    >
      {label}
    </Button>
  );
  return (
    <div className="nb-toolbar" role="toolbar" aria-label="Note formatting">
      {action(
        "Bold",
        () => {
          editor.chain().focus().toggleBold().run();
        },
        editor.isActive("bold"),
      )}
      {action(
        "Italic",
        () => {
          editor.chain().focus().toggleItalic().run();
        },
        editor.isActive("italic"),
      )}
      {action(
        "Underline",
        () => {
          editor.chain().focus().toggleUnderline().run();
        },
        editor.isActive("underline"),
      )}
      <label>
        Structure
        <select
          aria-label="Text structure"
          value=""
          onChange={(e) => {
            const v = e.target.value;
            if (v === "paragraph") editor.chain().focus().setParagraph().run();
            else if (v === "bullet")
              editor.chain().focus().toggleBulletList().run();
            else if (v === "number")
              editor.chain().focus().toggleOrderedList().run();
            else if (v === "quote")
              editor.chain().focus().toggleBlockquote().run();
            else if (v.startsWith("h"))
              editor
                .chain()
                .focus()
                .toggleHeading({ level: Number(v[1]) as 1 | 2 | 3 })
                .run();
          }}
        >
          <option value="">Choose…</option>
          <option value="paragraph">Paragraph</option>
          <option value="h1">Heading 1</option>
          <option value="h2">Heading 2</option>
          <option value="h3">Heading 3</option>
          <option value="bullet">Bullet list</option>
          <option value="number">Numbered list</option>
          <option value="quote">Quote</option>
        </select>
      </label>
      <label>
        Code language
        <select
          aria-label="Code language"
          value={editor.getAttributes("codeBlock").language ?? "plaintext"}
          onChange={(e) =>
            editor
              .chain()
              .focus()
              .updateAttributes("codeBlock", { language: e.target.value })
              .run()
          }
        >
          {[
            "plaintext",
            "javascript",
            "typescript",
            "python",
            "sql",
            "json",
            "html",
            "css",
            "bash",
          ].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
      {action("Copy code", () => {
        const node = editor.state.selection.$from.parent;
        if (node.type.name === "codeBlock")
          void navigator.clipboard.writeText(node.textContent);
      })}
      {action("Code", () => {
        editor.chain().focus().toggleCodeBlock().run();
      })}
      {action("Table", () => {
        editor
          .chain()
          .focus()
          .insertTable({ rows: 3, cols: 2, withHeaderRow: true })
          .run();
      })}
      {action("Fold", () => {
        editor.chain().focus().setDetails().run();
      })}
      <label>
        Highlight
        <select
          aria-label="Highlight color"
          defaultValue="none"
          onChange={(e) => {
            if (e.target.value === "none")
              editor.chain().focus().unsetHighlight().run();
            else
              editor
                .chain()
                .focus()
                .setHighlight({ color: e.target.value })
                .run();
          }}
        >
          {["none", "yellow", "green", "blue", "pink"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
      <label>
        Ink
        <select
          aria-label="Text color"
          defaultValue="default"
          onChange={(e) => {
            if (e.target.value === "default")
              editor.chain().focus().unsetColor().run();
            else editor.chain().focus().setColor(e.target.value).run();
          }}
        >
          {["default", "red", "amber", "green", "blue", "purple"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
      <label>
        Insert
        <select
          aria-label="Insert study block"
          value=""
          onChange={(e) => {
            if (e.target.value)
              editor
                .chain()
                .focus()
                .insertContent({
                  type: e.target.value,
                  content: [{ type: "paragraph" }],
                })
                .run();
          }}
        >
          <option value="">Study block…</option>
          {[
            "definition",
            "example",
            "comparison",
            "formula",
            "commonMistake",
            "question",
          ].map((x) => (
            <option value={x} key={x}>
              {x === "commonMistake"
                ? "Common mistake"
                : x[0].toUpperCase() + x.slice(1)}
            </option>
          ))}
        </select>
      </label>
      {action("Undo", () => {
        editor.chain().focus().undo().run();
      })}
      {action("Redo", () => {
        editor.chain().focus().redo().run();
      })}
    </div>
  );
}
