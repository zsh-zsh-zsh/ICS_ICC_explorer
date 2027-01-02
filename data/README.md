# Data sources and provenance

All files under `data/` are derived from or archived from official International Commission on Stratigraphy (ICS) publications. Copyright: (c) International Commission on Stratigraphy (ICS). Chart data licence: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). All files in this repository are in English and contain no CJK text (verbatim source text retains typographic punctuation such as en-dashes, `±` and accented author names).

## Sources

1. ICS chart RDF/Turtle (`chart.ttl`)
   - Repository: https://github.com/i-c-stratigraphy/chart (matches the embedded data of https://stratigraphy.org/chart/, verified 2026-12-30).
   - 19 snapshots were archived locally on 2026-12-30 and catalogued in `raw/ics-chart-ttl/manifest.csv` (columns: `snapshot_id`, `file`, `data_version`, `dcterms_modified`, `n_units`, `first_tag`, `all_tags`, `commit`, `commit_date`, `commit_subject`, `bytes`, `sha256`, `git_blob_sha`, `source_url`, `origin`). `source_url` gives the exact GitHub blob URL of each snapshot; `sha256` verifies a downloaded file.
   - Raw `.ttl` files are omitted from git because Turtle literals include Chinese (`@zh`) names. Cleaned CSV extracts for the three machine-readable versions `2023-09`, `2024-12`, `2026-06` are included in `analysis/`.
   - Official change log `references/ics-change-logs/ChangeLog2012-2026.txt`: from the ICS website repository https://github.com/i-c-stratigraphy/i-c-stratigraphy.github.io (`ICSchart/ChangeLog*.txt`), pinned at commit `81356c903fc3196bda5b5536d144ba71391b2b4a` and catalogued in `references/ics-change-logs/manifest.csv` (fetched 2027-01-02; 29,704 bytes; 28 releases and 208 entries parsed by `build_ics_explorer.py`).

2. ICS GSSP database
   - Index and boundary pages: https://stratigraphy.org/gssps/ (fetched 2026-12-30 via `tools/fetch_ics_gssp.py`, 0.4 s delay between requests; `dehps` project overview page skipped).
   - `raw/ics-gssp-db/manifest.csv` records `url`, `file`, `http_status`, `bytes`, `sha256`, `fetched_at` for every fetched file (index page + 75 boundary pages). Raw HTML files are not committed because the upstream index page embeds a third-party Mapbox access token; fetch them locally with `py -3 tools/fetch_ics_gssp.py` (gitignored), then run `py -3 tools/build_ics_gssp.py`.
   - `analysis/ics_gssp_records.csv` (98 rows x 51 columns): 97 boundary records (82 GSSP table rows + 15 GSSA table rows: 90 ratified, 7 proposed) plus 1 Chibanian SABS sub-marker row (`Chibanian#SABS`, skipped when mapping). `analysis/ics_gssp_references.csv` (223 rows x 7 columns: `record_id`, `record_key`, `source`, `seq`, `text`, `html`, `urls`) holds the indexed references from list rows and boundary pages.

## Derived and cleaned tables

- `analysis/ics_units_<version>.csv` (178 rows x 20 columns each): `code` (`skos:notation`), `rank`, `name`, `name_source`, `parent_code`, `children_codes`, `base_ma`, `base_err`, `base_uncertain`, `top_ma`, `top_err`, `top_uncertain`, `duration_ma`, `boundary_swapped`, `color`, `gssp`, `gssa`, `order`, `change_note`, `definition`. The `code` set is identical across the three versions, so `code` is the cross-version key. `base_ma` is the older (base) age and `top_ma` the younger (top) age in Ma.
- `derived/ics_version_changes.csv` (542 rows): field-level differences (`name`, `base_ma`, `top_ma`, `base_err`, `top_err`) between `2023-09` and `2024-12`, between `2024-12` and `2026-06`, and between `2023-09` and `2026-06`. Main changes `2024-12` -> `2026-06`: 23 units differ (15 `Early`/`Late` -> `Lower`/`Upper` renames, 10 boundary age updates, 4 uncertainty updates; e.g. Cretaceous base 145 -> 143.1 Ma).
- `analysis/ics_gssp_records.csv` columns: the first 28 are index and summary fields (`record_id`, `record_key`, `name`, `section`, `list_interval`, `unit_code`, `unit_name`, `unit_rank`, `chart_base_ma`, `db_age_text`, `db_age_ma`, `db_age_pm`, `age_diff_ma`, `status`, `status_class`, `location`, `coords_text`, `longitude`, `latitude`, `boundary_level`, `correlation_events`, `list_ref_text`, `page_slug`, `page_url`, `page_title`, `age_derivation`, `n_list_refs`, `n_page_refs`); columns 29-40 are plain-text page sections and tag lists (`page_definition`, `page_location`, `primary_markers`, `secondary_markers`, `other_locations`, `sedimentology`, `aux_sections`, `additional_comments`, `geochronology`, `page_correlation_events`, `primary_tags`, `marker_tags`); columns 41-51 are cleaned page-section HTML (`*_html` for the ten sections above plus `age_derivation_html`, with `<th>` normalized to `<td>` and standalone Paleomagnetics merged into Secondary markers). Coordinates exist for 83 of the 97 primary records.
- Mapping GSSP records to chart units: matched by normalized name/code to the `2026-06` unit table; all 97 primary records fall on the corresponding unit's defining base boundary (`age_diff_ma` = 0 for all 97). 117 chart boundaries carry a GSSP or GSSA flag. The timeline marker column shows 95 markers: 82 GSSP (triangles) + 13 GSSA (diamonds).

