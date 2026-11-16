import type { EditorNode, NotebookDocument } from "../../api/notebooksTypes";
export const blockId = () => crypto.randomUUID().replaceAll("-", "");
export const emptyDocument = (): NotebookDocument => ({
  schema_version: 1,
  title: "",
  content: {
    type: "doc",
    content: [{ type: "paragraph", attrs: { block_id: blockId() } }],
  },
  annotations: [],
  sources: [],
  origins: [],
});
const types = new Set([
  "doc",
  "text",
  "paragraph",
  "heading",
  "codeBlock",
  "bulletList",
  "orderedList",
  "listItem",
  "blockquote",
  "hardBreak",
  "horizontalRule",
  "table",
  "tableRow",
  "tableCell",
  "tableHeader",
  "details",
  "detailsSummary",
  "detailsContent",
  "image",
  "definition",
  "example",
  "comparison",
  "formula",
  "commonMistake",
  "question",
]);
export function canonicalBytes(value: unknown): Uint8Array {
  const sort = (v: unknown): unknown =>
    Array.isArray(v)
      ? v.map(sort)
      : v && typeof v === "object"
        ? Object.fromEntries(
            Object.entries(v)
              .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
              .map(([k, x]) => [k, sort(x)]),
          )
        : v;
  return new TextEncoder().encode(JSON.stringify(sort(value)));
}
export function validateDocument(value: unknown): NotebookDocument {
  const d = value as NotebookDocument;
  if (
    !d ||
    d.schema_version !== 1 ||
    typeof d.title !== "string" ||
    d.title.length > 200 ||
    !Array.isArray(d.annotations) ||
    !Array.isArray(d.sources) ||
    !Array.isArray(d.origins) ||
    canonicalBytes(d).length > 2097152
  )
    throw new Error("This document cannot be edited safely.");
  let count = 0;
  const ids = new Set<string>();
  const visit = (n: EditorNode, depth: number) => {
    if (!n || !types.has(n.type) || depth > 32 || ++count > 10000)
      throw new Error("Unsupported document content.");
    if (n.type !== "text" && n.type !== "doc") {
      const id = n.attrs?.block_id;
      if (typeof id !== "string" || !/^[a-f0-9]{32}$/.test(id) || ids.has(id))
        throw new Error("A block needs a unique identity.");
      ids.add(id);
    }
    if (
      n.type === "image" &&
      !/^data:image\/(png|jpeg|webp);base64,/.test(String(n.attrs?.src))
    )
      throw new Error("Use an inline image.");
    if (
      n.text !== undefined &&
      /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(
        n.text,
      )
    )
      throw new Error("Invalid text encoding.");
    n.content?.forEach((c) => visit(c, depth + 1));
  };
  if (d.content?.type !== "doc") throw new Error("Missing document.");
  visit(d.content, 0);
  return structuredClone(d);
}
export function normalizeNodes(node: EditorNode): EditorNode {
  const seen = new Set<string>();
  const visit = (n: EditorNode): EditorNode => {
    const out: EditorNode = { type: n.type };
    if (n.text !== undefined) out.text = n.text;
    if (n.attrs)
      out.attrs = Object.fromEntries(
        Object.entries(n.attrs).filter(([, v]) => v !== null),
      );
    if (n.type !== "doc" && n.type !== "text") {
      out.attrs = { ...out.attrs };
      let id = String(out.attrs.block_id ?? "");
      if (!/^[a-f0-9]{32}$/.test(id) || seen.has(id)) id = blockId();
      out.attrs.block_id = id;
      seen.add(id);
    }
    if (n.content) out.content = n.content.map(visit);
    if (n.marks) out.marks = n.marks;
    return out;
  };
  return visit(node);
}
