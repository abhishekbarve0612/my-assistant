import { appearanceStore, THEMES, useAppearance, type ColorMode } from "./appearance";
import { Icon } from "../ui/Icon";
import { Button } from "../ui/Button";
export const OPEN_APPEARANCE = "assistant:open-appearance";

const MODES: { id: ColorMode; label: string; description: string }[] = [
  { id: "light", label: "Light", description: "A bright desk" },
  { id: "dark", label: "Dark", description: "A quieter evening" },
  { id: "system", label: "System", description: "Follow your device" },
];

export function AppearanceSettings({ embedded = false }: { embedded?: boolean }) {
  const { theme, mode, resolved, persistence } = useAppearance();
  return <section className="settings-section appearance" aria-labelledby={embedded ? undefined : "settings-appearance"} aria-label={embedded ? "Theme choices" : undefined}>
    {!embedded && <h2 id="settings-appearance" tabIndex={-1}>Appearance</h2>}
    <p className="section-intro">Choose how your desk feels. Themes change typography, color, shapes and layout. Changes apply immediately on this device.</p>
    <fieldset className="appearance-modes">
      <legend>Color mode</legend>
      {MODES.map((item) => <label key={item.id} className="appearance-mode">
        <input type="radio" name="appearance-mode" value={item.id} checked={mode === item.id} onChange={() => appearanceStore.setMode(item.id)} />
        <span><strong>{item.label}</strong><small>{item.description}</small></span>
      </label>)}
    </fieldset>
    <fieldset className="appearance-presets">
      <legend>Theme</legend>
      <div className="theme-grid">
        {THEMES.map((item) => <label key={item.id} className="theme-option" data-selected={theme === item.id}>
          <input type="radio" name="appearance-theme" value={item.id} checked={theme === item.id} aria-label={`${item.name} — ${item.description} ${item.layout}`} onChange={() => appearanceStore.setTheme(item.id)} />
          <span className="theme-preview" data-skin={item.id} data-mode={resolved} aria-hidden="true">
            <span className="preview-margin"><span /><span /><span /></span>
            <span className="preview-paper"><span className="preview-heading">{item.sample}</span><span className="preview-rule" /><span className="preview-line" /><span className="preview-line short" /><span className="preview-action" /></span>
          </span>
          <span className="theme-caption"><strong>{item.name}</strong>{theme === item.id && <Icon name="check" size={18} />}<small>{item.layout}</small></span>
          <span className="theme-description">{item.description}</span>
        </label>)}
      </div>
    </fieldset>
    <p className="appearance-status" role="status">{persistence === "session" ? "Applied for this session. Your browser couldn’t save this choice for next time." : persistence === "saved" ? "Saved on this device." : "Your choice stays on this device."}{mode === "system" && ` System is using ${resolved} mode.`}</p>
  </section>;
}

export function AppearanceLink({ compact = false }: { compact?: boolean }) {
  const { theme } = useAppearance();
  return <Button onClick={() => window.dispatchEvent(new Event(OPEN_APPEARANCE))} className={compact ? "icon-button appearance-shortcut" : "rail-link appearance-shortcut"} aria-label="Appearance" aria-haspopup="dialog">
    <span className="appearance-swatch" aria-hidden="true" />
    {!compact && <><span>Appearance</span><small>{THEMES.find((item) => item.id === theme)?.name}</small></>}
  </Button>;
}
