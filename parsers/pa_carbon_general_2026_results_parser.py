#!/usr/bin/env python3
"""Parse Carbon County PA 2026 General precinct results (SOVC crosstab).

Adapted from pa_carbon_primary_2026_results_parser.py: contest headers carry no
party (party comes from the "(DEM)" suffix of each rotated column header), the
Governor ticket is cut to the gubernatorial candidate, write-in columns are
summed into ``Write-ins``. The crosstab carries totals only (no breakdowns).

Original primary docstring:

Parse Carbon County PA 2026 Primary precinct results.

Source: Carbon County StatementOfVotesCastRPT Final Official 060226.pdf
(SOVC crosstab with rotated column headers — same shape as Bedford's 2026
primary report. Contest list: Governor, Lieutenant Governor,
Representative in Congress 7th District, Representative in the General
Assembly 122nd District, and per-precinct Committee Person races.

Adapted from pa_carbon_primary_2026_results_parser.py with Carbon's
county name, committee contest name, and county-total markers.

Usage:
    python parsers/pa_carbon_primary_2026_results_parser.py <input.pdf> <output.csv>
"""

import csv
import re
import subprocess
import sys
from pathlib import Path

import pdfplumber


OFFICE_MAP = {
    "GOVERNOR": ("Governor", False),
    "LIEUTENANT GOVERNOR": ("Lieutenant Governor", False),
    "REPRESENTATIVE IN CONGRESS": ("U.S. House", True),
    "SENATOR IN THE GENERAL ASSEMBLY": ("State Senate", True),
    "REPRESENTATIVE IN THE GENERAL ASSEMBLY": ("State House", True),
}

DISTRICT_RE = re.compile(r"-\s*(\d+)\w*\s+DISTRICT\b", re.IGNORECASE)

HEADER_RE = re.compile(
    r"^(Governor and Lieutenant Governor|Representative in Congress"
    r"|Representative in the General Assembly|Senator in the General Assembly"
    r"|.+? Referendum)"
    r"\s*(?:[-\s]+(\d+)\w*\s+District)?\s*\(Vote for\s+\d+\)\s*$"
)

FIELDNAMES = [
    "county", "precinct", "office", "district", "party",
    "candidate", "votes",
]

SKIP_HEADER_TOKENS = (
    "PRECINCT", "TIMES CAST", "REGISTERED VOTERS", "TOTAL VOTES",
    "CARBON COUNTY",
)

VOTE_METHODS = ("Election Day", "Mail-In", "Provisional", "Total")


def normalize_office(raw: str) -> tuple[str, str]:
    upper = re.sub(r"\s+", " ", raw.upper()).strip()
    district = ""
    dm = DISTRICT_RE.search(upper)
    if dm:
        district = str(int(dm.group(1)))
        upper = DISTRICT_RE.sub("", upper).strip()
    for key, (norm, extract) in OFFICE_MAP.items():
        if upper.startswith(key):
            return (norm, district if extract else "")
    return (raw.title(), district)


def decode_rotated(cell: str) -> str:
    if not cell:
        return ""
    lines = cell.split("\n")
    decoded = [line[::-1] for line in lines]
    decoded.reverse()
    return " ".join(decoded).strip()


def finalize_candidate(name: str) -> str:
    name = name.replace(",", "").strip()
    if name.lower() == "write-in" or name.lower() == "write in":
        return "Write-In Totals"
    parts = name.split()
    out = []
    for w in parts:
        if w.upper() in ("JR", "SR", "II", "III", "IV"):
            out.append(w.upper().replace("JR", "Jr.").replace("SR", "Sr."))
        elif "-" in w and w.upper() != w:
            out.append("-".join(p.capitalize() for p in w.split("-")))
        elif w[:2].upper() == "MC" and len(w) > 2:
            out.append("Mc" + w[2:].capitalize())
        else:
            out.append(w.capitalize())
    return " ".join(out)


def is_ballot_candidate(name: str) -> bool:
    upper = name.upper()
    if upper in ("TOTAL VOTES", "WRITE-IN", "WRITE IN", "WRITE-IN TOTALS"):
        return False
    if upper.startswith("QUALIFIED WRITE IN"):
        return False
    return True


def parse_table_candidate(header_cell: str) -> str:
    decoded = decode_rotated(header_cell)
    if not decoded:
        return ""
    decoded = re.sub(r"\s+", " ", decoded)
    return decoded


