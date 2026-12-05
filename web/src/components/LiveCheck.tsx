import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { type Audit, api, auditSocket, fullTrackers } from "../api";

type State =
  | { phase: "idle" }
  | { phase: "running"; auditId: number; siteId: number; steps: string[] }
  | { phase: "done"; auditId: number; siteId: number; steps: string[]; audit: Audit; failed: boolean }
  | { phase: "error"; message: string };

const verdict = (a: Audit) => {
  if (!a.banner_found) return "No cookie banner on the first screen.";
  const reject = a.clicks_reject === null ? "no way to reject was found" : `rejecting takes ${a.clicks_reject} click${a.clicks_reject > 1 ? "s" : ""}`;
  return `Accepting takes ${a.clicks_accept ?? "?"} click${a.clicks_accept === 1 ? "" : "s"}; ${reject}.`;
};

/** Audit any site on demand and watch the browser work, step by step, over a WebSocket. */
export default function LiveCheck({ initial }: { initial?: string }) {
  const [url, setUrl] = useState(initial ?? "");
  const [state, setState] = useState<State>({ phase: "idle" });
  const socket = useRef<WebSocket | null>(null);
  const started = useRef(false);

  useEffect(() => () => {
    const ws = socket.current;
    socket.current = null; // mark as closed on purpose, so its close is not reported as an error
    ws?.close();
  }, []);

  const follow = (auditId: number, siteId: number) => {
    socket.current?.close();
    setState({ phase: "running", auditId, siteId, steps: [] });
    const ws = auditSocket(auditId);
    socket.current = ws;
    ws.onmessage = (event) => {
      if (socket.current !== ws) return;
      const msg = JSON.parse(event.data);
      setState((prev) => {
        if (prev.phase !== "running") return prev;
        if (msg.type === "step") return { ...prev, steps: [...prev.steps, msg.message] };
        if (msg.type === "done") return { ...prev, phase: "done", audit: msg.audit, failed: msg.status === "error" };
        if (msg.type === "error") return { phase: "error", message: msg.message };
        return prev;
      });
    };
    ws.onerror = () => socket.current === ws && setState({ phase: "error", message: "Lost the live connection. The result will still appear on the site page." });
  };

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    if (!url.trim()) return;
    try {
      const r = await api.check(url.trim());
      follow(r.audit_id, r.site_id);
    } catch (err) {
      setState({ phase: "error", message: (err as Error).message });
    }
  };

  useEffect(() => {
    if (initial && !started.current) {
      started.current = true; // StrictMode runs effects twice in development; check only once
      submit();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const steps = state.phase === "running" || state.phase === "done" ? state.steps : [];

  return (
    <section className="rounded-lg border border-line bg-surface-2 p-5">
      <h2 className="text-lg font-semibold">Check any site</h2>
      <p className="mt-1 text-sm text-ink-2">A browser opens the site twice, refuses then accepts, and reports back. About a minute.</p>
      <form onSubmit={submit} className="mt-4 flex flex-wrap gap-3">
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="example.ca" aria-label="Website to check"
          className="min-w-64 flex-1 rounded-md border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-ink-2" />
        <button disabled={state.phase === "running"}
          className="rounded-md bg-ink px-4 py-2 text-sm font-medium text-surface disabled:opacity-50">
          {state.phase === "running" ? "Checking..." : "Check"}
        </button>
      </form>

      {state.phase === "error" && <p className="mt-3 text-sm text-critical">{state.message}</p>}

      {steps.length > 0 && (
        <ol className="mt-4 space-y-1 font-mono text-xs text-ink-2" aria-live="polite">
          {steps.map((s, i) => (
            <li key={i} className={i === steps.length - 1 && state.phase === "running" ? "text-ink" : ""}>
              <span className="mr-2 text-line">{String(i + 1).padStart(2, "0")}</span>{s}
            </li>
          ))}
        </ol>
      )}

      {state.phase === "done" && (
        <div className="mt-4 border-t border-line pt-4 text-sm">
          {state.failed ? (
            <p className="text-critical">The site could not be audited (it may block automated browsers or be down).</p>
          ) : (
            <>
              <p className="text-base text-ink">{verdict(state.audit)}</p>
              <p className="mt-1 text-ink-2">
                {fullTrackers(state.audit.trackers_before).length} tracker domain(s) before any click
                {state.audit.reject_less_prominent ? " · the reject button is weaker than accept" : ""}
              </p>
            </>
          )}
          <Link to={`/sites/${state.siteId}`} className="mt-2 inline-block text-ink-2 underline hover:text-ink">Full result</Link>
        </div>
      )}
    </section>
  );
}
