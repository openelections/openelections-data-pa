#!/usr/bin/env python3
"""Parse Warren County PA 2026 General: per-precinct Electionware scans
("Precinct Level Results", one 2-page precinct report per 3-page spread — the
99-page image-only PDF has no text layer, so pages are OCRed with tesseract
and parsed).

Layout per page (OCR, --psm 4):
    Page: N of 3  ...
    Summary for: All Contests, <PRECINCT>, All Tabulators, All Counting Groups
    Voters Cast: 45 of 86 (52.33%)
    GOVERNOR AND LIEUTENANT GOVERNOR (Vote for 1)
    Times Cast 45 / 86
    JOSH SHAPIRO/AUSTIN            <- names wrap across 2 lines
    DAVIS DEM 8 1 0 9              <- party + ED/MI/PR/Total
    Total Vote 43 0 45
    <name> WRITE-IN 0 0 0 0        -> aggregated into Write-ins

Verified afterwards against the county's text-based countywide summary.
Usage:
    python parsers/pa_warren_general_2026_results_parser.py <pdf> <out.csv>
"""
import csv
import glob
import re
import subprocess
import sys
from pathlib import Path

TICKET = re.compile(r"\s*/.*$")
PARTY_TOK = re.compile(r"^(?:(.*?)[\s.]+)?(DEM|REP|LIB|GRN|IND|WRITE-IN|WRITEAN)\b[\s,.]*(.*)$")


def ocr_pages(pdf_dir, pdf):
    """render all pages to <pdf_dir>/*.png with pdftoppm (cached)"""
    if not glob.glob(f"{pdf_dir}/pg-*.png"):
        subprocess.run(["pdftoppm", "-r", "300", "-png", "-pg", pdf_dir, pdf], check=False)


def main():
    pdf, out = sys.argv[1:3]
    ocr_dir = Path("work2026g/ocr/warren")
    ocr_dir.mkdir(parents=True, exist_ok=True)
    pages = sorted(glob.glob(str(ocr_dir / "pg-*.png")))
    if not pages:
        n = "99"
        subprocess.run(["pdfinfo", pdf], check=False, capture_output=True)
        try:
            import pypdf
            with open(pdf, "rb") as fh:
                n = str(len(pypdf.PdfReader(fh).pages))
        except Exception:
            pass
        subprocess.run(["pdftoppm", "-r", "300", "-png", pdf, str(ocr_dir / "pg")], check=True)
        pages = sorted(glob.glob(str(ocr_dir / "pg-*.png")))
    rows = []
    precinct = None
    office = None
    pending_name = None
    wr = {}
    for png in pages:
        txt = subprocess.run(["tesseract", png, "stdout", "--psm", "4"], capture_output=True, text=True).stdout
        for raw in txt.splitlines():
            ln = " ".join(raw.split())
            if not ln:
                continue
            m = re.search(r"Summary for: All Contests, (.+?), All Tabulators", ln)
            if m:
                precinct = m.group(1).strip()
                office = None
                pending_name = None
                wr = {}
                continue
            if precinct is None:
                continue
            if ln.endswith("(Vote for 1)") or "(Vote" in ln:
                head = re.sub(r"\s*\(Vote.*$", "", ln).strip()
                if not head:
                    continue
                if head.isupper() or re.match(r"^(GOVERNOR|REPRESENTATIVE|SENATOR)", head.upper()):
                    up = " ".join(head.upper().split())
                    dm = re.search(r"(\d+)(?:ST|ND|RD|TH)?", up)
                    from pa_electionware_general_2026 import statewide_handler
                    sw = statewide_handler(up)
                    office, dist = sw if sw else (head.title(), "")
                    if office == head.title():
                        dm2 = re.search(r"(\d+)(?:ST|ND|RD|TH)?", head)
                        dist = str(int(dm2.group(1))) if dm2 and "DIST" in head.upper() else ""
                    pending_name = None
                continue
            if re.match(r"^Times Cast", ln, re.I):
                m2 = re.search(r"([\d,]+)\s*/\s*([\d,]+)", ln)
                if m2:
                    rows.append(dict(county="Warren", precinct=precinct, office="Ballots Cast",
                                     district="", party="", candidate="", votes=int(m2.group(1).replace(",", ""))))
                    rows.append(dict(county="Warren", precinct=precinct, office="Registered Voters",
                                     district="", party="", candidate="", votes=int(m2.group(2).replace(",", ""))))
                continue
            if re.match(r"^Total Vote", ln, re.I):
                continue
            if re.match(r"^Unresolved", ln, re.I):
                continue
            if re.search(r"WRITE[- ]?IN|WRITEAN", ln, re.I):
                m2 = re.search(r"([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)", ln)
                nm = re.sub(r"WRITE[- ]?IN.*$", "", ln, flags=re.I).strip()
                if m2 and nm:
                    key = (precinct, office if office else "", dist or "")
                    wr[key] = wr.get(key, 0) + int(m2.group(1).replace(",", ""))
                continue
            m2 = re.match(r"^(?:(.+?)\s+)?(DEM|REP|LIB|GRN|IND)\.?\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\.?$", ln)
            if m2 and office:
                name = (pending_name or "") + " " + (m2.group(1) or "")
                cand = " ".join(name.split())
                if office == "Governor":
                    cand = TICKET.sub("", cand).strip()
                cand = cand.title() if cand.isupper() else cand
                rows.append(dict(county="Warren", precinct=precinct, office=office, district=dist,
                                 party=m2.group(2), candidate=cand,
                                 votes=int(m2.group(6).replace(",", "")),
                                 election_day=int(m2.group(3).replace(",", "")),
                                 mail=int(m2.group(4).replace(",", "")),
                                 provisional=int(m2.group(5).replace(",", ""))))
                pending_name = None
                continue
            if re.match(r"^[\w/.]+", ln) and not re.search(r"^\d", ln) and office:
                pending_name = ln
    for (p, o, d), v in wr.items():
        rows.append(dict(county="Warren", precinct=p, office=o, district=d,
                         party="", candidate="Write-ins", votes=v))
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes",
            "election_day", "mail", "provisional"]
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, restval="")
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
