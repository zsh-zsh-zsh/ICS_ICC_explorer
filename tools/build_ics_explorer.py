#!/usr/bin/env python3
"""Assemble the single-file interactive explorer from the tidy CSV tables.

Inputs : data/analysis/ics_units_<version>.csv
         data/analysis/ics_gssp_records.csv + ics_gssp_references.csv   (GSSP database, 2026-06 mapping)
         data/derived/ics_version_changes.csv
         data/raw/ics-chart-ttl/manifest.csv   (snapshot metadata shown in the UI)
         data/raw/ics-gssp-db/manifest.csv     (GSSP fetch date)
         data/references/ics-change-logs/ChangeLog2012-2026.txt (+ manifest.csv when present)
         data/raw/ics-pages/subcommissions.md (subcommission homepages and anchors, optional fallback to pinned constants)
         tools/ics_explorer_template.html
Output : docs/html/ics_explorer.html   (self-contained except online map tiles / Leaflet CDN)

Run: py -3 tools/build_ics_explorer.py
"""
import csv
import datetime
import hashlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANALYSIS_DIR = os.path.join(ROOT, 'data', 'analysis')
DERIVED_DIR = os.path.join(ROOT, 'data', 'derived')
RAW_DIR = os.path.join(ROOT, 'data', 'raw', 'ics-chart-ttl')
GSSP_RAW_DIR = os.path.join(ROOT, 'data', 'raw', 'ics-gssp-db')
CHANGELOG_PATH = os.path.join(ROOT, 'data', 'references', 'ics-change-logs', 'ChangeLog2012-2026.txt')
SUBCOM_MD = os.path.join(ROOT, 'data', 'raw', 'ics-pages', 'subcommissions.md')
TEMPLATE = os.path.join(ROOT, 'tools', 'ics_explorer_template.html')
OUT = os.path.join(ROOT, 'docs', 'html', 'ics_explorer.html')

GSSP_SOURCE = 'https://stratigraphy.org/gssps/'
DEF_TOL = 0.02   # Ma; absorbs the TTL quirk N/N1 base 23.04 vs Aquitanian 23.03
RANK_DEPTH = {'Super-Eon': 0, 'Eon': 1, 'Era': 2, 'Period': 3, 'Sub-Period': 4, 'Epoch': 5, 'Age': 6}

VERSIONS = ['2023-09', '2024-12', '2026-06']
DEFAULT_VERSION = '2026-06'
SNAPSHOT_FILES = {
    '2023-09': '2023-09__v2023-09.ttl',
    '2024-12': '2024-12__v0.0.29.ttl',
    '2026-06': '2026-06__v2026-06.10.ttl',
}
PLACEHOLDER = '/*__ICS_DATA__*/null'
NUM_FIELDS = {'base_ma', 'top_ma', 'base_err', 'top_err'}
KNOWN_FIELDS = NUM_FIELDS | {'name', 'color', 'parent', 'rank', 'gssp', 'gssa', 'added', 'removed'}


def num(s):
    s = (s or '').strip()
    return None if s == '' else float(s)


def build_unit(row):
    return {
        'code': row['code'],
        'rank': row['rank'],
        'name': row['name'],
        'src': row['name_source'],
        'parent': row['parent_code'] or '',
        'children': [c for c in row['children_codes'].split(';') if c],
        'base': num(row['base_ma']),
        'baseErr': num(row['base_err']),
        'baseUnc': row['base_uncertain'] == 'TRUE',
        'top': num(row['top_ma']),
        'topErr': num(row['top_err']),
        'topUnc': row['top_uncertain'] == 'TRUE',
        'dur': num(row['duration_ma']),
        'swapped': row['boundary_swapped'] == 'TRUE',
        'color': row['color'],
        'gssp': row['gssp'],
        'gssa': row['gssa'],
        'order': int(row['order']) if row['order'] else None,
        'note': row['change_note'],
        'def': row['definition'],
    }


