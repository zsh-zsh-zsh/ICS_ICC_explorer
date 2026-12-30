# ICS International Chronostratigraphic Chart Explorer

Interactive single-file explorer for the International Commission on Stratigraphy (ICS) International Chronostratigraphic Chart, with GSSP / GSSA markers and links to the defining publications.

- Author: Shuhan Zhang (Nanjing University)
- Source repository: https://github.com/zsh-zsh-zsh/ICS_ICC_explorer
- Live page (GitHub Pages): https://zsh-zsh-zsh.github.io/ics_icc/
- Prebuilt standalone page in this repository: `index.html` (identical to `docs/html/ics_explorer.html`). Open it directly in any modern browser; no server or internet connection is needed to view the chart (literature links open external pages).

## Features

- Pure English UI, dark theme, single HTML file (native JavaScript + SVG, no external libraries).
- Vertical time axis (0 Ma at the top, older downwards). Scroll wheel pans up/down; Ctrl/Cmd + wheel zooms at the pointer; drag pans. Click a unit box to frame it; click its label or a GSSP/GSSA marker to open the detail sidebar.
- Six columns (Super-Eon, Eon, Era, Period, Epoch, Age). Sub-Periods (Mississippian and Pennsylvanian) are drawn as an inset strip at the Epoch side of the Period column; Sub-Period remains a filterable/sortable rank in the data table.
- GSSP / GSSA marker column (95 ratified markers), with clickable definition literature links, GSSP location, boundary level, correlation events, age-derivation notes, and page references from the ICS GSSP database.
- Chart versions `2023-09`, `2024-12`, and `2026-06` (178 units each) with version diff view and boundary flag warnings. The GSSP database itself is unversioned and is shown for reference under older chart versions.
- Search by name/code, filterable and sortable table view with CSV export. Resizable detail sidebar (default width 500 px; drag its left handle, double-click to reset).

## Repository layout

```
index.html                      Prebuilt standalone explorer (copy of docs/html/ics_explorer.html)
docs/html/ics_explorer.html     Output of tools/build_ics_explorer.py
tools/
  build_ics_explorer.py         Analysis CSVs + changes CSV + GSSP tables + manifests + template -> single HTML
  ics_explorer_template.html    Explorer template (inline CSS + native JS/SVG, placeholder /*__ICS_DATA__*/null)
  build_ics_dataset.py          Raw chart.ttl snapshots -> data/analysis/ics_units_*.csv + data/derived/ics_version_changes.csv
  fetch_ics_gssp.py             Fetch ICS GSSP database HTML -> data/raw/ics-gssp-db/ (+ manifest.csv)
  build_ics_gssp.py             Raw GSSP HTML -> data/analysis/ics_gssp_records.csv + ics_gssp_references.csv
data/
  analysis/                     Cleaned unit tables (3 versions), GSSP record table, GSSP reference table (CSV)
  derived/                      Field-level version differences between chart snapshots (CSV)
  raw/ics-chart-ttl/manifest.csv Provenance of 19 archived chart.ttl snapshots (tags, commits, SHA-256, source URLs)
  raw/ics-gssp-db/manifest.csv  Provenance of archived GSSP HTML snapshot (URL, HTTP status, bytes, SHA-256, fetched_at)
  references/ics-change-logs/   Official ICS ChangeLog2012-2026.txt
  README.md                     Data sources, licence, fields and known source anomalies
```

## Rebuilding

Only Python 3 standard library is used (no third-party packages). Run from this repository's root directory:

```bash
# Rebuild the single-file explorer offline from included CSV tables, manifests and template:
py -3 tools/build_ics_explorer.py
cp docs/html/ics_explorer.html index.html    # on Windows cmd: copy docs\html\ics_explorer.html index.html
```

`build_ics_explorer.py` works offline immediately after cloning because `data/analysis/*.csv`, `data/derived/ics_version_changes.csv`, and both `manifest.csv` files are committed.

To re-parse GSSP pages or rebuild the unit CSVs from raw snapshots, supply the raw inputs locally (they are intentionally not committed; see below) and run:

```bash
# GSSP CSVs (network needed once to download the raw HTML snapshot):
py -3 tools/fetch_ics_gssp.py
py -3 tools/build_ics_gssp.py

# Unit CSVs from chart.ttl (download first, see next section):
py -3 tools/build_ics_dataset.py
```

### Raw snapshots omitted from git (and how to obtain them)

