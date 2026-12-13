#!/usr/bin/env python3
"""Convert the legacy PA DOS fixed-width statewide precinct files (2000-2018)
to the standardized OpenElections 7-column schema: county,precinct,office,
district,candidate,party,votes.

Raw layout (33-col vintage, 0-indexed):
  0 year, 1 election type, 2 county code, 3 precinct code, 4 contest ballot
  rank, 5 contest district, 6 ballot position family, 7 ballot position
  (99 = write-in), 8 office code, 9 party, 10 candidate number, 11-14
  candidate last/first/middle/suffix, 15 votes, 16 cong. district,
  17 state senate district, 18 state house district, 19 municipality type,
  20 municipality, 21/22 breakdown-1 type/number, 23/24 breakdown-2
  type/number, 25/26 reserved, 27 municipality code, 28 precinct code,
  29-32 tail (CD/SD/HD or zeros).

2018 vintage (37 cols) shifts everything after column 15 (votes) right by 2
and adds trailing reserved columns: 16-17 reserved, 18 CD, 19 SD, 20 HD,
21 municipality type, 22 municipality, 23/24 bd1, 25/26 bd2, 27/28 reserved,
29 municipality code, 30 precinct code, 31/32 reserved, 33-36 tail.

Disambiguation: legacy DOS municipality names collide (Baldwin Bor vs
Baldwin Twp, ...). Colliding (county, precinct-label) rows get the
municipality type appended (' TOWNSHIP'/' BOROUGH'/...); collisions that
remain (same municipality type, e.g. two ballot-box splits the source
labels identically) additionally get the raw precinct code appended as
' [1234]'. The source occasionally prints a precinct block twice with
identical fields but different votes (one copy stale/zero); rows that still
share the output key are therefore collapsed to the maximum votes seen and
every such merge is reported.

Usage: python conv2.py <input.csv> <output.csv>
"""
import ast
import csv
import json
import re
import sys
from collections import defaultdict

utils_src = open('/Users/dwillis/code/openelections-data-pa/utils.py').read()
OFFICES = ast.literal_eval(re.search(r'OFFICES = (\{[^}]+\})', utils_src, re.S).group(1))
OFFICES["STH"] = "State House"   # repo convention
OFFICES.update({
    "DSC": "Member of Democratic State Committee",
    "RSC": "Member of Republican State Committee",
    "DED": "Delegate to the Democratic National Convention",
    "DER": "Delegate to the Republican National Convention",
    "ADD": "Alternate Delegate to the Democratic National Convention",
    "ADR": "Alternate Delegate to the Republican National Convention",
})
COUNTIES = ast.literal_eval(re.search(r'COUNTIES = (\{[^}]+\})', utils_src, re.S).group(1))

MUN_WORD = {'2': 'CITY', '4': 'TOWNSHIP', '5': 'TOWN', '6': 'BOROUGH'}
BD_LABEL = {"W": " Ward ", "D": " District ", "P": " Precinct "}


def norm_num(s):
    s = s.strip()
    return s.lstrip('0') if s else ''


def render_precinct(muni, bd1, num1, bd2, num2):
    muni = muni.strip()
    bd1, num1, bd2, num2 = bd1.strip(), norm_num(num1), bd2.strip(), norm_num(num2)
    if bd1 in BD_LABEL:
        if num2:
            return f"{muni}{BD_LABEL[bd1]}{num1}-{num2}"
        if num1:
            return f"{muni}{BD_LABEL[bd1]}{num1}"
        return muni
    if bd1 == 'X':
        if num2:
            return f"{muni} {num1}-{num2}"
        if num1:
            return f"{muni} {num1}"
        return muni
    return muni


def candidate_name(last, first, mid, suf):
    """Keep source casing (preserves distinct rows like 'Scattered' vs
    'SCATTERED'), ordered first middle last + suffix."""
    name = ' '.join(x.strip() for x in (first, mid, last) if x.strip())
    if suf.strip():
        name = f"{name} {' '.join(suf.split())}"
    return name


