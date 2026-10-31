# Companion browser acceptance follow-up

31 October 2026. This follows the accepted correction review at `f87215c`; it records additional checks requested by the owner's continued instruction to proceed.

## Mission activity display

A midpoint reload of the design mission exposed its checked child activity twice: once in the general learning panel and once at the mission checkpoint. After moving on, the general panel could also retain its older ready projection. The mission now owns presentation of its current and previously traversed child activities; their actual run IDs are taken from the existing public checkpoint/history records. Independent standalone practice remains visible.

`LearningCompanionPanel.test.tsx` reproduces the real restored-state shape: one activity also appears in a mission checkpoint. Before the display guard, the one-heading assertion failed. After correction, exactly one answer form is present; advancing to history also keeps the stale parent projection hidden. The optional `activity_run_id` TypeScript history field records an already-existing backend response field. No backend behavior or stored evidence changed.

Final checks: **644 tests passed across 146 web files in 45.53s** (`/tmp/companion-browser-final-web.log`). Typecheck/production build passed (`/tmp/companion-browser-final-build.log`), with the existing >500KB chunk warning. The backend runtime is unchanged from the full 1,282-pass run, except an AST-identical formatting change in `maps/learn.py`.

## Browser paths

All three authored mission families completed through real demo-backend responses. The design path reloaded at its assessed checkpoint before continuing; the flawed-explanation path retained its explicit exercise warning. Phone decisions and desktop/tablet presentation were sampled using native viewport overrides. These are representative paths, not exhaustive branch/theme/device certification.

A fresh learning tab reported **zero console errors** after the distinct component-key correction. The final mission tab also returned no errors after completing the additional mission families.

## Maximum scene

A separate disposable demo application seeded 12 nodes at x=120+250×column and y=100+240×row, eleven connections and two reveal steps. One label contains literal `<script>alert(1)</script>` text; remaining labels are long explanatory strings. Nothing was executed as markup. The preview used the built web client, no provider configuration, and a temporary SQLite database.

Read-only browser observation at phone size: viewport **360px**, document width **360px**, **12 node rectangles**, **20px label font** and horizontal overflow confined to the local drawing region. The ordered text equivalent contained the full literal labels. [Maximum-scene phone image](screens/companion-360-max-scene.png).

Measured keyboard action → saved step visible in the accessibility tree:

| Viewport | Actions | Observed elapsed time |
| --- | --- | --- |
| 1280px default desktop | Next, Previous, Next, Previous | 246ms, 360ms, 247ms, 218ms |
| 360px phone | Next, Previous | 278ms, 241ms |

These six samples include browser-driver input and accessibility observation overhead. They are a local end-to-end observation, not frame timing, p95/p99, a live model latency baseline or a guaranteed threshold.

Afterward, the disposable database contained **1 board, 6 board events, 0 jobs, 0 model calls and 0 budget reservations**. Viewport overrides were reset. No arbitrary mission generation, freehand/vision grading, external communication, owner data or paid provider was used.


## Theme samples and follow-up review

At 360×900, the maximum scene was sampled through the actual Appearance controls in all eight presets (Desk, Vellum, Cobalt, Brutal, Grid, Studio, Atelier, Garden), in both Light and Dark. All 16 computed-style samples retained twelve nodes, a 20px label font and document width equal to the 360px viewport. Opaque SVG label/rectangle colors have a minimum contrast ratio of **13.38:1**, calculated with standard sRGB relative luminance. [Raw observed samples](2026-10-31-companion-theme-samples.json). This checks the drawing's styles and overflow; it does not certify every other control or physical device. The fresh maximum-scene tab returned zero console errors; the temporary viewport override was reset. [Garden dark phone sample](screens/companion-360-garden-dark.png).

The independent [targeted follow-up review](../review/2026-10-31-companion-browser-followup-review.md) accepted the child-activity display guard at `c52be13`, with no findings. It also independently confirmed the Python formatting edit is AST-identical. The original accepted correction verdict remains unchanged.
