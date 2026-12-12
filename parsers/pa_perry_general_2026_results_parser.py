#!/usr/bin/env python3
"""Parse Perry County PA 2026 General: Dominion "Statement of Votes Cast by
Geography" precinct-by-precinct report (PA_Perry_PRECINCTBYPRECINTX2_2026G).

Same shape as the shared sovc_geo parser (pa_sovc_geo_general_2026.py) but
candidate rows print "Name  votes  ED  MI  PR" with no percent column:

    Precinct BLAIN BOROUGH
       Governor/Lieutenant Governor (Vote for 1)
       85 ballots (0 over voted ballots ...), 137 registered voters, turnout 62.04%
           JOSH SHAPIRO / AUSTIN DAVIS      20    15    5    0

Party codes are not printed; run work2026g/assign_party.py on the output.

Usage:
    python parsers/pa_perry_general_2026_results_parser.py <input.pdf> <out.csv>
"""
import re
import sys

sys.path.insert(0, __import__("pathlib").Path(__file__).resolve().parent)
import pa_sovc_geo_general_2026 as sovc  # noqa: E402

if __name__ == "__main__":
    # candidate rows: Name votes ED MI PR (no percent column)
    sovc.DATA = re.compile(r"^(.+?)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)$")
    sys.argv = ["pa_sovc_geo_general_2026.py", "Perry"] + sys.argv[1:]
    sovc.main()
