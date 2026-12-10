import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";

beforeEach(() => {
  const values = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    clear: () => values.clear(),
    removeItem: (key: string) => values.delete(key),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api client", () => {
  it("sends the signed-in session token", async () => {
    localStorage.setItem("quizbox-token", "session-token");
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: 3 }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(api<{ id: number }>("/me")).resolves.toEqual({ id: 3 });
    expect(fetchMock.mock.calls[0][1].headers.get("Authorization")).toBe("Bearer session-token");
  });

  it("surfaces API errors instead of hiding them", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Not permitted" }), { status: 403 }),
    ));

    await expect(api("/teacher/roster")).rejects.toThrow("Not permitted");
  });
});
