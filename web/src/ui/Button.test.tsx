// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Button } from "./Button";

afterEach(cleanup);
it("does not submit a form unless explicitly marked as a submit action", async () => {
  const submit = vi.fn();
  render(<form onSubmit={(event) => { event.preventDefault(); submit(); }}><Button>Cancel</Button><Button type="submit">Save</Button></form>);
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(submit).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(submit).toHaveBeenCalledTimes(1);
});
