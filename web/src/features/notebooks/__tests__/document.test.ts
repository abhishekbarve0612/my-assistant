import { describe, it, expect } from "vitest";
import { canonicalBytes, validateDocument } from "../document";
import { scalarToUtf16, utf16ToScalar } from "../selection";
const doc = {
  schema_version: 1,
  title: "Study",
  content: {
    type: "doc",
    content: [
      {
        type: "paragraph",
        attrs: { block_id: "00000000000000000000000000000001" },
        content: [{ type: "text", text: "A😀é B" }],
      },
    ],
  },
  annotations: [],
  sources: [],
  origins: [],
};
describe("notebook document boundary", () => {
  it("preserves Unicode and code point selections", () => {
    expect(scalarToUtf16("A😀é B", 2)).toBe(3);
    expect(utf16ToScalar("A😀é B", 3)).toBe(2);
    expect(
      new TextDecoder().decode(canonicalBytes(validateDocument(doc))),
    ).toContain("A😀é B");
  });
  it("rejects unknown versions and active nodes", () => {
    expect(() => validateDocument({ ...doc, schema_version: 9 })).toThrow();
    expect(() =>
      validateDocument({ ...doc, content: { type: "script" } }),
    ).toThrow();
  });
});

import unicodeFixture from "../../../../../tests/fixtures/notebooks/unicode.json?raw";
it("matches the shared server canonical byte fixture", () => {
  expect(
    new TextDecoder().decode(
      canonicalBytes(validateDocument(JSON.parse(unicodeFixture))),
    ),
  ).toBe(unicodeFixture.trim());
});
