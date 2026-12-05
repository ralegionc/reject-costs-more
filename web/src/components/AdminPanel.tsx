import { type FormEvent, useState } from "react";
import { adminToken, api } from "../api";

/** Owner controls. The token is checked by the server; the browser only stores it locally. */
export default function AdminPanel({ onChange }: { onChange: () => void }) {
  const [token, setToken] = useState(adminToken.get());
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [category, setCategory] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (fn: () => Promise<string>) => {
    setBusy(true);
    setMessage(null);
    try {
      setMessage({ ok: true, text: await fn() });
      onChange();
    } catch (e) {
      setMessage({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const add = (e: FormEvent) => {
    e.preventDefault();
    act(async () => {
      const site = await api.addSite(url, name, category);
      setUrl(""); setName("");
      return `Added ${site.url}. It is queued for its first audit.`;
    });
  };

  const input = "rounded-md border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-ink-2";
  const button = "rounded-md bg-ink px-3 py-1.5 text-sm font-medium text-surface disabled:opacity-50";

  return (
    <details className="rounded-lg border border-line bg-surface-2 p-4">
      <summary className="cursor-pointer text-sm text-ink-2">Owner controls</summary>
      <div className="mt-4 space-y-4">
        <label className="flex flex-wrap items-center gap-3 text-sm">
          Admin token
          <input type="password" value={token} className={input} autoComplete="off"
            onChange={(e) => { setToken(e.target.value); adminToken.set(e.target.value); }} />
        </label>
        <form onSubmit={add} className="flex flex-wrap gap-3">
          <input required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Website, e.g. example.ca" className={input} />
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name (optional)" className={input} />
          <input value={category} onChange={(e) => setCategory(e.target.value)} placeholder="Category (optional)" className={input} />
          <button disabled={busy} className={button}>Add and audit</button>
        </form>
        <button disabled={busy} className={button}
          onClick={() => act(async () => `Queued all ${(await api.runAll()).queued} sites.`)}>
          Audit every site now
        </button>
        {message && <p className={`text-sm ${message.ok ? "text-good" : "text-critical"}`}>{message.text}</p>}
      </div>
    </details>
  );
}
