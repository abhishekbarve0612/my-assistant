import { cloneElement, useId, type ReactElement } from "react";

/** A labelled control. The hint and error sit outside the label so the accessible name stays short. */
export function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string; children: ReactElement<Record<string, unknown>> }) {
  const id = useId();
  const noteId = `${id}-note`;
  const note = error ?? hint;
  return <div className={`field${error ? " is-invalid" : ""}`}>
    <label htmlFor={id}>{label}</label>
    {cloneElement(children, { id, "aria-describedby": note ? noteId : undefined, "aria-invalid": error ? true : undefined })}
    {note && <small id={noteId} className={error ? "field-error" : undefined}>{note}</small>}
  </div>;
}

export function ChoiceCards<T extends string>({ legend, name, options, value, onChange, disabled }: {
  legend: string; name: string; options: { id: T; label: string; description: string }[]; value: T; onChange: (value: T) => void; disabled?: boolean;
}) {
  return <fieldset className="display-options" disabled={disabled}>
    <legend>{legend}</legend>
    {options.map((option) => <label key={option.id} className={`display-option${option.id === value ? " is-selected" : ""}`}>
      <input type="radio" name={name} value={option.id} checked={option.id === value} onChange={() => onChange(option.id)} />
      <span><strong>{option.label}</strong><span>{option.description}</span></span>
    </label>)}
  </fieldset>;
}
