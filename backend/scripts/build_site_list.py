"""Build a list of Quebec websites from the Tranco research ranking of top domains.

Takes the highest-ranked .ca / .quebec domains, fetches each homepage once, and keeps the
ones with a Quebec signal: a French page language, a Quebec postal code (G, H or J), or a
.qc.ca / .quebec address. Writes url,name,category,rank,signal as CSV.

    python scripts/build_site_list.py --tranco top-1m.csv --top 12000 --out ../sites/quebec_sites.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import html
import re
import zipfile
from pathlib import Path

import httpx

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
QC_POSTAL = re.compile(r"\b[GHJ]\d[A-Z][ -]?\d[A-Z]\d\b")
LANG_FR = re.compile(r"<html[^>]*\blang=[\"']?fr", re.I)
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
SKIP = re.compile(r"^(api|cdn|static|img|images|mail|smtp|ns\d?|dns|cloud|edge|assets|login|auth)\.")


def read_tranco(path: Path) -> list[tuple[int, str]]:
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            text = z.read(z.namelist()[0]).decode()
    else:
        text = path.read_text()
    rows = []
    for line in text.splitlines():
        rank, _, domain = line.partition(",")
        if domain.endswith((".ca", ".quebec")) and not SKIP.match(domain):
            rows.append((int(rank), domain.strip()))
    return rows


async def probe(client: httpx.AsyncClient, rank: int, domain: str, sem: asyncio.Semaphore) -> dict | None:
    async with sem:
        for url in (f"https://www.{domain}/", f"https://{domain}/"):
            try:
                r = await client.get(url)
            except Exception:
                continue
            if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
                continue
            body = r.text[:400_000]
            final = str(r.url)
            host = httpx.URL(final).host
            signal = ("qc-domain" if host.endswith((".qc.ca", ".quebec")) else
                      "lang-fr" if LANG_FR.search(body) else
                      "qc-postal-code" if QC_POSTAL.search(body) else None)
            if not signal:
                return None
            m = TITLE.search(body)
            name = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()[:80] if m else domain
            return {"url": f"https://{host}/", "name": name or domain, "category": "", "rank": rank, "signal": signal}
        return None


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tranco", required=True, type=Path)
    ap.add_argument("--top", type=int, default=12000, help="how many .ca domains to probe, best-ranked first")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--concurrency", type=int, default=24)
    args = ap.parse_args()

    domains = read_tranco(args.tranco)[: args.top]
    print(f"probing {len(domains)} domains")
    sem = asyncio.Semaphore(args.concurrency)
    async with httpx.AsyncClient(follow_redirects=True, timeout=12, headers={"User-Agent": UA}) as client:
        results = await asyncio.gather(*(probe(client, r, d, sem) for r, d in domains))
    seen, kept = set(), []
    for row in results:
        if row and row["url"] not in seen:
            seen.add(row["url"])
            kept.append(row)
    kept.sort(key=lambda r: r["rank"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["url", "name", "category", "rank", "signal"])
        w.writeheader()
        w.writerows(kept)
    by = {s: sum(1 for r in kept if r["signal"] == s) for s in ("qc-domain", "lang-fr", "qc-postal-code")}
    print(f"kept {len(kept)} Quebec sites: {by}")


if __name__ == "__main__":
    asyncio.run(main())
