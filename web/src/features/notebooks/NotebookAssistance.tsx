import { useEffect, useState } from "react";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { useStoredDraft } from "../../drafts";
import { cancelGuideJob } from "../../api/materialWorkflows";
import {
  estimateNotebookAssistance,
  requestNotebookAssistance,
  listNotebookAssistance,
  decideNotebookSuggestion,
  type NotebookSuggestion,
} from "../../api/notebooks";
import type { PageState, SelectionTarget } from "../../api/notebooksTypes";
export function NotebookAssistance({
  pageId,
  selection,
  flush,
  onAccepted,
  localGeneration,
}: {
  pageId: string;
  selection: SelectionTarget | null;
  flush: () => Promise<PageState | null>;
  onAccepted: (p: PageState, generation: number) => number;
  localGeneration: number;
}) {
  const pending = useStoredDraft<{
    body: Record<string, unknown>;
    pageId: string;
  } | null>(
    `notebook-assistance-pending:${pageId}`,
    null,
    (v): v is { body: Record<string, unknown>; pageId: string } | null =>
      v === null ||
      (!!v && typeof v === "object" && "body" in v && "pageId" in v),
  );
  const [items, setItems] = useState<NotebookSuggestion[]>([]),
    [action, setAction] = useState("clean"),
    [scope, setScope] = useState("selection"),
    [instruction, setInstruction] = useState(""),
    [error, setError] = useState<string | null>(null),
    [busy, setBusy] = useState(false),
    [estimate, setEstimate] = useState<{
      upper_bound_usd: number | null;
      live: boolean;
      model: string | null;
      characters: number;
    } | null>(null),
    [generation, setGeneration] = useState(localGeneration);
  useEffect(
    () => setEstimate(null),
    [localGeneration, action, scope, instruction, selection?.quote],
  );
  const refresh = () =>
    listNotebookAssistance(pageId)
      .then((x) => setItems(x.items))
      .catch(() => {});
  useEffect(() => {
    void refresh();
    const id = setInterval(() => void refresh(), 3000);
    return () => clearInterval(id);
  }, [pageId]);
  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const state = await flush();
      if (!state) throw new Error("Write and save a passage first.");
      const body = pending.value?.body ?? {
        action,
        scope,
        selection: scope === "selection" ? selection : null,
        instruction,
        note_revision: state.note_revision,
        document_hash: state.document_hash,
        request_id: crypto.randomUUID(),
      };
      if (!pending.value) {
        const quote = await estimateNotebookAssistance(pageId, body);
        if (!estimate) {
          setEstimate(quote);
          return;
        }
      }
      pending.setValue({ body, pageId });
      setEstimate(null);
      await requestNotebookAssistance(pageId, body);
      pending.clear();
      setGeneration(localGeneration);
      await refresh();
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Could not request assistance.",
      );
    } finally {
      setBusy(false);
    }
  };
  const decide = async (
    item: NotebookSuggestion,
    ids: string[],
    decision: "accept" | "dismiss",
  ) => {
    setBusy(true);
    const submittedGeneration = localGeneration;
    try {
      const state = await flush();
      if (!state) throw new Error("Save this page first.");
      const r = await decideNotebookSuggestion(item.id, {
        action: decision,
        patch_ids: ids,
        expected_result_revision: item.revision,
        base_draft_revision: state.draft_revision,
        expected_note_revision: state.note_revision,
        document_hash: state.document_hash,
        request_id: crypto.randomUUID(),
      });
      setGeneration(onAccepted(r.page, submittedGeneration));
      await refresh();
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "This suggestion could not be applied.",
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <section>
      <h3>Writing assistant</h3>
      <p className="muted">Review changes before they enter your notes.</p>
      <label>
        Action
        <select
          value={action}
          onChange={(e) => {
            setAction(e.target.value);
            setEstimate(null);
          }}
        >
          <option value="clean">Clean up</option>
          <option value="organize">Organize</option>
          <option value="check">Check against source</option>
          <option value="expand">Expand with an example</option>
        </select>
      </label>
      <label>
        Scope
        <select
          value={scope}
          onChange={(e) => {
            setScope(e.target.value);
            setEstimate(null);
          }}
        >
          <option value="selection">Selected passage</option>
          <option value="page">Whole page</option>
        </select>
      </label>
      <label>
        Instruction (optional)
        <textarea
          rows={3}
          maxLength={1000}
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          style={{ resize: "none" }}
        />
      </label>
      <Button
        type="button"
        busy={busy}
        disabled={scope === "selection" && !selection}
        onClick={() => void start()}
      >
        {pending.value
          ? "Recover same request"
          : estimate
            ? "Run this review"
            : "Review scope and cost"}
      </Button>
      {estimate && (
        <p role="status">
          {estimate.live
            ? `Model: ${estimate.model}. Estimated upper bound: ${estimate.upper_bound_usd === null ? "unavailable; existing spending limits still apply" : `$${estimate.upper_bound_usd.toFixed(4)}`}.`
            : "Demo mode: no model will review or correct your writing."}{" "}
          Scope: {estimate.characters} characters. Sources use bounded excerpts.
        </p>
      )}
      {error && <Notice notice={{ message: error }} />}
      {items.map((item) => (
        <article key={item.id} className="nb-assistance-result">
          <h4>{item.action === "clean" ? "Clean up" : item.action}</h4>
          {!item.result ? (
            <>
              <p role="status">
                {item.job?.state === "failed"
                  ? "This request failed. Your writing is unchanged."
                  : item.job?.state === "needs_reconciliation"
                    ? "The provider response is uncertain. This request will not be resent automatically."
                    : "Preparing suggestions…"}
              </p>
              {item.job && ["queued", "running"].includes(item.job.state) && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() =>
                    void cancelGuideJob(item.id, crypto.randomUUID()).then(() =>
                      refresh(),
                    )
                  }
                >
                  Cancel request
                </Button>
              )}
            </>
          ) : (
            <>
              <p>{item.result.summary}</p>
              <small>{item.result.coverage}</small>
              {item.result.patches.filter(
                (p) =>
                  !item.accepted_ids.includes(p.id) &&
                  !item.dismissed_ids.includes(p.id),
              ).length > 1 && (
                <Button
                  type="button"
                  disabled={
                    busy || item.stale || localGeneration !== generation
                  }
                  onClick={() =>
                    void decide(
                      item,
                      item
                        .result!.patches.filter(
                          (p) =>
                            !item.accepted_ids.includes(p.id) &&
                            !item.dismissed_ids.includes(p.id),
                        )
                        .map((p) => p.id),
                      "accept",
                    )
                  }
                >
                  Accept all valid changes
                </Button>
              )}
              {(item.stale || localGeneration !== generation) && (
                <p className="nb-warning">
                  Your writing changed. Copy these suggestions or request a
                  fresh review.
                </p>
              )}
              {item.result.patches.map((p) => (
                <div key={p.id} className="nb-suggestion">
                  <blockquote>{p.quote || "(Insert)"}</blockquote>
                  <p className="nb-suggested-text">
                    {p.replacement || "(Remove this passage)"}
                  </p>
                  <p>{p.explanation}</p>
                  {p.block_type && p.block_type !== "keep" && (
                    <p>Format as {p.block_type}.</p>
                  )}
                  {p.after_block_id && (
                    <p>Move this block after the referenced passage.</p>
                  )}
                  {p.code_change && <strong>Changes code</strong>}
                  {item.accepted_ids.includes(p.id) ? (
                    <p>Accepted</p>
                  ) : item.dismissed_ids.includes(p.id) ? (
                    <p>Dismissed</p>
                  ) : (
                    <div className="card-actions">
                      <Button
                        type="button"
                        disabled={
                          busy || item.stale || localGeneration !== generation
                        }
                        onClick={() => void decide(item, [p.id], "accept")}
                      >
                        Accept change
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busy}
                        onClick={() => void decide(item, [p.id], "dismiss")}
                      >
                        Dismiss
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </>
          )}
        </article>
      ))}
    </section>
  );
}