# Explanations for upstream GSSP index/subpage mismatches surfaced in the detail card.
GSSP_SOURCE_NOTES = {
    'Aeronian': {
        'coordNote': 'Coordinate note: the upstream GSSP index coordinate cell reads "-14.2119, 49.923" (west longitude, placing the point in the Atlantic Ocean), but the ratified GSSP at Hlásná Třebaň, Czech Republic lies at 14.2119°E, 49.923°N (49°55′23″N 14°12′43″E). The longitude sign is corrected to +14.2119 here and on the map; the archived raw HTML is unchanged.',
        'locNote': 'Location note: the subpage "Full location & stratigraphy" section below still describes the former Trefawr Track section (Wales, UK). The Location above and the map pin use the current GSSP index entry for the replacement ratified in 2024 at Hlásná Třebaň, Czech Republic.',
    },
    'Telychian': {
        'locNote': 'Location note: the subpage "Full location & stratigraphy" section below still describes the former Cefn-cerig Road section (Wales, UK). The Location above and the map pin use the current GSSP index entry for the replacement ratified in 2024 at El Pintado 1, Sierra Norte de Sevilla, Spain.',
    },
}


def build_gssp(units):
    """Map GSSP database records onto 2026-06 boundary units.

    def[code]  = boundary unit whose base defines this unit's base (deepest descendant chain,
                 allowing DEF_TOL Ma of numeric slack)
    top[code]  = boundary unit at this unit's top (base of the overlying unit)
    markers    = [{code: boundary unit, kind: 'gssp'|'gssa'}] for the timeline marker column
    rec[code]  = GSSP database record attached to that boundary unit
    """
    by = {u['code']: u for u in units}

    def defining(u):
        cur = u
        while True:
            cand = [by[c] for c in cur['children'] if c in by and abs(by[c]['base'] - cur['base']) <= DEF_TOL]
            if not cand:
                return cur['code']
            cand.sort(key=lambda c: abs(c['base'] - cur['base']))
            cur = cand[0]

    defc = {u['code']: defining(u) for u in units}

    bflags = {}
    for u in units:
        bc = defc[u['code']]
        fl = bflags.setdefault(bc, {'gssp': False, 'gssa': False})
        if u['gssp'] == 'TRUE':
            fl['gssp'] = True
        if u['gssa'] == 'TRUE':
            fl['gssa'] = True

    top_def = {}
    for u in units:
        cands = []
        for x in units:
            if x['code'] == u['code'] or defc[x['code']] != x['code']:
                continue
            diff = abs(x['base'] - u['top'])
            # exact match, or the TTL 23.04 vs 23.03 slack (relative guard keeps the 0 Ma top and
            # the tightly spaced Holocene boundaries from matching each other)
            if diff < 1e-9 or (diff <= DEF_TOL and diff <= 0.001 * max(u['top'], x['base'])):
                cands.append((round(diff, 6), -RANK_DEPTH.get(x['rank'], 0), x['code']))
        cands.sort()
        top_def[u['code']] = cands[0][2] if cands else None

    # references (long table -> grouped by record)
    refs = {}
    with open(os.path.join(ANALYSIS_DIR, 'ics_gssp_references.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            g = refs.setdefault(r['record_id'], {'list': [], 'page': [], 'page_urls': []})
            if r['source'] == 'list':
                g['list'].append([r['text'], r['urls']])
            else:
                g['page'].append(r['html'])
                g['page_urls'].extend(u for u in re.split(r'\s*;\s*', r['urls']) if u)

    rec = {}
    sabs = {}
    with open(os.path.join(ANALYSIS_DIR, 'ics_gssp_records.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            if '#' in r['record_id']:   # secondary marker row (Chibanian SABS)
                code0 = r['unit_code']
                if code0:
                    g0 = refs.get(r['record_id'], {'list': []})
                    sabs[code0] = {
                        'id': r['record_id'], 'name': r['name'], 'ageText': r['db_age_text'],
                        'status': r['status'], 'sclass': r['status_class'], 'loc': r['location'],
                        'events': r['correlation_events'], 'refs': [x for x in g0['list'] if x[1]],
                        'refText': r['list_ref_text'],
                    }
                continue
            code = r['unit_code']
            if not code:
                continue
            assert defc[code] == code, (r['record_id'], code, defc[code])
            assert code not in rec, ('duplicate GSSP record for boundary', code, r['record_id'])
            g = refs.get(r['record_id'], {'list': [], 'page': [], 'page_urls': []})
            pdf = next((u for u in g['page_urls'] if re.search(r'https?://stratigraphy\.org/gssps/files/[^/]+\.pdf$', u, re.I)), '')
            rec[code] = {
                'id': r['record_id'],
                'name': r['name'],
                'sec': 'GSSP' if r['section'] == 'GSSPs' else 'GSSA',
                'ageText': r['db_age_text'],
                'ageMa': num(r['db_age_ma']),
                'agePm': num(r['db_age_pm']),
                'base': num(r['chart_base_ma']),
                'status': r['status'],
                'sclass': r['status_class'],
                'loc': r['location'],
                'coords': (r['longitude'] + ', ' + r['latitude']) if (r['longitude'] and r['latitude']) else r['coords_text'],
                'coordNote': GSSP_SOURCE_NOTES.get(r['record_id'], {}).get('coordNote', ''),
                'locNote': GSSP_SOURCE_NOTES.get(r['record_id'], {}).get('locNote', ''),
                'lon': num(r['longitude']),
                'lat': num(r['latitude']),
                'level': r['boundary_level'],
                'events': r['correlation_events'],
                'refs': [x for x in g['list'] if x[1]],
                'refText': r['list_ref_text'],
                'slug': r['page_slug'],
                'page': r['page_url'],
                'title': r['page_title'],
                'ageNote': r['age_derivation'],
                'pageRefs': g['page'],
                'pdf': pdf,
                'defHtml': r['page_definition_html'],
                'locHtml': r['page_location_html'],
                'primHtml': r['primary_markers_html'],
                'secHtml': r['secondary_markers_html'],
                'otherLocHtml': r['other_locations_html'],
                'sedHtml': r['sedimentology_html'],
                'auxHtml': r['aux_sections_html'],
                'commentsHtml': r['additional_comments_html'],
                'geochronHtml': r['geochronology_html'],
                'pageEventsHtml': r['page_correlation_events_html'],
                'ageNoteHtml': r['age_derivation_html'],
                'pTags': [t for t in r['primary_tags'].split(';') if t],
                'mTags': [t for t in r['marker_tags'].split(';') if t],
            }

    markers = []
    for bc, fl in bflags.items():
        r = rec.get(bc)
        kind = None
        if r and r['sec'] == 'GSSP' and r['sclass'] != 'proposed':
            kind = 'gssp'
        elif fl['gssp']:
            kind = 'gssa' if (r and r['sec'] != 'GSSP') else 'gssp'
        elif fl['gssa']:
            kind = 'gssa'
        if kind:
            markers.append({'code': bc, 'kind': kind})
    markers.sort(key=lambda m: by[m['code']]['base'])

    fetched = ''
    with open(os.path.join(GSSP_RAW_DIR, 'manifest.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            if r['fetched_at'] > fetched:
                fetched = r['fetched_at']
    fetched = fetched[:10]

    print('gssp: %d records, %d markers (gssp %d / gssa %d), %d boundaries with flags' % (
        len(rec), len(markers), sum(1 for m in markers if m['kind'] == 'gssp'),
        sum(1 for m in markers if m['kind'] == 'gssa'), len(bflags)))
    missing = [bc for bc, fl in bflags.items() if fl['gssp'] and bc not in rec]
    print('gssp: chart GSSP boundaries without database record:', sorted(missing))
    return {'source': GSSP_SOURCE, 'fetched': fetched, 'def': defc, 'top': top_def,
            'markers': markers, 'rec': rec, 'sabs': sabs}


CHANGELOG_RELEASE_RE = re.compile(r'^Changes ICS chart v\.(\S+)')
CHANGELOG_VER_RE = re.compile(r'^(\d{4}(?:/\d{1,2})?(?:/\d{4})?)(?:\s*[-:]\s*|\s+|$)')
CHANGELOG_DATE_RE = re.compile(r'\((\d{1,2})-(\d{1,2})-(\d{4})\)')

SUBCOM_ANCHOR_BY_CODE = {
    'PP1': 'precryogenian', 'PP2': 'precryogenian', 'PP3': 'precryogenian', 'PP4': 'precryogenian',
    'MP1': 'precryogenian', 'MP2': 'precryogenian', 'MP3': 'precryogenian', 'NP1': 'precryogenian',
    'NP2': 'cryogenian', 'NP3': 'ediacaran',
    'Ep': 'cambrian', 'O': 'ordovician', 'S': 'silurian', 'D': 'devonian', 'C': 'carboniferous',
    'P': 'permian', 'T': 'triassic', 'J': 'jurassic', 'K': 'cretaceous', 'E': 'paleogene',
    'N': 'neogene', 'Q': 'quaternary',
}

# Fallback Homepage URLs verified at i-c-stratigraphy.github.io@81356c903fc3196bda5b5536d144ba71391b2b4a
SUBCOM_FALLBACK_HOMEPAGE = {
    'precryogenian': '',
    'cryogenian': 'https://cryogenian.stratigraphy.org',
    'ediacaran': 'https://ediacaran.stratigraphy.org/',
    'cambrian': 'https://cambrian.stratigraphy.org/',
    'ordovician': 'https://ordovician.stratigraphy.org/',
    'silurian': 'https://silurian.stratigraphy.org/',
    'devonian': 'https://devonian.stratigraphy.org/',
    'carboniferous': 'https://carboniferous.stratigraphy.org/',
    'permian': 'https://permian.stratigraphy.org/',
    'triassic': 'https://albertiana-sts.org/subcommission/',
    'jurassic': 'https://jurassic.stratigraphy.org/',
    'cretaceous': 'https://cretaceous.stratigraphy.org/',
    'paleogene': 'https://www.paleogene.org/',
    'neogene': 'https://neogene.stratigraphy.org/',
    'quaternary': 'https://quaternary.stratigraphy.org/',
}


def release_sort_key(tag):
    """Chronological sort key for ChangeLog release tags such as 2024/12, 2013/Episodes, 2012, 2013/2015."""
    m = re.match(r'^(\d{4})/(\d{1,2})$', tag)
    if m:
        mo = int(m.group(2))
        if 1 <= mo <= 12:
            return (int(m.group(1)), mo, 0)
    if tag == '2013/Episodes':
        return (2013, 6, 1)
    if '/' in tag and re.match(r'^\d{4}/\d{4}$', tag):
        return (int(tag[:4]), 12, 1)
    m = re.match(r'^(\d{4})$', tag)
    if m:
        return (int(tag), 5, 0)
    return (9999, 0, 0)


def build_changelog(units_by_ver, gssp):
    raw = open(CHANGELOG_PATH, encoding='utf-8-sig').read()
    lines = raw.splitlines()

    header_tags = []
    for l in lines[:40]:
        m = CHANGELOG_RELEASE_RE.match(l.strip())
        if m and m.group(1) not in header_tags:
            header_tags.append(m.group(1))

    entries = []          # [release, section, text] in official document order
    cur_rel = ''
    cur_sec = ''
    cur_idx = None

    def new_item(rel, text):
        nonlocal cur_idx
        t = re.sub(r'\s+', ' ', text).strip()
        entries.append([rel, cur_sec, t])
        cur_idx = len(entries) - 1

    for raw_l in lines[1:]:
        if CHANGELOG_RELEASE_RE.match(raw_l.strip()):
            continue
        stripped = raw_l.strip()
        if not stripped or re.fullmatch(r'=+', stripped):
            continue
        vm = CHANGELOG_VER_RE.match(stripped)
        if vm:
            rel = vm.group(1)
            if rel not in header_tags:
                header_tags.append(rel)
            cur_rel = rel
            new_item(rel, stripped[vm.end():])
            continue
        # unindented short headers vs in-section ALL-CAPS block dividers (TOP-OF-CHART etc.)
        is_unindented = raw_l == raw_l.lstrip()
        alpha = re.sub(r'[^A-Za-z]', '', stripped)
        is_caps = len(alpha) >= 4 and alpha.isupper()
        known_secs = {
            'GTS synchronization', 'GSSPs added', 'GSSAs changed/dropped/introduced', 'Numeric Ages altered',
            'SUBSERIES GRAPHIC INDICATION', 'TYPE SETTING CHANGES', 'Descriptive text', 'GRAPHICS',
            'Adobe-illustrator file (main version layers)', 'Adobe-illustrator file (layers storing translations)',
        }
        is_sec_header = is_unindented and not stripped.startswith(('-', '.')) and (
            (len(stripped) < 46 and stripped.endswith(':')) or stripped in known_secs
        )
        if is_sec_header:
            cur_sec = stripped.rstrip(':')
            cur_rel = ''
            cur_idx = None
            continue
        is_block_divider = is_unindented and len(stripped) < 60 and not stripped.endswith(':') and (
            is_caps or stripped.endswith('BOUNDARY') or stripped.endswith('boundary')
        )
        if is_block_divider:
            cur_idx = None
            continue
        if not cur_sec and is_unindented:
            # intro prose before first section
            continue
        is_bullet = re.match(r'^\s*-\s+(?!-)', raw_l) is not None
        is_dot_leader = re.match(r'^\.{1,20}\s+\S', raw_l) is not None
        has_unit_hint = bool(re.search(r'\b(Stage|Series|Eon|Erathem|Ma)\b', stripped))
        is_num_age_stage = cur_sec.startswith('Numeric Ages') and has_unit_hint and is_unindented
        if cur_rel and (is_bullet or is_dot_leader or is_num_age_stage or (cur_sec.startswith('Numeric Ages') and re.match(r'^\s+\S', raw_l) and has_unit_hint)):
            txt = stripped[2:].strip() if is_bullet else stripped
            new_item(cur_rel, txt)
        elif not cur_rel and is_bullet:
            new_item('', stripped[2:].strip())
        else:
            if cur_idx is not None:
                entries[cur_idx][2] = re.sub(r'\s+', ' ', entries[cur_idx][2] + ' ' + stripped).strip()
            elif not cur_rel:
                new_item('', stripped)
    # drop empty-text entries with no continuation
    entries = [e for e in entries if e[2]]

    releases = sorted(set(header_tags) | {e[0] for e in entries if e[0]}, key=release_sort_key)

    # unit alias table across all 3 chart versions
    name_to_code = {}
    code_names = {}
    for ver_units in units_by_ver.values():
        for u in ver_units:
            code_names.setdefault(u['code'], set()).add(u['name'])
            n = u['name']
            if len(n) >= 4 and n not in ('Stage', 'Series', 'System'):
                if n.lower() in name_to_code and name_to_code[n.lower()] != u['code']:
                    # keep canonical 2026-06 name priority on collision
                    continue
                name_to_code[n.lower()] = u['code']
    # old Cambrian labels present only in older changelogs
    by_name26 = {u['name']: u['code'] for u in units_by_ver['2026-06']}
    name_to_code['series 3'] = by_name26['Miaolingian']
    name_to_code['hauteverian'] = by_name26['Hauterivian']

    keys = sorted(name_to_code.keys(), key=lambda s: (-len(s), s))
    alias_re = re.compile(r'(?<![A-Za-z])(' + '|'.join(re.escape(k) for k in keys) + r')(?![A-Za-z])', re.I)

    def match_codes(text, allow_stage_num=False):
        raw_matches = []
        for m in alias_re.finditer(text):
            tok = m.group(1).lower()
            code = name_to_code[tok]
            if re.fullmatch(r'(?:stage|series)\s+\d+', tok) and not allow_stage_num:
                ctx = text.lower()
                if not re.search(r'cambrian|terreneuvian|miaolingian|furongian|series\s+2|series\s+3', ctx):
                    continue
            raw_matches.append((m.start(), m.end(), code))
        # longest non-overlapping first
        raw_matches.sort(key=lambda x: (-(x[1] - x[0]), x[0]))
        kept = []
        for s, e, c in raw_matches:
            if any(s < e2 and e > s2 for s2, e2, _ in kept):
                continue
            kept.append((s, e, c))
        kept.sort(key=lambda x: x[0])
        # drop parent prefixes like "Lower Cretaceous: " or "Permian: numeric age base " before a specific unit
        filtered = []
        for i, (s, e, c) in enumerate(kept):
            nxt = kept[i + 1][0] if i + 1 < len(kept) else len(text)
            between = text[e:nxt]
            if i + 1 < len(kept) and re.fullmatch(
                    r'\s*(?:(?:Stage|Series|System|Subseries|Upper|Lower)\s*)?:\s*(?:(?:numeric|ages?|base|of|all|stages?)\s*)*',
                    between, re.I):
                continue
            filtered.append(c)
        out = []
        for c in filtered:
            if c not in out:
                out.append(c)
        return out

    by_unit = {}
    ratif = {}
    rel_rank = {r: i for i, r in enumerate(releases)}
    cambrian_until = -1
    for idx, (rel, sec, text) in enumerate(entries):
        tl = text.lower()
        if re.search(r'cambrian|terreneuvian|miaolingian|furongian', tl):
            cambrian_until = idx + 2
        elif idx <= cambrian_until and re.search(r'\b(ordovician|silurian|devonian|precambrian|archean)\b', tl):
            cambrian_until = -1
        codes = match_codes(text, allow_stage_num=(idx <= cambrian_until))
        for c in codes:
            by_unit.setdefault(c, []).append(idx)
        if CHANGELOG_DATE_RE.search(text) and (sec.startswith('GSSPs') or sec.startswith('GSSAs')):
            dm = CHANGELOG_DATE_RE.search(text)
            iso = '%s-%02d-%02d' % (dm.group(3), int(dm.group(2)), int(dm.group(1)))
            # ratification dates attach to the boundary unit whose own name matches the line
            cand_bcs = list(gssp['rec'].keys()) + ['b2', 'ep5']
            for bc in dict.fromkeys(cand_bcs):
                bc_names = code_names.get(bc, {bc}) | {gssp['rec'][bc]['name'] if bc in gssp['rec'] else ''}
                bc_names = {n for n in bc_names if len(n) >= 4}
                if bc in gssp['rec']:
                    if sec.startswith('GSSPs') and gssp['rec'][bc]['sec'] != 'GSSP':
                        continue
                    if sec.startswith('GSSAs') and (gssp['rec'][bc]['sec'] != 'GSSA' or 'instated' not in text):
                        continue
                else:
                    if not sec.startswith('GSSPs'):
                        continue
                if any(re.search(r'(?<![A-Za-z])' + re.escape(nm) + r'(?![A-Za-z])', text, re.I) for nm in bc_names):
                    ratif.setdefault(bc, iso)

    # sort per-unit indices newest release first, then document order
    for c in by_unit:
        by_unit[c].sort(key=lambda i: (-rel_rank.get(entries[i][0], -1), i))

    fetched = ''
    mpath = os.path.join(os.path.dirname(CHANGELOG_PATH), 'manifest.csv')
    if os.path.exists(mpath):
        with open(mpath, encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                fetched = r.get('fetched_at', '')[:10]
    sha256 = hashlib.sha256(open(CHANGELOG_PATH, 'rb').read()).hexdigest()
    print('changelog: %d entries, %d releases, %d units with entries, %d ratification dates, %d codes matched' % (
        len(entries), len(releases), len(by_unit), len(ratif), len(by_unit)))
    return {
        'file': os.path.basename(CHANGELOG_PATH),
        'url': 'https://github.com/i-c-stratigraphy/i-c-stratigraphy.github.io/blob/81356c903fc3196bda5b5536d144ba71391b2b4a/ICSchart/ChangeLog2012-2026.txt',
        'fetched': fetched,
        'sha256': sha256,
        'releases': releases,
        'entries': entries,
        'byUnit': by_unit,
        'ratif': ratif,
    }


def build_period_links(units_26):
    homepages = dict(SUBCOM_FALLBACK_HOMEPAGE)
    titles = {}
    if os.path.exists(SUBCOM_MD):
        txt = open(SUBCOM_MD, encoding='utf-8').read()
        parts = re.split(r'##\s*<a id="([^"]+)"></a>([^\n]+)', txt)
        for i in range(1, len(parts), 3):
            aid, title, body = parts[i], parts[i + 1].strip(), parts[i + 2]
            titles[aid] = title
            hp = re.search(r'\[Homepage\]\((https?://[^)]+)\)', body)
            if hp:
                homepages[aid] = hp.group(1)
            elif aid == 'precryogenian':
                homepages[aid] = ''

    corr_special = {
        'Q': [
            ['Quaternary global correlation table (PDF)', 'https://stratigraphy.org/ICSchart/QuaternaryChart.pdf'],
            ['Quaternary correlation table explanation dataset (Mendeley)', 'https://data.mendeley.com/datasets/dtsn3xn3n6/5'],
            ['ICS correlation tables portal', 'https://stratigraphy.org/correlations'],
        ],
        'O': [
            ['Ordovician regional chronostratigraphic correlation chart (JPG)', 'https://stratigraphy.org/ICSchart/OrdChartHigh.jpg'],
            ['Ordovician carbon isotope curve (JPG)', 'https://stratigraphy.org/ICSchart/OrdCarbonIsotopeHigh.jpg'],
            ['Bergström et al. 2008, Lethaia (DOI)', 'https://doi.org/10.1111/j.1502-3931.2008.00136.x'],
            ['ICS correlation tables portal', 'https://stratigraphy.org/correlations'],
        ],
        'P': [
            ['Permian Time Scale 2012 (Shen S.Z. et al., JPG)', 'https://stratigraphy.org/ICSchart/PermianTimeScaleHigh2012.jpg'],
            ['ICS correlation tables portal', 'https://stratigraphy.org/correlations'],
        ],
    }
    out = {}
    period_codes = sorted(u['code'] for u in units_26 if u['rank'] == 'Period')
    assert set(period_codes) == set(SUBCOM_ANCHOR_BY_CODE.keys()), (period_codes, list(SUBCOM_ANCHOR_BY_CODE))
    for u in units_26:
        code = u['code']
        if code not in SUBCOM_ANCHOR_BY_CODE:
            continue
        aid = SUBCOM_ANCHOR_BY_CODE[code]
        anchor_url = 'https://stratigraphy.org/subcommissions#' + aid
        hp = homepages.get(aid, '')
        label = titles.get(aid) or ('Subcommission on ' + u['name'] + ' Stratigraphy')
        if aid == 'precryogenian':
            label = 'Subcommission on Precryogenian Stratigraphy'
        out[code] = {
            'subLabel': label + ' homepage',
            'subUrl': hp or anchor_url,
            'subPage': anchor_url,
            'precryo': aid == 'precryogenian',
            'corr': corr_special.get(code, [
                ['ICS correlation tables portal (Quaternary / Ordovician / Permian)', 'https://stratigraphy.org/correlations'],
            ]),
            'hasSpecificCorr': code in corr_special,
        }
    print('period links: %d Period units mapped to subcommissions' % len(out))
    return out


def main():
    units = {}
    codes_ref = None
    for ver in VERSIONS:
        path = os.path.join(ANALYSIS_DIR, 'ics_units_%s.csv' % ver)
        with open(path, encoding='utf-8', newline='') as f:
            rows = list(csv.DictReader(f))
        units[ver] = [build_unit(r) for r in rows]
        codes = sorted(u['code'] for u in units[ver])
        if codes_ref is None:
            codes_ref = codes
        elif codes != codes_ref:
            raise AssertionError('unit code sets differ for %s' % ver)
        for u in units[ver]:
            assert None not in (u['base'], u['top'], u['dur']), (ver, u['code'])
        print('[%s] %d units' % (ver, len(rows)))

    changes = []
    with open(os.path.join(DERIVED_DIR, 'ics_version_changes.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            field = r['field']
            assert field in KNOWN_FIELDS, field
            delta = None
            if r['delta'] != '':
                delta = float(r['delta'])
            changes.append([r['from_version'], r['to_version'], r['code'], field,
                            r['old_value'], r['new_value'], delta])
    print('changes rows:', len(changes))

    meta = {}
    with open(os.path.join(RAW_DIR, 'manifest.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            if r['file'] in SNAPSHOT_FILES.values():
                for ver, fn in SNAPSHOT_FILES.items():
                    if fn == r['file']:
                        meta[ver] = {
                            'file': fn,
                            'tag': r['first_tag'],
                            'modified': r['dcterms_modified'],
                            'commit': r['commit_date'],
                        }

    gssp = build_gssp(units[DEFAULT_VERSION])
    changelog = build_changelog(units, gssp)
    period_links = build_period_links(units[DEFAULT_VERSION])

    payload = {
        'built': datetime.date.today().isoformat(),
        'source': 'https://stratigraphy.org/chart/',
        'versions': VERSIONS,
        'default_version': DEFAULT_VERSION,
        'meta': meta,
        'units': units,
        'changes': changes,
        'gssp': gssp,
        'log': changelog,
        'periodLinks': period_links,
    }
    blob = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')

    with open(TEMPLATE, encoding='utf-8') as f:
        tpl = f.read()
    if tpl.count(PLACEHOLDER) != 1:
        raise AssertionError('template placeholder count = %d' % tpl.count(PLACEHOLDER))
    html = tpl.replace(PLACEHOLDER, blob)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)
    print('wrote %s (%.1f KB, data JSON %.1f KB)' % (
        os.path.relpath(OUT, ROOT).replace('\\', '/'), len(html.encode('utf-8')) / 1024, len(blob.encode('utf-8')) / 1024))


if __name__ == '__main__':
    main()
