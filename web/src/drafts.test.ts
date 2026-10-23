// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readDraft, useStoredDraft } from "./drafts";

const isText = (value: unknown): value is string => typeof value === "string";
afterEach(() => { cleanup(); localStorage.clear(); vi.restoreAllMocks(); });

describe("recoverable local drafts", () => {
  it("restores a thread draft after unmount without mixing another thread", () => {
    const first = renderHook(() => useStoredDraft("thread:a", "", isText));
    act(() => first.result.current.setValue("Unsent question"));
    first.unmount();
    const second = renderHook(() => useStoredDraft("thread:a", "", isText));
    expect(second.result.current.value).toBe("Unsent question");
    expect(second.result.current.recovered).toBe(true);
    expect(renderHook(() => useStoredDraft("thread:b", "", isText)).result.current.value).toBe("");
  });

  it("stores the original note revision alongside its recovered writing", () => {
    type NoteDraft = { text: string; base: string };
    const validate = (value: unknown): value is NoteDraft => !!value && typeof value === "object" && "text" in value && typeof value.text === "string" && "base" in value && typeof value.base === "string";
    const editor = renderHook(() => useStoredDraft("note:old-base", { text: "Saved", base: "revision-1" }, validate));
    act(() => editor.result.current.setValue(previous => ({ ...previous, text: "My unsaved edit" })));
    editor.unmount();
    const recovered = renderHook(() => useStoredDraft("note:old-base", { text: "Newer saved text", base: "revision-2" }, validate));
    expect(recovered.result.current.value).toEqual({ text: "My unsaved edit", base: "revision-1" });
  });

  it("clears only on explicit successful completion or discard", () => {
    const editor = renderHook(() => useStoredDraft("thread:clear", "", isText));
    act(() => editor.result.current.setValue("Kept through failure"));
    expect(readDraft("thread:clear", isText)).toBe("Kept through failure");
    act(() => editor.result.current.clear());
    expect(readDraft("thread:clear", isText)).toBeNull();
    expect(editor.result.current.value).toBe("");
  });

  it("keeps current writing and reports unavailable persistence when storage fills", () => {
    const editor = renderHook(() => useStoredDraft("thread:quota", "", isText));
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("Full", "QuotaExceededError"); });
    act(() => editor.result.current.setValue("Still here"));
    expect(editor.result.current.value).toBe("Still here");
    expect(editor.result.current.status).toBe("unavailable");
  });

  it("ignores corrupt or unexpected schemas instead of replacing current text", () => {
    localStorage.setItem("assistant:draft:v1:bad", '{"version":1,"value":42}');
    expect(renderHook(() => useStoredDraft("bad", "Safe initial text", isText)).result.current.value).toBe("Safe initial text");
  });
});
