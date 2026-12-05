import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { adminToken, api, type Disagreement, type LabelItem } from "../api";

type Draft = { banner: "" | "yes" | "no"; accept: string; reject: string; notes: string };

const toDraft = (item: LabelItem): Draft =>
  item.label
    ? { banner: item.label.banner_found ? "yes" : "no", accept: item.label.clicks_accept?.toString() ?? "",
        reject: item.label.clicks_reject?.toString() ?? "", notes: item.label.notes ?? "" }
    : { banner: "", accept: "", reject: "", notes: "" };

function Row({ item, onSaved }: { item: LabelItem; onSaved: () => void }) {
  const [d, setD] = useState<Draft>(toDraft(item));
  const [msg, setMsg] = useState<string | null>(null);
  const field = "w-16 rounded-md border border-line bg-surface px-2 py-1 text-sm";

  const save = async () => {
    if (!d.banner) return setMsg("Say whether a banner showed.");
    const num = (v: string) => (v.trim() === "" ? null : Number(v));
    try {
      await api.saveLabel({ audit_id: item.audit_id, banner_found: d.banner === "yes",
        clicks_accept: num(d.accept), clicks_reject: num(d.reject), notes: d.notes || null });
      setMsg("Saved");
      onSaved();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  return (
    <li className={`grid gap-3 border-b border-line py-4 md:grid-cols-[1fr_auto] ${item.label ? "opacity-70" : ""}`}>
      <div>
        <a href={item.url} target="_blank" rel="noreferrer" className="font-medium text-ink hover:underline">{item.site} ↗</a>
        <div className="text-xs text-ink-2">{item.url}</div>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1">Banner
          <select value={d.banner} onChange={(e) => setD({ ...d, banner: e.target.value as Draft["banner"] })}
            className="rounded-md border border-line bg-surface px-2 py-1">
            <option value="">?</option><option value="yes">yes</option><option value="no">no</option>
          </select>
        </label>
        <label className="flex items-center gap-1">Accept
          <input type="number" min={1} value={d.accept} disabled={d.banner === "no"} placeholder="none"
            onChange={(e) => setD({ ...d, accept: e.target.value })} className={field} />
        </label>
        <label className="flex items-center gap-1">Reject
          <input type="number" min={1} value={d.reject} disabled={d.banner === "no"} placeholder="none"
            onChange={(e) => setD({ ...d, reject: e.target.value })} className={field} />
        </label>
        <input value={d.notes} onChange={(e) => setD({ ...d, notes: e.target.value })} placeholder="notes"
          className="w-40 rounded-md border border-line bg-surface px-2 py-1 text-sm" />
        <button onClick={save} className="rounded-md bg-ink px-3 py-1 text-sm font-medium text-surface">Save</button>
        {msg && <span className="text-xs text-ink-2">{msg}</span>}
      </div>
    </li>
  );
}

/**
 * Blind hand-check: open each site in a private window, count the clicks yourself, record them.
 * The crawler's answers are not shown here, so they cannot sway the count.
 */
export default function LabelPage() {
  const [items, setItems] = useState<LabelItem[] | null>(null);
  const [disagreements, setDisagreements] = useState<Disagreement[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.labelSample().then(setItems).catch((e: Error) => setError(e.message));
    api.agreement().then((r) => setDisagreements(r.disagreements)).catch(() => undefined);
  }, []);
  useEffect(load, [load]);

  if (!adminToken.get()) return <p className="mt-10 text-ink-2">Enter the admin token under Owner controls on the <Link to="/" className="underline">overview</Link> first.</p>;
  if (error) return <p className="mt-10 text-critical">{error}</p>;
  if (!items) return <p className="mt-10 text-ink-2">Loading...</p>;
  const done = items.filter((i) => i.label).length;

  return (
    <main className="mt-8 space-y-8">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Hand check</h1>
        <p className="mt-2 max-w-3xl text-ink-2">
          Open each site in a private window, so no earlier choice is remembered. Note whether a cookie banner shows,
          then count the clicks to accept and, in a fresh private window, to refuse. Count unticking a pre-ticked box
          as a click. Leave a count empty if there is no way to do it. {done} of {items.length} done.
        </p>
      </div>
      <ul className="m-0 list-none p-0">{items.map((it) => <Row key={it.audit_id} item={it} onSaved={load} />)}</ul>
      {disagreements.length > 0 && (
        <section>
          <h2 className="mb-3 text-lg font-semibold">Where the crawler disagrees with you</h2>
          <table className="w-full text-sm">
            <thead className="border-b border-line text-left text-ink-2">
              <tr><th className="py-2 font-medium">Site</th><th className="font-medium">You (banner, accept, reject)</th><th className="font-medium">Crawler</th><th className="font-medium">Notes</th></tr>
            </thead>
            <tbody>
              {disagreements.map((d) => (
                <tr key={d.audit_id} className="border-b border-line/60">
                  <td className="py-2">{d.site}</td>
                  <td className="num">{d.human.banner_found ? "yes" : "no"}, {d.human.clicks_accept ?? "-"}, {d.human.clicks_reject ?? "-"}</td>
                  <td className="num">{d.crawler.banner_found ? "yes" : "no"}, {d.crawler.clicks_accept ?? "-"}, {d.crawler.clicks_reject ?? "-"}</td>
                  <td className="text-ink-2">{d.human.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </main>
  );
}
