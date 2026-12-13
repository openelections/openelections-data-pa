# Data-test fixes (Dec 12, 2026)

Fixes for the four openelections/openelections-data-tests v2.2.0 checks
(`duplicate_entries`, `file_format`, `missing_values`) that were failing CI.

## 1. Legacy statewide fixed-width files converted to the OE schema

The 18 statewide `*precinct.csv` files from 2000-04-04 through 2018-05-17
were the raw PA DOS fixed-width export: no header row, so `file_format`
treated the first data row as the (uppercase, partial) header and failed.
They are now converted in place to the standardized 7-column schema
(`county,precinct,office,district,candidate,party,votes`), matching the
format the 2016 general file already used.

Converter: `parsers/pa_legacy_dos_state_precinct_converter.py` (re-run it
against the original raw export from git history if ever needed, e.g.
`git show 27fd3f9:2016/20161108__pa__general__precinct.csv` for 2016).

Column mapping (0-indexed): 0 year, 1 election type, 2 county code,
3 precinct code, 4 contest ballot rank, 5 contest district, 6 ballot
position family, 7 ballot position (99 = write-in), 8 office code,
9 party, 10 candidate number, 11-14 candidate last/first/middle/suffix,
15 votes, 16 CD, 17 SD, 18 HD, 19 municipality type, 20 municipality,
21-24 breakdowns, 27/28 municipality/precinct codes. The 2018 export
(37 columns) shifts everything after column 15 right by two and adds
reserved columns; the converter handles both vintages.

Conversion rules:

* `office` from the DOS code (`USP`/`USC`/`STS`/`STH`/`DSC`/`RSC`/delegate
  codes, etc.); `STH` maps to `State House` per repo convention.
* `district` = contest district (column 5) for U.S. House/State Senate/
  State House/delegate contests.
* `precinct` = municipality + breakdown labels (`Ward`/`District`/
  `Precinct`/plain number), matching the logic in `utils.py`.
* Candidate casing is kept verbatim (source has both `Scattered` and
  `SCATTERED` as distinct rows; title-casing would merge them into
  false duplicates).

* Name collisions: legacy DOS municipality names omit borough/township, so
  same-named municipalities (Baldwin Bor/Twp, Meshoppen, Darlington, ...)
  collided on identical output keys. Colliding precicnt labels get the
  municipality type appended (`BALDWIN BOROUGH District 1`), and same-type
  collisions (ballot-box splits the source labels identically, e.g. Upper
  Dublin's two `5-1` precincts in 2002-2010 exports) get the raw precinct
  code appended (`UPPER DUBLIN 5-1 [2837]`).
* Duplicate-print artifacts: the raw export occasionally prints a precinct
  block twice with identical fields but different votes (one copy stale,
  often `0`; e.g. Montgomery Hatfield 2012 pairs `0/16`, Upper Dublin
  2006 `5-1` pairs). Rows sharing an output key are collapsed to the max
  votes seen; every such merge is reported in the converter's JSON output
  (2012 general: 564, all `0/x` write-in pairs or write-in slot triples).

Spot checks: precinct-level sums match the certified county-level files
almost exactly where those exist (2000: ~206/402 county-candidate pairs
exact, rest within a few hundred votes of the certified feed; 2012:
matches the 2012 county file exactly for all counties except small
deltas in Allegheny/Philadelphia).

## 2. 2016 general precinct-name disambiguation

`2016/20161108__pa__general__precinct.csv` is a stitched file (legacy
conversion + recanvass batches + an Allegheny Dominion-snapshot block), so
it was not regenerated from the export. Its 53 same-named borough/township
precincts (2,334 duplicate rows flagged in CI) were renamed surgically:
`parsers/pa_2016_general_precinct_name_disambiguator.py` reads the original
raw export from git (which carries the municipality type per row), and
renames colliding precinct labels to `... TOWNSHIP`/`... BOROUGH`,
matching rows by key (votes preferred, then type order). 106 distinct name
pairs across 20 counties; zero duplicate keys remain. Values were not
changed, only names.

## 3. 2024 primary delegate write-in rows (Bucks, Wayne, Lycoming)

The 2024 primary files for Bucks/Wayne/Lycoming emitted one `Write-In
Totals` row per delegate seat (the SOVC-by-geography source prints one
write-in line per ballot slot for `Vote for N` contests; the block's Total
row sums them). The rows shared an output key and failed
`duplicate_entries`.

Fix in `parsers/sovc_geo_primary_np.py`: write-in lines within a contest
are aggregated into a single `Write-In Totals` row (votes and all
breakdown columns summed), matching the one-row-per-contest convention of
every other 2024/2022 county file. All three files were regenerated from
their source PDFs; before/after diffs show the only changed rows are the
merged write-in rows, with vote/breakdown sums preserved.

## 4. Erie 2025 local races

`2025/counties/20251104__pa__general__erie__precinct.csv` had 908 junk
"Cumulative" precinct rows (aggregate rows from the source workbook,
parsing as a precinct with zeros) and its multi-term offices colliding
(e.g. two `Elgin Auditor` sheets for the 6- and 4-year seats, so the two
`Write-ins` rows shared a key). `parsers/pa_erie_general_2025_results_parser.py`
now skips the Cumulative/County-Total summary rows (2022/2023 parser
precedent) and appends the seat term to office names only where the same
contest appears with multiple terms (`Elgin Auditor (6-Year Term)` vs
`(4-Year Term)`). Regenerated: 9,468 rows; every remaining row is
value-identical to the old file, 908 Cumulative rows dropped. The 19 Erie
Cumulative rows in `2025/20251104__pa__general__precinct.csv` (Commonwealth
Court etc., all zeros) were removed to match.

## 5. Special-election district-total rows (2000-2012)

Twenty small special-election files carried a trailing per-candidate
"district total" block with an empty county per multi-county district.
The empty county fails `missing_values`; the totals are either exactly
derivable from the file's own per-county rows or inconsistent with them
(different vote vintage), so they are dropped.
`parsers/pa_special_files_drop_district_totals.py` removed them (45 rows
across the 20 files).
