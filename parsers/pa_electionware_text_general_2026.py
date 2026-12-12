#!/usr/bin/env python3
"""
Text-based 2026 PA general precinct parser for Electionware "Precinct Summary"
PDFs whose layouts do not fit the shared natural-pdf engine (single TOTAL
column, extra "VOTE %" column, statistics numbers printed above their labels,
wrapped write-in names, last-name-only Governor tickets, ...).

Works from ``pdftotext -layout``. For each precinct block it extracts
Registered Voters / Ballots Cast / Ballots Cast Blank plus every contest.
Trailing numeric tokens on a candidate row are read after dropping percent
tokens: 4 ints = total, election_day, mail, provisional; 1 int = total only
(breakdown columns left blank).

Office names: Governor / U.S. House / State Senate / State House are
normalised here; anything else goes through the county's 2025-general
``ElectionwareConfig`` when ``--county`` has one, else is title-cased as
printed. Governor tickets are reduced to the gubernatorial candidate; where the
report prints surnames only (Blair), the full name is restored from the
names printed in other counties' 2026 reports (SHAPIRO -> JOSH SHAPIRO, ...).

Usage:
    python parsers/pa_electionware_text_general_2026.py <County> <input.pdf> <output.csv>
"""

from __future__ import annotations

import csv
import importlib
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import electionware_precinct_np as eng  # noqa: E402
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

GOV_FULL = {"SHAPIRO": "JOSH SHAPIRO", "GARRITY": "STACY GARRITY", "KRAWCHUK": "KEN KRAWCHUK"}

BANNER = re.compile(
    r"^(Summary Results Report|Precinct Summary Results Report|OFFICIAL RESULTS|UNOFFICIAL RESULTS|"
    r"General Election|2026 General|General 2026|General November|November 3,? 2026|Precinct Summary - |"
    r"Report generated with|Page \d+|\d+ of \d+|Statistics|STATISTICS|Voter Turnout|"
    r"2026 OFFICIAL GENERAL ELECTION|2026 Federal General|.+ General Election 2026|November 3rd,? 2026|"
    r"- 11/\d+/\d{4}|Last Updated:|"
    r"General Election November|.+ GENERAL ELECTION)",
    re.I,
)
COLHDR = re.compile(r"^[A-Z/%\s\-]*$")  # no lowercase, no digits
HDR_TOKENS = {"TOTAL", "ELECTION", "DAY", "ABSENTEE", "MAIL", "IN", "PROVISIONAL", "PROVISIO", "NAL",
              "VOTE", "%", "ABS", "ELECTIO", "N", "ABSENTEE/", "/MAIL-IN", "MAIL-IN", "ABSENTEE/MAIL-IN",
              "AIL-IN", "ABSENTEE/M", "AL", "EARLY", "VOTING", "MAIL-IN/", "ABS/", "PROVISION", "/", "-"}
NUMTAIL = re.compile(r"^(.*?)((?:\s+[\d,]+(?:\.\d+)?%?)+)\s*$")
NUMONLY = re.compile(r"^\s*([\d,]+(?:\s+[\d,]+)*)\s*$")


def is_hdr(line: str) -> bool:
    toks = re.split(r"\s+", line.upper().strip())
    return all(t in HDR_TOKENS for t in toks if t)


def nums(tail: str):
    out = []
    for t in tail.split():
        if t.endswith("%") or "." in t:
            continue
        out.append(int(t.replace(",", "")))
    return out


