import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, type Site, type Summary } from "../api";
import AdminPanel from "../components/AdminPanel";
import ClickLadder from "../components/ClickLadder";
import LiveCheck from "../components/LiveCheck";
import SiteTable from "../components/SiteTable";
import TrackerBars from "../components/TrackerBars";

function Stat({ value, label, note }: { value: string; label: string; note?: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface-2 p-4">
      <div className="num text-3xl font-semibold tracking-tight">{value}</div>
      <div className="mt-1 text-sm text-ink">{label}</div>
      {note && <div className="mt-1 text-xs text-ink-2">{note}</div>}
    </div>
  );
}

const pct = (v: number | null) => (v === null ? "-" : `${Math.round(v)}%`);

export default function Overview() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [sites, setSites] = useState<Site[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [params] = useSearchParams();

  const load = useCallback(() => {
    Promise.all([api.summary(), api.sites()])
      .then(([s, list]) => { setSummary(s); setSites(list); setError(null); })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 15_000); // picks up audits as the worker finishes them
    return () => clearInterval(timer);
  }, [load]);

  if (error) return <p className="mt-10 text-critical">Could not reach the API: {error}</p>;
  if (!summary) return <p className="mt-10 text-ink-2">Loading...</p>;

  const lastRun = summary.last_run?.finished_at ?? summary.last_run?.started_at;

  return (
    <main className="mt-8 space-y-12">
      <section>
        <h1 className="max-w-3xl text-3xl font-semibold leading-tight tracking-tight">
          How many clicks does it take to say no to cookies on Quebec websites?
        </h1>
        <p className="mt-3 max-w-3xl text-ink-2">
          Since September 2023, Quebec's Law 25 has required consent before tracking. Every week a headless browser
          in Montreal visits each site twice with a clean slate: once to refuse cookies by the shortest route,
          once to accept. It also logs which trackers fire before anyone clicks anything.
        </p>
        <p className="mt-2 text-sm text-ink-2">
          {summary.audited} of {summary.sites} sites audited
          {lastRun ? ` · last run ${new Date(lastRun).toLocaleDateString("en-CA")}` : ""}
        </p>
      </section>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat value={pct(summary.reject_first_layer_pct)} label="let you reject on the first screen"
          note={`of ${summary.with_banner} sites that show a banner`} />
        <Stat value={`${summary.median_clicks_accept ?? "-"} vs ${summary.median_clicks_reject ?? "-"}`}
          label="median clicks: accept vs reject" note="counting unticking pre-ticked boxes" />
        <Stat value={pct(summary.reject_less_prominent_pct)} label="make the reject button weaker than accept"
          note={`smaller, fainter, or plain text; of ${summary.prominence_measured} with both on the first screen`} />
        <Stat value={pct(summary.tracking_before_consent_pct)} label="send data to trackers before any click"
          note="Google Consent Mode's cookieless pings not counted" />
        <Stat value={String(summary.no_reject_option)} label="banners with no way to reject found" />
        <Stat value={String(summary.tracking_after_reject)} label="still send data to trackers after you reject" />
        <Stat value={String(summary.cookies_after_reject)} label="set tracking cookies after you reject" />
        <Stat value={summary.agreement.labelled ? `${summary.agreement.full_match} / ${summary.agreement.labelled}` : "not yet"}
          label="crawler matches a hand count"
          note={summary.agreement.labelled ? "sites where banner, accept and reject counts all agree" : "hand check pending"} />
      </section>

      <LiveCheck initial={params.get("check") ?? undefined} />

      <section>
        <h2 className="mb-1 text-lg font-semibold">Clicks to accept vs clicks to reject</h2>
        <p className="mb-4 text-sm text-ink-2">Each dot is a site with a cookie banner, placed by how many clicks it takes.</p>
        <ClickLadder sites={sites} />
      </section>

      <section>
        <h2 className="mb-1 text-lg font-semibold">Who gets data before you click anything</h2>
        <p className="mb-4 text-sm text-ink-2">Number of sites sending requests to each company before any click on the banner.</p>
        <TrackerBars sites={sites} />
      </section>

      <section>
        <h2 className="mb-4 text-lg font-semibold">Every site</h2>
        <SiteTable sites={sites} />
      </section>

      <AdminPanel onChange={load} />
      <p className="text-sm text-ink-2">
        Owner: <Link to="/label" className="underline hover:text-ink">hand-check a sample of sites</Link> to measure how often the crawler is right.
      </p>
    </main>
  );
}