def main(fn_in, fn_out):
    with open(fn_in, newline='') as f:
        rows = list(csv.reader(f))
    layout = 'wide' if rows and rows[0] and len(rows[0]) == 37 else 'narrow'
    unknown_offices = set()
    aggregates = {}       # key -> [votes, count]
    for row in rows:
        if not row or len(row) < 8:
            continue
        try:
            county = COUNTIES[int(row[2])]
            office = OFFICES[row[8]]
        except (KeyError, ValueError):
            unknown_offices.add(row[8])
            continue
        votes_raw = row[15].strip().replace(',', '')
        if votes_raw and not votes_raw.isdigit():
            raise SystemExit(f"non-numeric votes: {row}")
        votes = int(votes_raw) if votes_raw else 0
        if layout == 'wide':
            muni, bd1_i = row[22], 23
        else:
            muni, bd1_i = row[20], 21
        muntype = row[19 if layout == 'narrow' else 21].strip()
        bd1, num1, bd2, num2 = row[bd1_i], row[bd1_i + 1], row[bd1_i + 2], row[bd1_i + 3]
        name = render_precinct(muni, bd1, num1, bd2, num2)
        d5 = row[5].strip()
        if d5.isdigit() and int(d5):
            district = str(int(d5))
        elif d5.isdigit():
            district = ''
        else:
            district = d5
        cand = candidate_name(row[11], row[12], row[13], row[14])
        key = (county, name, muntype, row[3].strip(), office, district, row[9].strip(), cand)
        agg = aggregates.get(key)
        if agg is None:
            aggregates[key] = [votes, 1, [votes]]
        else:
            agg[0] = max(agg[0], votes)
            agg[1] += 1
            agg[2].append(votes)
    if unknown_offices:
        raise SystemExit(f"unknown office codes: {sorted(unknown_offices)}")

    # collision analysis
    types = defaultdict(set)        # (county, label) -> muntype codes
    for (county, name, muntype, code, _o, _d, _p, _c) in aggregates:
        types[(county, name)].add(muntype)
    type_colliding = {k for k, t in types.items()
                      if len({x for x in t if x}) > 1}
    for k in type_colliding:
        if any(x not in MUN_WORD for x in types[k] if x):
            raise SystemExit(f"unmapped municipality type {k} {sorted(types[k])}")
    # after applying type suffixes, find same-type collisions
    codes = defaultdict(set)        # (county, final label) -> raw precinct codes
    for (county, name, muntype, code, _o, _d, _p, _c) in aggregates:
        label = (county, f"{name} {MUN_WORD[muntype]}" if (county, name) in type_colliding else name)
        codes[label].add(code)
    code_colliding = {k for k, cs in codes.items() if len(cs) > 1}

    merges, results = [], []
    for key, (votes, count, vals) in aggregates.items():
        county, name, muntype, code, office, district, party, cand = key
        label = (county, f"{name} {MUN_WORD[muntype]}" if (county, name) in type_colliding else name)
        if label in code_colliding:
            label = (label[0], f"{label[1]} [{code}]")
        precinct = label[1]
        if count > 1:
            merges.append([precinct, office, district, party, cand, count, votes, vals])
        results.append([county, precinct, office, district, cand, party, str(votes)])

    def dist_sort(v):
        return int(v) if v.isdigit() else 9999
    results.sort(key=lambda r: (r[0].lower(), r[1].lower(), r[2].lower(),
                                dist_sort(r[3]), r[4], r[5].lower()))
    with open(fn_out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['county', 'precinct', 'office', 'district', 'candidate', 'party', 'votes'])
        w.writerows(results)
    return {'layout': layout, 'rows_in': len(rows), 'rows_out': len(results),
            'keys': len(aggregates), 'merges': merges,
            'type_colliding': sorted(type_colliding),
            'code_colliding': sorted(code_colliding)}


if __name__ == '__main__':
    print(json.dumps(main(sys.argv[1], sys.argv[2]), indent=1))
