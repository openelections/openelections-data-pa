#!/usr/bin/env python3
"""
Parser for Fulton County, PA 2026 General Election precinct results.

The source PDF is a per-municipality Electionware-style summary with
Mail / Election Day Voting / Provisional / Total columns. Text is extracted
with `pdftotext -layout`.

Usage:
    python parsers/pa_fulton_general_2026_results_parser.py input.pdf output.csv
"""

import csv
import re
import subprocess
import sys

COUNTY = 'Fulton'

PRECINCT_RE = re.compile(r'^([A-Z][A-Z \-]+?)\s{2,}([\d,]+) of ([\d,]+) registered voters')
OFFICE_RE = re.compile(r'^(.+?) - \(Vote for')
NUM_PCT = r'([\d,]+)\s+[\d.]+%'
CANDIDATE_RE = re.compile(
    r'^(\S.*?)\s{2,}([A-Z]{3})\s+' + NUM_PCT + r'\s+' + NUM_PCT + r'\s+' + NUM_PCT + r'\s+' + NUM_PCT + r'\s*$'
)
OVER_UNDER_RE = re.compile(r'^\s*(Undervotes|Overvotes):\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s*$')

PARTY_MAP = {'LBR': 'LIB'}

PRECINCT_NAMES = {
    'MCCONNELLSBURG BOROUGH': 'McConnellsburg Borough',
    'VALLEY HI BOROUGH': 'Valley-Hi Borough',
}


def num(s):
    return int(s.replace(',', ''))


def normalize_office(raw):
    raw = raw.strip()
    if raw.startswith('GOVERNOR'):
        return 'Governor', ''
    m = re.match(r'REPRESENTATIVE IN CONGRESS (\d+)\w\w DISTRICT', raw)
    if m:
        return 'U.S. House', m.group(1)
    m = re.match(r'SENATOR IN THE GENERAL ASSEMBLY (\d+)\w\w DISTRICT', raw)
    if m:
        return 'State Senate', m.group(1)
    m = re.match(r'REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)\w\w DISTRICT', raw)
    if m:
        return 'State House', m.group(1)
    return raw.title(), ''


def normalize_candidate(name, office):
    name = ' '.join(name.split())
    if office == 'Governor':
        # Joint ticket "GOV FIRST GOV LAST LG FIRST LG LAST": keep the governor only
        parts = name.split()
        name = ' '.join(parts[:2])
    return name


def parse(pdf_path):
    text = subprocess.run(
        ['pdftotext', '-layout', pdf_path, '-'], capture_output=True, text=True, check=True
    ).stdout

    rows = []
    precinct = None
    office = district = None
    for line in text.splitlines():
        m = PRECINCT_RE.match(line)
        if m:
            raw = m.group(1).strip()
            precinct = PRECINCT_NAMES.get(raw, raw.title())
            ballots, registered = num(m.group(2)), num(m.group(3))
            rows.append([COUNTY, precinct, 'Registered Voters', '', '', '', registered, '', '', ''])
            rows.append([COUNTY, precinct, 'Ballots Cast', '', '', '', ballots, '', '', ''])
            office = None
            continue
        m = OFFICE_RE.match(line)
        if m:
            office, district = normalize_office(m.group(1))
            continue
        if not office or not precinct:
            continue
        m = CANDIDATE_RE.match(line)
        if m:
            name, party, mail, eday, prov, total = m.groups()
            mail, eday, prov, total = num(mail), num(eday), num(prov), num(total)
            assert mail + eday + prov == total, line
            rows.append([COUNTY, precinct, office, district, PARTY_MAP.get(party, party),
                         normalize_candidate(name, office), total, eday, mail, prov])
            continue
        m = OVER_UNDER_RE.match(line)
        if m:
            label = m.group(1)
            mail, eday, prov, total = (num(g) for g in m.groups()[1:])
            assert mail + eday + prov == total, line
            rows.append([COUNTY, precinct, office, district, '', label, total, eday, mail, prov])
    return rows


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    rows = parse(sys.argv[1])
    with open(sys.argv[2], 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['county', 'precinct', 'office', 'district', 'party', 'candidate',
                    'votes', 'election_day', 'mail', 'provisional'])
        w.writerows(rows)
    print(f'Wrote {len(rows)} rows to {sys.argv[2]}')


if __name__ == '__main__':
    main()
