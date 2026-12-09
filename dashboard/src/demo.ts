// Public static demonstration mode (build-time). Local execution is unchanged when VITE_DEMO_MODE is not "true".
// The no-backend guarantee lives HERE (not in product/api.ts, whose bytes are bound by the historical protocol-0.6 manifest):
// in demo mode every request to the API path space is rejected before it leaves the browser, so product/api.ts reports its normal
// "network" error. Static data under /data is still served.
export const DEMO = import.meta.env.VITE_DEMO_MODE === "true";

type FetchFn = typeof fetch;

const isApiRequest = (url: string): boolean => {
  try {
    const p = new URL(url, "http://local.invalid").pathname;
    return p === "/api" || p.startsWith("/api/");
  } catch {
    return true; // unparseable target: fail closed
  }
};

export function guardFetch(orig: FetchFn): FetchFn {
  return (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : (input as Request).url;
    return isApiRequest(url) ? Promise.reject(new TypeError("DEMO_MODE_NO_BACKEND")) : orig(input, init);
  };
}

export function installDemoGuard(enabled: boolean = DEMO, g: { fetch: FetchFn } = globalThis as unknown as { fetch: FetchFn }): boolean {
  if (!enabled) return false;
  g.fetch = guardFetch(g.fetch.bind(globalThis));
  return true;
}

installDemoGuard();
