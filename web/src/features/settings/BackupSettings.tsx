import { useEffect, useState } from "react";
import { ApiError } from "../../api/errors";
import { backUpNow, getBackups, type Backups } from "../../api/backups";
import { Button } from "../../ui/Button";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";

const when = (at: string) => new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const size = (bytes: number) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

/** The nightly backup: where it goes, the last one, and a button to make one now. */
export function BackupSettings() {
  const [data, setData] = useState<Backups | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    getBackups(controller.signal).then(setData, (failure) => {
      if (!controller.signal.aborted) setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't read the backup status." });
    });
    return () => controller.abort();
  }, []);

  const run = async () => {
    setBusy(true); setStatus(""); setNotice(null);
    try {
      const made = await backUpNow();
      setData(made);
      setStatus(made.last_error && made.last_error_at && (!made.last_at || made.last_error_at > made.last_at) ? `The backup failed: ${made.last_error}` : "Backed up.");
    } catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't back up." }); }
    finally { setBusy(false); }
  };

  if (!data) return notice ? <Notice notice={notice} /> : <Loading label="Reading backups…" />;
  if (!data.enabled) return <p className="muted">Nightly backups are off (ASSISTANT_BACKUP_DIR=off). Remove that line from .env to turn them back on.</p>;
  const failed = data.last_error_at && (!data.last_at || data.last_error_at > data.last_at);
  return <div className="backup-settings">
    <p>Every night after {data.hour}:00, the database and files are copied to <code>{data.folder}</code>, keeping the newest {data.keep}. A Mac asleep then backs up when it next wakes.</p>
    <p>{data.last_at ? <>Last backup {when(data.last_at)}{data.last_size != null && ` (${size(data.last_size)})`}; {data.count} kept.</> : "No backup yet."}</p>
    {failed && <p className="connection-error">The last backup failed: {data.last_error}</p>}
    {notice && <Notice notice={notice} />}
    <Button busy={busy} onClick={() => void run()}>Back up now</Button>
    <p className="muted">Restore is a command, so it can't be run by mistake: <code>python -m assistant restore &lt;file&gt;</code> with the app stopped. Pointing ASSISTANT_BACKUP_DIR at an iCloud Drive folder keeps a copy off the Mac.</p>
    <p className="muted" role="status">{status}</p>
  </div>;
}
