// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";
import type { MailItem } from "../../../api/contracts";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const bill: MailItem = {
  id: "mi1", kind: "bill", title: "Electricity bill", due_date: "2026-11-05", amount: "Rs. 2,340",
  quote: "Your electricity bill of Rs. 2,340 is due on 5 November 2026.", link: "https://mail.google.com/mail/u/0/#all/m1",
  received_at: "2026-10-20T09:00:00Z", state: "suggested", action_id: null,
};

describe("Gmail settings", () => {
  it("connects with the label chosen and opens Google's sign-in", async () => {
    const user = userEvent.setup();
    const open = vi.fn();
    vi.stubGlobal("open", open);
    const { fake } = renderApp("/settings#settings-gmail");
    const input = await screen.findByLabelText("Gmail label to read");
    await user.clear(input);
    await user.type(input, "Bills");
    await user.click(screen.getByRole("button", { name: "Connect Gmail" }));
    await waitFor(() => expect(open).toHaveBeenCalledWith("https://accounts.example.test/oauth?mail", "_blank", "noopener"));
    expect(fake.mail.label).toBe("Bills");
  });

  it("shows each suggestion with its quoted line, and adds or dismisses it", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings#settings-gmail", {}, (f) => {
      f.addWorkspace("Life");
      f.mail.state = "connected";
      f.mailItems = [{ ...bill }, { ...bill, id: "mi2", kind: "renewal", title: "Gym renewal", quote: "Your membership renews on 1 December 2026." }];
    });
    expect(await screen.findByText(bill.quote)).toBeTruthy();
    const [first, second] = screen.getAllByRole("listitem").filter((li) => li.className === "mail-item");
    await user.click(within(first).getByRole("button", { name: "Add to-do" }));
    await waitFor(() => expect(fake.mailItems[0].state).toBe("accepted"));
    expect(await screen.findByText("Added a to-do due 2026-11-05.")).toBeTruthy();
    await user.click(within(second).getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(fake.mailItems[1].state).toBe("dismissed"));
    expect(screen.queryByText(/Gym renewal/)).toBeNull();
  });

  it("asks for a reconnect when the weekly sign-in has expired, and can disconnect", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings#settings-gmail", {}, (f) => { f.mail.state = "needs_reconnect"; });
    expect(await screen.findByText(/sign-in has expired/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Disconnect Gmail" }));
    await waitFor(() => expect(fake.mail.state).toBe("disconnected"));
  });

  it("says why mail checks paused when Google refuses for a reason the owner must fix", async () => {
    renderApp("/settings#settings-gmail", {}, (f) => {
      f.mail.state = "connected";
      f.mail.problem = "Google says the Gmail API is turned off in your Google Cloud project.";
    });
    expect(await screen.findByText(/Mail checks are paused\. Google says the Gmail API is turned off/)).toBeTruthy();
  });

  it("explains the setup when no OAuth client is configured", async () => {
    renderApp("/settings#settings-gmail", {}, (f) => { f.mail.configured = false; });
    expect(await screen.findByText(/Gmail isn't set up/)).toBeTruthy();
  });

  it("rechecks after sign-in and preserves an unsaved label while refreshing suggestions", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings#settings-gmail");
    const input = await screen.findByLabelText("Gmail label to read");
    await user.clear(input); await user.type(input, "My pending label");
    fake.mail.state = "connected";
    fake.mailItems = [{ ...bill }];
    await user.click(screen.getByRole("button", { name: "Refresh Gmail" }));
    expect(await screen.findByRole("button", { name: "Save label" })).toBeTruthy();
    expect((screen.getByLabelText("Gmail label to read") as HTMLInputElement).value).toBe("My pending label");
    expect(await screen.findByText(bill.quote)).toBeTruthy();
  });

  it("confirms disconnecting when the owner also requests dropping imported open to-dos", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings#settings-gmail", {}, (f) => { f.mail.state = "connected"; });
    await user.click(await screen.findByRole("checkbox", { name: "Keep to-dos I added from mail" }));
    await user.click(screen.getByRole("button", { name: "Disconnect Gmail" }));
    const dialog = screen.getByRole("dialog", { name: "Disconnect Gmail and drop open to-dos?" });
    expect(fake.requests("DELETE", "/mail")).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(fake.mail.state).toBe("connected");
    await user.click(screen.getByRole("button", { name: "Disconnect Gmail" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Disconnect and drop to-dos" }));
    await waitFor(() => expect(fake.mail.state).toBe("disconnected"));
  });
});
