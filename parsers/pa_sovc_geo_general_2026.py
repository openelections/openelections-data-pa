#!/usr/bin/env python3
"""
Parse Dominion "Statement of Votes Cast by Geography" / "Official Results by
Precinct" PDFs (Bucks, Wayne, Lycoming) for the 2026 PA general election.

Source layout (pdftotext -layout): "Precinct <name>" boundary lines; contest
header "OFFICE (Vote for N)" (Lycoming appends ", N registered voters,
turnout P%"; Bucks/Wayne print a following "N ballots (a over voted ballots,
b overvotes, c undervotes), R registered voters, turnout P%" line); candidate
lines "Name  votes  pct%  ED  MI  PR"; "Write-in", "Total", and (Bucks)
"Overvotes"/"Undervotes" lines.

Output: Registered Voters (every precinct); Ballots Cast where the report
prints a ballots figure (Bucks/Wayne; Lycoming prints only turnout %, so no
Ballots Cast row is derived); per-contest candidate rows with election_day /
mail (MI) / provisional (PR); one ``Write-ins`` row; Overvotes/Undervotes rows
where printed. These reports print NO party codes: ``party`` is left blank here
and filled afterwards by work2026g/assign_party.py from nominee lists already
published in the repo's 2026 files.

Usage: python parsers/pa_sovc_geo_general_2026.py <County> <input.pdf> <out.csv>
"""
from __future__ import annotations
import csv, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

SKIP = re.compile(r"^(Statement of Votes Cast|Jurisdiction Wide|All Precincts|Total Ballots Cast|Overall|Turnout:|"
                  r"\d+ precincts reported|Choice\b|Official Results by Precinct|November 3, 2026|.* County\s*$|"
                  r"[A-Z ]+ COUNTY, NOVEMBER|Page:)", re.I)
HDR = re.compile(r"^(.*?)\s*\(Vote for (\d+)\)(?:,\s*([\d,]+) registered voters, turnout ([\d.]+)%)?\s*$")
BAL = re.compile(r"^([\d,]+) ballots \(([\d,]+) over voted ballots, ([\d,]+) overvotes, ([\d,]+) undervotes\), ([\d,]+) registered voters")
DATA = re.compile(r"^(.+?)\s+([\d,]+)\s+[\d.]+%\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)$")
I = lambda s: int(s.replace(",", ""))


def office_of(text):
    t = re.sub(r"\((\d+)(?:st|nd|rd|th) District\)", r"\1TH DISTRICT", text, flags=re.I)
    t = re.sub(r"`?\s*(\d+)\s+Dist\b", r" District \1", t, flags=re.I)
    sw = statewide_handler(t.strip())
    if sw:
        return sw
    return (" ".join(text.split()).title(), "")


def main():
    county, pdf, out = sys.argv[1:4]
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    rows = []
    prec = None; off = dist = None; stats_done = set()
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes", "election_day", "mail", "provisional"]

    def add(o, d, cand, v, ed="", ml="", pr=""):
        rows.append(dict(county=county, precinct=prec, office=o, district=d, party="", candidate=cand,
                         votes=v, election_day=ed, mail=ml, provisional=pr))

    for raw in text.replace("\f", "\n").split("\n"):
        ln = raw.strip()
        if not ln:
            continue
        if ln == "All Precincts":  # countywide roll-up section follows the last precinct
            prec = None
            continue
        m = re.match(r"^Precinct\s+(.+)$", ln)
        if m and not SKIP.match(ln):
            prec = m.group(1).strip(); off = None
            continue
        if SKIP.match(ln) or prec is None:
            continue
        m = HDR.match(ln)
        if m:
            off, dist = office_of(m.group(1))
            if m.group(3) and prec not in stats_done:
                stats_done.add(prec)
                rows.append(dict(county=county, precinct=prec, office="Registered Voters", district="", party="",
                                 candidate="", votes=I(m.group(3)), election_day="", mail="", provisional=""))
            continue
        m = BAL.match(ln)
        if m and off:
            if prec not in stats_done:
                stats_done.add(prec)
                rows.append(dict(county=county, precinct=prec, office="Registered Voters", district="", party="",
                                 candidate="", votes=I(m.group(5)), election_day="", mail="", provisional=""))
                rows.append(dict(county=county, precinct=prec, office="Ballots Cast", district="", party="",
                                 candidate="", votes=I(m.group(1)), election_day="", mail="", provisional=""))
            continue
        if off is None:
            continue
        m = re.match(r"^(Overvotes|Undervotes)\s+([\d,]+)$", ln)
        if m:
            add(off, dist, m.group(1), I(m.group(2)))
            continue
        m = DATA.match(ln)
        if m:
            name = m.group(1).strip()
            if name == "Total":
                continue
            if name.lower() == "write-in":
                name = "Write-ins"
            elif off == "Governor":
                name = re.sub(r"\s*/.*$", "", name)
            if name.upper() in ("YES", "NO"):
                name = name.capitalize()
            add(off, dist, name, I(m.group(2)), I(m.group(3)), I(m.group(4)), I(m.group(5)))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
