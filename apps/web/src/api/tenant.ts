// Tenant selection for the web app.
//
// A tenant can be chosen with ?tenant=<name> in the page URL (kept in localStorage
// afterwards). API calls send it as the X-Chitram-Tenant header. Media the browser
// loads itself (<video>, <img>, downloads) cannot send headers, so those URLs carry
// the tenant in the path: /api/t/<tenant>/projects/... The API also remembers an
// explicit tenant in the chitram_tenant cookie as a fallback.
// With no tenant chosen, nothing changes and the server's default tenant is used.

const KEY = "chitram_tenant";
const VALID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;

function readTenant(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const fromUrl = new URLSearchParams(window.location.search).get("tenant");
    if (fromUrl && VALID.test(fromUrl)) {
      window.localStorage.setItem(KEY, fromUrl);
      return fromUrl;
    }
    const stored = window.localStorage.getItem(KEY);
    return stored && VALID.test(stored) ? stored : null;
  } catch {
    return null;
  }
}

export const tenant: string | null = readTenant();

export function tenantHeaders(extra?: HeadersInit): HeadersInit | undefined {
  if (!tenant) return extra;
  const h = new Headers(extra);
  h.set("X-Chitram-Tenant", tenant);
  return h;
}

/** Prefix an /api/... media path with the tenant when one is selected. */
export function mediaUrl(path: string): string {
  if (!tenant || !path.startsWith("/api/projects/")) return path;
  return "/api/t/" + encodeURIComponent(tenant) + path.slice("/api".length);
}
