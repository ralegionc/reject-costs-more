import { useMemo, useState } from "react";
import { fullTrackers, type Site, siteLabel } from "../api";

const TOP = 12;

/** Which companies receive data before the visitor has clicked anything: count of sites per company. */
export default function TrackerBars({ sites }: { sites: Site[] }) {
  const [hover, setHover] = useState<string | null>(null);
  const rows = useMemo(() => {
    const byCompany = new Map<string, Set<string>>();
    for (const s of sites) {
      if (!s.latest) continue;
      for (const t of fullTrackers(s.latest.trackers_before)) {
        byCompany.set(t.company, (byCompany.get(t.company) ?? new Set()).add(siteLabel(s)));
      }
    }
    return [...byCompany.entries()]
      .map(([company, set]) => ({ company, sites: [...set].sort() }))
      .sort((a, b) => b.sites.length - a.sites.length || a.company.localeCompare(b.company))
      .slice(0, TOP);
  }, [sites]);
  const audited = sites.filter((s) => s.latest).length;

  if (!rows.length) return <p className="text-sm text-ink-2">No trackers seen before consent yet.</p>;
  const max = rows[0].sites.length;

  return (
    <div className="space-y-1.5">
      {rows.map((r) => (
        <div key={r.company} className="relative grid grid-cols-[7.5rem_1fr_3rem] items-center gap-3 text-sm"
          onMouseEnter={() => setHover(r.company)} onMouseLeave={() => setHover(null)}>
          <span className="truncate text-ink">{r.company}</span>
          <div className="h-3">
            <div className="h-3 rounded-r-[4px]" style={{ width: `${(r.sites.length / max) * 100}%`,
              background: hover === r.company ? "#b3a8f4" : "#9887ef" }} />
          </div>
          <span className="num text-right text-ink-2">{r.sites.length}</span>
          {hover === r.company && (
            <div className="pointer-events-none absolute left-32 top-6 z-10 max-w-sm rounded-md border border-line bg-surface-2 px-3 py-2 text-xs shadow-lg">
              <div className="font-medium text-ink">
                {r.company}: {r.sites.length} of {audited} sites ({Math.round((100 * r.sites.length) / audited)}%)
              </div>
              <div className="text-ink-2">{r.sites.slice(0, 12).join(", ")}{r.sites.length > 12 ? ", ..." : ""}</div>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
