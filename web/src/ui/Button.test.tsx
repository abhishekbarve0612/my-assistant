// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Button } from "./Button";
import { Icon } from "./Icon";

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

it("replaces an icon with a single loading indicator when requested", () => {
  const { rerender } = render(<Button busy busyContent="replace" aria-label="Sending message"><Icon name="send" /></Button>);
  const button = screen.getByRole("button", { name: "Sending message" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  expect(button.getAttribute("aria-busy")).toBe("true");
  expect(button.querySelectorAll(".button-spinner")).toHaveLength(1);
  expect(button.querySelector("svg")).toBeNull();
  rerender(<Button busyContent="replace" aria-label="Send"><Icon name="send" /></Button>);
  expect(button.querySelector(".button-spinner")).toBeNull();
  expect(button.querySelector("svg")).toBeTruthy();
});

it("preserves labeled button content with the default loading indicator", () => {
  render(<Button busy>Save changes</Button>);
  expect(screen.getByRole("button", { name: "Save changes" }).textContent).toBe("Save changes");
});