def is_non_candidate_column(name: str) -> bool:
    """True for turnout/total/write-in-aggregate columns to skip."""
    upper = name.upper()
    if upper in (
        "TIMES CAST", "REGISTERED VOTERS", "TOTAL VOTES", "VOTERS CAST",
        "VOTERS REGISTERED", "CAST VOTERS", "REGISTERED CAST",
    ):
        return True
    # "Qualified Write In <name>" columns are individual write-in candidate
    # columns; the rotated decode produces jumbled word order like
    # "Stacy Qualified Garrity Write In". Skip any column whose decoded
    # name contains QUALIFIED or WRITE IN / WRITE-IN / UNRESOLVED.
    if "QUALIFIED" in upper or "WRITE IN" in upper or "WRITE-IN" in upper:
        return True
    if "UNRESOLVED" in upper or "UNSOLVED" in upper:
        return True
    return False


def clean_precinct(name: str) -> str:
    """Collapse embedded newlines and whitespace in a precinct label."""
    return re.sub(r"\s+", " ", name).strip()


STATS_WANTED = True
PARTY_TAG = re.compile(r"\((dem|rep|lib|grn|ind|con|cst|nan|non)\)", re.I)


def summary_candidates(summary_pdf: Path) -> list[list[tuple[str, str]]]:
    """Ordered [(name, party)] of ballot candidates per contest, in report order,
    from the county 'ElectionSummaryReport' (non-WRITE-IN rows with a party)."""
    text = subprocess.run(["pdftotext", "-layout", str(summary_pdf), "-"],
                          capture_output=True, text=True, check=True).stdout
    contests: list[list[tuple[str, str]]] = []
    for ln in text.split("\n"):
        if "(Vote for" in ln:
            contests.append([])
            continue
        m = re.match(r"^(\S.*?)\s{2,}(DEM|REP|LIB|GRN|IND|CST|CON|NON)\s+[\d,]+", ln)
        if m and contests:
            contests[-1].append((m.group(1).strip(), m.group(2)))
    return contests


def parse_contest(pdf, start_page: int, end_page: int, office_raw: str, cands) -> list[dict]:
    office, district = normalize_office(office_raw)
    votes: dict[str, dict[str, int]] = {}
    precinct_order: list[str] = []
    cand_order: list[tuple[str, str]] = []
    last = min(end_page, len(pdf.pages))
    for i in range(start_page, last):
        for tbl in pdf.pages[i].extract_tables():
            if not tbl or len(tbl) < 2:
                continue
            cols: list[tuple[int, str]] = []  # (col, key) key = candidate name or "__W__"
            for ci, cell in enumerate(tbl[0]):
                if ci == 0 or not cell:
                    continue
                dec = decode_rotated(cell)
                low = dec.lower()
                if PARTY_TAG.search(dec):
                    hit = None
                    for nm, pt in cands or []:
                        first = nm.split("/")[0].strip()
                        sur = first.split()[-1].lower()
                        if sur in low and pt.lower() in PARTY_TAG.search(dec).group(1).lower():
                            hit = (nm, pt)
                            break
                    if hit is None:
                        sys.exit(f"cannot match column {dec!r} on page {i+1} to {cands}")
                    cols.append((ci, hit[0]))
                    if hit not in cand_order:
                        cand_order.append(hit)
                elif "qualified" in low or "unresolved" in low or low.startswith("write"):
                    cols.append((ci, "__W__"))
                elif low.strip() in ("yes", "no"):
                    cols.append((ci, "__" + low.strip().upper() + "__"))
                    if ("Yes" if low.strip() == "yes" else "No", "") not in cand_order:
                        cand_order.append(("Yes" if low.strip() == "yes" else "No", ""))
                elif "times cast" in low or "cast times" in low:
                    cols.append((ci, "__BC__"))
                elif "registered" in low:
                    cols.append((ci, "__RV__"))
            if not cols:
                continue
            for row in tbl[1:]:
                if not row or not (row[0] or "").strip():
                    continue
                label = (row[0] or "").strip()
                up = label.upper()
                if (up in ("CARBON COUNTY", "CUMULATIVE") or up.startswith(("PAGE", "CUMULATIVE"))
                        or "COUNTY - TOTAL" in up or label in VOTE_METHODS):
                    continue
                prec = clean_precinct(label)
                if prec not in votes:
                    votes[prec] = {}
                    precinct_order.append(prec)
                for ci, key in cols:
                    if ci >= len(row) or not (row[ci] or "").strip():
                        continue
                    try:
                        v = int(row[ci].replace(",", "").strip())
                    except ValueError:
                        continue
                    votes[prec][key] = votes[prec].get(key, 0) + v
    out = []
    for prec in precinct_order:
        for nm, pt in cand_order:
            if pt == "" and nm in ("Yes", "No"):
                out.append({"county": "Carbon", "precinct": prec, "office": office, "district": district,
                            "party": "", "candidate": nm, "votes": votes[prec].get("__" + nm.upper() + "__", 0)})
                continue
            cand = nm.split("/")[0].strip() if office == "Governor" else nm
            out.append({"county": "Carbon", "precinct": prec, "office": office, "district": district,
                        "party": pt, "candidate": cand, "votes": votes[prec].get(nm, 0)})
        if STATS_WANTED:
            for key, lab in (("__RV__", "Registered Voters"), ("__BC__", "Ballots Cast")):
                if key in votes[prec]:
                    out.append({"county": "Carbon", "precinct": prec, "office": lab, "district": "",
                                "party": "", "candidate": "", "votes": votes[prec][key]})
        if "__W__" in votes[prec] and not any(n in ("Yes", "No") for n, _ in cand_order):
            out.append({"county": "Carbon", "precinct": prec, "office": office, "district": district,
                        "party": "", "candidate": "Write-ins", "votes": votes[prec]["__W__"]})
    return out


