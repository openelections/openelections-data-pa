#!/usr/bin/env python3
"""Parse Jefferson County PA 2026 General precinct results (SOVC crosstab).

Sources: ``Jefferson County StatementOfVotesCast Official 2026 General.pdf``
(rotated-header crosstab, one block per precinct: Election Day / Mail-In /
Provisional / Total rows x candidate columns) and the county
``ElectionSummaryReport`` (ordered ballot candidates + party per contest, used
to name the rotated column headers).

PRIVACY REDACTION: the county prints "****" (Insufficient Turnout to Protect
Voter Privacy) for individual Election Day / Mail-In / Provisional cells of
small precincts (242 cells). The Total row is never redacted, so ``votes`` is
always the printed Total; a redacted method cell is written as ``*`` in the
election_day / mail / provisional column. Registered Voters and Ballots Cast come from the
turnout pages (Ballots Cast carries the same breakdown, "*" where redacted).
Write-in columns ("Qualified Write In" + "Unresolved") are summed per method
into one ``Write-ins`` row ("*" if any summand is redacted).
Because of the "*" cells this file intentionally does not satisfy the numeric
vote_breakdown_totals / file_format checks.

Usage: python parsers/pa_jefferson_general_2026_results_parser.py <sovc.pdf> <election_summary.pdf> <out.csv>
"""
import csv, re, subprocess, sys
from pathlib import Path
import pdfplumber
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

GOV_FULL = {"SHAPIRO": "Josh Shapiro", "GARRITY": "Stacy Garrity", "KRAWCHUK": "Ken Krawchuk"}
METHODS = {"Election Day": "election_day", "Mail-In": "mail", "Provisional": "provisional", "Total": "votes"}
TAG = re.compile(r"\((dem|rep|lib|grn|ind|cst|con|non)\)", re.I)
COLS = ["county", "precinct", "office", "district", "party", "candidate", "votes", "election_day", "mail", "provisional"]


def dec(cell):
    return " ".join(l[::-1] for l in reversed((cell or "").split("\n"))).strip()


def val(x):
    x = (x or "").strip()
    if "*" in x:
        return "*"
    return int(x.replace(",", "")) if x else None


def addv(a, b):
    return "*" if "*" in (a, b) else a + b


def summary(path):
    text = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, check=True).stdout
    cs = []
    for ln in text.split("\n"):
        if "(Vote for" in ln:
            cs.append([])
        m = re.match(r"^(\S.*?)\s{2,}(DEM|REP|LIB|GRN|IND|CST|CON)\s+[\d,]+", ln)
        if m and cs:
            cs[-1].append((m.group(1).strip(), m.group(2)))
    return cs


def blocks(table):
    """yield (precinct, {method: row}) from a crosstab table."""
    cur = None
    out = []
    for r in table[1:]:
        lab = (r[0] or "").replace("\n", " ").strip()
        if not lab:
            continue
        if lab.upper().startswith(("JEFFERSON COUNTY", "CUMULATIVE")):
            cur = None  # countywide / cumulative roll-ups are not precincts
            continue
        if lab in METHODS:
            if cur is not None and out:
                out[-1][1][lab] = r
        else:
            cur = lab
            out.append((cur, {}))
    return out


def main():
    pdf_path, sum_path, out = sys.argv[1:4]
    summ = summary(sum_path)
    text = subprocess.run(["pdftotext", "-layout", pdf_path, "-"], capture_output=True, text=True, check=True).stdout
    page, heads = 0, []
    for ln in text.split("\n"):
        pm = re.search(r"Page:\s+(\d+)\s+of\s+\d+", ln)
        if pm:
            page = int(pm.group(1)) - 1
        m = re.match(r"^(.*?)\s*\(Vote for\s+\d+\)", ln.strip())
        if m and (page, m.group(1)) not in heads:
            heads.append((page, m.group(1)))
    rows = []
    with pdfplumber.open(pdf_path) as pdf:
        first = heads[0][0]
        for i in range(first):  # turnout pages
            for t in pdf.pages[i].extract_tables():
                for prec, ms in blocks(t):
                    rv = val(ms["Total"][1])
                    rows.append(dict(county="Jefferson", precinct=prec, office="Registered Voters", votes=rv))
                    d = {METHODS[k]: val(ms[k][2]) for k in METHODS if k in ms}
                    rows.append(dict(county="Jefferson", precinct=prec, office="Ballots Cast", **d))
        for hi, (pg, title) in enumerate(heads):
            end = heads[hi + 1][0] if hi + 1 < len(heads) else len(pdf.pages)
            office, dist = statewide_handler(title.replace(" - ", " ")) or (" ".join(title.split()).title(), "")
            cands = summ[hi] if hi < len(summ) else []
            data = {}  # prec -> key -> {field: v}
            order = []
            for i in range(pg, end):
                for t in pdf.pages[i].extract_tables():
                    colmap = []
                    for ci, cell in enumerate(t[0]):
                        if ci == 0 or not cell:
                            continue
                        d = dec(cell)
                        low = d.lower()
                        if TAG.search(d):
                            hit = next(((n, p) for n, p in cands if n.split("/")[0].split()[-1].lower() in low
                                        and p.lower() == TAG.search(d).group(1).lower()), None)
                            if hit is None:
                                sys.exit(f"unmatched column {d!r} p{i+1} {cands}")
                            colmap.append((ci, hit))
                        elif "qualified" in low or "unresolved" in low:
                            colmap.append((ci, "W"))
                    if not colmap:
                        continue
                    for prec, ms in blocks(t):
                        for ci, key in colmap:
                            for mname, f in METHODS.items():
                                if mname not in ms or ci >= len(ms[mname]):
                                    continue
                                v = val(ms[mname][ci])
                                if v is None:
                                    continue
                                slot = data.setdefault(prec, {}).setdefault(key, {})
                                slot[f] = addv(slot[f], v) if (key == "W" and f in slot) else v
                        if prec not in order:
                            order.append(prec)
            for prec in order:
                for key, f in data[prec].items():
                    if key == "W":
                        cand, party = "Write-ins", ""
                    else:
                        cand, party = key[0], key[1]
                        if office == "Governor":
                            cand = GOV_FULL.get(cand.split("/")[0].strip().upper(), cand.split("/")[0].strip())
                    rows.append(dict(county="Jefferson", precinct=prec, office=office, district=dist, party=party,
                                     candidate=cand, **f))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, restval="")
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
