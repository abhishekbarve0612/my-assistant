import { useRef, useState, type FormEvent } from "react";
import type { StudyPracticeList } from "../../api/contracts";
import { newRequestId } from "../../api/client";
import type { StudyPracticeInput } from "../../api/studyCoach";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";

type Mode = "paste" | "file" | "link";

export function PracticeLists({ lists, trackName, busy, onAdd, onRemove }: {
  lists: StudyPracticeList[];
  trackName?: string;
  busy: boolean;
  onAdd: (input: StudyPracticeInput, requestId: string) => Promise<boolean>;
  onRemove: (id: string) => void;
}) {
  const [mode, setMode] = useState<Mode>("paste");
  const [pasted, setPasted] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [remove, setRemove] = useState<string | null>(null);
  const [picked, setPicked] = useState<{ listId: string; problemId: string } | null>(null);
  const disclosure = useRef<HTMLDetailsElement>(null);
  const requestId = useRef(newRequestId());
  const input = mode === "file" ? file && { file }
    : mode === "link" ? url.trim() && { url: url.trim() }
    : pasted.trim() && { text: pasted };
  const changed = () => { requestId.current = newRequestId(); };
  const chosen = lists.find(list => list.id === picked?.listId)?.problems.find(problem => problem.id === picked?.problemId);

  function pick(list: StudyPracticeList) {
    const choices = list.problems.filter(problem => list.problems.length === 1 ||
      picked?.listId !== list.id || picked.problemId !== problem.id);
    const problem = choices[Math.floor(Math.random() * choices.length)];
    if (problem) setPicked({ listId: list.id, problemId: problem.id });
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (!input || busy || !await onAdd(input, requestId.current)) return;
    form.reset();
    setPasted("");
    setFile(null);
    setUrl("");
    changed();
    if (disclosure.current) disclosure.current.open = false;
  }

  return <div className="study-practice-lists">
    {lists.map(list => <details key={list.id}>
      <summary>{list.title} · {list.problem_count} {list.problem_count === 1 ? "problem" : "problems"}</summary>
      <ul className="study-practice-list-items">
        {list.problems.map(problem => <li key={problem.id}>
          {problem.url ? <a href={problem.url} target="_blank" rel="noreferrer">{problem.title}</a> : problem.title}
          {problem.difficulty && <span> · {problem.difficulty}</span>}
          {problem.topics && <span> · {problem.topics}</span>}
        </li>)}
      </ul>
      {picked?.listId === list.id && chosen && <p role="status">
        Try {chosen.url ? <a href={chosen.url} target="_blank" rel="noreferrer">{chosen.title}</a> : chosen.title}
      </p>}
      <div className="study-actions">
        <Button disabled={!list.problems.length} onClick={() => pick(list)}>Pick a problem</Button>
        {list.url && <a href={list.url} target="_blank" rel="noreferrer">Open original list</a>}
        {remove === list.id ? <>
          <Button disabled={busy} onClick={() => { onRemove(list.id); setRemove(null); }}>Remove from coaching</Button>
          <Button disabled={busy} onClick={() => setRemove(null)}>Cancel</Button>
        </> : <Button disabled={busy} onClick={() => setRemove(list.id)}>Remove list</Button>}
      </div>
    </details>)}
    <details ref={disclosure}>
      <summary>Add practice list</summary>
      <form onSubmit={event => void save(event)}>
        <p className="study-quiet">{trackName ? `Add problems to ${trackName}.` : "Use this list in your setup discussion and carry it into your new track."}</p>
        <Field label="Add from">
          <select value={mode} disabled={busy} onChange={event => { setMode(event.target.value as Mode); changed(); }}>
            <option value="paste">Paste a list</option>
            <option value="file">Upload a file</option>
            <option value="link">Use a public link</option>
          </select>
        </Field>
        {mode === "paste" && <Field label="Problem list" hint="Paste a table or one problem name or link per line.">
          <textarea rows={7} maxLength={200_000} value={pasted} required onChange={event => { setPasted(event.target.value); changed(); }} />
        </Field>}
        {mode === "file" && <Field label="Practice list file" hint="CSV, TSV, PDF, Markdown or text, up to 2 MiB.">
          <input type="file" accept=".csv,.tsv,.pdf,.md,.txt" required
            onChange={event => { setFile(event.target.files?.[0] ?? null); changed(); }} />
        </Field>}
        {mode === "link" && <Field label="Public list URL" hint="Use a public web page, Google Sheet or file link.">
          <input type="url" value={url} required maxLength={2000} onChange={event => { setUrl(event.target.value); changed(); }} />
        </Field>}
        <Button type="submit" busy={busy} disabled={busy || !input}>Save practice list</Button>
      </form>
    </details>
  </div>;
}
