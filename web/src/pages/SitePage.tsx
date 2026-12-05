import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api, type Audit, fullTrackers, hostOf, type Me, type Prominence, type SiteDetail, siteLabel, type Tracker } from "../api";

function Path({ steps, colour }: { steps: string[] | null; colour: string }) {
  if (!steps?.length) return <span className="text-ink-2">none</span>;
  return (
    <ol className="m-0 flex list-none flex-wrap items-center gap-2 p-0">
      {steps.map((s, i) => (
        <li key={i} className="flex items-center gap-2">
          {i > 0 && <span className="text-ink-2">→</span>}
          <span className="rounded-md border px-2 py-1 text-sm" style={{ borderColor: colour }}>{s}</span>
        </li>
      ))}
    </ol>
  );
}

function Trackers({ rows }: { rows: Tracker[] | null }) {
  const full = fullTrackers(rows);
  const pings = (rows ?? []).filter((r) => r.requests === r.denied_pings);
  if (!full.length && !pings.length) return <p className="text-sm text-ink-2">None of the known trackers.</p>;
  return (
    <ul className="m-0 list-none space-y-1 p-0 text-sm">
      {full.map((t) => (
        <li key={t.domain}>
          <span className="text-ink">{t.company}</span> <span className="text-ink-2">{t.domain} · {t.requests} requests</span>
        </li>
      ))}
      {pings.map((t) => (
        <li key={t.domain} className="text-ink-2">{t.company} {t.domain}: consent-mode "denied" pings only</li>
      ))}
    </ul>
  );
}

function ProminenceTable({ accept, reject }: { accept: Prominence | null; reject: Prominence | null }) {
  if (!accept || !reject) return null;
  const style = (p: Prominence) => (p.filled ? "filled button" : p.outlined ? "outlined" : "plain text");
  const rows: [string, string, string][] = [
    ["Size", `${accept.area.toLocaleString()} px²`, `${reject.area.toLocaleString()} px²`],
    ["Text contrast", `${accept.contrast}:1`, `${reject.contrast}:1`],
    ["Drawn as", style(accept), style(reject)],
    ["Font", `${accept.font_size}px, weight ${accept.font_weight}`, `${reject.font_size}px, weight ${reject.font_weight}`],
  ];
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-ink-2">
        <tr><th className="py-1 font-medium" /><th className="font-medium" style={{ color: "var(--color-accept)" }}>Accept</th>
          <th className="font-medium" style={{ color: "var(--color-reject)" }}>Reject</th></tr>
      </thead>
      <tbody>
        {rows.map(([k, a, r]) => (
          <tr key={k} className="border-t border-line/60"><td className="py-1 text-ink-2">{k}</td><td className="num">{a}</td><td className="num">{r}</td></tr>
        ))}
      </tbody>
    </table>
  );
}

function WatchButton({ site, onChange }: { site: SiteDetail; onChange: () => void }) {
  const [me, setMe] = useState<Me | null>(null);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => { api.me().then(setMe).catch(() => undefined); }, []);
  if (!me?.enabled) return null;
  if (!me.user) return <a href="/api/auth/login" className="text-sm text-ink-2 underline hover:text-ink">Sign in to get an email when this site changes</a>;
  const toggle = async () => {
    const r = site.watching ? await api.unwatch(site.id) : await api.watch(site.id);
    setNote(r.watching && "email" in r && !r.email ? "Watching, but your GitHub account has no public verified email to write to." : null);
    onChange();
  };
  return (
    <span className="text-sm">
      <button onClick={toggle} className="rounded-md border border-line px-3 py-1 hover:border-ink-2">
        {site.watching ? "Stop watching" : "Watch for changes"}
      </button>
      {note && <span className="ml-3 text-ink-2">{note}</span>}
    </span>
  );
}

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString("en-CA", { dateStyle: "medium", timeStyle: "short" }) : "-");
const clicks = (a: Audit, v: number | null) => (!a.banner_found ? "no banner" : v === null ? "no way found" : String(v));

