import { useEffect, useState } from "react";
import { getReadiness } from "../../api/client";
import type { Readiness } from "../../api/contracts";
import { Link, paths } from "../../router";
import { ReadinessCard } from "../interview/ReadinessPanel";

/** A read-only look at interview readiness, for a glance on the phone. Hidden until there is any. */
export function ReadinessTodayCard() {
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  useEffect(() => {
    let live = true;
    getReadiness().then((found) => { if (live) setReadiness(found); }).catch(() => { /* Today works without it. */ });
    return () => { live = false; };
  }, []);
  if (!readiness?.items.length) return null;
  return <section className="today-section readiness-today" aria-labelledby="readiness-today-heading">
    <div className="card-head">
      <h2 id="readiness-today-heading">Interview readiness</h2>
      <Link to={paths.interview}>Open</Link>
    </div>
    <div className="readiness-grid">{readiness.items.map((item) => <ReadinessCard key={item.kind} item={item} compact />)}</div>
  </section>;
}
