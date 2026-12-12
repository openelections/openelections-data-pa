#!/usr/bin/env python3
"""
Armstrong County 2026 PA general: per-precinct Electionware "Election Summary
Report" PDFs (one 2-page file per precinct, extracted from the source zip).

Layout handled:
  * "Summary for: All Contests, <precinct>, All Tabulators..." gives the name
  * elector block gives Registered Voters / Ballots Cast ("Total 390 881")
  * contest headers span 1-2 lines ending "(Vote for 1)" (may split "(Vote" / "for 1)")
  * candidate cells wrap over up to 3 lines: name-part / "REP 178 14 0 192" / "RICHEY"
  * per-contest write-in rows (Scatter / named / Unresolved) aggregate to Write-ins

Breakdown columns: election_day, mail, provisional. Governor tickets are cut to
the gubernatorial candidate.

Usage:
    python parsers/pa_armstrong_general_2026_results_parser.py <pdf-dir> <out.csv>
"""
import csv
import glob
import re
import subprocess
import sys

sys.path.insert(0, __import__("pathlib").Path(__file__).resolve().parent)
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

NUM = re.compile(r"(?<![\d.,%])(?:\d+(?:,\d+)*)(?!\.\d)")
PARTY = re.compile(r"\b(DEM|REP|LIB|GRN|IND|CST|NON)\b")
LABEL = re.compile(r"^(Total Votes\b|DEM,REP|Candidate\b|Election Day\b|Elector Group|Unresolved Write-In\b|for \d+\))",
                   re.I)


def has_nums(s):
    return not not NUM.search(s)


def add(rows, precinct, office, district, cand, party, v):
    if office == "Governor":
        cand = re.sub(r"/.*$", "", cand).strip()  # cut "STACY GARRITY/JASON RICHEY" ticket
    rows.append(dict(county="Armstrong", precinct=precinct, office=office, district=district,
                     party=party, candidate=cand, votes=v[3],
                     election_day=v[0], mail=v[1], provisional=v[2]))


