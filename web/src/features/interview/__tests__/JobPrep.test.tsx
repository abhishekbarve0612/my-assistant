// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(cleanup);

const POSTING = `Backend Engineer at Acme
Requirements:
Java and Spring Boot services, Kafka messaging, system design for high-throughput systems.
Strong data structures and algorithms.
Nice to have:
Docker and Kubernetes.
${"We build payment services for partner banks across the country. ".repeat(3)}`;

it("turns a posting into a gap map and a weekly plan, added to goals only on request", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/interview/jobs", {}, (f) => { f.addWorkspace("Interview prep"); });
  await user.type(await screen.findByLabelText("Job title"), "Backend Engineer");
  await user.type(screen.getByLabelText("Company (optional)"), "Acme");
  await user.click(screen.getByLabelText("Job posting"));
  await user.paste(POSTING);
  await user.selectOptions(screen.getByLabelText("Weeks until the interview"), "2");
  await user.click(screen.getByRole("button", { name: "Make my gap map" }));

  const gaps = await screen.findByRole("table", { name: /Skills the posting asks for/ });
  const kafka = within(gaps).getByRole("row", { name: /Kafka and messaging/ });
  expect(kafka.textContent).toContain("Required");
  expect(kafka.textContent).toContain("No evidence yet");
  expect(within(gaps).getByRole("row", { name: /Core Java/ }).textContent).toContain("Solid");
  expect(within(gaps).getByRole("row", { name: /Docker/ }).textContent).toContain("Nice to have");
  expect(screen.getByRole("heading", { name: "Week 1" })).toBeTruthy();
  expect(screen.getByText("Mock interview: Java and Spring Boot (full length)")).toBeTruthy();
  expect(fake.jobPreps.adopted).toEqual([]);

  await user.click(screen.getByRole("button", { name: "Add this plan to my goals" }));
  expect(await screen.findByText(/Added to your goals/)).toBeTruthy();
  expect(screen.getByText("This plan is in your goals.")).toBeTruthy();
  expect(fake.jobPreps.adopted).toHaveLength(1);

  await user.click(screen.getByRole("link", { name: "All job preps" }));
  expect(await screen.findByRole("link", { name: "Backend Engineer at Acme" })).toBeTruthy();
});
