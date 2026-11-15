import { useEffect, useState } from "react";
import type { NotebookDocument } from "../../api/notebooksTypes";
import { Button } from "../../ui/Button";
import { blockId } from "./document";
import { listSources, addSource } from "../../api/client";
import type { Source } from "../../api/contracts";
export function NotebookSources({
  document,
  onChange,
  workspaceId,
}: {
  document: NotebookDocument;
  workspaceId: string;
  onChange: (d: NotebookDocument) => void;
}) {
  const [label, setLabel] = useState(""),
    [url, setUrl] = useState(""),
    [quote, setQuote] = useState(""),
    [sources, setSources] = useState<Source[]>([]),
    [error, setError] = useState<string | null>(null);
  useEffect(() => {
    void listSources(workspaceId)
      .then(setSources)
      .catch(() => {});
  }, [workspaceId]);
  return (
    <section>
      <h3>Sources</h3>
      {error && <p role="alert">{error}</p>}
      <label>
        Attach existing material
        <select
          value=""
          onChange={(e) => {
            const s = sources.find((x) => x.id === e.target.value);
            if (s)
              onChange({
                ...document,
                sources: [
                  ...document.sources,
                  {
                    id: blockId(),
                    label: s.name,
                    source_id: s.id,
                    revision: s.revision,
                  },
                ],
              });
          }}
        >
          <option value="">Choose saved source…</option>
          {sources.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Source quotation
        <textarea
          rows={4}
          value={quote}
          onChange={(e) => setQuote(e.target.value)}
          style={{ resize: "none" }}
        />
      </label>
      <Button
        type="button"
        disabled={!quote.trim()}
        onClick={() => {
          const requestId = crypto.randomUUID();
          void addSource(
            workspaceId,
            { text: quote, name: label || "Notebook quotation" },
            requestId,
          )
            .then((r) => {
              onChange({
                ...document,
                sources: [
                  ...document.sources,
                  {
                    id: blockId(),
                    label: label || "Notebook quotation",
                    source_id: r.source_id,
                    revision: r.revision,
                  },
                ],
              });
              setQuote("");
            })
            .catch((e) => setError(e.message));
        }}
      >
        Attach quotation as source
      </Button>
      {document.sources.map((s, i) => (
        <div key={s.id ?? i} className="nb-source">
          <strong>{s.label}</strong>
          {s.url && (
            <a href={s.url} target="_blank" rel="noreferrer">
              Open reference
            </a>
          )}
          <small>
            {s.source_id
              ? "Attached source"
              : "Reference only · not read by the assistant"}
          </small>
          <Button
            type="button"
            variant="outline"
            onClick={() =>
              onChange({
                ...document,
                sources: document.sources.filter((_, j) => j !== i),
              })
            }
          >
            Remove reference
          </Button>
        </div>
      ))}
      <label>
        Source name
        <input value={label} onChange={(e) => setLabel(e.target.value)} />
      </label>
      <label>
        Link (optional)
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          type="url"
        />
      </label>
      <Button
        type="button"
        disabled={!label.trim() || (!!url && !/^https?:\/\//.test(url))}
        onClick={() => {
          onChange({
            ...document,
            sources: [
              ...document.sources,
              { id: blockId(), label: label.trim(), ...(url ? { url } : {}) },
            ],
          });
          setLabel("");
          setUrl("");
        }}
      >
        Add reference
      </Button>
    </section>
  );
}
