import { appearanceStore, STYLES, useAppearance, type ColorMode } from "./appearance";
import { Icon } from "../ui/Icon";
import { Button } from "../ui/Button";
export const OPEN_APPEARANCE = "assistant:open-appearance";

const MODES: { id: ColorMode; label: string; description: string }[] = [
  { id: "light", label: "Light", description: "Bright and colorful" },
  { id: "dark", label: "Dark", description: "A quieter evening" },
  { id: "system", label: "System", description: "Follow your device" },
];

export function AppearanceSettings({ embedded = false }: { embedded?: boolean }) {
  const { style, mode, resolved, persistence } = useAppearance();
  return <section className="settings-section appearance" aria-labelledby={embedded ? undefined : "settings-appearance"} aria-label={embedded ? "Style choices" : undefined}>
    {!embedded && <h2 id="settings-appearance" tabIndex={-1}>Appearance</h2>}
    <p className="section-intro">Pick the style that feels right. Each one changes the layout, colors and personality of the app. Changes apply right away on this device.</p>
    <fieldset className="appearance-styles">
      <legend>Style</legend>
      <div className="style-grid">
        {STYLES.map((item) => <label key={item.id} className="style-option" data-selected={style === item.id}>
          <input type="radio" name="appearance-style" value={item.id} checked={style === item.id} aria-label={`${item.name} — ${item.description}`} onChange={() => appearanceStore.setStyle(item.id)} />
          <span className="style-preview" data-skin={item.id} data-mode={resolved} aria-hidden="true">
            <span className="style-preview-nav"><span /><span /><span /><span /></span>
            <span className="style-preview-hero" />
            <span className="style-preview-tiles"><span /><span /><span /><span /></span>
          </span>
          <span className="theme-caption"><strong>{item.name}</strong>{style === item.id && <Icon name="check" size={18} />}</span>
          <span className="theme-description">{item.description}</span>
        </label>)}
      </div>
    </fieldset>
    <fieldset className="appearance-modes">
      <legend>Light or dark</legend>
      {MODES.map((item) => <label key={item.id} className="appearance-mode">
        <input type="radio" name="appearance-mode" value={item.id} checked={mode === item.id} onChange={() => appearanceStore.setMode(item.id)} />
        <span><strong>{item.label}</strong><small>{item.description}</small></span>
      </label>)}
    </fieldset>
    <p className="appearance-status" role="status">{persistence === "session" ? "Applied for this session. Your browser couldn’t save this choice for next time." : persistence === "saved" ? "Saved on this device." : "Your choice stays on this device."}{mode === "system" && ` System is using ${resolved} mode.`}</p>
  </section>;
}

export function AppearanceLink({ compact = false }: { compact?: boolean }) {
  const { style } = useAppearance();
  return <Button onClick={() => window.dispatchEvent(new Event(OPEN_APPEARANCE))} className={compact ? "icon-button appearance-shortcut" : "rail-link appearance-shortcut"} aria-label="Appearance" aria-haspopup="dialog">
    <span className="appearance-swatch" aria-hidden="true" />
    {!compact && <><span>Appearance</span><small>{STYLES.find((item) => item.id === style)?.name}</small></>}
  </Button>;
}
