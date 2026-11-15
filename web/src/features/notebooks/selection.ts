import type { Editor } from "@tiptap/react";
import type { SelectionTarget } from "../../api/notebooksTypes";
export const scalarToUtf16 = (text: string, offset: number) =>
  Array.from(text).slice(0, offset).join("").length;
export const utf16ToScalar = (text: string, offset: number) =>
  Array.from(text.slice(0, offset)).length;
export function editorSelectionToTarget(
  editor: Editor,
): SelectionTarget | null {
  const { from, to, $from, $to } = editor.state.selection;
  if (
    from === to ||
    $from.parent !== $to.parent ||
    !$from.parent.attrs.block_id
  )
    return null;
  const text = $from.parent.textContent;
  return {
    block_ids: [$from.parent.attrs.block_id],
    start: utf16ToScalar(text, $from.parentOffset),
    end: utf16ToScalar(text, $to.parentOffset),
    quote: editor.state.doc.textBetween(from, to, "\n"),
  };
}
