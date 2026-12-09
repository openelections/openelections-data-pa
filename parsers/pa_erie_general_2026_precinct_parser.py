#!/usr/bin/env python3
"""Parse Erie County PA 2026 General precinct results from the county's
"General Election Results by Precinct" Excel export.

Layout: sheet 'Registered Voters' (Precinct, Registered Voters, Ballots Cast,
turnout); then one sheet per contest: row 1 = contest title ("GOVERNOR AND
LIEUTENANT GOVERNOR ( 1)"), row 2 = candidate names, one per 4-column group
(Election Day, Mail-in, Provisional, Total Votes) starting at the third
column, row 3 = column labels, rows 4+ = precincts. Candidates before the
"Write-in" group are ballot candidates; the "Write-in" group (a total that already includes the named write-in groups
printed after it -- verified against the county summary) becomes the single ``Write-ins`` row. The
trailing countywide "Total"/"Cumulative" rows are skipped. The export carries
no party codes: ``party`` is filled afterwards by work2026g/assign_party.py.

Usage: python parsers/pa_erie_general_2026_precinct_parser.py <in.xlsx> <out.csv>
"""
import csv, re, sys
from pathlib import Path
import openpyxl
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

TOTAL = re.compile(r"^(total|cumulative|county|erie county)", re.I)


def main():
    src, out = sys.argv[1:3]
    wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
    rows = []
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes",
            "election_day", "mail", "provisional"]

    def add(p, o, d, cand, v, ed="", ml="", pr=""):
        rows.append(dict(county="Erie", precinct=p, office=o, district=d, party="", candidate=cand,
                         votes=v, election_day=ed, mail=ml, provisional=pr))

    for r in list(wb["Registered Voters"].iter_rows(values_only=True))[1:]:
        if not r[0] or TOTAL.match(str(r[0])):
            continue
        add(r[0], "Registered Voters", "", "", int(r[1]))
        add(r[0], "Ballots Cast", "", "", int(r[2]))
    for name in wb.sheetnames:
        if name in ("Table of Contents", "Registered Voters"):
            continue
        data = list(wb[name].iter_rows(values_only=True))
        title = re.sub(r"\s*\(\s*\d+\s*\)\s*$", "", str(data[0][0])).replace("–", " ")
        sw = statewide_handler(" ".join(title.split()))
        if sw:
            office, dist = sw
        else:
            office, dist = " ".join(title.split()).title(), ""
        names = [c for c in data[1] if c is not None]
        for r in data[3:]:
            if not r[0] or TOTAL.match(str(r[0])):
                continue
            prec = str(r[0]).strip()
            wr = [0, 0, 0, 0]
            seen_wr = False
            for gi, nm in enumerate(names):
                base = 2 + 4 * gi
                v = [int(x or 0) for x in r[base:base + 4]]
                if len(v) < 4:
                    continue
                if seen_wr:
                    continue  # named write-ins: detail of the "Write-in" total already taken
                if str(nm).strip().lower() in ("write-in", "write in"):
                    seen_wr = True
                    wr = v
                    continue
                cand = str(nm).strip()
                if office == "Governor":
                    cand = re.sub(r"\s*/.*$", "", cand)
                if cand.upper() in ("YES", "NO"):
                    cand = cand.capitalize()
                add(prec, office, dist, cand, v[3], v[0], v[1], v[2])
            if seen_wr and not any(str(n).strip().upper() in ("YES", "NO") for n in names):
                add(prec, office, dist, "Write-ins", wr[3], wr[0], wr[1], wr[2])
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
