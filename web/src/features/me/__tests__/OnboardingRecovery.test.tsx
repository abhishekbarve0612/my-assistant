// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
it("recovers profile answers and the current step after canceling and returning", async () => {
  const { fake } = renderApp("/onboarding");
  await userEvent.type(await screen.findByLabelText("Work starts"), "10:00");
  await userEvent.type(screen.getByLabelText("Work ends"), "19:30");
  await userEvent.click(screen.getByRole("button", { name: "Next" }));
  await userEvent.type(screen.getByLabelText("Wake"), "07:30");
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await userEvent.click(await screen.findByRole("link", { name: "Update" }));
  expect((await screen.findByLabelText("Wake") as HTMLInputElement).value).toBe("07:30");
  expect(fake.requests("PUT", "/profile")).toHaveLength(0);
});

it("does not apply recovered profile answers over a newer saved revision", async () => {
  const { fake } = renderApp("/onboarding");
  await userEvent.type(await screen.findByLabelText("Where you usually work"), "My unsaved location");
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await screen.findByRole("heading", { name: "Me", level: 1 });
  fake.profile.revision = "changed-elsewhere";
  await userEvent.click(await screen.findByRole("link", { name: "Update" }));
  expect((await screen.findByLabelText("Where you usually work") as HTMLInputElement).value).toBe("");
  expect(await screen.findByText(/About me changed elsewhere/)).toBeTruthy();
});

it("retains unfinished first-run answers when skipped for now", async () => {
  renderApp("/today", { onboarded: false });
  await userEvent.type(await screen.findByLabelText("Where you usually work"), "Home office");
  await userEvent.click(screen.getByRole("button", { name: "Skip for now" }));
  if (!screen.queryByRole("link", { name: "Me" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await userEvent.click(await screen.findByRole("link", { name: "Me" }));
  await userEvent.click(await screen.findByRole("link", { name: "Update" }));
  expect((await screen.findByLabelText("Where you usually work") as HTMLInputElement).value).toBe("Home office");
});