def run(county: str, pdf: str):
    try:
        cfg = importlib.import_module(f"pa_{county.lower()}_general_2025_results_parser").CONFIG
    except Exception:
        cfg = None
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    lines = [l.rstrip() for l in text.replace("\f", "\n").split("\n")]
    # drop blanks but keep index relationships
    L = [l.strip() for l in lines if l.strip()]
    rows = []
    precinct = None
    office = district = None
    pending_stat = None
    expect_precinct = False
    last_precinct = None

    def add(off, dist, party, cand, v):
        tot = v[0]
        r = dict(county=county, precinct=precinct, office=off, district=dist, party=party, candidate=cand, votes=tot)
        if len(v) >= 4:
            r.update(election_day=v[1], mail=v[2], provisional=v[3])
        rows.append(r)

    i = 0
    while i < len(L):
        ln = L[i]
        nxt = L[i + 1] if i + 1 < len(L) else ""
        if re.match(r"^(Summary Results Report|Precinct Summary Results Report)", ln):
            expect_precinct = True
        if re.search(r"Page \d+ of\s*\d*|Precinct Summary - \d", ln):
            i += 1
            continue
        if BANNER.match(ln) or ln.startswith("Contest Totals") or ln.startswith("Total Votes Cast") or is_hdr(ln):
            i += 1
            continue
        if re.match(r"^Vote For", ln, re.I):
            i += 1
            continue
        if expect_precinct:
            precinct = (cfg.prettify_precinct(ln) if cfg else ln.title())
            expect_precinct = False
            if precinct != last_precinct:
                office = district = None
            last_precinct = precinct
            i += 1
            continue
        # Stats rows (numbers may precede label)
        m = re.match(r"^Registered Voters - Total\s+([\d,]+)", ln)
        if m:
            rows.append(dict(county=county, precinct=precinct, office="Registered Voters", district="", party="", candidate="", votes=int(m.group(1).replace(",", ""))))
            i += 1
            continue
        m = re.match(r"^Ballots Cast - (Total|Blank)\s*((?:[\d,]+\s*)*)$", ln)
        if m:
            vals = nums(m.group(2)) if m.group(2).strip() else pending_stat
            pending_stat = None
            if vals:
                add("Ballots Cast" if m.group(1) == "Total" else "Ballots Cast Blank", "", "", "", vals)
            i += 1
            continue
        if NUMONLY.match(ln):
            # numbers printed above a "Ballots Cast" label (or write-in wrap numbers)
            if nxt.startswith("Ballots Cast - "):
                pending_stat = nums(ln)
            i += 1
            continue
        # Office header
        if nxt.lower().startswith("vote for"):
            sw = statewide_handler(ln)
            if sw:
                office, district = sw
            elif cfg is not None:
                office, district = eng.normalize_office(ln, cfg)
            else:
                office, district = eng.title_case(ln), ""
            i += 1
            continue
        mt = NUMTAIL.match(ln)
        if mt and office is not None and precinct is not None:
            head = mt.group(1).strip()
            v = nums(mt.group(2))
            if not head or not v:
                i += 1
                continue
            if head.startswith("Write-In:") or head.upper() == "NOT ASSIGNED":
                i += 1
                continue
            if re.match(r"^[-.]|\d+/\d+/\d{4}\b|\bLast Updated\b", head):
                i += 1
                continue
            if head == "Write-In Totals":
                add(office, district, "", "Write-ins", v)
            elif head in ("Overvotes", "Undervotes"):
                add(office, district, "", head, v)
            elif head.upper() in ("YES", "NO"):
                add(office, district, "", head.capitalize(), v)
            else:
                pm = eng.PARTY_RE.match(head)
                if pm:
                    party, cand = pm.group(1).upper(), pm.group(2).strip()
                else:
                    party, cand = "", head
                if office == "Governor":
                    cand = re.sub(r"\s*/\s*.*$|\s+and\s+.*$|,\s*Governor\s*$", "", cand, flags=re.I)
                    cand = GOV_FULL.get(cand.upper(), cand)
                add(office, district, party, cand, v)
            i += 1
            continue
        if mt is None and re.match(r"^Write-In:", ln):
            i += 1
            continue
        # Otherwise: precinct name (first non-banner line after a page banner)
        if expect_precinct:
            precinct = (cfg.prettify_precinct(ln) if cfg else ln.title())
            expect_precinct = False
            if precinct != last_precinct:
                office = district = None
            last_precinct = precinct
        i += 1
    return [r for r in rows if not re.match(r"(Election Day|Precincts|Absentee|Ballots$|GOVERNOR|General November)", r['precinct'] or '')]


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    county, pdf, out = sys.argv[1:]
    rows = run(county, pdf)
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes"]
    if any("election_day" in r for r in rows):
        cols += ["election_day", "mail", "provisional"]
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
