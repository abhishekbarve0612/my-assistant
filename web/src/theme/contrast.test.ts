import css from "./tokens.css?raw";
import { expect, it } from "vitest";
import { STYLES } from "./appearance";

const blocks = [...css.matchAll(/([^{}]+)\{([^{}]+)\}/g)].map((match) => ({ selector: match[1].replace(/\/\*[\s\S]*?\*\//g, "").trim(), values: Object.fromEntries([...match[2].matchAll(/--([\w-]+):\s*([^;]+);/g)].map((value) => [value[1], value[2].trim()])) }));
function luminance(hex: string) {
  if (!/^#[a-f\d]{6}$/i.test(hex)) throw new Error(`Expected an opaque sRGB token, got ${hex}`);
  const channels = [1, 3, 5].map((offset) => parseInt(hex.slice(offset, offset + 2), 16) / 255).map((value) => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4);
  return channels[0] * .2126 + channels[1] * .7152 + channels[2] * .0722;
}
function contrast(a: string, b: string) { const values = [luminance(a), luminance(b)].sort((x, y) => y - x); return (values[0] + .05) / (values[1] + .05); }
for (const theme of STYLES) for (const mode of ["light", "dark"]) {
  it(`${theme.name} ${mode} keeps text, statuses and focus readable`, () => {
    const tokens = Object.assign({}, blocks[0].values,
      mode === "dark" ? blocks[1].values : {},
      blocks.find((block) => block.selector === `[data-skin="${theme.id}"]`)?.values,
      mode === "dark" ? blocks.find((block) => block.selector === `[data-skin="${theme.id}"][data-mode="dark"]`)?.values : {});
    for (const foreground of ["text", "muted", "primary-hover"]) for (const background of ["paper", "surface", "rail-surface", "selected"]) {
      expect(contrast(tokens[foreground], tokens[background]), `${foreground} on ${background}`).toBeGreaterThanOrEqual(4.5);
    }
    expect(contrast(tokens["on-primary"], tokens.primary), "primary button").toBeGreaterThanOrEqual(4.5);
    // Resolve the shipped ink/surface mix used by native field boundaries.
    const amount = Number(tokens["control-line"].match(/var\(--text\) (\d+)%/)![1]) / 100;
    const controlLine = "#" + [1, 3, 5].map((offset) => Math.round(parseInt(tokens.text.slice(offset, offset + 2), 16) * amount + parseInt(tokens.surface.slice(offset, offset + 2), 16) * (1 - amount)).toString(16).padStart(2, "0")).join("");
    expect(contrast(controlLine, tokens.surface), "field boundary").toBeGreaterThanOrEqual(3);
    for (const status of ["danger", "warning", "info", "success"]) {
      expect(contrast(tokens[status], tokens[status + "-surface"]), status).toBeGreaterThanOrEqual(4.5);
    }
    for (const category of ["logic", "conversation", "project", "lab", "workshop"]) {
      const surface = tokens[`activity-${category}-surface`];
      expect(contrast(tokens[`activity-${category}-ink`], surface), `${category} label`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(tokens.text, surface), `${category} body`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(tokens.focus, surface), `${category} focus`).toBeGreaterThanOrEqual(3);
      const action = tokens[`activity-${category}-action`];
      expect(contrast(tokens[`activity-${category}-ink`], action), `${category} action label`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(tokens.focus, action), `${category} action focus`).toBeGreaterThanOrEqual(3);
    }
    for (const room of ["today", "study", "write", "notes", "practice"]) {
      expect(contrast(tokens[`room-${room}-ink`], tokens[`room-${room}`]), `${room} room`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(tokens[`room-${room}-on-strong`], tokens[`room-${room}-strong`]), `${room} strong`).toBeGreaterThanOrEqual(4.5);
    }
    for (const background of ["paper", "surface", "selected"]) expect(contrast(tokens.focus, tokens[background]), `focus on ${background}`).toBeGreaterThanOrEqual(3);
  });
}
