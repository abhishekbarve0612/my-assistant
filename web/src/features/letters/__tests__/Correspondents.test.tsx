// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
vi.mock("../../../api/letters", () => ({
  listCorrespondents: vi.fn(),
  getCorrespondent: vi.fn(),
  setCorrespondentVoice: vi.fn(),
}));
vi.mock("../../../api/voice", () => ({ getVoiceStatus: vi.fn(), speakReply: vi.fn() }));
import { getCorrespondent, listCorrespondents, setCorrespondentVoice } from "../../../api/letters";
import { getVoiceStatus, speakReply } from "../../../api/voice";
import { CorrespondentsView } from "../CorrespondentsView";
import { ReadAloud } from "../ReadAloud";
import { parseRoute } from "../../../router";

const teacher = {
  id: "c1", signature: "the old teacher", style: "Plain and kind.", notices: "skipped days",
  state: "active", letters: 3, last_used_at: "2026-11-15T10:00:00Z", voice: "bm_george",
  signals: { helped: 2, acted: 0, not_that: 0, too_harsh: 0, too_soft: 0 },
};
const settings = { voice: "af_heart", speed: 1 };
const status = (reachable: boolean) => ({
  server: { configured: true, reachable, fallback: null, voices: [{ id: "bm_george", label: "George" }, { id: "af_bella", label: "Bella" }] },
  settings,
});

afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getVoiceStatus).mockResolvedValue(status(true) as never);
});

describe("correspondents", () => {
  it("parses the correspondents routes", () => {
    expect(parseRoute("/letters/correspondents")).toMatchObject({ area: "correspondents", correspondentId: null });
    expect(parseRoute("/letters/correspondents/c1")).toMatchObject({ area: "correspondents", correspondentId: "c1" });
  });

  it("lists who has written and changes a voice", async () => {
    vi.mocked(listCorrespondents).mockResolvedValue({ items: [teacher] } as never);
    vi.mocked(setCorrespondentVoice).mockResolvedValue({ ...teacher, voice: "af_bella" } as never);
    render(<CorrespondentsView id={null} />);
    expect(await screen.findByRole("link", { name: "the old teacher" })).toBeTruthy();
    expect(screen.getByText(/3 letters/).textContent).toContain("helped 2");
    await screen.findByRole("option", { name: "Bella" });
    fireEvent.change(screen.getByLabelText("Voice"), { target: { value: "af_bella" } });
    await waitFor(() => expect(setCorrespondentVoice).toHaveBeenCalledWith("c1", "af_bella"));
    await waitFor(() => expect((screen.getByLabelText("Voice") as HTMLSelectElement).value).toBe("af_bella"));
  });

  it("shows one correspondent's letters", async () => {
    vi.mocked(listCorrespondents).mockResolvedValue({ items: [teacher] } as never);
    vi.mocked(getCorrespondent).mockResolvedValue({
      ...teacher,
      letters_list: [{ id: "l1", subject: "Off day", last_message_at: "2026-11-15T10:00:00Z", excerpt: "I skipped." }],
    } as never);
    render(<CorrespondentsView id="c1" />);
    expect(await screen.findByText("Their letters")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Off day/ }).getAttribute("href")).toBe("/letters/l1");
  });

  it("reads a reply in the correspondent's own voice", async () => {
    vi.mocked(speakReply).mockResolvedValue(new Blob(["x"]));
    const play = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("Audio", class { play = play; pause = vi.fn(); onended: unknown = null; });
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    render(<ReadAloud text="Dear you." voice="bm_george" />);
    fireEvent.click(screen.getByRole("button", { name: "Read aloud" }));
    await screen.findByRole("button", { name: "Stop reading" });
    expect(vi.mocked(speakReply).mock.calls[0][1].voice).toBe("bm_george");
    expect(play).toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
});
