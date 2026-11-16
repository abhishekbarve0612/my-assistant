import { useEffect, useState } from "react";
import { getCorrespondent, listCorrespondents, setCorrespondentVoice, type Correspondent, type Letter } from "../../api/letters";
import { getVoiceStatus } from "../../api/voice";
import { Link } from "../../router";
import { ReadAloud } from "./ReadAloud";
import "./letters.css";

const SIGNALS: Record<string, string> = { helped: "helped", acted: "acted on", not_that: "not that", too_harsh: "too harsh", too_soft: "too soft" };
const FALLBACK_VOICES = ["bm_george", "af_heart", "am_michael", "bf_emma", "af_bella"].map(id => ({ id, label: id }));

/** Who has written to him, how often, how their letters landed, and their letters. */
export function CorrespondentsView({ id }: { id: string | null }) {
  const [items, setItems] = useState<Correspondent[] | null>(null);
  const [one, setOne] = useState<(Correspondent & { letters_list: Letter[] }) | null>(null);
  const [voices, setVoices] = useState(FALLBACK_VOICES);
  const [error, setError] = useState("");
  useEffect(() => {
    listCorrespondents().then(r => setItems(r.items)).catch(() => setError("Couldn't load your correspondents."));
    getVoiceStatus().then(s => { if (s.server.voices.length) setVoices(s.server.voices); }).catch(() => {});
  }, []);
  useEffect(() => {
    setOne(null);
    if (id) getCorrespondent(id).then(setOne).catch(() => setError("That correspondent was not found."));
  }, [id]);
  const changeVoice = (c: Correspondent, voice: string) => {
    setError("");
    setCorrespondentVoice(c.id, voice || null).then(updated => {
      setItems(old => old?.map(x => x.id === updated.id ? updated : x) ?? null);
      setOne(old => old && old.id === updated.id ? { ...old, ...updated } : old);
    }).catch(() => setError("Couldn't change the voice."));
  };
  const card = (c: Correspondent, detail = false) => <article key={c.id} className="correspondent">
    <h2>{detail ? c.signature : <Link to={`/letters/correspondents/${encodeURIComponent(c.id)}`}>{c.signature}</Link>}{c.state === "resting" && <small className="muted"> · resting</small>}</h2>
    <p>{c.style}</p>
    {c.notices && <p className="muted">Notices: {c.notices}</p>}
    <p className="muted">{c.letters} {c.letters === 1 ? "letter" : "letters"} · last wrote {new Date(c.last_used_at).toLocaleDateString()}
      {Object.entries(c.signals).filter(([, n]) => n > 0).map(([k, n]) => ` · ${SIGNALS[k] ?? k} ${n}`).join("")}</p>
    <div className="correspondent-voice">
      <label>Voice<select value={c.voice ?? ""} onChange={e => changeVoice(c, e.target.value)}>
        <option value="">Your default voice</option>
        {voices.map(v => <option key={v.id} value={v.id}>{v.label}</option>)}
      </select></label>
      <ReadAloud text={`This is how ${c.signature} sounds when reading a letter to you.`} voice={c.voice} label="Hear it" />
    </div>
  </article>;
  return <section className="letter-page correspondents-page">
    <div className="letters-heading"><Link to={id ? "/letters/correspondents" : "/inbox"}>← {id ? "All correspondents" : "Inbox"}</Link></div>
    <h1>{id ? "Correspondent" : "Who writes to you"}</h1>
    {error && <p role="alert">{error}</p>}
    {id ? one && <>{card(one, true)}<h2>Their letters</h2>
      {one.letters_list.length ? one.letters_list.map(l => <Link key={l.id} className="letter-row" to={`/letters/${l.id}`}><div><h3>{l.subject}</h3><small>{new Date(l.last_message_at).toLocaleDateString()}</small><p>{l.excerpt}</p></div></Link>) : <p className="muted">No letters yet.</p>}</>
      : items === null ? !error && <p role="status">Loading…</p>
      : items.length ? items.map(c => card(c)) : <p className="muted">Nobody has written yet. Send a letter from Write and whoever answers will appear here.</p>}
  </section>;
}
