#!/usr/bin/env python3
"""
Parse a Clarity/"ElectionResult" detail.xml snapshot for the 2026 PA general
election (Beaver, Crawford, York) into the standard precinct CSV.

Per <Contest>: office via the shared 2026 general statewide handler
(Governor / U.S. House / State Senate / State House + district), otherwise
the contest text as printed (title-cased). Per <Choice>: ballot candidates
are those carrying a real party attribute; every party-less / "NON" choice is a
write-in. Write-ins are aggregated into one ``Write-ins`` row per precinct
(York prints a ``Write-in (Total)`` choice that already includes every named
and "SCATTERED" write-in below it, so only that choice is used there;
Crawford/Beaver have no such total so all party-less choices are summed).
Governor tickets ("A // B", "A and B", "A / B", "DEM A / B") are cut to the
gubernatorial candidate. Over/Undervotes (contest-level VoteTypes) become
``Overvotes`` / ``Undervotes`` rows (no breakdown). Registered Voters and
Ballots Cast come from the <VoterTurnout><Precinct totalVoters ballotsCast>
block (no breakdown).

Vote breakdown columns: election_day, mail (mail-in/absentee), provisional.

Usage:
    python parsers/pa_clarity_detail_general_2026.py <County> <detail.xml> <out.csv>
"""
from __future__ import annotations

import csv
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

TICKET = re.compile(r"\s*(//|/)\s*.*$|\s+and\s+.*$|\s+-\s+.*$", re.I)
FULL_PARTY = {"DEMOCRATIC": "DEM", "REPUBLICAN": "REP", "LIBERTARIAN": "LIB",
              "GREEN": "GRN", "CONSTITUTION": "CST"}


def office_of(text: str):
    t = " ".join(text.replace("GONGRESS", "CONGRESS").replace(",", " ").split())
    sw = statewide_handler(t)
    if sw:
        return sw
    return (t.title(), "")


def vt_kind(name: str):
    n = name.lower()
    if "election day" in n:
        return "election_day"
    if "mail" in n or "absentee" in n:
        return "mail"
    if "provisional" in n:
        return "provisional"
    return None


def main():
    county, xml, out = sys.argv[1:4]
    root = ET.parse(xml).getroot()
    rows = []
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes",
            "election_day", "mail", "provisional"]

    def add(prec, off, dist, party, cand, votes, ed="", mail="", prov=""):
        rows.append(dict(county=county, precinct=prec, office=off, district=dist, party=party,
                         candidate=cand, votes=votes, election_day=ed, mail=mail, provisional=prov))

    for p in root.find("VoterTurnout/Precincts"):
        n = p.get("name")
        add(n, "Registered Voters", "", "", "", int(p.get("totalVoters")))
        add(n, "Ballots Cast", "", "", "", int(p.get("ballotsCast")))

    for c in root.findall("Contest"):
        off, dist = office_of(c.get("text"))
        precs = None
        wr = {}  # precinct -> [votes, ed, mail, prov] for write-ins
        has_total = any(re.match(r"write-in \(total\)", ch.get("text", ""), re.I) for ch in c.findall("Choice"))
        for ch in c.findall("Choice"):
            party = ch.get("party")
            if party:
                party = FULL_PARTY.get(party.upper(), party)
            text = ch.get("text").strip()
            real = party not in (None, "", "NON")
            per = {}  # precinct -> dict
            for vt in ch.findall("VoteType"):
                k = vt_kind(vt.get("name"))
                for pr in vt.findall("Precinct"):
                    d = per.setdefault(pr.get("name"), dict(election_day=0, mail=0, provisional=0))
                    if k:
                        d[k] += int(pr.get("votes"))
            if not real:
                if has_total and not re.match(r"write-in \(total\)", text, re.I):
                    continue
                for pn, d in per.items():
                    w = wr.setdefault(pn, dict(election_day=0, mail=0, provisional=0))
                    for k in d:
                        w[k] += d[k]
                continue
            cand = re.sub(r"^(DEM|REP|LIB|IND|GRN|NON)\s+", "", text)
            cand = re.sub(r"^\(\d+\)\s+", "", cand)  # ticket line number
            if off == "Governor":
                cand = TICKET.sub("", cand)
                # Delaware prints the Lt. Gov half with no separator
                cand = re.sub(r"\s+(AUSTIN DAVIS|JASON RICHEY|JOHN THOMAS)\s*$", "", cand, flags=re.I)
            if text.upper() in ("YES", "NO"):
                cand = text.capitalize()
                party = ""
            for pn, d in per.items():
                add(pn, off, dist, party if real and cand not in ("Yes", "No") else "", cand,
                    d["election_day"] + d["mail"] + d["provisional"], d["election_day"], d["mail"], d["provisional"])
        for pn, d in wr.items():
            add(pn, off, dist, "", "Write-ins", d["election_day"] + d["mail"] + d["provisional"],
                d["election_day"], d["mail"], d["provisional"])
        for vt in c.findall("VoteType"):
            nm = vt.get("name")
            if nm in ("Overvotes", "Undervotes"):
                for pr in vt.findall("Precinct"):
                    add(pr.get("name"), off, dist, "", nm, int(pr.get("votes")))

    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
