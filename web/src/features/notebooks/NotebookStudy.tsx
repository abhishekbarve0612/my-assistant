import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import {
  estimateNotebookStudyGuide,
  listNotebookStudyGuides,
  makeNotebookRecallQuestions,
  makeNotebookStudyGuide,
  type NotebookStudyGuide,
  type StudyGuideEstimate,
} from "../../api/notebooks";
import type { PageState } from "../../api/notebooksTypes";
import { Button } from "../../ui/Button";

const message = (e: unknown, fallback: string) =>
  e instanceof ApiError ? e.message : fallback;

const guideStatus = (g: NotebookStudyGuide) =>
  g.guide
    ? null
    : g.skipped
      ? "Stopped before writing."
      : g.state === "failed"
        ? "Couldn't write it. Try again later."
        : g.state === "unavailable"
          ? "No longer available."
          : "Writing the guide…";

/**
 * Turn the saved page into study material. Both actions are explicit, run on the saved
 * version only, and show their reach (and cost, for a guide) before any model call.
 */
export function NotebookStudy({
  pageId,
  flush,
}: {
  pageId: string;
  flush: () => Promise<PageState | null>;
}) {
  const [guides, setGuides] = useState<NotebookStudyGuide[]>([]),
    [estimate, setEstimate] = useState<StudyGuideEstimate | null>(null),
    [pending, setPending] = useState<{ revision: string; requestId: string } | null>(null),
    [length, setLength] = useState<"short" | "standard" | "deep">("standard"),
    [focus, setFocus] = useState(""),
    [busy, setBusy] = useState<"estimate" | "guide" | "recall" | null>(null),
    [status, setStatus] = useState<string | null>(null);

  const refresh = () =>
    listNotebookStudyGuides(pageId)
      .then((r) => setGuides(r.items))
      .catch(() => {});
  useEffect(() => {
    void refresh();
  }, [pageId]);
  const writing = guides.some((g) => !g.guide && (g.state === "queued" || g.state === "running"));
  useEffect(() => {
    if (!writing) return;
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => window.clearInterval(timer);
  }, [writing, pageId]);

  const saved = async () => {
    const state = await flush();
    if (!state?.note_revision) throw new Error("Save the page first.");
    return state.note_revision;
  };

  const prepareGuide = async () => {
    setBusy("estimate");
    setStatus(null);
    try {
      const revision = await saved();
      const requestId = crypto.randomUUID();
      setEstimate(
        await estimateNotebookStudyGuide(pageId, {
          note_revision: revision,
          request_id: requestId,
        }),
      );
      setPending({ revision, requestId });
    } catch (e) {
      setStatus(message(e, e instanceof Error ? e.message : "Couldn't check the page."));
    } finally {
      setBusy(null);
    }
  };

  const makeGuide = async () => {
    if (!pending) return;
    setBusy("guide");
    try {
      await makeNotebookStudyGuide(pageId, {
        note_revision: pending.revision,
        request_id: pending.requestId,
        length,
        focus,
      });
      setEstimate(null);
      setPending(null);
      setStatus("Writing a study guide from this page. It opens in your Library when done.");
      await refresh();
    } catch (e) {
      setStatus(message(e, "Couldn't start the guide."));
    } finally {
      setBusy(null);
    }
  };

  const recall = async () => {
    setBusy("recall");
    setStatus(null);
    try {
      const revision = await saved();
      await makeNotebookRecallQuestions(pageId, {
        note_revision: revision,
        request_id: crypto.randomUUID(),
      });
      setStatus("Writing recall questions. They'll wait on Practice for your OK.");
    } catch (e) {
      setStatus(message(e, e instanceof Error ? e.message : "Couldn't ask for questions."));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="nb-study" aria-label="Study from this page">
      <h2>Study from this page</h2>
      <p className="muted">
        Uses the saved version. Your page stays as you wrote it.
      </p>

      <div className="nb-study-action">
        <h3>Recall questions</h3>
        <p className="muted">3–5 questions from this page, added only after your OK.</p>
        <Button
          type="button"
          variant="outline"
          busy={busy === "recall"}
          disabled={busy !== null}
          onClick={() => void recall()}
        >
          Make recall questions
        </Button>
      </div>

      <div className="nb-study-action">
        <h3>Study guide</h3>
        <p className="muted">
          A separate guide built from your page and its attached sources. Where they
          disagree, the guide says so.
        </p>
        {!estimate ? (
          <Button
            type="button"
            variant="outline"
            busy={busy === "estimate"}
            disabled={busy !== null}
            onClick={() => void prepareGuide()}
          >
            Make a study guide…
          </Button>
        ) : (
          <div className="nb-study-confirm">
            <p>
              Reads {estimate.characters.toLocaleString()} characters
              {estimate.attached_sources
                ? ` from this page and ${estimate.attached_sources} attached source${estimate.attached_sources === 1 ? "" : "s"}`
                : " from this page"}
              , in {estimate.calls} call{estimate.calls === 1 ? "" : "s"} ({estimate.shape}).
            </p>
            {estimate.unavailable_sources.length > 0 && (
              <p className="nb-warning">
                Not available, left out: {estimate.unavailable_sources.join(", ")}.
              </p>
            )}
            <p>
              {!estimate.live
                ? "No live model is set up, so the guide can't be written yet."
                : estimate.upper_bound_usd === null
                  ? `Model: ${estimate.models.join(", ")}. Cost can't be priced in advance.`
                  : `At most about US$${estimate.upper_bound_usd.toFixed(2)} (${estimate.models.join(", ")}).`}
            </p>
            <label>
              Length
              <select
                value={length}
                onChange={(e) => setLength(e.target.value as typeof length)}
              >
                <option value="short">Short</option>
                <option value="standard">Standard</option>
                <option value="deep">Deep</option>
              </select>
            </label>
            <label>
              Focus (optional)
              <input
                value={focus}
                maxLength={300}
                onChange={(e) => setFocus(e.target.value)}
                placeholder="e.g. interview answers"
              />
            </label>
            <div className="card-actions">
              <Button
                type="button"
                variant="primary"
                busy={busy === "guide"}
                disabled={busy !== null || !estimate.live}
                onClick={() => void makeGuide()}
              >
                Write the guide
              </Button>
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  setEstimate(null);
                  setPending(null);
                }}
              >
                Cancel
              </Button>
            </div>
          </div>
        )}
      </div>

      {status && <p role="status">{status}</p>}

      {guides.length > 0 && (
        <div className="nb-study-action">
          <h3>Guides from this page</h3>
          <ul className="nb-study-guides">
            {guides.map((g) => (
              <li key={g.job_id}>
                {g.guide ? (
                  <a href={`/library/notes/${encodeURIComponent(g.guide.note_id)}`}>
                    {g.guide.title}
                  </a>
                ) : (
                  <span className="muted">{guideStatus(g)}</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
