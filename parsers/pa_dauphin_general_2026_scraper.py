#!/usr/bin/env python3
"""Scrape Dauphin County PA 2026 General precinct results (official).

Source: https://elections.dauphincounty.gov/?key=42  (2026 General Election
Results, "OFFICIAL RESULTS"). Per contest the race page gives party-coded
candidates; "/PreceinctByBallot?key=42&race=<office>" gives every precinct's
Machine / Mail-in / Provisional / Total per candidate, which is what is written
(election_day = Machine, mail = Mail-in, provisional). Office text such as
"SENATOR IN THE GENERAL ASSEMBLY - SD34" is mapped to State Senate / district 34
etc. The "Representative in Congress" contest carries no district in the source
(blank). WRITE-IN1 rows become ``Write-ins``. The site has no registered-voter /
ballots-cast figures, so none are written.

Usage: python parsers/pa_dauphin_general_2026_scraper.py <out.csv>
"""
import csv, re, sys, urllib.parse
import requests
from bs4 import BeautifulSoup

BASE = "https://elections.dauphincounty.gov"
KEY = 42


def get(path):
    r = requests.get(BASE + path, timeout=60)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def office_of(text):
    t = " ".join(text.upper().split())
    if t.startswith("GOVERNOR"):
        return "Governor", ""
    if "CONGRESS" in t:
        return "U.S. House", ""
    m = re.search(r"SD\s*(\d+)", t)
    if "SENATOR" in t and m:
        return "State Senate", m.group(1)
    m = re.search(r"HD\s*(\d+)", t)
    if "REPRESENTATIVE" in t and m:
        return "State House", m.group(1)
    return t.title(), ""


def main():
    out = sys.argv[1]
    home = get(f"/?key={KEY}")
    races = []
    for a in home.find_all("a", href=True):
        m = re.match(rf"^/\?key={KEY}&race=(.+)$", a["href"].replace("&amp;", "&"))
        if m and m.group(1) not in races:
            races.append(m.group(1))
    rows = []
    for race in races:
        page = get(f"/?key={KEY}&race={race}")
        for tbl in page.find_all("table", id="tblRace"):
            head = tbl.find("span", class_="color-lightgrey font-weight-bolder")
            title = re.sub(r"\s*\(\s*Vote\s+For\s+\d+\s*\)", "", head.get_text(" ", strip=True), flags=re.I)
            party = {}
            for m in re.finditer(r"\b([A-Z]{3,5})\s+\.\s+([A-Z][A-Z .'\-]+?)\s+\d[\d,]*\s", tbl.get_text(" ", strip=True) + " "):
                party[m.group(2).strip()] = m.group(1)
            office, dist = office_of(title)
            bb = get(f"/PreceinctByBallot?key={KEY}&race={urllib.parse.quote(title)}")
            n = 0
            for t in bb.find_all("table"):
                trs = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr")]
                trs = [r for r in trs if any(r)]
                if len(trs) < 2 or "Machine" not in " ".join(trs[0]):
                    continue
                prec = " ".join(t.find_previous(string=lambda x: x and x.strip()).split())
                for r in trs[1:]:
                    if len(r) < 5:
                        continue
                    name = r[0].strip()
                    ed, ml, pv, tot = (int(x.replace(",", "")) for x in r[1:5])
                    if re.fullmatch(r"WRITE-IN\d*", name, re.I):
                        pty, cand = "", "Write-ins"
                    else:
                        pty, cand = party.get(name, ""), name
                        pty = {"LIBRT": "LIB", "LBR": "LIB"}.get(pty, pty)
                    rows.append(dict(county="Dauphin", precinct=prec, office=office, district=dist, party=pty,
                                     candidate=cand, votes=tot, election_day=ed, mail=ml, provisional=pv))
                n += 1
            print(f"{title}: {n} precincts", file=sys.stderr)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["county", "precinct", "office", "district", "party", "candidate", "votes",
                                           "election_day", "mail", "provisional"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {out}")


if __name__ == "__main__":
    main()
