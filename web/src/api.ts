export type Tracker = { domain: string; company: string; requests: number; denied_pings: number };

export type Audit = {
  id: number;
  status: "queued" | "running" | "done" | "error";
  run_id: number | null;
  queued_at: string;
  finished_at: string | null;
  error: string | null;
  final_url: string | null;
  banner_found: boolean | null;
  cmp: string | null;
  clicks_accept: number | null;
  clicks_reject: number | null;
  reject_first_layer: boolean | null;
  accept_path: string[] | null;
  reject_path: string[] | null;
  trackers_before: Tracker[] | null;
  trackers_after_reject: Tracker[] | null;
  cookies_before: number | null;
  third_party_cookies_before: number | null;
  screenshot: string | null;
  interstitial: string | null;
  prominence: { accept: Prominence | null; reject: Prominence | null } | null;
  reject_less_prominent: boolean | null;
  tracking_cookies_after_reject: string[] | null;
};

export type Prominence = { area: number; contrast: number; filled: boolean; outlined: boolean; font_weight: number; font_size: number };

export type Site = {
  id: number;
  url: string;
  name: string | null;
  category: string | null;
  pending: string | null;
  tracked: boolean;
  latest: Audit | null;
};

export type SiteDetail = Site & { audits: Audit[]; watching: boolean };

export type Agreement = { labelled: number; banner_match: number; reject_match: number; full_match: number };

export type LabelItem = {
  audit_id: number;
  site: string;
  url: string;
  screenshot: string | null;
  label: { banner_found: boolean; clicks_accept: number | null; clicks_reject: number | null; notes: string | null } | null;
};

export type Disagreement = {
  audit_id: number;
  site: string;
  url: string;
  human: { banner_found: boolean; clicks_accept: number | null; clicks_reject: number | null; notes: string | null };
  crawler: { banner_found: boolean | null; clicks_accept: number | null; clicks_reject: number | null };
};

export type Me = { enabled: boolean; user: { login: string; has_email: boolean } | null };

export type Summary = {
  sites: number;
  audited: number;
  with_banner: number;
  banner_pct: number | null;
  reject_first_layer_pct: number | null;
  no_reject_option: number;
  median_clicks_reject: number | null;
  median_clicks_accept: number | null;
  tracking_before_consent_pct: number | null;
  tracking_after_reject: number;
  reject_less_prominent_pct: number | null;
  prominence_measured: number;
  cookies_after_reject: number;
  popup_first: number;
  agreement: Agreement;
  last_run: { id: number; kind: string; started_at: string; finished_at: string | null } | null;
};

const TOKEN_KEY = "rcm-admin-token";
export const adminToken = {
  get: () => localStorage.getItem(TOKEN_KEY) ?? "",
  set: (t: string) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", "X-Admin-Token": adminToken.get(), ...init?.headers },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  summary: () => request<Summary>("/api/summary"),
  sites: () => request<Site[]>("/api/sites"),
  site: (id: number) => request<SiteDetail>(`/api/sites/${id}`),
  addSite: (url: string, name?: string, category?: string) =>
    request<Site>("/api/sites", { method: "POST", body: JSON.stringify({ url, name: name || null, category: category || null }) }),
  auditNow: (id: number) => request<{ queued: number }>(`/api/sites/${id}/audit`, { method: "POST" }),
  runAll: () => request<{ run_id: number; queued: number }>("/api/runs", { method: "POST" }),
  check: (url: string) =>
    request<{ audit_id: number; site_id: number; reused: boolean }>("/api/check", { method: "POST", body: JSON.stringify({ url }) }),
  audit: (id: number) => request<{ site: { id: number; url: string; name: string | null; tracked: boolean }; progress: string[]; audit: Audit }>(`/api/audits/${id}`),
  me: () => request<Me>("/api/auth/me"),
  watch: (siteId: number) => request<{ watching: boolean; email: boolean }>(`/api/sites/${siteId}/watch`, { method: "POST" }),
  unwatch: (siteId: number) => request<{ watching: boolean }>(`/api/sites/${siteId}/watch`, { method: "DELETE" }),
  labelSample: () => request<LabelItem[]>("/api/labels/sample"),
  saveLabel: (body: { audit_id: number; banner_found: boolean; clicks_accept: number | null; clicks_reject: number | null; notes: string | null }) =>
    request<{ saved: boolean }>("/api/labels", { method: "POST", body: JSON.stringify(body) }),
  agreement: () => request<{ summary: Agreement; disagreements: Disagreement[] }>("/api/labels/agreement"),
};

export const auditSocket = (auditId: number) =>
  new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ws/audits/${auditId}`);

/** Trackers that sent more than Google Consent Mode's cookieless "denied" pings. */
export const fullTrackers = (rows: Tracker[] | null) => (rows ?? []).filter((r) => r.requests > r.denied_pings);

export const hostOf = (url: string) => url.replace(/^https?:\/\//, "").replace(/\/$/, "");
export const siteLabel = (s: Pick<Site, "name" | "url">) => s.name ?? hostOf(s.url);
