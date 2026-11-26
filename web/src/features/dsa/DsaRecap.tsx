import { useEffect, useState } from "react";
import { listRecall } from "../../api/client";
import type { RecallItem } from "../../api/contracts";
import type { DsaSession } from "../../api/dsa";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { RecallCard } from "../today/RecallCard";
import { VERDICT } from "./DsaLog";
import type { DsaController } from "./useDsaSession";

const MARK = { good: "Good", shaky: "Shaky", wrong: "Wrong", not_reached: "Not assessed" };
const ASPECTS = ["solution", "reasoning", "explanation"] as const;

export function DsaRecap({ session, control }: { session: DsaSession; control: DsaController }) {
  const recap = session.recap;
  const statementHelp = session.events.filter((event) => event.kind === "hint" &&
    (event.data.statement_action === "scope_check" || event.data.statement_action === "clarification"));
  return <section className="dsa-recap" aria-labelledby={`dsa-recap-${session.id}`}>
    <h3 id={`dsa-recap-${session.id}`}>Practice recap</h3>
    {session.recap_state === "pending" && <p role="status">Preparing recap. Recorded work remains available below. Use Refresh practice to check again.</p>}
    {["no_model", "rejected", "none"].includes(session.recap_state) && <div><p className="muted">{session.recap_state === "rejected" ? "The generated recap did not pass its checks." : "A generated recap isn't available."} Recorded facts are still kept.</p><p className="muted">Preparing a recap uses the configured model and spending limits.</p><Button variant="outline" disabled={control.locked} busy={control.busy === "recap"} onClick={() => void control.write("recap", {})}>Prepare recap</Button></div>}
    {recap && <>
      <p className="muted">{recap.marks_from === "events" ? "Recorded checks" : "Model recap · quotes from your work"}</p>
      {recap.summary && <p>{recap.summary}</p>}
      <div className="dsa-marks">{ASPECTS.map((key) => { const mark = recap.marks[key]; return <article key={key} className="dsa-mark"><h4>{key[0].toUpperCase() + key.slice(1)}</h4><strong>{MARK[mark.verdict]}</strong>{mark.note && <p>{mark.note}</p>}{mark.quote && <blockquote>{mark.quote}</blockquote>}</article>; })}</div>
      {recap.facts.verdict && <p>Self-reported LeetCode verdict: {VERDICT[recap.facts.verdict]}</p>}
      <p className="muted">Hints recorded: {recap.facts.help.hints} · Flags recorded: {recap.facts.help.flags}{recap.facts.minutes !== null ? ` · ${recap.facts.minutes} minutes` : ""}</p>
      {!!Object.keys(recap.facts.help.strongest).length && <p>Strongest help: {Object.entries(recap.facts.help.strongest).map(([ladder, rung]) => `${ladder.replaceAll("_", " ")}: ${rung.replaceAll("_", " ")}`).join("; ")}</p>}
      {!!recap.found_alone.length && <section><h4>Found independently</h4><ul>{recap.found_alone.map((text, i) => <li key={i}>{text}</li>)}</ul></section>}
      {!!recap.needed_help.length && <section><h4>Where help was used</h4><ul>{recap.needed_help.map((text, i) => <li key={i}>{text}</li>)}</ul></section>}
      {recap.next_time && <section><h4>Next time</h4><p>{recap.next_time}</p></section>}
      {!!recap.recall_ids.length && <RecapRecall session={session} />}
    </>}
    {!!statementHelp.length && <section><h4>Problem statement</h4><ul>{statementHelp.map((event) => <li key={event.id}><strong>{event.data.statement_action === "scope_check" ? "Requirement check" : "Clarification"}</strong> · {event.detail}</li>)}</ul></section>}
    {session.interview_marks && <section><h4>Interview rubric scores</h4><p className="muted">Practice scores on a 1–4 rubric, separate from the recap marks.</p>{ASPECTS.map((key) => { const mark = session.interview_marks?.[key]; return mark ? <article className="dsa-mark" key={key}><strong>{key[0].toUpperCase() + key.slice(1)} · {mark.score}/4</strong>{mark.scores.map((score, i) => <div key={i}><p>{score.dimension}: {score.score}/4 · {score.note}</p>{score.quote && <blockquote>{score.quote}</blockquote>}</div>)}</article> : null; })}</section>}
    {!!session.flags.length && <section><h4>Interview timeline</h4><ol>{session.flags.map((flag, i) => <li key={i}><strong>{flag.category === "good_move" ? "Good move" : flag.category.replaceAll("_", " ")}</strong> · {flag.note}</li>)}</ol></section>}
    {session.brief ? <details className="dsa-disclosure"><summary>Answer key · revealed after practice</summary><div className="dsa-problem"><p>{session.brief.restatement}</p><h4>Key points</h4><ul>{session.brief.key_points.map((point) => <li key={point.id}>{point.text}</li>)}</ul><h4>Brute force</h4><p>{session.brief.brute_force.idea} · {session.brief.brute_force.time} time, {session.brief.brute_force.space} space.</p>
      <h4>Better approaches</h4>{session.brief.approaches.map((approach, i) => <section key={i}><strong>{approach.name}</strong><p>{approach.idea}</p><p>{approach.insight}</p><p>{approach.time} time · {approach.space} space</p></section>)}<p>{session.brief.complexity_reasoning}</p><p>Pattern: {session.brief.pattern}</p>
      {!!session.brief.edge_cases.length && <><h4>Edge cases</h4><ul>{session.brief.edge_cases.map((c, i) => <li key={i}><code>{c.input}</code> · {c.why}</li>)}</ul></>}
      {!!session.brief.pitfalls.length && <><h4>Common mistakes</h4><ul>{session.brief.pitfalls.map((p, i) => <li key={i}>{p}</li>)}</ul></>}
    </div></details> : <div><p className="muted">{session.brief_state === "pending" ? "The answer key is still being prepared." : "No answer key is available for this problem."}</p>{["no_model", "rejected"].includes(session.brief_state) && <><p className="muted">Preparing it uses the configured model and spending limits.</p><Button variant="outline" disabled={control.locked} busy={control.busy === "brief"} onClick={() => void control.write("brief", {})}>Prepare answer key</Button></>}</div>}
  </section>;
}

function RecapRecall({ session }: { session: DsaSession }) {
  const [items, setItems] = useState<RecallItem[]>([]); const [error, setError] = useState(false); const [retry, setRetry] = useState(0);
  const ids = session.recap!.recall_ids.join(",");
  useEffect(() => {
    let live = true;
    listRecall(session.workspace_id).then((found) => { if (live) { setItems(found.filter((i) => session.recap!.recall_ids.includes(i.id))); setError(false); } }, () => { if (live) setError(true); });
    return () => { live = false; };
  }, [session.workspace_id, ids, retry]);
  return <section><h4>Questions from this practice</h4>{error && <Notice notice={{ message: "Couldn't load the proposed recall questions.", action: { label: "Retry questions", run: () => setRetry((n) => n + 1) } }} />}{items.map((item) => <RecallCard key={item.id} item={item} />)}</section>;
}
