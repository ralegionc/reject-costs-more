# Reject Costs More

**How many clicks does it take to say no to cookies on Quebec websites?**

Since September 2023, Quebec's Law 25 has required consent before a site tracks you. Every week a headless Chromium
in Montreal visits each site twice with a clean slate: once to refuse cookies by the shortest route, once to accept.
It counts the clicks, measures whether the reject button is drawn weaker than the accept button, and records which
trackers fire and which tracking cookies are set before you click and after you refuse. A dashboard shows the results,
anyone can check a site live, signed-in visitors can watch a site for changes, and a browser extension shows the
score for the site you are on.

## What it measures

| Measure | How |
|---|---|
| Clicks to reject | Shortest route: a reject button on the banner (1), or settings then reject (2), or settings, untick each pre-ticked box, then save (2 + boxes) |
| Clicks to accept | Same, for accepting |
| Weaker reject button | On the first screen: accept is a filled button and reject is not, or reject has under half the area, or reject text fails 3:1 contrast while accept passes. Raw size, contrast and styling are stored, so the rule can change without re-crawling |
| No way to reject | A banner was found but no route to refusing was |
| Trackers before any click | Requests to 63 hand-picked ad, analytics and session-replay domains before the banner is touched |
| Trackers and cookies after rejecting | The same list, plus tracking cookies (`_ga`, `_fbp`, ...) that appear after the reject click |
| Popups in front | A language or region chooser in front of the banner is closed first, and recorded |
| Consent tool | Recognised from its scripts or markup (21 tools, including OneTrust, Didomi and Cookiebot) |

Banners are found by visible buttons inside a container that talks about cookies (English or French), including
banners in iframes and in shadow DOM. Google Consent Mode's cookieless "denied" pings are counted separately.

**The browser presents itself as ordinary Chrome.** Some consent tools hide the banner from a browser whose
user agent says "HeadlessChrome": SAQ's Didomi banner, for one, only appears without that marker. Visitors see the
banner, so the audit must too.

## Is the crawler right?

The `/label` page draws a fixed random sample of 50 audited sites for a person to check by hand, in a private
window, without seeing the crawler's answers. The dashboard then reports how often the two agree and lists every
disagreement. Quote numbers only after this is done.

## Architecture

```
  browser / extension
         |
  +------v------+    /api/*, WebSocket    +--------------+      +---------+
  |    Caddy    |------------------------>|   FastAPI    |<---->|  Redis  |
  | HTTPS + the |                         | REST + live  |      | live    |
  |  React app  |                         | + GitHub     |      | steps,  |
  +-------------+                         |   sign-in    |      | limits  |
                                          +------+-------+      +----^----+
                                                 |                   |
                                          +------v-------+           |
                                          |   Postgres   |           |
                                          | sites, runs, |           |
                                          | audits/queue,|           |
                                          | labels, users|           |
                                          +------^-------+           |
                                                 |                   |
   Discord / email  <---- digest ------+---------+------+------------+
                                       |     worker     |
                                       |  Playwright +  |
                                       |   scheduler    |
                                       +----------------+
            Prometheus scrapes API and worker; Grafana shows queue, failures, timings.
```

Why each piece is there:

- **Playwright (Python)**: banners are built by JavaScript, so only a real browser sees them.
- **Postgres** holds history (the weekly comparison needs every past result) and is the job queue: workers claim
  audits with `SELECT ... FOR UPDATE SKIP LOCKED`, so any number of them can share it. Live checks get a higher
  priority and jump the weekly queue. A separate broker (RabbitMQ) was left out on purpose: every job is already a
  database row, and a second queue would only add a second source of truth.
- **Alembic** migrations run at startup (Compose) or in a pre-upgrade Job (Kubernetes).
- **FastAPI**: REST with OpenAPI docs at `/docs`, plus a WebSocket that streams a live check step by step. The
  database is the source of truth for progress; Redis pub/sub only wakes the socket instantly. Without Redis it
  falls back to one-second polling, so nothing breaks.
- **Redis** also keeps the per-visitor rate limit for live checks (5 an hour by default) shared across API processes.
- **GitHub OAuth + JWT session cookie** so visitors can watch sites and get an email when a banner changes.
- **Security**: owner actions need an admin token; submitted URLs are checked so the crawler cannot be pointed at
  private addresses (SSRF); cross-origin access is limited to public GET reads; `/metrics` is not exposed publicly.
- **React + TypeScript + Tailwind** dashboard; **Chrome extension** (Manifest V3) in `extension/`.
- **Caddy** serves the app, proxies the API and WebSocket, and gets HTTPS certificates automatically.
- **Prometheus + Grafana** (Compose profile `monitoring`): queue depth, audits per hour, audit time, API latency,
  hours since the last weekly run.

## Tests

- **Known-answer pages** (`backend/tests/fixtures`): fake banners whose answers are known in advance. They cover
  reject on the first screen, reject behind settings, pre-ticked boxes, no reject option, shadow DOM, iframes, a
  settings link that leaves the page, a tracker after rejecting, a region popup in front of the banner, a faint tiny
  reject link, and a tracking cookie set after rejecting.
- **API**: the live check (reuse, priority, rate limit with and without Redis), the WebSocket stream, GitHub sign-in
  with GitHub mocked, watching, labelling and agreement, the extension lookup, metrics, SSRF checks.
- **Extension**: the real extension loaded in Chromium, popup checked against a mocked API.
- **CI** (GitHub Actions): backend tests against a real Postgres service, the web build, Docker builds, `terraform
  validate` and `helm lint`.

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
```

## Sites

`sites/quebec_seed.csv` is 40 hand-picked sites. `sites/quebec_sites.csv` is built by
`backend/scripts/build_site_list.py` from the [Tranco](https://tranco-list.eu) research ranking: the best-ranked
`.ca` domains, kept if the homepage is in French, shows a Quebec postal code, or is on `.qc.ca` / `.quebec`. The
`signal` column says which. Postal codes also catch national companies headquartered in Quebec.

## Run locally without Docker

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.venv\Scripts\python.exe -m playwright install chromium

cd backend
..\.venv\Scripts\python.exe -m rcm.crawler.audit https://www.stm.info/     # audit one site

$env:SEED_FILE="..\sites\quebec_seed.csv"; ..\.venv\Scripts\python.exe -m rcm.worker
..\.venv\Scripts\python.exe run_dev.py                                    # API on :8000
cd ..\web; npm install; npm run dev                                       # dashboard on :5173
```

Load `extension/` in Chrome via chrome://extensions, Developer mode, "Load unpacked".

## Deploy

- **One server (recommended):** [deploy/oracle/README.md](deploy/oracle/README.md), Oracle Cloud Always Free.
  [deploy/terraform/oracle](deploy/terraform/oracle) creates the network and server for you.
- **Kubernetes:** [deploy/helm/reject-costs-more](deploy/helm/reject-costs-more), with a migration Job and KEDA
  scaling the workers from the number of queued audits in Postgres.

## Limits

- **One visit, one location, one browser.** Results are from a Montreal IP in Chromium with a French-Canadian locale.
  Sites can vary by visitor, A/B test or time of day.
- **Label matching can miss.** Icon-only or unusually worded buttons can read as "no way to reject" or be missed.
  The hand check measures how often.
- **"Weaker" is a rule of thumb.** It catches the common patterns (grey text link next to a coloured button), not
  every visual trick.
- **The tracker list is short on purpose.** A miss undercounts; it never flags a harmless request.
- **This measures design, not legality.** Whether a banner complies with Law 25 is for the Commission d'accès à
  l'information and the courts.
