import { useEffect, useRef, useState } from "react";
import { EditorContent, useEditor, type Editor } from "@tiptap/react";
import type {
  NotebookDocument,
  SelectionTarget,
} from "../../api/notebooksTypes";
import { notebookExtensions } from "./editorSchema";
import { canonicalBytes, normalizeNodes } from "./document";
import { editorSelectionToTarget } from "./selection";
export function NotebookEditor({
  document,
  onTransaction,
  onSelectionChange,
  onEditor,
  readOnly = false,
}: {
  document: NotebookDocument;
  onTransaction: (document: NotebookDocument) => void;
  onSelectionChange?: (selection: SelectionTarget | null) => void;
  onEditor?: (editor: Editor) => void;
  readOnly?: boolean;
}) {
  const [pasteError,setPasteError]=useState<string|null>(null);
  const current = useRef(document);
  current.current = document;
  const callback = useRef(onTransaction);
  callback.current = onTransaction;
  const editor = useEditor({
    extensions: notebookExtensions(),
    content: document.content,
    editable: !readOnly,
    editorProps: {
      attributes: {
        class: "nb-writing",
        "aria-label": "Your study notes",
        role: "textbox",
        "aria-multiline": "true",
      },
      handlePaste(_view, event) {
        setPasteError(null);
        const incoming=event.clipboardData?.getData('text/html')||event.clipboardData?.getData('text/plain')||'';
        const expanded=incoming.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
        if(canonicalBytes(current.current).length+new TextEncoder().encode(expanded).length>2097152){event.preventDefault();setPasteError('This paste would exceed the page size limit. Your current writing and clipboard are unchanged.');return true;}
        const image = Array.from(event.clipboardData?.files ?? []).find((f) =>
          /^image\/(png|jpeg|webp)$/.test(f.type),
        );
        if (!image) return false;
        event.preventDefault();
        if (image.size > 1200000) {setPasteError("This image is too large for the page. Use a smaller PNG, JPEG or WebP image.");return true;}
        const reader = new FileReader();
        reader.onload = () => {
          if (editor && !editor.isDestroyed)
            editor
              .chain()
              .focus()
              .setImage({
                src: String(reader.result),
                alt: image.name || "Pasted image",
              })
              .run();
        };
        reader.readAsDataURL(image);
        return true;
      },
      transformPastedHTML(html) {
        const dom = new DOMParser().parseFromString(html, "text/html");
        dom
          .querySelectorAll("script,style,iframe,object,embed,svg")
          .forEach((n) => n.remove());
        dom.querySelectorAll("*").forEach((n) => {
          for (const a of Array.from(n.attributes))
            if (
              a.name.startsWith("on") ||
              a.name === "style" ||
              a.name === "class" ||
              a.name === "data-block-id"
            )
              n.removeAttribute(a.name);
        });
        dom.querySelectorAll("img").forEach((n) => {
          if (
            !/^data:image\/(png|jpeg|webp);base64,/.test(
              n.getAttribute("src") ?? "",
            )
          )
            n.replaceWith(
              dom.createTextNode(n.getAttribute("alt") ?? "[Image omitted]"),
            );
        });
        return dom.body.innerHTML;
      },
    },
    onUpdate({ editor }) {
      if (editor.view.composing) return;
      const content = normalizeNodes(editor.getJSON());
      callback.current({ ...current.current, content });
    },
    onSelectionUpdate({ editor }) {
      onSelectionChange?.(editorSelectionToTarget(editor));
    },
  });
  useEffect(() => {
    if (editor) onEditor?.(editor);
  }, [editor]);
  useEffect(() => {
    if (!editor) return;
    const serialized = JSON.stringify(normalizeNodes(editor.getJSON()));
    if (serialized !== JSON.stringify(document.content))
      editor.commands.setContent(document.content, { emitUpdate: false });
    editor.setEditable(!readOnly);
  }, [document.content, editor, readOnly]);
  return <>{pasteError&&<p role="alert">{pasteError}</p>}<EditorContent editor={editor} /></>;
}
