#!/usr/bin/env python3
"""Assemble the single-file interactive explorer from the tidy CSV tables.

Inputs : data/analysis/ics_units_<version>.csv
         data/analysis/ics_gssp_records.csv + ics_gssp_references.csv   (GSSP database, 2026-06 mapping)
         data/derived/ics_version_changes.csv
         data/raw/ics-chart-ttl/manifest.csv   (snapshot metadata shown in the UI)
         data/raw/ics-gssp-db/manifest.csv     (GSSP fetch date)
         tools/ics_explorer_template.html
Output : docs/html/ics_explorer.html   (self-contained, no external assets)

Run: py -3 tools/build_ics_explorer.py
"""
import csv
import datetime
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANALYSIS_DIR = os.path.join(ROOT, 'data', 'analysis')
DERIVED_DIR = os.path.join(ROOT, 'data', 'derived')
RAW_DIR = os.path.join(ROOT, 'data', 'raw', 'ics-chart-ttl')
GSSP_RAW_DIR = os.path.join(ROOT, 'data', 'raw', 'ics-gssp-db')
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
            g = refs.setdefault(r['record_id'], {'list': [], 'page': []})
            if r['source'] == 'list':
                g['list'].append([r['text'], r['urls']])
            else:
                g['page'].append(r['html'])

    rec = {}
    with open(os.path.join(ANALYSIS_DIR, 'ics_gssp_records.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            if '#' in r['record_id']:   # secondary marker row (Chibanian SABS) shares the primary record's page
                continue
            code = r['unit_code']
            if not code:
                continue
            assert defc[code] == code, (r['record_id'], code, defc[code])
            assert code not in rec, ('duplicate GSSP record for boundary', code, r['record_id'])
            g = refs.get(r['record_id'], {'list': [], 'page': []})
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
                'coords': r['coords_text'],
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
            'markers': markers, 'rec': rec}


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

    payload = {
        'built': datetime.date.today().isoformat(),
        'source': 'https://stratigraphy.org/chart/',
        'versions': VERSIONS,
        'default_version': DEFAULT_VERSION,
        'meta': meta,
        'units': units,
        'changes': changes,
        'gssp': gssp,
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
