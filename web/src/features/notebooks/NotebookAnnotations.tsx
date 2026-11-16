import { useState } from "react";
import type {
  NotebookDocument,
  SelectionTarget,
  Annotation,
} from "../../api/notebooksTypes";
import { Button } from "../../ui/Button";
import { blockId } from "./document";
export function NotebookAnnotations({
  document,
  selection,
  onChange,
}: {
  document: NotebookDocument;
  selection: SelectionTarget | null;
  onChange: (d: NotebookDocument) => void;
}) {
  const [body, setBody] = useState(""),
    [label, setLabel] = useState<Annotation["label"]>("Still unclear");
  return (
    <section className="nb-annotations">
      <h3>Margin notes</h3>
      {document.annotations.map((a) => (
        <aside key={a.id} className="nb-sticky">
          <strong>{a.label}</strong>
          {!a.anchor && <small> · Detached</small>}
          {a.quote && <blockquote>{a.quote}</blockquote>}
          <p>{a.body}</p>
          <Button
            type="button"
            variant="outline"
            onClick={() =>
              onChange({
                ...document,
                annotations: document.annotations.filter((x) => x.id !== a.id),
              })
            }
          >
            Remove
          </Button>
        </aside>
      ))}
      <label>
        Note kind
        <select
          value={label}
          onChange={(e) => setLabel(e.target.value as Annotation["label"])}
        >
          {["My example", "Why?", "Still unclear", "Remember"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
      <label>
        Annotation
        <textarea
          value={body}
          onChange={(e) => setBody(e.target.value)}
          rows={3}
          style={{ resize: "none" }}
        />
      </label>
      <p className="muted">
        {selection
          ? "Attached to your selected passage."
          : "Select a passage to attach this note, or keep it as a detached note."}
      </p>
      <Button
        type="button"
        disabled={!body.trim()}
        onClick={() => {
          onChange({
            ...document,
            annotations: [
              ...document.annotations,
              {
                id: blockId(),
                label,
                body,
                quote: selection?.quote ?? "",
                anchor: selection
                  ? {
                      block_id: selection.block_ids[0],
                      start: selection.start,
                      end: selection.end,
                      quote: selection.quote,
                    }
                  : null,
              },
            ],
          });
          setBody("");
        }}
      >
        Add margin note
      </Button>
    </section>
  );
}
