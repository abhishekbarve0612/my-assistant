import { useId } from "react";

export type ReadingWidth = "reading" | "wide" | "full";
export const isReadingWidth = (value: unknown): value is ReadingWidth => value === "reading" || value === "wide" || value === "full";

export function ReadingWidthControl({ value, onChange }: { value: ReadingWidth; onChange: (value: ReadingWidth) => void }) {
  const id = useId();
  return <div className="field reading-width-control">
    <label htmlFor={id}>Conversation width</label>
    <select id={id} value={value} onChange={event => { if (isReadingWidth(event.target.value)) onChange(event.target.value); }}>
      <option value="reading">Reading</option><option value="wide">Wide</option><option value="full">Full</option>
    </select>
  </div>;
}
