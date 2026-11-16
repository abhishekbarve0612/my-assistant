import { useEffect, useState } from "react";
import { listCommitments, type Commitment } from "../../api/letters";
import { CheckIn } from "./CheckIn";
import "./letters.css";

/** Today: steps accepted from letters that are due, each with a quick check-in. */
export function LetterCheckInsToday() {
  const [items, setItems] = useState<Commitment[]>([]);
  useEffect(() => {
    let live = true;
    listCommitments().then(r => { if (live) setItems(r.items); }).catch(() => {});
    return () => { live = false; };
  }, []);
  if (!items.length) return null;
  return <section className="today-section letter-check-ins" aria-labelledby="letter-check-ins-heading">
    <h2 id="letter-check-ins-heading">How did it go?</h2>
    <p className="muted">Steps you took on from letters. Your answer goes into the next letter.</p>
    {items.map(item => <CheckIn key={item.action_id} commitment={item} showLetter />)}
  </section>;
}
