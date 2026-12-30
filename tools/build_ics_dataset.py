#!/usr/bin/env python3
"""Build tidy unit tables and version-change tables from the archived ICS chart TTL snapshots.

Inputs : data/raw/ics-chart-ttl/<snapshot>.ttl  (Turtle, see data/README.md)
Outputs: data/analysis/ics_units_<version>.csv
         data/derived/ics_version_changes.csv

Run: py -3 tools/build_ics_dataset.py
"""
import csv
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, 'data', 'raw', 'ics-chart-ttl')
ANALYSIS_DIR = os.path.join(ROOT, 'data', 'analysis')
DERIVED_DIR = os.path.join(ROOT, 'data', 'derived')

VERSIONS = [
    ('2023-09', '2023-09__v2023-09.ttl'),
    ('2024-12', '2024-12__v0.0.29.ttl'),
    ('2026-06', '2026-06__v2026-06.10.ttl'),
]

RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
SKOS_CONCEPT = 'http://www.w3.org/2004/02/skos/core#Concept'

TOKEN_DELIMS = set(' \t\r\n;,[]()')
NUM_RE = re.compile(r'[+-]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][+-]?\d+)?')


class Turtle:
    """Minimal Turtle reader covering the subset used by the ICS chart files."""

    def __init__(self, text):
        self.s = text
        self.n = len(text)
        self.i = 0
        self.prefixes = {}
        self.triples = {}

    def parse(self):
        s = self.s
        while True:
            self._skip_ws()
            if self.i >= self.n:
                break
            if s.startswith('@prefix', self.i) or s[self.i:self.i + 6].lower() == 'prefix':
                self._parse_prefix()
                continue
            subj = self._read_resource()
            po = self.triples.setdefault(subj, {})
            self._read_po(po)
            self._skip_ws()
            if self.i < self.n and s[self.i] == '.':
                self.i += 1
            else:
                raise ValueError('expected "." at %d: %r' % (self.i, s[self.i:self.i + 60]))
        return self.triples

    def _skip_ws(self):
        s = self.s
        while self.i < self.n:
            c = s[self.i]
            if c in ' \t\r\n':
                self.i += 1
            elif c == '#':
                while self.i < self.n and s[self.i] != '\n':
                    self.i += 1
            else:
                break

    def _parse_prefix(self):
        self.i += 7 if self.s[self.i] == '@' else 6
        self._skip_ws()
        j = self.s.index(':', self.i)
        name = self.s[self.i:j].strip()
        self.i = j + 1
        self._skip_ws()
        assert self.s[self.i] == '<'
        k = self.s.index('>', self.i)
        self.prefixes[name] = self.s[self.i + 1:k]
        self.i = k + 1
        self._skip_ws()
        if self.i < self.n and self.s[self.i] == '.':
            self.i += 1

    def _read_token(self):
        s = self.s
        j = self.i
        while j < self.n and s[j] not in TOKEN_DELIMS and s[j] != '.':
            j += 1
        tok = s[self.i:j]
        self.i = j
        return tok

    def _expand(self, tok):
        pre, sep, local = tok.partition(':')
        if not sep or pre not in self.prefixes:
            raise ValueError('unknown prefix: %r at %d' % (tok, self.i))
        return self.prefixes[pre] + local

    def _read_resource(self):
        self._skip_ws()
        s = self.s
        if s[self.i] == '<':
            k = s.index('>', self.i)
            iri = s[self.i + 1:k]
            self.i = k + 1
            return iri
        return self._expand(self._read_token())

    def _read_po(self, po):
        s = self.s
        while True:
            self._skip_ws()
            if self.i >= self.n or s[self.i] in '.]':
                break
            if s[self.i] == 'a' and (self.i + 1 >= self.n or s[self.i + 1] in TOKEN_DELIMS):
                self.i += 1
                pred = RDF_TYPE
            else:
                pred = self._read_resource()
            while True:
                obj = self._read_object()
                po.setdefault(pred, []).append(obj)
                self._skip_ws()
                if self.i < self.n and s[self.i] == ',':
                    self.i += 1
                    continue
                break
            self._skip_ws()
            if self.i < self.n and s[self.i] == ';':
                self.i += 1
                continue
            break

    def _read_object(self):
        self._skip_ws()
        s = self.s
        c = s[self.i]
        if c == '[':
            self.i += 1
            d = {}
            self._read_po(d)
            self._skip_ws()
            assert s[self.i] == ']', s[self.i:self.i + 40]
            self.i += 1
            return ('bnode', d)
        if c == '(':
            self.i += 1
            items = []
            while True:
                self._skip_ws()
                if s[self.i] == ')':
                    self.i += 1
                    break
                items.append(self._read_object())
            return ('list', items)
        if c == '<':
            k = s.index('>', self.i)
            iri = s[self.i + 1:k]
            self.i = k + 1
            return ('iri', iri)
        if c == '"':
            return self._read_literal()
        if c in '+-.0123456789':
            m = NUM_RE.match(s, self.i)
            if m:
                self.i = m.end()
                return ('num', float(m.group(0)))
        for kw, val in (('true', True), ('false', False)):
            if s.startswith(kw, self.i) and (self.i + len(kw) >= self.n or s[self.i + len(kw)] in TOKEN_DELIMS):
                self.i += len(kw)
                return ('bool', val)
        return ('iri', self._expand(self._read_token()))

    def _read_literal(self):
        s = self.s
        if s.startswith('"""', self.i):
            k = s.index('"""', self.i + 3)
            val = s[self.i + 3:k]
            self.i = k + 3
        else:
            j = self.i + 1
            while True:
                if s[j] == '\\':
                    j += 2
                    continue
                if s[j] == '"':
                    break
                j += 1
            val = s[self.i + 1:j]
            self.i = j + 1
        if '\\' in val:
            val = re.sub(r'\\(.)', lambda m: {'n': '\n', 't': '\t', 'r': '\r', '"': '"', '\\': '\\'}.get(m.group(1), m.group(1)), val)
        lang = None
        dtype = None
        if self.i < self.n and s[self.i] == '@':
            m = re.match(r'@[A-Za-z0-9-]+', s[self.i:])
            lang = m.group(0)[1:]
            self.i += len(m.group(0))
        elif s.startswith('^^', self.i):
            self.i += 2
            if s[self.i] == '<':
                k = s.index('>', self.i)
                dtype = s[self.i + 1:k]
                self.i = k + 1
            else:
                dtype = self._expand(self._read_token())
        return ('lit', val, lang, dtype)


