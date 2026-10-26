import { useEffect, useState } from "react";
import { ApiError, getReadiness } from "../../api/client";
import type { Readiness } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Notice } from "../../ui/Notice";
import { ReadinessCard } from "../interview/ReadinessPanel";

/** A read-only look at interview readiness, for a glance on the phone. Hidden until there is any. */
export function ReadinessTodayCard() {
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    setError(null);
    let live = true;
    getReadiness().then((found) => { if (live) setReadiness(found); }).catch((failure) => { if (live) setError(failure instanceof ApiError ? failure.message : "Couldn’t check interview readiness. Your other work is still available."); });
    return () => { live = false; };
  }, [version]);
  if (!readiness?.items.length && !error) return null;
  return <section className="today-section readiness-today" aria-labelledby="readiness-today-heading">
    <div className="card-head">
      <h2 id="readiness-today-heading">Interview readiness</h2>
      <Link to={paths.interview}>Open</Link>
    </div>
    <Notice notice={error ? { message: error, action: { label: "Retry interview readiness", run: () => setVersion(v => v + 1) } } : null} />
    {!!readiness?.items.length && <details><summary>Readiness across {readiness.items.length} practice {readiness.items.length === 1 ? "area" : "areas"}</summary>
      {readiness.note && <p className="muted">{readiness.note}</p>}
      <div className="readiness-grid">{readiness.items.map((item) => <ReadinessCard key={item.kind} item={item} compact />)}</div>
    </details>}
  </section>;
}
