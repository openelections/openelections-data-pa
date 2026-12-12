#!/usr/bin/env python3
"""
Generic 2026 PA general-election precinct parser for Electionware counties.

Reuses each county's existing 2025-general ``ElectionwareConfig`` (local-office
normalizers, precinct prettifier, local-office handling) via the shared
``electionware_precinct_np`` engine, and adapts:

  * report-banner ``skip_prefixes`` ("2026 General Gubernatorial Election",
    "November 3, 2026", ...);
  * statewide / federal / legislative office headers (Governor, U.S. House,
    State Senate, State House) via a high-priority extra handler;
  * Governor candidates printed as a ticket ("JOSH SHAPIRO / AUSTIN") are cut
    to the gubernatorial candidate's name (the Lt. Governor half is routinely
    truncated in the source and is not a separate contest row).

Output columns: county,precinct,office,district,party,candidate,votes,
election_day,mail,provisional (the ``vote_for`` bookkeeping column of the
shared engine is dropped, matching the other 2026 files).

Usage:
    python parsers/pa_electionware_general_2026.py <County> <input.pdf> <output.csv>
"""

from __future__ import annotations

import csv
import importlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import electionware_precinct_np as eng  # noqa: E402

DISTRICT_RE = re.compile(r"(\d+)(?:ST|ND|RD|TH)?\s+(?:LEGISLATIVE\s+|SENATORIAL\s+|CONGRESSIONAL\s+)?DISTRICT", re.I)

STATEWIDE = [
    # (regex on upper-cased header, office, takes_district)
    (r"^GOVERNOR(?: AND (?:LIEUTENANT GOVERNOR|LT GOV))?$", "Governor", False),
    (r"^REPRESENTATIVE IN CONGRESS\b(.*)$", "U.S. House", True),
    (r"^REP(?:\.|RESENTATIVE)? IN (?:THE )?CONGRESS\b(.*)$", "U.S. House", True),
    (r"^SENATOR IN THE GENERAL ASSEMBLY\b(.*)$", "State Senate", True),
    (r"^SEN(?:\.|ATOR)? IN (?:THE )?GEN(?:\.|ERAL)? ASSEMBLY\b(.*)$", "State Senate", True),
    (r"^REPRESENTATIVE IN (?:THE )?GENERAL ASSEMBLY\b(.*)$", "State House", True),
    (r"^REP(?:\.|RESENTATIVE)? IN (?:THE )?GEN(?:\.|ERAL)? ASSEMBLY\b(.*)$", "State House", True),
]


def statewide_handler(line: str):
    up = " ".join(line.upper().replace(".", " ").split())
    if re.match(r"^GOVERNOR( AND| /|/| &)? ?(LIEUTENANT GOVERNOR|LT GOVERNOR|LT GOV)?$", up):
        return ("Governor", "")
    if re.match(r"^(US|UNITED STATES) (REP|REPRESENTATIVE|HOUSE)\b", up) or re.match(r"^(REP|REPRESENTATIVE) IN (THE )?CONGRESS\b", up) or re.match(r"^REP CONGRESS\b", up):
        kind = "U.S. House"
    elif re.match(r"^(SEN|SENATOR|STATE SENATOR|STATE SENATE)\b", up) and ("ASSEMBLY" in up or "STATE" in up or re.search(r"\d", up)):
        kind = "State Senate"
    elif re.match(r"^(REP|REPRESENTATIVE|STATE REPRESENTATIVE|STATE HOUSE)\b", up) and ("ASSEMBLY" in up or "STATE" in up or re.search(r"\d+(ST|ND|RD|TH)\b", up)):
        kind = "State House"
    else:
        return None
    dm = re.search(r"(\d+)(?:ST|ND|RD|TH)\b", up) or re.search(r"DISTRICT\s+(\d+)", up)
    return (kind, str(int(dm.group(1))) if dm else "")


GENERAL_SKIP = (
    "Summary Results Report",
    "Precinct Summary Report",
    "PRECINCT SUMMARY REPORT",
    "2026 General",
    "2026 GENERAL",
    "GENERAL ELECTION",
    "General Election",
    "November 3, 2026",
    "NOVEMBER 3, 2026",
    "Precinct Summary - ",
    "Report generated with Electionware",
    "Statistics TOTAL",
    "N DAY NAL",
    "TOTAL ELECTIO",
    "Voter Turnout - Total",
    "Vote For ",
    "Total Votes Cast",
    "Contest Totals",
)


def adapt_skip(prefixes):
    out = []
    for p in prefixes:
        p2 = p.replace("2025 MUNICIPAL ELECTION", "2026 GENERAL")
        p2 = p2.replace("Municipal Election", "General Election")
        p2 = p2.replace("MUNICIPAL ELECTION", "GENERAL ELECTION")
        for old in ("November 4, 2025", "NOVEMBER 4, 2025", "November 4 2025", "11/04/2025", "11/4/2025"):
            p2 = p2.replace(old, "November 3, 2026")
        out.append(p2)
    for c in GENERAL_SKIP:
        if c not in out:
            out.append(c)
    return tuple(out)


def load_config(county: str) -> eng.ElectionwareConfig:
    modname = f"pa_{county.lower()}_general_2025_results_parser"
    mod = importlib.import_module(modname)
    base = mod.CONFIG
    base.skip_prefixes = adapt_skip(base.skip_prefixes)
    base.extra_office_handlers = [statewide_handler] + list(base.extra_office_handlers)
    return base


TICKET_RE = re.compile(r"\s*/\s*.*$")


def main():
    if len(sys.argv) != 4:
        sys.exit("Usage: pa_electionware_general_2026.py <County> <input.pdf> <output.csv>")
    county, pdf, out = sys.argv[1:]
    cfg = load_config(county)
    rows, n = eng.parse_pdf(Path(pdf), cfg)
    cols = ["county", "precinct", "office", "district", "party", "candidate",
            "votes", "election_day", "mail", "provisional"]
    for r in rows:
        if r["office"] == "Governor" and r["candidate"]:
            r["candidate"] = TICKET_RE.sub("", r["candidate"])
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {n} precincts to {out}")


if __name__ == "__main__":
    main()
