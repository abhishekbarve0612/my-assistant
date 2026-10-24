import type { DsaProblem } from "../../api/dsa";

export const ORIGIN = { leetcode: "LeetCode", capture: "Captured from Chrome", paste: "Pasted", memory: "From memory" };
export function leetcodeUrl(value: string | null): string | null {
  try { const url = new URL(value ?? ""); return url.protocol === "https:" && url.hostname === "leetcode.com" ? url.href : null; } catch { return null; }
}

/** Only non-spoiler fields are mounted while a problem is being solved. */
export function ProblemDetails({ problem, ended = false }: { problem: DsaProblem; ended?: boolean }) {
  const url = leetcodeUrl(problem.url);
  const budget = problem.budget;
  return <div className="dsa-problem">
    <p className="muted">{ORIGIN[problem.origin]}{problem.difficulty ? ` · ${problem.difficulty}` : ""}{url && <> · <a href={url} target="_blank" rel="noreferrer">Open on LeetCode</a></>}</p>
    {problem.origin === "memory" && <p className="dsa-caution">From memory; check the exact statement and constraints on your screen.</p>}
    <p className="dsa-statement">{problem.statement}</p>
    {problem.examples.map((example, i) => <section key={i} className="dsa-example"><h4>Example {i + 1}</h4><dl><dt>Input</dt><dd><pre>{example.input}</pre></dd><dt>Output</dt><dd><pre>{example.output}</pre></dd></dl>{example.explanation && <p>{example.explanation}</p>}</section>)}
    <section><h4>Constraints</h4>{problem.constraints.length ? <ul>{problem.constraints.map((line, i) => <li key={i}><code>{line}</code></li>)}</ul> : <p className="muted">No constraints recorded. Read them from the problem before choosing an approach.</p>}</section>
    {budget.size && budget.fits && <p className="dsa-budget">n ≤ {budget.size.label}: aim for {budget.fits} or faster.{budget.too_slow && <> {budget.too_slow} is about {budget.too_slow_steps} steps.</>} <small>Estimate from the constraints; actual runtime varies.</small></p>}
    {!!budget.notes.length && <ul className="muted">{budget.notes.map((note, i) => <li key={i}>{note}</li>)}</ul>}
    {!!budget.assumed.length && <p className="muted">Copied-text assumptions: {budget.assumed.join("; ")}</p>}
    {ended && <section><h4>Patterns and hints</h4><p>{problem.tags.join(" · ") || "No pattern tags recorded."}</p>{budget.usually && <p>{budget.usually}</p>}{!!problem.hints.length && <ul>{problem.hints.map((hint, i) => <li key={i}>{hint}</li>)}</ul>}
      {!!problem.similar.length && <><h4>Similar problems</h4><ul>{problem.similar.map((p) => <li key={p.slug}><a href={`https://leetcode.com/problems/${encodeURIComponent(p.slug)}/`} target="_blank" rel="noreferrer">{p.title}</a> · {p.difficulty}</li>)}</ul></>}
    </section>}
  </div>;
}
