#!/usr/bin/env python3
"""Parse Greene County PA 2026 General: CountySuite "Official Results by
Precinct" HTML (42 precinct sections concatenated, each with Ballots Cast -
Total / Blank and per-contest candidate blocks).

Token stream per precinct:
    <Precinct Name> Voting Precinct
    Ballots Cast - Total / (Ballots Cast Total) 100% 142        -> Ballots Cast row
    Ballots Cast - Blank / (No Party Specified) 0% 0            -> ignored
    Governor And Lieutenant Governor
    Dem Josh | Shapiro | (Democrat) | 35.3% | 49                -> candidate rows
    WRITE-IN | (No Party Specified) | 0.7% | 1                  -> Write-ins row

No registered-voters or vote-breakdown data is printed; party codes come from
the leading word (Dem/Rep/Lib/...) before the candidate name.

Usage:
    python parsers/pa_greene_general_2026_results_parser.py <input.html> <out.csv>
"""
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

PARTY_FULL = re.compile(r"^\((Democrat|Republican|Libertarian|Independent|Green|Constitution|No Party Specified)\)$", re.I)
PARTY_PREFIX = re.compile(r"^(Dem|Rep|Lib|Ind|Grn|Con)\s+(.+)$", re.I)
PARTY_BY_TOKEN = {"DEM": "DEM", "REP": "REP", "LIB": "LIB", "IND": "IND", "GRN": "GRN", "CON": "CST"}
PCT = re.compile(r"^[\d.]+%$")


def office_of(text: str):
    t = " ".join(text.split())
    up = t.upper()
    sw = statewide_handler(up)
    if sw:
        return sw
    if up.startswith("REPRESENTATIVE"):
        return ("State Representative", "")
    return (t.title(), "")


def main():
    html, out = sys.argv[1:3]
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(open(html, encoding="utf-8", errors="replace").read(), "html.parser")
    toks = [s.strip() for s in soup.stripped_strings]
    rows = []
    precinct = None
    office = None
    pending_office = ""
    i = 0
    state = None
    while i < len(toks):
        t = toks[i]
        i += 1
        if not t:
            continue
        if t.endswith("Voting Precinct"):
            precinct = t[: -len("Voting Precinct")].strip()
            office = None
            state = None
            continue
        if t == "Ballots Cast - Total" or t == "Ballots Cast -":
            state = "bc"
            continue
        if state == "bc":
            # tokens: Total|Blank, "(Ballots Cast Total)"|" (No...)", pct, value
            if t not in ("Total", "Blank"):
                continue
            kind = t
            t2 = toks[i] if i < len(toks) else ""
            if t2 == "(Ballots Cast Total)":
                if kind == "Total":
                    i += 1
                    if PCT.match(toks[i] if i < len(toks) else ""):
                        i += 1
                    if re.match(r"^\d+$", toks[i] if i < len(toks) else ""):
                        rows.append(dict(county="Greene", precinct=precinct, office="Ballots Cast", district="",
                                         party="", candidate="", votes=int(toks[i])))
                        i += 1
                state = None
            elif t2 == "(No Party Specified)":
                i += 2
                if i < len(toks) and re.match(r"^\d+$", toks[i]):
                    i += 1
                state = None
            continue
        # office header
        if re.match(r"^(Governor|Representative|Senator|Lieutenant Governor)", t):
            pending_office = t
            state = "office"
            continue
        if state == "office":
            if t == "District":
                pending_office += " District" if pending_office else ""
                office, dist = office_of(pending_office)
                state = "cand"
            elif t == "Candidate":
                office, dist = office_of(pending_office)
                state = "cand"
            elif t.startswith("("):
                # no district appended; office set from pending
                office, dist = office_of(pending_office)
                state = "cand"
                t = toks[i - 1]
            continue
        # candidate block
        if state == "cand":
            if t in ("Candidate", "Percent", "Votes"):
                continue
            if t.startswith("Ballots Cast -"):
                state = "bc"
                continue
            if re.match(r"^(Governor|Representative|Senator|Lieutenant Governor)", t):
                pending_office = t
                state = "office"
                continue
            pm = PARTY_PREFIX.match(t)
            if pm:
                party = PARTY_BY_TOKEN.get(pm.group(1).upper(), "")
                name = pm.group(2)
                # collect until (Party)
                while i < len(toks) and not PARTY_FULL.match(toks[i]):
                    name += " " + toks[i]
                    i += 1
                partyfull_party = PARTY_FULL.match(toks[i]).group(1) if i < len(toks) and PARTY_FULL.match(toks[i]) else ""
                if partyfull_party and not party:
                    party = PARTY_BY_TOKEN.get(partyfull_party.replace("(No Party Specified)", "").strip(), "") or party
                i += 1
                pct = toks[i] if i < len(toks) else ""
                if PCT.match(pct):
                    i += 1
                votes = toks[i] if i < len(toks) else ""
                i += 1
                cand = "Write-ins" if name.upper() == "WRITE-IN" else name.strip()
                rows.append(dict(county="Greene", precinct=precinct, office=office, district=dist,
                                 party="" if cand == "Write-ins" else party, candidate=cand, votes=int(votes)))
                continue
            if t == "WRITE-IN":
                while i < len(toks) and toks[i].startswith("("):
                    i += 1
                if i < len(toks) and PCT.match(toks[i]):
                    i += 1
                votes = toks[i] if i < len(toks) else ""
                i += 1
                dist2 = dist if office else ""
                rows.append(dict(county="Greene", precinct=precinct, office=office, district=dist2,
                                 party="", candidate="Write-ins", votes=int(votes)))
                continue
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes"]
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
