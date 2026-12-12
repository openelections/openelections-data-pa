#!/usr/bin/env python3
"""Parse Bedford County PA 2026 General precinct results.

Source: Bedford County Certified SOVC Report 2026 General.pdf (Dominion SOVC
crosstab with rotated candidate-column headers) plus the county's Certified
Election Summary Report Official 2026 General.pdf, which supplies the
canonical per-contest candidate names/parties.

The rotated headers of the crosstab jumble candidate names when they wrap, so
this parser maps each extracted column to a canonical name by token overlap
(order-insensitive), cuts Governor tickets to the gubernatorial candidate,
aggregates qualified write-in candidate columns into one Write-ins row, and
takes Registered Voters / Ballots Cast from the SOVC front-page precinct list.
Table/row logic is shared with pa_bedford_primary_2026_results_parser.py.

Usage:
    python parsers/pa_bedford_general_2026_results_parser.py <sov.pdf> <summary.pdf> <out.csv>
"""
import csv
import re
import subprocess
import sys
from pathlib import Path

import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pa_bedford_primary_2026_results_parser as bp  # noqa: E402

bp.HEADER_RE = re.compile(
    r"^(Governor(?: and Lieutenant Governor)?|Representative in Congress"
    r"|Senator in the General Assembly|Representative in the General Assembly)"
    r"\s*(?:-\s*(\d+)\w*\s*(?:Congressional|Senatorial|Legislative)?\s*District)?"
    r"\s*\(Vote for\s+\d+\)\s*$",
    re.IGNORECASE,
)
bp.OFFICE_MAP = {
    "GOVERNOR": ("Governor", False),
    "REPRESENTATIVE IN CONGRESS": ("U.S. House", True),
    "SENATOR IN THE GENERAL ASSEMBLY": ("State Senate", True),
    "REPRESENTATIVE IN THE GENERAL ASSEMBLY": ("State House", True),
}
bp.FIELDNAMES = ["county", "precinct", "office", "district", "party", "candidate", "votes"]
# keep qualified-write-in candidate columns (aggregated to Write-ins in main)
_orig_non_candidate = bp.is_non_candidate_column


def keep_qualified_wi(name: str) -> bool:
    up = name.upper()
    if "UNRESOLVED" in up or "UNSOLVED" in up:
        return True
    if "QUALIFIED" in up or "WRITE-IN" in up or "WRITE IN" in up:
        return False  # treat as a qualified write-in candidate column
    return _orig_non_candidate(name)


bp.is_non_candidate_column = keep_qualified_wi

STOP = {"in", "write", "qualified", "unresolved", "total", "votes", "scatter", "writein", "writein"}


def toks(name: str):
    n = re.sub(r"\((?:DEM|REP|LIB|GRN|IND|CST|NON)\)", " ", name.upper())
    return frozenset(t for t in re.split(r"[^A-Z0-9]+", n) if t and t not in STOP)


def summary_candidates(summary_pdf: str) -> dict:
    """contest title -> [(candidate, party), ...] in order, from the county summary."""
    txt = subprocess.run(["pdftotext", "-layout", summary_pdf, "-"], capture_output=True, text=True, check=True).stdout
    out: dict[str, list] = {}
    cur = None
    for ln in txt.splitlines():
        s = ln.strip()
        m = re.match(r"^([A-Z][A-Za-z].*?)\s*\(Vote for\s+\d+\)\s*$", s)
        if m:
            cur = m.group(1).strip()
            out.setdefault(cur, [])
            continue
        m = re.match(r"^(.+?)\s+(DEM|REP|LIB|GRN|IND|CST)\s+([\d,]+)\s*$", s)
        if m and cur:
            out[cur].append((m.group(1).strip(), m.group(2)))
    return out


def normalize_contest(title: str):
    up = re.sub(r"\s+", " ", title.upper().strip())
    district = ""
    dm = re.search(r"-\s*(\d+)\w*\s", up)
    if dm:
        district = str(int(dm.group(1)))
    if up.startswith("GOVERNOR"):
        return "Governor", ""
    if up.startswith("REPRESENTATIVE IN CONGRESS"):
        return "U.S. House", district
    if up.startswith("SENATOR"):
        return "State Senate", district
    if up.startswith("REPRESENTATIVE"):
        return "State House", district
    return title, district


