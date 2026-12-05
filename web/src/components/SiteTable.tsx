import { useMemo, useState } from "react";
import { Link } from "react-router";
import { fullTrackers, hostOf, type Site, siteLabel } from "../api";

type Key = "site" | "category" | "cmp" | "accept" | "reject" | "trackers";

// Descending puts "no way found" first, then most clicks; sites with no banner and never-audited sites last.
const clickRank = (s: Site, side: "accept" | "reject") => {
  const a = s.latest;
  if (!a) return -1;
  if (!a.banner_found) return 0;
  const v = side === "accept" ? a.clicks_accept : a.clicks_reject;
  return v ?? 99;
};

const value = (s: Site, key: Key): string | number => {
  switch (key) {
    case "site": return siteLabel(s).toLowerCase();
    case "category": return s.category ?? "~";
    case "cmp": return s.latest?.cmp ?? "~";
    case "accept": return clickRank(s, "accept");
    case "reject": return clickRank(s, "reject");
    case "trackers": return -fullTrackers(s.latest?.trackers_before ?? null).length;
  }
};

function Clicks({ site, side }: { site: Site; side: "accept" | "reject" }) {
  const a = site.latest;
  if (!a) return <span className="text-ink-2">-</span>;
  if (!a.banner_found) return <span className="text-ink-2">no banner</span>;
  const v = side === "accept" ? a.clicks_accept : a.clicks_reject;
  if (v === null) return <span className="text-reject">no way found</span>;
  return (
    <span className="num">
      {v}
      {side === "reject" && a.reject_first_layer && <span className="ml-2 text-xs text-ink-2">first screen</span>}
      {side === "reject" && a.reject_less_prominent && <span className="ml-2 text-xs text-reject">weaker button</span>}
    </span>
  );
}

export default function SiteTable({ sites }: { sites: Site[] }) {
  const [sort, setSort] = useState<{ key: Key; dir: 1 | -1 }>({ key: "reject", dir: -1 });
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const categories = useMemo(() => [...new Set(sites.map((s) => s.category).filter(Boolean))].sort() as string[], [sites]);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return sites
      .filter((s) => (!category || s.category === category) &&
        (!q || siteLabel(s).toLowerCase().includes(q) || s.url.includes(q)))
      .sort((a, b) => {
        const va = value(a, sort.key), vb = value(b, sort.key);
        return (va < vb ? -1 : va > vb ? 1 : 0) * sort.dir;
      });
  }, [sites, query, category, sort]);

  const header = (key: Key, label: string, right = false) => (
    <th className={`cursor-pointer select-none py-2 font-medium text-ink-2 hover:text-ink ${right ? "text-right" : "text-left"}`}
      onClick={() => setSort((s) => ({ key, dir: s.key === key ? (-s.dir as 1 | -1) : 1 }))}
      aria-sort={sort.key === key ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
      {label}{sort.key === key ? (sort.dir === 1 ? " ↑" : " ↓") : ""}
    </th>
  );

  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-3">
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search sites"
          className="rounded-md border border-line bg-surface-2 px-3 py-1.5 text-sm outline-none focus:border-ink-2" />
        <select value={category} onChange={(e) => setCategory(e.target.value)}
          className="rounded-md border border-line bg-surface-2 px-3 py-1.5 text-sm">
          <option value="">All categories</option>
          {categories.map((c) => <option key={c}>{c}</option>)}
        </select>
        <span className="self-center text-sm text-ink-2">{rows.length} sites</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead className="border-b border-line">
            <tr>
              {header("site", "Site")}
              {header("category", "Category")}
              {header("cmp", "Consent tool")}
              {header("accept", "Clicks to accept", true)}
              {header("reject", "Clicks to reject", true)}
              {header("trackers", "Trackers before any click", true)}
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} className="border-b border-line/60 hover:bg-surface-2">
                <td className="py-2 pr-3">
                  <Link to={`/sites/${s.id}`} className="text-ink hover:underline">{siteLabel(s)}</Link>
                  <div className="text-xs text-ink-2">{hostOf(s.url)}{s.pending ? ` · ${s.pending}` : ""}</div>
                </td>
                <td className="py-2 pr-3 text-ink-2">{s.category ?? "-"}</td>
                <td className="py-2 pr-3 text-ink-2">{s.latest?.cmp ?? "-"}</td>
                <td className="py-2 pr-3 text-right"><Clicks site={s} side="accept" /></td>
                <td className="py-2 pr-3 text-right"><Clicks site={s} side="reject" /></td>
                <td className="num py-2 text-right">{s.latest ? fullTrackers(s.latest.trackers_before).length : "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
