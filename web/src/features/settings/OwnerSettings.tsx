import { useState, type ReactNode } from "react";
import { DataControlsSection, MemorySection } from "./OwnerControls";

/** Keep occasional data controls reachable without loading them on every Settings visit. */
export function OwnerSettings({ onDataChanged }: { onDataChanged?: () => void }) {
  return <section className="settings-section" aria-labelledby="settings-memory-and-data">
    <h2 id="settings-memory-and-data" tabIndex={-1}>Memory and data</h2>
    <p className="section-intro">Inspect remembered facts, export your records, or review deletion options.</p>
    <OwnerDisclosure title="Remembered facts"><MemorySection /></OwnerDisclosure>
    <OwnerDisclosure title="Exports and deletion"><DataControlsSection onDataChanged={onDataChanged} /></OwnerDisclosure>
  </section>;
}

function OwnerDisclosure({ title, children }: { title: string; children: ReactNode }) {
  const [opened, setOpened] = useState(false);
  return <details className="owner-settings-disclosure" onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>{title}</summary>
    {opened && children}
  </details>;
}