export default function SitePage() {
  const id = Number(useParams().id);
  const [site, setSite] = useState<SiteDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => api.site(id).then(setSite).catch((e: Error) => setError(e.message)), [id]);
  useEffect(() => { load(); }, [load]);

  if (error) return <p className="mt-10 text-critical">{error}</p>;
  if (!site) return <p className="mt-10 text-ink-2">Loading...</p>;
  const a = site.latest;

  return (
    <main className="mt-8 space-y-10">
      <div>
        <Link to="/" className="text-sm text-ink-2 hover:text-ink">← All sites</Link>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">{siteLabel(site)}</h1>
        <a href={site.url} target="_blank" rel="noreferrer" className="text-sm text-ink-2 hover:text-ink">{hostOf(site.url)}</a>
        {site.pending && <span className="ml-3 text-sm text-ink-2">audit {site.pending}</span>}
        <div className="mt-3"><WatchButton site={site} onChange={load} /></div>
      </div>

      {!a ? (
        <p className="text-ink-2">Not audited yet.</p>
      ) : (
        <div className="grid gap-8 md:grid-cols-[3fr_2fr]">
          <div>
            {a.screenshot ? (
              <img src={`/api/screenshots/${a.screenshot}`} alt={`${siteLabel(site)} as first loaded, before any click`}
                className="w-full rounded-lg border border-line" />
            ) : <p className="text-ink-2">No screenshot kept for this audit.</p>}
            <p className="mt-2 text-xs text-ink-2">
              As first loaded, before any click · {fmt(a.finished_at)}
              {a.interstitial ? ` · a popup ("${a.interstitial}") was closed first` : ""}
            </p>
            {a.prominence?.accept && a.prominence?.reject && (
              <div className="mt-6">
                <h2 className="mb-2 text-sm font-medium text-ink-2">
                  First-screen buttons {a.reject_less_prominent ? "· reject is weaker" : "· comparable"}
                </h2>
                <ProminenceTable accept={a.prominence.accept} reject={a.prominence.reject} />
              </div>
            )}
          </div>
          <div className="space-y-6">
            <div>
              <h2 className="mb-2 text-sm font-medium text-ink-2">To reject ({clicks(a, a.clicks_reject)})</h2>
              <Path steps={a.reject_path} colour="var(--color-reject)" />
            </div>
            <div>
              <h2 className="mb-2 text-sm font-medium text-ink-2">To accept ({clicks(a, a.clicks_accept)})</h2>
              <Path steps={a.accept_path} colour="var(--color-accept)" />
            </div>
            <div className="text-sm text-ink-2">
              Consent tool: <span className="text-ink">{a.cmp ?? "not recognised"}</span> · cookies before any click:{" "}
              <span className="num text-ink">{a.cookies_before ?? "-"}</span> ({a.third_party_cookies_before ?? 0} third-party)
            </div>
            <div>
              <h2 className="mb-2 text-sm font-medium text-ink-2">Trackers before any click</h2>
              <Trackers rows={a.trackers_before} />
            </div>
            {a.trackers_after_reject && (
              <div>
                <h2 className="mb-2 text-sm font-medium text-ink-2">Trackers after rejecting</h2>
                <Trackers rows={a.trackers_after_reject} />
              </div>
            )}
            {a.tracking_cookies_after_reject && (
              <div>
                <h2 className="mb-2 text-sm font-medium text-ink-2">Tracking cookies set after rejecting</h2>
                {a.tracking_cookies_after_reject.length
                  ? <p className="text-sm text-reject">{a.tracking_cookies_after_reject.join(", ")}</p>
                  : <p className="text-sm text-ink-2">None.</p>}
              </div>
            )}
          </div>
        </div>
      )}

      <section>
        <h2 className="mb-3 text-lg font-semibold">History</h2>
        <table className="w-full border-collapse text-sm">
          <thead className="border-b border-line text-left text-ink-2">
            <tr><th className="py-2 font-medium">Date</th><th className="font-medium">Status</th>
              <th className="font-medium">Consent tool</th><th className="text-right font-medium">Accept</th>
              <th className="text-right font-medium">Reject</th><th className="text-right font-medium">Trackers before click</th></tr>
          </thead>
          <tbody>
            {site.audits.map((h) => (
              <tr key={h.id} className="border-b border-line/60">
                <td className="py-2">{fmt(h.finished_at ?? h.queued_at)}</td>
                <td className={h.status === "error" ? "text-critical" : "text-ink-2"} title={h.error ?? undefined}>{h.status}</td>
                <td className="text-ink-2">{h.cmp ?? "-"}</td>
                <td className="num text-right">{h.status === "done" ? clicks(h, h.clicks_accept) : "-"}</td>
                <td className="num text-right">{h.status === "done" ? clicks(h, h.clicks_reject) : "-"}</td>
                <td className="num text-right">{h.status === "done" ? fullTrackers(h.trackers_before).length : "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}
