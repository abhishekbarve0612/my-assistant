import { useCallback, useEffect, useRef, useState } from "react";
import { getDebrief, listDebriefs, type Debrief, type DebriefSummary } from "../../api/debrief";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Loading, Notice } from "../../ui/Notice";
import { DebriefCard } from "./DebriefCard";
export function DebriefHistory() {
  const [items, setItems] = useState<DebriefSummary[] | null>(null); const [error, setError] = useState(false);
  const [selected, setSelected] = useState<string | null>(null); const [record, setRecord] = useState<Debrief | null>(null); const [detailError, setDetailError] = useState(false);
  const reader = useRef<AbortController | null>(null);
  const load = useCallback(async (signal?: AbortSignal) => {
    setError(false);
    try { const d = await listDebriefs(signal); if (!signal?.aborted) setItems(d); }
    catch { if (!signal?.aborted) setError(true); }
  }, []);
  useEffect(() => { const controller = new AbortController(); void load(controller.signal); return () => { controller.abort(); reader.current?.abort(); }; }, [load]);
  const open = async (id: string) => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setSelected(id); setRecord(null); setDetailError(false);
    try { const d = await getDebrief(id, controller.signal); if (!controller.signal.aborted) setRecord(d); }
    catch { if (!controller.signal.aborted) setDetailError(true); }
  };
  return <section className="settings-section debrief-history" aria-labelledby="debrief-history-heading">
    <h2 id="debrief-history-heading">Daily debriefs</h2><p className="section-intro">Past readings of your practice, with the records behind each line. The latest 30 debriefs.</p>
    {error ? <Notice notice={{ message: "Couldn't load past debriefs.", action: { label: "Retry debrief history", run: () => void load() } }} /> : items === null ? <Loading label="Loading debrief history…" /> : !items.length ? <p className="muted">No daily debriefs yet.</p> : <ul className="plain-list">{items.map((d) => <li key={d.id}><Button className="debrief-history-button" onClick={() => void open(d.id)}>{d.local_date} · {d.origin === "owner" ? "Today so far" : "Yesterday, looked over"}<small>{d.first_line || `${d.noticed} findings`}{d.state === "dismissed" ? " · Dismissed" : ""}</small></Button></li>)}</ul>}
    {selected && <Dialog title={`Daily debrief · ${record?.local_date ?? "Loading"}`} sheet onClose={() => { reader.current?.abort(); setSelected(null); }}>
      {detailError ? <Notice notice={{ message: "Couldn't read that debrief.", action: { label: "Retry this debrief", run: () => void open(selected) } }} /> : record ? <DebriefCard key={record.id} record={record} onChange={setRecord} historical /> : <Loading />}
    </Dialog>}
  </section>;
}