def main(argv):
    global _PARTY
    _PARTY = {}
    if len(argv) != 4:
        sys.exit(f"Usage: {Path(argv[0]).name} <sovc.pdf> <summary.pdf> <out.csv>")
    sovc, summ, out_path = argv[1:4]

    canon = {}
    for title, cands in summary_candidates(summ).items():
        office, district = normalize_contest(title)
        party_by_name = {}
        for cand, party in cands:
            c = re.sub(r"\s*WRITE-IN\s*$", "", cand, flags=re.I)
            if party == "WRITE-IN":
                continue
            canon.setdefault(office, []).append(c)
            party_by_name[c] = party
        _PARTY[office] = party_by_name

    rows = bp.parse_bedford(Path(sovc))
    # map extracted (jumbled) candidate names to canonical names via token overlap
    for off in list({r["office"] for r in rows}):
        canonical = canon.get(off) or []
        ctok = {c: toks(c) for c in canonical}
    for r in rows:
        cand = r["candidate"]
        lower = cand.lower()
        if "qualified" in lower or "unresolved" in lower or re.search(r"\bwrite\b", lower) or "write-in" in lower:
            r["candidate"] = "Write-ins"
            continue
        t = toks(cand)
        best, bs = None, 0
        for c in canon.get(r["office"], []):
            ct = ctok.get(c) or toks(c)
            ov = len(t & ct)
            if ov > bs:
                best, bs = c, ov
        if best and bs >= max(2, len(t) - 1):
            r["candidate"] = best
        elif canonical and len(canonical) > 0:
            print(f"UNMATCHED candidate in {r['office']}: {cand!r} (tokens {sorted(t)})")
    # drop rows still unmatched after mapping (duplicate jumbled copies)
    rows = [r for r in rows if r["candidate"] not in
            ("Write-In Totals", "Total Votes", "In Write Qualified")]
    # aggregate write-ins per precinct/contest
    agg = {}
    for r in rows:
        if r["candidate"] == "Write-ins":
            agg[(r["precinct"], r["office"], r["district"])] = agg.get((r["precinct"], r["office"], r["district"]), 0) + int(r["votes"])
    rows = [r for r in rows if r["candidate"] != "Write-ins"]
    for r in rows:
        v = agg.pop((r["precinct"], r["office"], r["district"]), None)
        if v is not None:
            rows.append(dict(r, candidate="Write-ins", party="", votes=v))
            agg.pop((r["precinct"], r["office"], r["district"]), None)
    for (p, o, d), v in agg.items():
        rows.append({"county": "Bedford", "precinct": p, "office": o, "district": d,
                     "party": "", "candidate": "Write-ins", "votes": v})
    # governor ticket cut + party from summary
    for r in rows:
        if r["office"] == "Governor":
            r["candidate"] = re.sub(r"/.*$", "", r["candidate"]).strip()
        party_by = _PARTY.get(r["office"], {})
        r["party"] = party_by.get(r["candidate"], "")
    # Registered Voters / Ballots Cast from the SOVC front pages
    rv = {}
    with pdfplumber.open(sovc) as pdf:
        for page in pdf.pages:
            for tbl in page.extract_tables():
                h = [re.sub(r"\s+", " ", (c or "")) for c in (tbl[0] or [])]
                if not h or not h[0].strip().startswith("Precinct"):
                    if h and "TSAC SEMIT" in h[1].upper().replace(" ", ""):
                        break
                    continue
                if len(h) < 3 or "%" not in h[-1]:
                    break
                for row in tbl[1:]:
                    label = re.sub(r"\s+", " ", (row[0] or "")).strip()
                    if not label or label.upper().startswith("BEDFORD") or label.upper().startswith("PAGE"):
                        continue
                    if row[1] and row[2]:
                        rv[label] = (int(row[2].replace(",", "")), int(row[1].replace(",", "")))
                else:
                    continue
                break
            else:
                continue
            break
    all_rows = []
    for p, (rv_n, bc_n) in ((k, (v[1], v[0])) for k, v in rv.items()):
        all_rows.append({"county": "Bedford", "precinct": p, "office": "Registered Voters",
                         "district": "", "party": "", "candidate": "", "votes": rv_n})
        all_rows.append({"county": "Bedford", "precinct": p, "office": "Ballots Cast",
                         "district": "", "party": "", "candidate": "", "votes": bc_n})
    # align contest-table precinct spelling to the SOVC list
    all_rows.extend(rows)
    with open(out_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=bp.FIELDNAMES)
        w.writeheader()
        for r in all_rows:
            w.writerow({k: r.get(k, "") for k in bp.FIELDNAMES})
    print(f"Wrote {len(all_rows)} rows across {len({r['precinct'] for r in all_rows})} precincts to {out_path}")


if __name__ == "__main__":
    main(sys.argv)
