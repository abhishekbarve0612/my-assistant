// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { LabResult } from "../LabResult";
import type { LabRun } from "../../../api/labs";
afterEach(cleanup);
const run: LabRun = { id: "saved", lab_id: "token-bucket", title: "Token bucket", workspace_id: "w", params: {}, outputs: [{ key: "accepted", label: "Accepted", value: 17, unit: "", note: "" }, { key: "rejected", label: "Rejected", value: 3, unit: "", note: "" }], verdicts: [], prediction: null, table: null, created_at: "2026-10-25T00:00:00Z" };
it("compares exact saved output values and never substitutes for missing outputs", () => {
  const view = render(<LabResult run={run} label="Saved result" />);
  const meters = screen.getAllByRole("meter");
  expect(meters.map((m) => Number(m.getAttribute("value")))).toEqual([17, 3]);
  expect(screen.queryByRole("button", { name: "Copy static result" })).toBeNull();
  view.rerender(<LabResult run={{ ...run, outputs: [run.outputs[0], { ...run.outputs[1], value: null, note: "grows without limit" }] }} label="Saved result" />);
  expect(screen.queryAllByRole("meter")).toHaveLength(0);
  expect(screen.getByText(/No finite result/)).toBeTruthy();
  expect(screen.getByText(/grows without limit/)).toBeTruthy();
});