def parse_carbon(pdf_path: Path, summary_pdf: Path) -> list[dict]:
    summ = summary_candidates(summary_pdf)
    rows: list[dict] = []
    # pdftotext sees the contest header banner (e.g. "Governor (DEM) (Vote
    # for 1)") which pdfplumber's extract_text misses on these pages. Use
    # pdftotext -layout to find header line numbers, then map each to a
    # pdfplumber page index by counting "Page: N of M" markers.
    proc = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        capture_output=True, text=True, check=True,
    )
    text = proc.stdout
    # Build a map: line_index -> pdfplumber page index (0-based). The
    # "Page: N of M" marker precedes each page's content.
    line_to_page: list[int] = []
    current_page = 0
    for line in text.split("\n"):
        # pdftotext prefixes page markers with a form-feed char (\x0c).
        pm = re.search(r"Page:\s+(\d+)\s+of\s+\d+", line)
        if pm:
            current_page = int(pm.group(1)) - 1
        line_to_page.append(current_page)

    header_pages: list[tuple[int, str, str]] = []
    seen: set[tuple[int, str]] = set()
    for li, line in enumerate(text.split("\n")):
        m = HEADER_RE.match(line.strip())
        if not m:
            continue
        office_raw = m.group(1)
        district_grp = m.group(2) or ""
        party = ""
        office_raw_full = office_raw
        if district_grp:
            office_raw_full = f"{office_raw} -{district_grp} District"
        page_idx = line_to_page[li] if li < len(line_to_page) else 0
        key = (page_idx, office_raw_full)
        if key in seen:
            continue
        seen.add(key)
        header_pages.append((page_idx, office_raw_full, party))

    # Sort by start page and compute end page for each contest (the page
    # index of the next contest header, or total pages for the last one).
    header_pages.sort(key=lambda t: t[0])
    with pdfplumber.open(str(pdf_path)) as pdf:
        n_pages = len(pdf.pages)
        for idx, (page_idx, office_raw_full, party) in enumerate(header_pages):
            end_page = header_pages[idx + 1][0] if idx + 1 < len(header_pages) else n_pages
            globals()['STATS_WANTED'] = (idx == 0)
            rows.extend(parse_contest(pdf, page_idx, end_page, office_raw_full, summ[idx] if idx < len(summ) else None))
    return rows


def main(argv: list[str]) -> None:
    if len(argv) != 4:
        sys.exit(f"Usage: {Path(argv[0]).name} <sovc.pdf> <election_summary.pdf> <output.csv>")
    pdf_path = Path(argv[1])
    out_path = Path(argv[3])
    if not pdf_path.exists():
        sys.exit(f"Missing PDF: {pdf_path}")
    rows = parse_carbon(pdf_path, Path(argv[2]))
    with out_path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDNAMES)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in FIELDNAMES})
    precincts = len({r["precinct"] for r in rows})
    print(f"Wrote {len(rows)} rows across {precincts} precincts to {out_path}")


if __name__ == "__main__":
    main(sys.argv)