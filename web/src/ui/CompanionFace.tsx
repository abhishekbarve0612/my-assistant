/** A small friendly face for the Companion style; decorative only. */
export function CompanionFace({ size = 112, mood = "calm" }: { size?: number; mood?: "calm" | "thinking" | "happy" }) {
  return <svg data-mood={mood} className="companion-face" width={size} height={size} viewBox="0 0 132 132" aria-hidden="true">
    <circle cx="66" cy="72" r="52" fill="var(--companion-face)" />
    <path d="M66 20c6-14 22-18 30-14-2 12-14 20-30 14z" fill="var(--companion-leaf)" />
    <circle className="companion-eye" cx="48" cy="70" r="6" fill="var(--companion-ink)" />
    <circle className="companion-eye" cx="84" cy="70" r="6" fill="var(--companion-ink)" />
    {mood === "thinking" ? <circle cx="70" cy="94" r="5" fill="var(--companion-ink)" /> : <path d={mood === "happy" ? "M48 89q18 27 36 0z" : "M50 92c8 8 24 8 32 0"} fill={mood === "happy" ? "var(--companion-ink)" : "none"} stroke="var(--companion-ink)" strokeWidth="5" strokeLinecap="round" />}
    <circle cx="38" cy="86" r="7" fill="var(--companion-cheek)" opacity="0.55" />
    <circle cx="94" cy="86" r="7" fill="var(--companion-cheek)" opacity="0.55" />
  </svg>;
}
