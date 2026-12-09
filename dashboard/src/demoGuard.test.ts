import { describe, expect, it, vi } from "vitest";
import { guardFetch, installDemoGuard } from "./demo";

const ok = () => new Response("{}", { status: 200 });

describe("public demo request guard", () => {
  it("is a no-op when demo mode is off (local product behaviour unchanged)", () => {
    const g = { fetch: vi.fn(ok) as unknown as typeof fetch };
    const before = g.fetch;
    expect(installDemoGuard(false, g)).toBe(false);
    expect(g.fetch).toBe(before);
  });

  it("rejects every API-path request and still serves static data", async () => {
    const orig = vi.fn(ok) as unknown as typeof fetch;
    const guarded = guardFetch(orig);
    for (const u of ["/api/health", "/api/session", "/api", "http://127.0.0.1:8000/api/jobs", "https://x.example/api/repos/1", "/api/../api/health"]) {
      await expect(guarded(u)).rejects.toThrow("DEMO_MODE_NO_BACKEND");
    }
    await expect(guarded(new URL("http://localhost:8000/api/health"))).rejects.toThrow("DEMO_MODE_NO_BACKEND");
    await expect(guarded(new Request("http://localhost:8000/api/health"))).rejects.toThrow("DEMO_MODE_NO_BACKEND");
    expect((orig as unknown as ReturnType<typeof vi.fn>).mock.calls.length).toBe(0);
    expect((await guarded("/data/lab.json")).status).toBe(200);
    expect((orig as unknown as ReturnType<typeof vi.fn>).mock.calls.length).toBe(1);
  });

  it("makes the unmodified product API client fail with its normal network error and send nothing", async () => {
    const stub = vi.fn(ok);
    vi.stubGlobal("fetch", stub);
    expect(installDemoGuard(true)).toBe(true);
    const { api, ApiError } = await import("./product/api");
    await expect(api.health()).rejects.toBeInstanceOf(ApiError);
    await expect(api.health()).rejects.toMatchObject({ kind: "network", status: 0 });
    await expect(api.createRepo("https://github.com/o/r")).rejects.toMatchObject({ kind: "network" });
    expect(stub).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
});