def main():
    pdfdir, out = sys.argv[1:3]
    rows = []
    for pdf in sorted(glob.glob(f"{pdfdir}/*.pdf"), key=lambda p: int(re.search(r"(\d+)\.pdf$", p).group(1))):
        text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
        m = re.search(r"Summary for: All Contests, (.+?), All Tabulators", text)
        precinct = m.group(1).strip()
        bc = rv = None
        for ln in text.splitlines():
            m3 = re.match(r"^Total\s+(?:Election Day)?\s+([\d,]+)\s+([\d,]+)\s+\d+\.\d+%?\s*$", ln.strip())
            if m3:
                bc, rv = int(m3.group(1).replace(",", "")), int(m3.group(2).replace(",", ""))
        if bc is None:
            print("no elector totals:", pdf); continue
        rows.append(dict(county="Armstrong", precinct=precinct, office="Registered Voters", district="", party="", candidate="", votes=rv))
        rows.append(dict(county="Armstrong", precinct=precinct, office="Ballots Cast", district="", party="", candidate="", votes=bc))

        L = [l.strip() for l in text.replace("\f", "\n").split("\n")]
        n = len(L)
        # locate contest headers: lines containing "(Vote for" merged with up to 2 all-caps lines above
        starts = []  # (line_index, office, district)
        for i, ln in enumerate(L):
            if "(Vote" in ln:
                k = i
                steps = 0
                while k > 0 and steps < 2:
                    kk = L[k - 1]
                    if (not kk or LABEL.match(kk) or "WRITE-IN" in kk.upper() or not kk.isupper()
                            or (NUM.search(kk) and not re.search(r"\b\d+(ST|ND|RD|TH)\b", kk.upper()))):
                        break
                    k -= 1
                    steps += 1
                head = " ".join(L[k:i + 1])
                head = re.sub(r"\(Vote for \d+\).*$", "", head)
                head = re.sub(r"\(Vote.*$", "", head).strip()
                up = " ".join(head.upper().split())
                sw = statewide_handler(up)
                starts.append((k, sw if sw else (head.title(), ""), i))
                # mark consumed header lines and any "for 1)" continuation below
        consumed = set()
        for k, _, _ in starts:
            consumed.add(k)
        if not starts:
            print("no contests:", pdf); continue
        starts.append((n, None, n))
        for si in range(len(starts) - 1):
            k, hd, hi = starts[si]
            if hd is None:
                continue
            office, district = hd
            if k not in consumed:
                consumed.add(k)
            j = hi + 1
            # skip the "(Vote for 1)" tail line if present
            if j < n and re.match(r"^for \d+\)", L[j]):
                j += 1
            # find the Candidate column-label line
            while j < n and not LABEL.match(L[j]) and "Page:" not in L[j] and j < starts[si + 1][0]:
                j += 1
            while j < starts[si + 1][0]:
                ln = L[j]
                if LABEL.match(ln) or "Page:" in ln or COLHDR_OK(ln) or not ln:
                    j += 1
                    continue
                if "WRITE-IN" in ln.upper():
                    nums4 = NUM.findall(ln)
                    if len(nums4) >= 4:
                        v = [int(x.replace(",", "")) for x in nums4[:4]]
                        w = [r for r in rows if r["precinct"] == precinct and r["office"] == office and r["candidate"] == "Write-ins"]
                        if not w:
                            rows.append(dict(county="Armstrong", precinct=precinct, office=office, district=district,
                                             party="", candidate="Write-ins", votes=v[3],
                                             election_day=v[0], mail=v[1], provisional=v[2]))
                        else:
                            w[0]["votes"] += v[3]; w[0]["election_day"] += v[0]
                            w[0]["mail"] += v[1]; w[0]["provisional"] += v[2]
                    j += 1
                    continue
                # assemble one candidate cell
                name_parts = []
                pm = None
                v = None
                # absorb leading letter-only lines
                while j < starts[si + 1][0] and L[j] and not has_nums(L[j]) and not LABEL.match(L[j]) and "Page:" not in L[j] and "WRITE-IN" not in L[j].upper() and not COLHDR_OK(L[j]):
                    name_parts.append(L[j])
                    j += 1
                # now expect a line with numbers (party + numbers)
                if j < starts[si + 1][0] and has_nums(L[j]) and not LABEL.match(L[j]) and "WRITE-IN" not in L[j].upper() and not COLHDR_OK(L[j]):
                    lnn = L[j]
                    pm = PARTY.search(lnn)
                    if name_parts:
                        name_parts.append(re.sub(r"^(\D*?)\s*\b(?:DEM|REP|LIB|GRN|IND|CST|NON)\b.*$", "", lnn).strip() or "")
                    else:
                        name_parts.append(lnn.split(PARTY.search(lnn).group(1))[0].strip() if pm else "")
                    nums4 = NUM.findall(lnn)
                    v = [int(x.replace(",", "")) for x in nums4[:4]]
                    j += 1
                    if v and len(v) == 4 and j < starts[si + 1][0] and L[j] and not has_nums(L[j]) and not LABEL.match(L[j]) and "Page:" not in L[j] and "WRITE-IN" not in L[j].upper() and not COLHDR_OK(L[j]):
                        name_parts.append(L[j])
                        j += 1
                if v and len(v) == 4:
                    name = " ".join(p for p in name_parts if p).strip()
                    party = pm.group(1) if pm else ""
                    add(rows, precinct, office, district, name, party, v)
                continue
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["county", "precinct", "office", "district", "party", "candidate", "votes", "election_day", "mail", "provisional"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


def COLHDR_OK(ln):
    return not not re.match(r"^[\s|]*(?:Election Day|Votes|%|Mail|Provisional|\||-|Total)+[\s|.]*$", ln, re.I)


if __name__ == "__main__":
    main()