def local(iri):
    return re.split(r'[#/]', iri)[-1]


def camel_to_label(x):
    x = re.sub(r'(?<=[a-z])(?=[A-Z0-9])', ' ', x)
    return x.strip()


def lit_en(objs):
    for o in objs:
        if o[0] == 'lit' and o[2] == 'en':
            return o[1]
    return ''


def lit_text(objs):
    """@en literal if present, else the first language-less literal (e.g. skos:changeNote)."""
    en = lit_en(objs)
    if en:
        return en
    for o in objs:
        if o[0] == 'lit' and o[2] is None:
            return o[1]
    return ''


def bnode_boundary(objs):
    for o in objs:
        if o[0] == 'bnode':
            bd = {}
            for p, oo in o[1].items():
                bd.setdefault(local(p), []).extend(oo)
            mya = ''
            err = ''
            uncertain = False
            for v in bd.get('inMYA', []):
                if v[0] == 'num':
                    mya = v[1]
            for v in bd.get('marginOfError', []):
                if v[0] == 'num':
                    err = v[1]
            for v in bd.get('note', []):
                if v[0] == 'lit' and 'uncertain' in v[1]:
                    uncertain = True
            return mya, err, uncertain
    return '', '', False


def fmt(v):
    return '' if v == '' else ('%g' % v)


