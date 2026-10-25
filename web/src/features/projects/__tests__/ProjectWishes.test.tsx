// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ProjectWishes } from "../ProjectWishes";
import { addPracticeWish, listPracticeWishes, setPracticeWishState, type PracticeWish } from "../../../api/projectPractice";
vi.mock("../../../api/projectPractice", () => ({ addPracticeWish: vi.fn(), listPracticeWishes: vi.fn(), setPracticeWishState: vi.fn() }));
afterEach(() => { cleanup(); localStorage.clear(); vi.resetAllMocks(); });
const wish: PracticeWish = { id: "wish", text: "Build a queue", closest_task_id: null, state: "open", created_at: "2026-10-25" };
it("loads only after disclosure opens and adds only on explicit submit", async () => {
  vi.mocked(listPracticeWishes).mockResolvedValue([]); vi.mocked(addPracticeWish).mockResolvedValue(wish);
  render(<ProjectWishes />);
  expect(listPracticeWishes).not.toHaveBeenCalled();
  await userEvent.click(screen.getByText("Practice wishes"));
  await screen.findByLabelText("What would you like to practise?");
  expect(addPracticeWish).not.toHaveBeenCalled();
  await userEvent.type(screen.getByLabelText("What would you like to practise?"), wish.text);
  await userEvent.click(screen.getByRole("button", { name: "Save practice wish" }));
  expect(addPracticeWish).toHaveBeenCalledWith({ text: wish.text }, expect.any(AbortSignal));
});
it("persists uncertain adds, checks by reading after remount and never replays automatically", async () => {
  vi.mocked(listPracticeWishes).mockResolvedValue([]); vi.mocked(addPracticeWish).mockRejectedValue(new TypeError("lost"));
  const view = render(<ProjectWishes />); await userEvent.click(screen.getByText("Practice wishes"));
  await userEvent.type(await screen.findByLabelText("What would you like to practise?"), wish.text);
  await userEvent.click(screen.getByRole("button", { name: "Save practice wish" }));
  await screen.findByText(/Couldn't confirm the wish/); view.unmount();
  vi.mocked(listPracticeWishes).mockResolvedValue([wish]);
  render(<ProjectWishes />); await userEvent.click(screen.getByText("Practice wishes"));
  await screen.findByRole("button", { name: "Mark done" });
  expect(addPracticeWish).toHaveBeenCalledTimes(1);
  vi.mocked(setPracticeWishState).mockResolvedValue({ ...wish, state: "done" });
  await userEvent.click(screen.getByRole("button", { name: "Mark done" }));
  expect(setPracticeWishState).toHaveBeenCalledWith("wish", "done", expect.any(AbortSignal));
});
it("keeps failed reads explicit, links only known closest tasks, and drops deliberately", async () => {
  vi.mocked(listPracticeWishes).mockRejectedValueOnce(new TypeError("offline"));
  const task = { id: "task/id", title: "Known queue task" } as import("../../../api/projectPractice").ProjectTask;
  render(<ProjectWishes tasks={[task]} />); await userEvent.click(screen.getByText("Practice wishes"));
  await screen.findByText(/Couldn't load practice wishes/);
  expect((screen.getByRole("button", { name: "Save practice wish" }) as HTMLButtonElement).disabled).toBe(true);
  vi.mocked(listPracticeWishes).mockResolvedValue([{ ...wish, closest_task_id: task.id }]);
  await userEvent.click(screen.getByRole("button", { name: "Refresh wishes" }));
  expect((await screen.findByRole("link", { name: /Closest available task/ })).getAttribute("href")).toBe("#project-task-task%2Fid");
  vi.mocked(setPracticeWishState).mockResolvedValue({ ...wish, state: "dropped" });
  await userEvent.click(screen.getByRole("button", { name: "Drop wish" }));
  expect(setPracticeWishState).toHaveBeenCalledWith("wish", "dropped", expect.any(AbortSignal));
  expect(addPracticeWish).not.toHaveBeenCalled();
});
