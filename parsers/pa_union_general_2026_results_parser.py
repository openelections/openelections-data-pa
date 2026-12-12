#!/usr/bin/env python3
"""
Union County 2026 PA general: per-precinct "Precinct Summary Report" PDFs
(one file per precinct, single Total column incl. percent).

  Registered Voters 752 - Total Ballots 411 : 54.65%
  GOVERNOR / Vote For 1 / Total Votes N
   JOSH SHAPIRO (DEM)   78   18.98%
   Write-in             0    0%

Office headers hit the shared 2026 statewide handler (REP IN CONGRESS 15TH);
"GENERAL ASSEMBLY <n>" is a State House district. Output columns have no
breakdown (source prints total only).

Usage:
    python parsers/pa_union_general_2026_results_parser.py <pdf-dir> <out.csv>
"""
import csv
import glob
import re
import sys

sys.path.insert(0, __import__("pathlib").Path(__file__).resolve().parent)
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

PRIMARY = {"Buffalo_1": "Buffalo District 1", "Buffalo_2": "Buffalo District 2",
           "East_Buffalo_1": "East Buffalo District 1", "East_Buffalo_2": "East Buffalo District 2",
           "East_Buffallo_3": "East Buffalo District 3", "East_Buffalo_3": "East Buffalo District 3",
           "East_Buffalo_4": "East Buffalo District 4", "Kelly_1": "Kelly District 1",
           "Kelly_2": "Kelly District 2", "Lewisburg_1": "Lewisburg Ward 1",
           "Lewisburg_2": "Lewisburg Ward 2", "Lewisburg_3": "Lewisburg Ward 3",
           "Lewisburg_4": "Lewisburg Ward 4", "Mifflinburg_East": "Mifflinburg East Precinct",
           "Mifflinburg_West": "Mifflinburg West Precinct", "New_Berlin": "New Berlin",
           "White_Deer_1": "White Deer District 1", "White_Deer_2": "White Deer District 2",
           "White_Deer_3": "White Deer District 3", "White_Deer_4": "White Deer District 4"}


def main():
    pdfdir, out = sys.argv[1:3]
    rows = []
    for pdf in sorted(glob.glob(f"{pdfdir}/Union County Precinct Summary* 2026 General.pdf")):
        tag = re.search(r"Precinct Summary (.+?) 2026 General", pdf).group(1)
        precinct = PRIMARY.get(tag, tag.replace("_", " "))
        import subprocess
        text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
        L = [l.strip() for l in text.replace("\f", "\n").split("\n") if l.strip()]
        st = re.search(r"Registered Voters\s+([\d,]+) - Total Ballots\s+([\d,]+)", text)
        if not st:
            print("no voters line:", pdf); continue
        rows.append(dict(county="Union", precinct=precinct, office="Registered Voters", district="",
                         party="", candidate="", votes=int(st.group(1).replace(",", ""))))
        rows.append(dict(county="Union", precinct=precinct, office="Ballots Cast", district="",
                         party="", candidate="", votes=int(st.group(2).replace(",", ""))))
        office = district = None
        for ln in L:
            up = ln.upper()
            if ln == "---" or re.match(r"^(GENERAL ELECTION|UNION COUNTY|NOVEMBER|Unofficial|Page |Election Day|LEWIS$)", ln):
                continue
            m = re.match(r"^(GENERAL ASSEMBLY)\s+(\d+)$", up)
            if m:
                office, district = "State House", m.group(2)
                continue
            if re.match(r"^[A-Z][A-Z &/0-9.]+$", ln):
                sw = statewide_handler(ln)
                if sw:
                    office, district = sw
                else:
                    office, district = None, None
                continue
            if re.match(r"^Vote For \d", ln, re.I) or re.match(r"^Total Votes\b", ln, re.I):
                continue
            m = re.match(r"^(.+?)\s+\((DEM|REP|LIB|IND|GRN|NON)\)\s+([\d,]+)\s+[\d.]+%?\s*$", ln, re.I)
            if m:
                cand = re.sub(r"\s*\((DEM|REP|LIB|IND|GRN|NON)\)\s*$", "", m.group(1).strip()).strip()
                rows.append(dict(county="Union", precinct=precinct, office=office, district=district,
                                 party=m.group(2).upper(), candidate=cand, votes=int(m.group(3).replace(",", ""))))
                continue
            m = re.match(r"^Write-?in\b.*?\s(\d[\d,]*)\s+[\d.]+%?\s*$", ln, re.I)
            if m and office:
                rows.append(dict(county="Union", precinct=precinct, office=office, district=district,
                                 party="", candidate="Write-ins", votes=int(m.group(1).replace(",", ""))))
            else:
                m2 = re.match(r"^(YES|NO)\b.*?\s(\d[\d,]*)\s*$", ln, re.I)
                if m2 and office:
                    rows.append(dict(county="Union", precinct=precinct, office=office, district=district,
                                     party="", candidate=ln.split()[0].capitalize(), votes=int(m2.group(2).replace(",", ""))))
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes"]
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
