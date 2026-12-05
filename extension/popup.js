// Popup: look up the current tab's site in the Reject Costs More API and show the latest result.
const DEFAULT_API = "http://localhost:5173";
const out = document.getElementById("out");

const el = (tag, attrs = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), attrs);
  node.append(...children);
  return node;
};

async function currentHost() {
  const forced = new URLSearchParams(location.search).get("host"); // used by the automated test
  if (forced) return forced;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const url = new URL(tab.url);
  if (!/^https?:$/.test(url.protocol)) throw new Error("This page is not a website.");
  return url.hostname.replace(/^www\./, "");
}

function clicks(n, banner) {
  if (!banner) return "-";
  return n === null ? "no way" : String(n);
}

function render(host, data, base) {
  out.replaceChildren(el("h1", {}, host));
  if (!data.found) {
    out.append(
      el("p", { className: "muted" }, "Not audited yet."),
      el("button", { onclick: () => chrome.tabs.create({ url: `${base}/?check=${encodeURIComponent(host)}` }) }, "Check this site"),
    );
    return;
  }
  const a = data.site.latest;
  if (!a.banner_found) {
    out.append(el("p", {}, "No cookie banner on the first screen."));
  } else {
    out.append(
      el("div", { className: "row" },
        el("div", {}, el("div", { className: "big accept" }, clicks(a.clicks_accept, true)), el("div", { className: "muted" }, "clicks to accept")),
        el("div", {}, el("div", { className: "big reject" }, clicks(a.clicks_reject, true)), el("div", { className: "muted" }, "clicks to reject")),
      ),
    );
    if (a.reject_less_prominent) out.append(el("p", {}, "The reject button is weaker than the accept button."));
  }
  const trackers = (a.trackers_before || []).filter((t) => t.requests > t.denied_pings).length;
  out.append(
    el("p", {}, `${trackers} tracker domain${trackers === 1 ? "" : "s"} before any click.`),
    el("p", { className: "muted" }, `Audited ${new Date(a.finished_at).toLocaleDateString()}. `,
      el("a", { href: data.page_url, target: "_blank" }, "Details")),
  );
}

(async () => {
  try {
    const { apiBase } = await chrome.storage.sync.get({ apiBase: DEFAULT_API });
    const host = await currentHost();
    const res = await fetch(`${apiBase}/api/lookup?host=${encodeURIComponent(host)}`);
    if (!res.ok) throw new Error(`The audit server answered ${res.status}.`);
    render(host, await res.json(), apiBase);
  } catch (err) {
    out.replaceChildren(el("p", {}, err.message), el("a", { href: "options.html", target: "_blank" }, "Settings"));
  }
})();
