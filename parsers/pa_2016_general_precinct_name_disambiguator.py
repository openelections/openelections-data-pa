#!/usr/bin/env python3
"""Disambiguate borough/township precinct-name collisions in
2016/20161108__pa__general__precinct.csv.

The file was stitched from multiple sources and keeps the legacy DOS
municipality names, in which boroughs and townships can share a name
(Baldwin Bor/Baldwin Twp, Meshoppen Bor/Twp, Darlington Bor/Twp, ...).
Rows for the two municipalities collide on (county, precinct, office,
district, party, candidate) and fail the duplicate-entries test.

The raw export (git 27fd3f9) carries the municipality type per row, so each
colliding (county, name) gets ' BOROUGH'/' TOWNSHIP' appended. Within a key,
rows are matched to the raw export's occurrences by votes, then by order
(the raw's first occurrence of the name sets the type order).
"""
import ast
import collections
import csv
import re
import subprocess

BD_LABEL = {"W": " Ward ", "D": " District ", "P": " Precinct "}
MUN_WORD = {'2': 'CITY', '4': 'TOWNSHIP', '5': 'TOWN', '6': 'BOROUGH'}
REPO = '/Users/dwillis/code/openelections-data-pa'
_utils = open(REPO + '/utils.py').read()
COUNTIES = ast.literal_eval(re.search(r'COUNTIES = (\{[^}]+\})', _utils, re.S).group(1))
OFFICES = ast.literal_eval(re.search(r'OFFICES = (\{[^}]+\})', _utils, re.S).group(1))
OFFICES['STH'] = 'State House'   # repo convention


def nn(s):
    s = s.strip()
    return s.lstrip('0') if s else ''


def rname(muni, bd1, num1, bd2, num2):
    muni, bd1, num1, bd2, num2 = muni.strip(), bd1.strip(), nn(num1), bd2.strip(), nn(num2)
    if bd1 in BD_LABEL:
        return f"{muni}{BD_LABEL[bd1]}{num1}-{num2}" if num2 else (
            f"{muni}{BD_LABEL[bd1]}{num1}" if num1 else muni)
    if bd1 == 'X':
        return f"{muni} {num1}-{num2}" if num2 else (f"{muni} {num1}" if num1 else muni)
    return muni


def norm_c(s):
    return ' '.join(s.upper().replace('.', ' ').split())


def cand(row):
    parts = [row[12], row[13], row[11], row[14]]
    return ' '.join(x.strip() for x in parts if x.strip()).strip()


def load_raw():
    raw = subprocess.run(
        ['git', 'show', '27fd3f9:2016/20161108__pa__general__precinct.csv'],
        capture_output=True, text=True, cwd=REPO).stdout
    prec_types = collections.defaultdict(set)
    raw_occ = collections.defaultdict(list)   # key -> [(votes, muntype), ...]
    first_type = {}                           # (county, name) -> [t1, t2]
    for row in csv.reader(raw.splitlines()[1:]):
        if not row:
            continue
        name = rname(row[20], row[21], row[22], row[23], row[24])
        ckey = (COUNTIES[int(row[2])], name)
        prec_types[ckey].add(row[19])
        district = row[5].strip()
        district = district.lstrip('0') if district.isdigit() else district
        key = (ckey[0], name, OFFICES[row[8]], district, norm_c(row[9]), norm_c(cand(row)))
        raw_occ[key].append((row[15].strip(), row[19]))
        t = first_type.get(ckey)
        if t is None:
            first_type[ckey] = [row[19]]
        elif len(t) == 1 and row[19] != t[0]:
            t.append(row[19])
    return prec_types, raw_occ, first_type


def main():
    prec_types, raw_occ, first_type = load_raw()
    colliding = {}
    for (c, n), t in prec_types.items():
        if len(t) > 1:
            if any(x not in MUN_WORD for x in t):
                raise SystemExit(f"unmapped types for {c} {n}: {sorted(t)}")
            ft = first_type[(c, n)]
            if len(ft) != 2:
                raise SystemExit(f"type order for {c} {n}: {ft}")
            colliding[(c, n)] = (MUN_WORD[ft[0]], MUN_WORD[ft[1]])
    print('colliding names:', len(colliding))

    with open(REPO + '/2016/20161108__pa__general__precinct.csv') as f:
        current = list(csv.DictReader(f))

    cur_occ = collections.defaultdict(list)
    for i, row in enumerate(current):
        key = (row['county'], row['precinct'], row['office'], row['district'],
               norm_c(row['party']), norm_c(row['candidate']))
        cur_occ[key].append(i)

    renames, problems = [], []
    for ckey, cidxs in cur_occ.items():
        c, name, office, district, party, candidate = ckey
        if (c, name) not in colliding:
            if len(cidxs) > 1:
                problems.append(('DUP-KEY-noncolliding', list(ckey),
                                 [current[i]['votes'] for i in cidxs]))
            continue
        t1, t2 = colliding[(c, name)]
        occ = raw_occ.get(ckey, [])
        used = set()
        assign = []
        for i in cidxs:
            v = current[i]['votes'].strip()
            mtype = None
            if len(occ) == len(cidxs):
                for j, (ov, ot) in enumerate(occ):
                    if j not in used and ov == v:
                        mtype, used = ot, used | {j}
                        break
            elif len(cidxs) == 2 and len(occ) == 1:
                # one raw municipality row: first row takes it, other takes
                # the complementary type from the name's order pattern
                other = t2 if MUN_WORD.get(occ[0][1], occ[0][1]) == t1 else t1
                assign = [occ[0][1], other]
                continue
            elif len(cidxs) == 1 and len(occ) == 1:
                # one raw municipality row: its type is authoritative
                mtype = occ[0][1]
            elif len(occ) > len(cidxs):
                for j, (ov, ot) in enumerate(occ):
                    if j not in used and ov == v:
                        mtype, used = ot, used | {j}
                        break
            assign.append(mtype)
        if all(a is None for a in assign) and len(cidxs) == 2:
            assign = [t1, t2]   # fall back to type order (MUN words)
        for mtype, i in zip(assign, cidxs):
            if mtype is None:
                problems.append(('UNRESOLVED', list(ckey), [current[j]['votes'] for j in cidxs]))
                continue
            word = MUN_WORD.get(mtype, mtype)
            renames.append((i, name, f"{name} {word}"))
    n_order = sum(1 for i, o, n in renames)
    print('renames:', n_order)
    for p in problems[:20]:
        print('PROBLEM:', p)
    print('problems:', len(problems))
    for i, _old, new in renames:
        current[i]['precinct'] = new
    with open(REPO + '/2016/20161108__pa__general__precinct.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['county', 'precinct', 'office', 'district',
                                          'candidate', 'party', 'votes'])
        w.writeheader()
        w.writerows(current)
    cnt = collections.Counter(f"{o} -> {n}" for _i, o, n in renames)
    print(len(cnt), 'distinct name renames')


if __name__ == '__main__':
    main()
