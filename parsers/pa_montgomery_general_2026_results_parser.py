#!/usr/bin/env python3
"""Parse Montgomery County PA 2026 General certified precinct results (JSON).

Source: ``Montgomery County Certified Precinct Results 2026 General.json``
(``precinct_results``: one record per precinct/contest/candidate with party,
registered_voters, ballots_cast, total_votes, election_day, mail_in,
provisional). Registered Voters / Ballots Cast rows come from the per-record
precinct fields (once per precinct, from its first record). Governor tickets
("A AND B") are cut to the gubernatorial candidate; write-in records, if any,
are normalized to ``Write-ins``. Breakdown columns: election_day, mail,
provisional.

Usage: python parsers/pa_montgomery_general_2026_results_parser.py <in.json> <out.csv>
"""
import csv, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402


def main():
    src, out = sys.argv[1:3]
    d = json.load(open(src))
    # The export lists two distinct records under the same precinct name for
    # "Horsham 4-1" and "Lower Merion 11-3" (different registered_voters /
    # ballots_cast). The primary file treats each as one precinct, so records
    # sharing (precinct, contest, candidate) are summed and registered voters /
    # ballots cast are summed over the distinct (precinct, rv, bc) records.
    # Registered Voters / Ballots Cast: the Governor contest's per-precinct
    # figures (ballots_cast differs by a few between contests in the export).
    stats = {}
    first = {}
    govfirst = {}
    keycount = {}
    dups = set()
    agg = {}
    order = []
    for r in d["precinct_results"]:
        p = r["precinct"]
        stats.setdefault(p, set()).add((r["registered_voters"], r["ballots_cast"]))
        if r["contest"].startswith("Governor") and p not in govfirst:
            govfirst[p] = (r["registered_voters"], r["ballots_cast"])
        first.setdefault(p, (r["registered_voters"], r["ballots_cast"]))
        kk = (p, r["contest"], r["candidate"])
        if kk in keycount:
            dups.add(p)
        keycount[kk] = 1
        cand = r["candidate"].strip()
        off, dist = statewide_handler(r["contest"]) or (" ".join(r["contest"].split()), "")
        if off == "Governor":
            cand = re.sub(r"\s+AND\s+.*$", "", cand, flags=re.I)
        if cand.lower().startswith("write"):
            cand = "Write-ins"
        elif cand.upper() in ("YES", "NO"):
            cand = cand.capitalize()
        k = (p, off, dist, r.get("party") or "", cand)
        if k not in agg:
            agg[k] = [0, 0, 0, 0]
            order.append(k)
        for i, f in enumerate(("total_votes", "election_day", "mail_in", "provisional")):
            agg[k][i] += r[f]
    rows, seen = [], set()
    pre_order = []
    for k in order:
        if k[0] not in pre_order:
            pre_order.append(k[0])
    by_prec = {}
    for k in order:
        by_prec.setdefault(k[0], []).append(k)
    for p in pre_order:
        for lab, idx in (("Registered Voters", 0), ("Ballots Cast", 1)):
            rows.append(dict(county="Montgomery", precinct=p, office=lab, district="", party="", candidate="",
                             votes=(sum(t[idx] for t in stats[p]) if p in dups else (govfirst.get(p) or first[p])[idx]), election_day="", mail="", provisional=""))
        for k in by_prec[p]:
            v = agg[k]
            rows.append(dict(county="Montgomery", precinct=p, office=k[1], district=k[2], party=k[3], candidate=k[4],
                             votes=v[0], election_day=v[1], mail=v[2], provisional=v[3]))
        seen.add(p)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["county", "precinct", "office", "district", "party", "candidate",
                                           "votes", "election_day", "mail", "provisional"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len(seen)} precincts to {out}")


if __name__ == "__main__":
    main()
