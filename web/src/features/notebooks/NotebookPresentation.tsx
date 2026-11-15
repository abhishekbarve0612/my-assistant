import { useState } from "react";
import type { PageState } from "../../api/notebooksTypes";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
export function NotebookPresentation({
  pageId,
  flush,
}: {
  pageId: string;
  flush: () => Promise<PageState | null>;
}) {
  const [revision, setRevision] = useState<string | null>(null),
    [style, setStyle] = useState("clean"),
    [error, setError] = useState<string | null>(null);
  const url = (mode: string) =>
    `/api/v1/notebooks/pages/${encodeURIComponent(pageId)}/${mode}?revision=${encodeURIComponent(revision ?? "")}&style=${style}`;
  return (
    <>
      <Button
        type="button"
        variant="outline"
        onClick={() =>
          void flush()
            .then((s) => {
              if (s?.note_revision) setRevision(s.note_revision);
              else setError("Save a page before presenting it.");
            })
            .catch((e) => setError(e.message))
        }
      >
        Presentation
      </Button>
      {error && <span role="status">{error}</span>}
      {revision && (
        <Dialog
          title="Note presentation"
          onClose={() => setRevision(null)}
          className="nb-presentation-dialog"
        >
          <label>
            Appearance
            <select value={style} onChange={(e) => setStyle(e.target.value)}>
              <option value="clean">Clean</option>
              <option value="handwritten">Handwritten</option>
            </select>
          </label>
          <p>Same words, different presentation. Code stays monospace.</p>
          <iframe
            title="Note presentation preview"
            sandbox=""
            src={url("presentation")}
            style={{
              width: "100%",
              height: "60vh",
              border: "1px solid var(--border,#ccc)",
            }}
          />
          <div className="card-actions">
            <a className="button button-primary" href={url("export")} download>
              Download HTML
            </a>
            <a
              className="button button-outline"
              href={url("presentation")}
              target="_blank"
              rel="noreferrer"
            >
              Open printable page
            </a>
          </div>
          <p className="muted">
            In the printable page, use your browser’s Print → Save as PDF.
          </p>
        </Dialog>
      )}
    </>
  );
}
