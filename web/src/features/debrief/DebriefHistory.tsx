import { useCallback, useEffect, useRef, useState } from "react";
import { getDebrief, getDebriefHistoryPage, type Debrief, type DebriefSummary } from "../../api/debrief";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Loading, Notice } from "../../ui/Notice";
import { DebriefCard } from "./DebriefCard";
export function DebriefHistory() {
  const [items, setItems] = useState<DebriefSummary[] | null>(null); const [error, setError] = useState(false);
  const [selected, setSelected] = useState<string | null>(null); const [record, setRecord] = useState<Debrief | null>(null); const [detailError, setDetailError] = useState(false);
  const reader = useRef<AbortController | null>(null);
  const listReader = useRef<AbortController | null>(null);
  const [next, setNext] = useState<string | null | undefined>(undefined);
  const [busy, setBusy] = useState(false); const [failedCursor, setFailedCursor] = useState<string | undefined>();
  const load = useCallback(async (before?: string) => {
    if (listReader.current) return;
    const controller = new AbortController(); listReader.current = controller;
    setBusy(true); setError(false); setFailedCursor(before);
    try {
      const page = await getDebriefHistoryPage(before, controller.signal);
      if (!controller.signal.aborted) { setItems(previous => before ? Array.from(new Map([...(previous ?? []), ...page.items].map(item => [item.id,item])).values()) : page.items); setNext(page.next_before); }
    } catch { if (!controller.signal.aborted) setError(true); }
    finally { if (listReader.current === controller) { listReader.current = null; if (!controller.signal.aborted) setBusy(false); } }
  }, []);
  useEffect(() => { void load(); return () => { listReader.current?.abort(); listReader.current = null; reader.current?.abort(); }; }, [load]);
  const open = async (id: string) => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setSelected(id); setRecord(null); setDetailError(false);
    try { const d = await getDebrief(id, controller.signal); if (!controller.signal.aborted) setRecord(d); }
    catch { if (!controller.signal.aborted) setDetailError(true); }
  };
  return <section className="settings-section debrief-history" aria-labelledby="debrief-history-heading">
    <h2 id="debrief-history-heading">Daily debriefs</h2><p className="section-intro">Past readings of your practice, with the records behind each line. Older pages load only when you ask.</p>
    <Notice notice={error ? {message: "Couldn't load past debriefs. Previously loaded records are still available.", action:{label:"Retry debrief history",run:()=>void load(failedCursor)}} : null} />
    {items === null && !error && <Loading label="Loading debrief history…" />}
    {items?.length === 0 && !error && <p className="muted">No daily debriefs yet.</p>}
    {!!items?.length && <><ul className="plain-list">{items.map(d => <li key={d.id}><Button className="debrief-history-button" onClick={()=>void open(d.id)}>{d.local_date} · {d.origin === "owner" ? "Today so far" : "Yesterday, looked over"}<small>{d.first_line || `${d.noticed} findings`}{d.state === "dismissed" ? " · Dismissed" : ""}</small></Button></li>)}</ul><p className="muted">{items.length} debriefs loaded.</p></>}
    {next && <Button busy={busy} onClick={()=>void load(next)}>Load older debriefs</Button>}
    {items !== null && next === undefined && <p className="muted">This server returned a bounded history without an older-page cursor.</p>}
    {selected && <Dialog title={`Daily debrief · ${record?.local_date ?? "Loading"}`} sheet onClose={() => { reader.current?.abort(); setSelected(null); }}>
      {detailError ? <Notice notice={{ message: "Couldn't read that debrief.", action: { label: "Retry this debrief", run: () => void open(selected) } }} /> : record ? <DebriefCard key={record.id} record={record} onChange={setRecord} historical /> : <Loading />}
    </Dialog>}
  </section>;
}