1. Raw `chart.ttl` files are omitted because their Turtle literals contain non-English labels (including CJK `@zh` strings), and this repository is kept free of CJK text. Download the three snapshots into `data/raw/ics-chart-ttl/` using the exact filenames below (all 19 archived URLs, tags and SHA-256 hashes are in `data/raw/ics-chart-ttl/manifest.csv`; these `.ttl` paths are gitignored):

   - `2023-09__v2023-09.ttl`: https://raw.githubusercontent.com/i-c-stratigraphy/chart/240b3756b20c0d8e9ac9b247fa9076479ae120e5/chart.ttl
   - `2024-12__v0.0.29.ttl`: https://raw.githubusercontent.com/i-c-stratigraphy/chart/f68a3140e4799d58d6c015c7fca8f04834975f4a/chart.ttl
   - `2026-06__v2026-06.10.ttl`: https://raw.githubusercontent.com/i-c-stratigraphy/chart/d13dc2c9f5f45f74773623ee4ba2ab2a3e15a66a/chart.ttl

2. Raw GSSP HTML pages (`data/raw/ics-gssp-db/gssps.html` and `pages/*.html`) are omitted because the upstream index page embeds a third-party Mapbox access token that trips GitHub secret scanning. Run `py -3 tools/fetch_ics_gssp.py` to fetch them locally from https://stratigraphy.org/gssps/ (gitignored). Exact archived URLs, HTTP statuses and SHA-256 hashes are recorded in `data/raw/ics-gssp-db/manifest.csv` (snapshot date 2026-12-30), and the cleaned CSV extracts built from that snapshot are committed in `data/analysis/`.

## Data sources, licence and citation

All stratigraphic data, names, boundary ages, uncertainty values, GSSP/GSSA statuses, and GSSP boundary descriptions originate from the International Commission on Stratigraphy (ICS). Code in `tools/` and the explorer template was written for this archive; the underlying data are copyright (c) International Commission on Stratigraphy (ICS).

1. ICS International Chronostratigraphic Chart (`chart.ttl` RDF/Turtle snapshots)
   - Official machine-readable repository: https://github.com/i-c-stratigraphy/chart (web viewer: https://stratigraphy.org/chart/, verified on 2026-12-30 to embed identical data).
   - Website repository for older TTL files and official change logs: https://github.com/i-c-stratigraphy/i-c-stratigraphy.github.io (`ICSchart/data/`, `ICSchart/ChangeLog*.txt`).
   - Snapshots included as derived tables: `2023-09` (tag `v2023/09`), `2024-12` (tag `v0.0.29`), `2026-06` (tag `v2026-06.10`). Earlier chart editions (2013-2023) were published only as PDF/JPG and are not machine-readable.
   - Licence: Creative Commons Attribution 4.0 International (CC BY 4.0), https://creativecommons.org/licenses/by/4.0/ — copyright ICS.

2. ICS GSSP database (Global Boundary Stratotype Sections and Points / GSSA)
   - Source: International Commission on Stratigraphy, https://stratigraphy.org/gssps/ (snapshot fetched on 2026-12-30: 1 index page + 75 boundary pages).
   - Licence: copyright (c) International Commission on Stratigraphy (ICS); please attribute ICS when reusing GSSP data.

Recommended citation (also stated in the chart files and page footer):
> Cohen, K.M., Finney, S.C., Gibbard, P.L. & Fan, J.-X. (2013; updated) The ICS International Chronostratigraphic Chart. Episodes 36: 199-204.

Data citation: International Chronostratigraphic Chart, International Commission on Stratigraphy (https://stratigraphy.org/chart/), CC BY 4.0 (c) ICS. GSSP database: International Commission on Stratigraphy, https://stratigraphy.org/gssps/ (accessed 2026-12-30); (c) ICS.

## Notes on source data anomalies

Source anomalies are preserved and flagged in the UI rather than silently altered. For details, see `data/README.md`:
- 2023-09 `PZ`, `t2`, `b2` have swapped `hasBeginning`/`hasEnd` values and no GSSP/GSSA fields.
- 2026-06: 21 units lack an `@en` `skos:prefLabel` (names derived from IRI); 2024-12: 3 labels are short `Early`/`Late` labels (joined with the parent name).
- The chart flags `b2` and `ep5` as ratified GSSP, but the GSSP database snapshot (2026-12-30) has no record entry for them; `NA`, `MA`, `PA` are flagged ratified GSSA on the chart while the database lists them as `Proposed`.
