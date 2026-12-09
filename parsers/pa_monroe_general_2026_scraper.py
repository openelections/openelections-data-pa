#!/usr/bin/env python3
"""Scrape Monroe County PA 2026 General precinct results (official).

Source: https://agencies2.monroecountypa.gov/ElectionResults?id=10 ("2026 General
Election Results are OFFICIAL"). Each contest page (``/ElectionResults/Contest?ct=<contest>&id=10``)
has a "View Results by District" table (district = precinct) with one column per
candidate (totals only -- no vote-method breakdown, no registered voters / ballots
cast). Party comes from the "NAME (PARTY)" text of the contest summary. Write-in
columns become ``Write-ins``. Contests mapped with the shared 2026 general
statewide handler.

Usage: python parsers/pa_monroe_general_2026_scraper.py <out.csv>
"""
import csv, re, sys, urllib.parse
from pathlib import Path
import requests
from bs4 import BeautifulSoup
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

BASE = "https://agencies2.monroecountypa.gov"
ID = 10
PARTY = {"DEMOCRATIC": "DEM", "REPUBLICAN": "REP", "LIBERTARIAN": "LIB", "GREEN": "GRN", "INDEPENDENT": "IND",
         "CONSTITUTION": "CST"}


def soup(path):
    r = requests.get(BASE + path, timeout=60)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def main():
    out = sys.argv[1]
    home = soup(f"/ElectionResults?id={ID}")
    cts = []
    for a in home.find_all("a", href=True):
        m = re.match(rf"^/ElectionResults/Contest\?ct=(.+)&id={ID}$", a["href"])
        if m and a["href"] not in cts:
            cts.append(a["href"])
    rows = []
    for href in cts:
        pg = soup(href)
        title = urllib.parse.unquote_plus(re.search(r"ct=(.+)&id", href).group(1))
        off, dist = statewide_handler(title) or (" ".join(title.split()).title(), "")
        text = pg.get_text(" ", strip=True)
        party = {m.group(1).strip(): PARTY.get(m.group(2).upper(), m.group(2).upper()[:3])
                 for m in re.finditer(r"([A-Z][A-Z .'\-]+?)\s+\(([A-Z]+)\)\s+\d", text)}
        n = 0
        for t in pg.find_all("table"):
            trs = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr")]
            trs = [r for r in trs if r]
            if not trs or trs[0][0] != "Districts" or len(trs[0]) < 2 or len(trs) < 3 or len(trs[0]) > 20:
                continue
            if any(len(r) > 20 for r in trs):
                continue  # outer wrapper table
            cands = trs[0][1:]
            for r in trs[1:]:
                if len(r) != len(cands) + 1:
                    continue
                n += 1
                for c, v in zip(cands, r[1:]):
                    if c.lower().startswith("write"):
                        p, cand = "", "Write-ins"
                    else:
                        p, cand = party.get(c, ""), c
                        if cand.upper() in ("YES", "NO"):
                            cand = cand.capitalize()
                    rows.append(dict(county="Monroe", precinct=r[0], office=off, district=dist, party=p,
                                     candidate=cand, votes=int(v.replace(",", ""))))
            break
        print(f"{title}: {n} precinct rows", file=sys.stderr)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["county", "precinct", "office", "district", "party", "candidate", "votes"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {out}")


if __name__ == "__main__":
    main()