def build_units(graph, ver):
    raw = {}
    for subj, po in graph.items():
        types = [o[1] for o in po.get(RDF_TYPE, []) if o[0] == 'iri']
        if SKOS_CONCEPT not in types:
            continue
        d = {}
        for pred, objs in po.items():
            d.setdefault(local(pred), []).extend(objs)
        if 'rank' not in d:
            continue
        raw[subj] = d

    iri_code = {}
    for subj, d in raw.items():
        iri_code[subj] = d['notation'][0][1]

    gssp_supported = any('ratifiedGSSP' in d for d in raw.values())
    gssa_supported = any('ratifiedGSSA' in d for d in raw.values())

    def flag(d, key, supported):
        if key in d:
            return 'TRUE' if any(o[0] == 'bool' and o[1] for o in d[key]) else 'FALSE'
        return 'FALSE' if supported else 'NA'

    rows = []
    for subj, d in raw.items():
        code = d['notation'][0][1]
        rank = local(d['rank'][0][1])
        name = lit_en(d.get('prefLabel', []))
        src = 'prefLabel@en'
        if not name:
            name = camel_to_label(local(subj))
            src = 'iri-fallback'
        base, base_err, base_unc = bnode_boundary(d.get('hasBeginning', []))
        top, top_err, top_unc = bnode_boundary(d.get('hasEnd', []))
        color = ''
        for o in d.get('color', []):
            if o[0] == 'lit':
                color = o[1]
        parent = ''
        for o in d.get('broader', []):
            if o[0] == 'iri':
                parent = iri_code.get(o[1], '??' + local(o[1]))
        kids = [iri_code.get(o[1], '') for o in d.get('narrower', []) if o[0] == 'iri']
        order = ''
        for o in d.get('order', []):
            if o[0] == 'num':
                order = int(o[1])
        note = lit_text(d.get('changeNote', []))
        note = ' '.join(note.split())
        definition = ' '.join(lit_text(d.get('definition', [])).split())
        swapped = base != '' and top != '' and base < top
        duration = round(abs(base - top), 6) if base != '' and top != '' else ''
        rows.append({
            'code': code,
            'rank': rank,
            'name': name,
            'name_source': src,
            'parent_code': parent,
            'children_codes': ';'.join(k for k in kids if k),
            'base_ma': fmt(base),
            'base_err': fmt(base_err),
            'base_uncertain': 'TRUE' if base_unc else 'FALSE',
            'top_ma': fmt(top),
            'top_err': fmt(top_err),
            'top_uncertain': 'TRUE' if top_unc else 'FALSE',
            'duration_ma': fmt(duration),
            'boundary_swapped': 'TRUE' if swapped else 'FALSE',
            'color': color,
            'gssp': flag(d, 'ratifiedGSSP', gssp_supported),
            'gssa': flag(d, 'ratifiedGSSA', gssa_supported),
            'order': order,
            'change_note': note,
            'definition': definition,
        })

    codes = [r['code'] for r in rows]
    assert len(codes) == len(set(codes)), 'duplicate notation codes in %s' % ver
    # sanity: parents resolve, children symmetric
    by = {r['code']: r for r in rows}
    # some snapshots (2024-12) store bare "Early"/"Late" prefLabels on sub-units;
    # expand them with the parent name so every version displays a full unit name
    for r in rows:
        if r['name'] in ('Early', 'Middle', 'Late') and r['parent_code'] in by:
            r['name'] = r['name'] + ' ' + by[r['parent_code']]['name']
            r['name_source'] = 'prefLabel@en+parent'
    for r in rows:
        if r['parent_code'] and r['parent_code'] not in by:
            raise AssertionError('unresolved parent %s for %s' % (r['parent_code'], r['code']))
        for k in filter(None, r['children_codes'].split(';')):
            if k not in by:
                raise AssertionError('unresolved child %s of %s' % (k, r['code']))
    rows.sort(key=lambda r: (-float(r['base_ma'] or 0), float(r['top_ma'] or 0)))
    return rows, ortho_checks(rows)


def ortho_checks(rows):
    by = {r['code']: r for r in rows}
    info = {
        'n': len(rows),
        'fallback_names': [r['code'] for r in rows if r['name_source'] != 'prefLabel@en'],
        'roots': [r['code'] for r in rows if not r['parent_code']],
        'no_base': [r['code'] for r in rows if r['base_ma'] == ''],
        'no_color': [r['code'] for r in rows if not r['color']],
        'gssp': sum(r['gssp'] == 'TRUE' for r in rows),
        'gssa': sum(r['gssa'] == 'TRUE' for r in rows),
        'gssp_na': sum(r['gssp'] == 'NA' for r in rows),
        'with_base_err': sum(r['base_err'] != '' for r in rows),
        'with_top_err': sum(r['top_err'] != '' for r in rows),
        'base_uncertain': sum(r['base_uncertain'] == 'TRUE' for r in rows),
        'with_note': sum(bool(r['change_note']) for r in rows),
        'swapped': [r['code'] for r in rows if r['boundary_swapped'] == 'TRUE'],
        'with_definition': sum(bool(r['definition']) for r in rows),
        'ranks': sorted(set(r['rank'] for r in rows)),
    }
    # parent/child symmetry
    bad = []
    for r in rows:
        for k in filter(None, r['children_codes'].split(';')):
            if by[k]['parent_code'] != r['code']:
                bad.append((r['code'], k))
        if r['parent_code'] and r['code'] not in by[r['parent_code']]['children_codes'].split(';'):
            bad.append((r['parent_code'], r['code']))
    info['asym'] = bad
    return info


