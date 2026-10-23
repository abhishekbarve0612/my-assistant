import { useEffect, useState } from "react";
import { ApiError, getSourceLocation } from "../../api/client";
import type { MaterialRef, SourceLocation } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Icon } from "../../ui/Icon";
import { Loading } from "../../ui/Notice";

const NOTE_KINDS = new Set(["study_guide", "my_note", "note"]);

/**
 * A reference to stored material. It opens exactly the revision and place that was cited; a
 * reference that doesn't resolve is shown as unavailable, never as a link.
 */
export function MaterialRefLink({ value }: { value: MaterialRef }) {
  const [open, setOpen] = useState(false);
  const label = value.label ?? value.title ?? (NOTE_KINDS.has(value.kind) ? "Note" : "Source");
  const isLocation = value.kind === "source_location";
  if (value.status === "unavailable" || (isLocation && !value.location_id)) {
    return <span className="ref ref-unavailable" title="The material this pointed to was deleted or never stored.">
      <Icon name="link" size={14} />{value.label ? `${value.label}: ` : ""}Reference unavailable
    </span>;
  }
  // A reference stored on a mark was checked when it was made, so it carries no status.
  const usable = value.status === undefined || value.status === "available";
  const unverified = value.status === "unverified" && <span className="ref-flag"> (unverified)</span>;
  if (NOTE_KINDS.has(value.kind) && usable) return <Link className="ref" to={`${paths.note(value.id)}${value.revision ? `?revision=${encodeURIComponent(value.revision)}` : ""}`}><Icon name="link" size={14} />{label}</Link>;
  if (!isLocation || !usable) return <span className="ref"><Icon name="link" size={14} />{label}{unverified}</span>;
  return <>
    <Button type="button" className="ref ref-button" onClick={() => setOpen(true)}>
      <Icon name="link" size={14} />{label}
    </Button>
    {open && <SourceLocationDialog value={value} onClose={() => setOpen(false)} />}
  </>;
}

function SourceLocationDialog({ value, onClose }: { value: MaterialRef; onClose: () => void }) {
  const [location, setLocation] = useState<SourceLocation | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getSourceLocation(value.id, value.location_id!, value.revision)
      .then(setLocation)
      .catch((failure) => setError(failure instanceof ApiError && (failure.code === "not_found" || failure.code === "route_missing")
        ? "This place in the source is no longer stored. The reference is kept so you can see what was cited."
        : "Couldn't open the source. Try again in a moment."));
  }, [value]);

  return <Dialog title={location?.heading || value.label || "Source"} onClose={onClose}>
    {!location && !error && <Loading />}
    {error && <p className="muted" role="status">{error}</p>}
    {location && <div className="source-location">
      <p className="eyebrow">{location.title}{location.page ? ` · page ${location.page}` : ""}</p>
      <blockquote>{location.text}</blockquote>
      <p className="muted">
        {location.current ? "This is the current version." : "A newer version exists; this is the version that was cited."}
      </p>
      {NOTE_KINDS.has(location.kind) && <Link className="button button-outline" to={`${location.href.split("#")[0]}?revision=${encodeURIComponent(location.revision)}`} onClick={onClose}>Open the note</Link>}
    </div>}
  </Dialog>;
}
