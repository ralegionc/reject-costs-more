import { useMemo, useState } from "react";
import { type Site, siteLabel } from "../api";

const BUCKETS = ["1", "2", "3", "4", "5+", "No option"] as const;
type Bucket = (typeof BUCKETS)[number];

const bucketOf = (clicks: number | null): Bucket =>
  clicks === null ? "No option" : clicks >= 5 ? "5+" : (String(clicks) as Bucket);

const COLS = 10; // dots per row inside one bucket
const DOT = 8;
const STEP = 11; // dot + gap
const BUCKET_W = COLS * STEP + 34;
const MAX_ROWS = 14;
const LEFT = 70;

type Dot = { x: number; y: number; label: string; bucket: Bucket; side: "accept" | "reject" };

/**
 * Unit chart of clicks needed, one dot per site (or per k sites when the list is long).
 * Accept stacks upward from the centre line, reject stacks downward, so the two
 * distributions read as mirror images and a shift to the right on the bottom is the finding.
 */
export default function ClickLadder({ sites }: { sites: Site[] }) {
  const [hover, setHover] = useState<Dot | null>(null);
  const withBanner = sites.filter((s) => s.latest?.banner_found);

  const { dots, counts, perDot, height, mid } = useMemo(() => {
    const groups = { accept: new Map<Bucket, Site[]>(), reject: new Map<Bucket, Site[]>() };
    for (const s of withBanner) {
      for (const side of ["accept", "reject"] as const) {
        const b = bucketOf(side === "accept" ? s.latest!.clicks_accept : s.latest!.clicks_reject);
        groups[side].set(b, [...(groups[side].get(b) ?? []), s]);
      }
    }
    const biggest = Math.max(1, ...[...groups.accept.values(), ...groups.reject.values()].map((g) => g.length));
    const perDot = Math.max(1, Math.ceil(biggest / (COLS * MAX_ROWS)));
    const rowsNeeded = Math.ceil(Math.ceil(biggest / perDot) / COLS);
    const half = rowsNeeded * STEP + 26;
    const mid = half + 8;
    const dots: Dot[] = [];
    const counts: Record<string, number> = {};
    BUCKETS.forEach((bucket, bi) => {
      for (const side of ["accept", "reject"] as const) {
        const members = groups[side].get(bucket) ?? [];
        counts[`${side}-${bucket}`] = members.length;
        const n = Math.ceil(members.length / perDot);
        for (let i = 0; i < n; i++) {
          const col = i % COLS;
          const row = Math.floor(i / COLS);
          const x = LEFT + bi * BUCKET_W + col * STEP + DOT / 2;
          const y = side === "accept" ? mid - 10 - row * STEP : mid + 10 + row * STEP;
          const label = perDot === 1 ? siteLabel(members[i]) : `${perDot} sites`;
          dots.push({ x, y, label, bucket, side });
        }
      }
    });
    return { dots, counts, perDot, height: mid * 2 + 30, mid };
  }, [withBanner]);

  const width = LEFT + BUCKETS.length * BUCKET_W;

  if (!withBanner.length) {
    return <p className="text-sm text-ink-2">No banners audited yet.</p>;
  }

  return (
    <figure className="m-0">
      <div className="mb-3 flex flex-wrap items-center gap-5 text-sm text-ink-2">
        <span className="flex items-center gap-2">
          <svg width="10" height="10" aria-hidden><circle cx="5" cy="5" r="4" fill="var(--color-accept)" /></svg>
          Clicks to accept
        </span>
        <span className="flex items-center gap-2">
          <svg width="10" height="10" aria-hidden><circle cx="5" cy="5" r="4" fill="var(--color-reject)" /></svg>
          Clicks to reject
        </span>
        <span>
          1 dot = {perDot} site{perDot > 1 ? "s" : ""} with a banner ({withBanner.length})
        </span>
      </div>
      <div className="relative">
        <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img"
          aria-label="Number of clicks needed to accept and to reject cookies, one dot per site">
          <line x1={LEFT - 6} x2={width - 20} y1={mid} y2={mid} stroke="var(--color-line)" strokeWidth={1} />
          <text x={0} y={mid - 14} fill="var(--color-ink-2)" fontSize={12}>Accept</text>
          <text x={0} y={mid + 22} fill="var(--color-ink-2)" fontSize={12}>Reject</text>
          {BUCKETS.map((b, bi) => {
            const x = LEFT + bi * BUCKET_W;
            const centre = x + (COLS * STEP) / 2;
            return (
              <g key={b}>
                <text x={centre} y={height - 6} textAnchor="middle" fill="var(--color-ink)" fontSize={12}>
                  {b === "No option" ? "no way found" : `${b} click${b === "1" ? "" : "s"}`}
                </text>
                <text x={x + COLS * STEP + 2} y={mid - 4} fill="var(--color-ink-2)" fontSize={11} className="num">
                  {counts[`accept-${b}`] || ""}
                </text>
                <text x={x + COLS * STEP + 2} y={mid + 13} fill="var(--color-ink-2)" fontSize={11} className="num">
                  {counts[`reject-${b}`] || ""}
                </text>
              </g>
            );
          })}
          {dots.map((d, i) => (
            <g key={i} onMouseEnter={() => setHover(d)} onMouseLeave={() => setHover(null)}>
              <rect x={d.x - STEP / 2} y={d.y - STEP / 2} width={STEP} height={STEP} fill="transparent" />
              <circle cx={d.x} cy={d.y} r={DOT / 2}
                fill={d.side === "accept" ? "var(--color-accept)" : "var(--color-reject)"}
                stroke={hover === d ? "var(--color-ink)" : "none"} strokeWidth={1.5} />
            </g>
          ))}
        </svg>
        {hover && (
          <div className="pointer-events-none absolute z-10 rounded-md border border-line bg-surface-2 px-3 py-2 text-xs shadow-lg"
            style={{ left: `${(hover.x / width) * 100}%`, top: `${(hover.y / height) * 100}%`, transform: "translate(-50%, -120%)" }}>
            <div className="font-medium text-ink">{hover.label}</div>
            <div className="text-ink-2">
              {hover.side === "accept" ? "Accept" : "Reject"}: {hover.bucket === "No option" ? "no way found" : `${hover.bucket} click(s)`}
            </div>
          </div>
        )}
      </div>
    </figure>
  );
}