## Known source anomalies preserved in the data

- `2023-09` `PZ` (Paleozoic), `t2` and `b2` (Valanginian) have `hasBeginning` < `hasEnd` in the source file (`boundary_swapped=TRUE`); `duration_ma` is the absolute value. The UI plots the corrected physical span `max(base, top)` and shows a warning. That snapshot also lacks GSSP/GSSA fields (`NA`, shown as "not recorded in this snapshot").
- `2026-06` has 21 units without an English (`@en`) `skos:prefLabel`; names are derived from the IRI (`name_source=iri-fallback`) and the UI notes this.
- `2024-12` has 3 short `Early`/`Late` labels; they are joined with the parent name (`name_source=prefLabel@en+parent`).
- `2026-06` has 9 `skos:changeNote` entries, displayed in the detail cards.
- GSSP database differences relative to the chart flags (snapshot 2026-12-30):
  - `b2` (Valanginian) and `ep5` (Wuliuan): chart says ratified GSSP, database snapshot has no record -> marker shown, card notes no definition reference available.
  - `NA` (Neoarchean), `MA` (Mesoarchean), `PA` (Paleoarchean): chart says ratified GSSA, database record status is `Proposed` -> marker drawn with a note about the discrepancy.
  - Neoproterozoic (`NP`) has both GSSP and GSSA flags TRUE; the boundary maps to the Tonian GSSA record and is drawn as GSSA.
  - 22 records have no dedicated page (9 GSSP, 13 GSSA) and 15 have no indexed URL (shown as reference text). 38 boundary pages lack a "Notes on Derivation of Age" section; `toarcian` lacks a References section.
  - `Greenlandian`'s GSSP page is hosted at `/gssps/holocene` (the Holocene page defines the Greenlandian base), aligned by `FALLBACK_PAGES` in `build_ics_gssp.py`. The misspelling `ratifed` in the Greenlandian status text is preserved verbatim from the source.
  - Aeronian index coordinates: the index cell reads `-14.2119, 49.923` (west longitude in the Atlantic), a typo for the ratified GSSP at Hlasna Treban, Czech Republic (`14.2119°E, 49.923°N`). `COORD_OVERRIDES` in `tools/build_ics_gssp.py` sets numeric `longitude`/`latitude` to `14.2119, 49.923` while `coords_text` and the archived HTML remain verbatim; the explorer shows a coordinate note. Telychian's subpage "Full location & stratigraphy" text still describes the former Cefn-cerig Road section (Wales) while the index and pin use El Pintado 1 (Sevilla, Spain); the explorer shows a location note. Aeronian's subpage location text likewise still describes its former Trefawr Track section (Wales). All other 82 coordinate records were checked against their stated country/region.
  - The GSSP database is unversioned; under `2023-09` or `2024-12` the records are reused for reference and labelled accordingly, while timeline ages always come from the selected chart version.

## Citation

Cohen, K.M., Finney, S.C., Gibbard, P.L. & Fan, J.-X. (2013; updated) The ICS International Chronostratigraphic Chart. Episodes 36: 199-204. CC BY 4.0 (c) ICS.
GSSP database: International Commission on Stratigraphy, https://stratigraphy.org/gssps/ (accessed 2026-12-30); (c) ICS.