UNIT_COLS = ['code', 'rank', 'name', 'name_source', 'parent_code', 'children_codes',
             'base_ma', 'base_err', 'base_uncertain', 'top_ma', 'top_err', 'top_uncertain',
             'duration_ma', 'boundary_swapped', 'color', 'gssp', 'gssa', 'order', 'change_note', 'definition']

NUM_FIELDS = ['base_ma', 'base_err', 'top_ma', 'top_err']
STR_FIELDS = ['color', 'name', 'parent_code', 'rank']
FLAG_FIELDS = ['gssp', 'gssa']
FIELD_LABEL = {'parent_code': 'parent'}


def diff_pair(a, b, a_ver, b_ver):
    out = []
    ba = {r['code']: r for r in a}
    bb = {r['code']: r for r in b}
    for c in ba:
        if c not in bb:
            out.append((a_ver, b_ver, c, ba[c]['name'], 'removed', ba[c]['name'], '', ''))
    for c in bb:
        if c not in ba:
            out.append((a_ver, b_ver, c, bb[c]['name'], 'added', '', bb[c]['name'], ''))
    for c in sorted(set(ba) & set(bb)):
        ua, ub = ba[c], bb[c]
        nm = ub['name'] or ua['name']
        for f in NUM_FIELDS:
            va, vb = ua[f], ub[f]
            if va == '' or vb == '':
                continue
            xa, xb = float(va), float(vb)
            if abs(xa - xb) < 1e-9:
                continue
            out.append((a_ver, b_ver, c, nm, f, va, vb, fmt(round(xb - xa, 6))))
        for f in STR_FIELDS:
            va, vb = ua[f], ub[f]
            if va == vb:
                continue
            out.append((a_ver, b_ver, c, nm, FIELD_LABEL.get(f, f), va, vb, ''))
        for f in FLAG_FIELDS:
            va, vb = ua[f], ub[f]
            if va == 'NA' or vb == 'NA' or va == vb:
                continue
            out.append((a_ver, b_ver, c, nm, f, va, vb, ''))
    return out


def main():
    os.makedirs(ANALYSIS_DIR, exist_ok=True)
    os.makedirs(DERIVED_DIR, exist_ok=True)
    data = {}
    for ver, fname in VERSIONS:
        text = open(os.path.join(RAW_DIR, fname), encoding='utf-8').read()
        graph = Turtle(text).parse()
        rows, info = build_units(graph, ver)
        data[ver] = rows
        path = os.path.join(ANALYSIS_DIR, 'ics_units_%s.csv' % ver)
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=UNIT_COLS)
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print('[%s] %.1f KB ttl -> %d units -> %s' % (ver, len(text) / 1024, len(rows), os.path.basename(path)))
        print('   ranks:', info['ranks'])
        print('   roots:', info['roots'], '| asym:', info['asym'])
        print('   fallback names (%d): %s' % (len(info['fallback_names']), info['fallback_names']))
        print('   gssp=%d gssa=%d gssp_NA=%d | base_err=%d top_err=%d | base_uncertain=%d | notes=%d | no_base=%d no_color=%d' % (
            info['gssp'], info['gssa'], info['gssp_na'], info['with_base_err'], info['with_top_err'],
            info['base_uncertain'], info['with_note'], len(info['no_base']), len(info['no_color'])))
        print('   swapped boundaries: %s | with definition: %d' % (info['swapped'], info['with_definition']))
    versions = [v for v, _ in VERSIONS]
    changes = []
    for i in range(len(versions) - 1):
        a, b = versions[i], versions[i + 1]
        changes += diff_pair(data[a], data[b], a, b)
    changes += diff_pair(data[versions[0]], data[versions[-1]], versions[0], versions[-1])
    path = os.path.join(DERIVED_DIR, 'ics_version_changes.csv')
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['from_version', 'to_version', 'code', 'unit_name', 'field', 'old_value', 'new_value', 'delta'])
        for r in changes:
            w.writerow(r)
    print('changes rows:', len(changes), '->', os.path.basename(path))
    from collections import Counter
    c = Counter((r[0], r[1], r[4]) for r in changes)
    for k in sorted(c):
        print('   ', k, c[k])


if __name__ == '__main__':
    main()
