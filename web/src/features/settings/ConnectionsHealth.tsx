import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/errors";
import { getConnections, testConnection, type Connection, type Connections } from "../../api/connections";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import "./connections-health.css";

const STATE_LABELS: Record<Connection["state"], string> = { ok: "Working", problem: "Needs attention", off: "Not set up", untested: "Not checked yet" };
const when = (at: string | null) => at ? new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : null;

/** Every outside service in one place: whether it works, when it last did, and how to fix it. */
export function ConnectionsHealth() {
  const [data, setData] = useState<Connections | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [loading, setLoading] = useState(true);
  const [testing, setTesting] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const reader = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort();
    const controller = new AbortController(); reader.current = controller;
    setLoading(true); setNotice(null);
    try { const loaded = await getConnections(controller.signal); if (!controller.signal.aborted) setData(loaded); }
    catch (failure) { if (!controller.signal.aborted) setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't check the connections.", action: { label: "Retry connections", run: () => void load() } }); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => reader.current?.abort(); }, [load]);

  const test = async (item: Connection) => {
    if (testing) return;
    setTesting(item.key); setStatus(""); setNotice(null);
    try {
      const result = await testConnection(item.key);
      setData((current) => current && { ...current, connections: current.connections.map((c) => c.key === result.key ? result : c), problems: current.connections.filter((c) => (c.key === result.key ? result : c).state === "problem").length });
      setStatus(result.tested?.ok ? `${item.label} works.` : `${item.label}: ${result.tested?.error ?? "the test failed."}`);
    } catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : `Couldn't test ${item.label}.` }); }
    finally { setTesting(null); }
  };

  if (!data) return loading ? <Loading label="Checking connections…" /> : notice ? <Notice notice={notice} /> : null;
  return <div className="connections-health">
    <p className="connections-summary" role="status">{data.problems ? `${data.problems} connection${data.problems === 1 ? " needs" : "s need"} attention.` : "Nothing needs attention."}
      {" "}<Button variant="outline" busy={loading} onClick={() => void load()}>Check again</Button></p>
    {notice && <Notice notice={notice} />}
    <ul className="connections-list">
      {data.connections.map((item) => <li key={item.key} className={`connection is-${item.state}`}>
        <div className="connection-head">
          <h3>{item.label}</h3>
          <span className="connection-state">{STATE_LABELS[item.state]}</span>
        </div>
        <p className="connection-summary">{item.summary}</p>
        {(item.last_ok_at || item.last_error_at) && <p className="connection-times">
          {item.last_ok_at && <span>Last worked {when(item.last_ok_at)}</span>}
          {item.last_error_at && <span>Last error {when(item.last_error_at)}</span>}
        </p>}
        {item.last_error && item.state === "problem" && <p className="connection-error">{item.last_error}</p>}
        {item.fix && <p className="connection-fix">{item.fix}</p>}
        {(item.testable || item.link) && <div className="connection-actions">
          {item.testable && <Button busy={testing === item.key} disabled={!!testing && testing !== item.key} onClick={() => void test(item)}>Test {item.label}</Button>}
          {item.link && <Link to={item.link}>Open settings</Link>}
        </div>}
      </li>)}
    </ul>
    <p className="muted connections-note">Tests are free: models and paid search are judged by use, never called just to check.</p>
    <p className="muted connections-note" role="status">{status}</p>
  </div>;
}
