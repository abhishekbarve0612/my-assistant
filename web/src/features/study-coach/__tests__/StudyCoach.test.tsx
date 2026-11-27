// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("creates and unlocks the private vault, then saves a subscription and study track", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");

  await user.click(await screen.findByRole("button", { name: "Create encrypted vault" }));
  expect(await screen.findByText("fake-study-recovery-key-000000000000")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Confirm recovery key" }));
  await screen.findByRole("heading", { name: "Today’s study" });

  await user.click(screen.getByRole("button", { name: "Add subscription" }));
  await user.type(screen.getByLabelText("Subscription name"), "HelloInterview");
  await user.type(screen.getByLabelText("Provider"), "HelloInterview");
  await user.type(screen.getByLabelText("Subject or use"), "System design");
  await user.click(screen.getByRole("button", { name: "Save subscription" }));
  await waitFor(() => expect(fake.studyCoach.data.subscriptions).toHaveLength(1));

  await user.click(screen.getByRole("button", { name: "Add track" }));
  await user.type(screen.getByLabelText("Track name"), "System design prep");
  await user.type(screen.getByLabelText("What are you aiming for?"), "Prepare for a system design interview.");
  await user.type(screen.getByLabelText("Target date"), "2026-12-01");
  await user.click(screen.getByLabelText("HelloInterview"));
  await user.click(screen.getByRole("button", { name: "Create track" }));
  await waitFor(() => expect(fake.studyCoach.data.tracks).toHaveLength(1));
  expect(fake.studyCoach.data.tracks[0].subscription_ids).toEqual(["sub-1"]);
  expect(await screen.findByRole("heading", { name: "System design prep", level: 3 })).toBeTruthy();
});
