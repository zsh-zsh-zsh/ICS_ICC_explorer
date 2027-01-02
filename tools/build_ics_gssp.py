#!/usr/bin/env python3
"""Parse the archived ICS GSSP database HTML into tidy analysis tables.

Inputs (raw, fetched by tools/fetch_ics_gssp.py):
  data/raw/ics-gssp-db/gssps.html         index page with 17 interval tables (98 record rows)
  data/raw/ics-gssp-db/pages/<slug>.html  one page per GSSP record (75 pages)
  data/raw/ics-gssp-db/manifest.csv
  data/analysis/ics_units_2026-06.csv     chart units (mapping target)

Outputs:
  data/analysis/ics_gssp_records.csv      one row per GSSP database record (98 rows)
  data/analysis/ics_gssp_references.csv   long table of reference items (list links + page reference paragraphs)

Standard library only.
"""
import csv
import html
import os
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, 'data', 'raw', 'ics-gssp-db')
ANALYSIS = os.path.join(ROOT, 'data', 'analysis')
CHART_CSV = os.path.join(ANALYSIS, 'ics_units_2026-06.csv')
OUT_RECORDS = os.path.join(ANALYSIS, 'ics_gssp_records.csv')
OUT_REFS = os.path.join(ANALYSIS, 'ics_gssp_references.csv')
SITE = 'https://stratigraphy.org/gssps/'
# The index links the Holocene Epoch heading (not the Greenlandian row) to /gssps/holocene;
# that page defines the base of the Holocene = base of the Greenlandian Stage.
FALLBACK_PAGES = {'Greenlandian': 'holocene'}
# The index coordinate cell for Aeronian reads "-14.2119, 49.923" (west longitude in the Atlantic),
# whereas the GSSP ratified in 2024 at Hlasna Treban, Czech Republic lies at 14.2119 E, 49.923 N.
# coords_text keeps the verbatim cell; only numeric longitude/latitude columns are corrected here.
COORD_OVERRIDES = {'Aeronian': (14.2119, 49.923)}

RECORD_COLS = ['record_id', 'record_key', 'name', 'section', 'list_interval', 'unit_code', 'unit_name', 'unit_rank',
               'chart_base_ma', 'db_age_text', 'db_age_ma', 'db_age_pm', 'age_diff_ma', 'status', 'status_class',
               'location', 'coords_text', 'longitude', 'latitude', 'boundary_level', 'correlation_events',
               'list_ref_text', 'page_slug', 'page_url', 'page_title', 'age_derivation', 'n_list_refs', 'n_page_refs',
               'page_definition', 'page_location', 'primary_markers', 'secondary_markers', 'other_locations',
               'sedimentology', 'aux_sections', 'additional_comments', 'geochronology', 'page_correlation_events',
               'primary_tags', 'marker_tags',
               'page_definition_html', 'page_location_html', 'primary_markers_html', 'secondary_markers_html',
               'other_locations_html', 'sedimentology_html', 'aux_sections_html', 'additional_comments_html',
               'geochronology_html', 'page_correlation_events_html', 'age_derivation_html']
REF_COLS = ['record_id', 'record_key', 'source', 'seq', 'text', 'html', 'urls']

ALLOWED_TAGS = {'i', 'em', 'b', 'strong', 'sup', 'sub'}
MOJIBAKE_RE = re.compile(r'(?:[ÃÂÎ][\u0080-\u00bf])+')

# Canonical section keys mapped from GSSP page <h4> titles
SECTION_MAP = {
    'definition': 'definition',
    'location': 'location',
    'primary markers': 'primary',
    'secondary markers': 'secondary',
    'other locations around the world': 'other_loc',
    'sedimentology': 'sed',
    'auxiliary sections': 'aux',
    'additional comments': 'comments',
    'geochronology': 'geochron',
    'correlation events': 'page_events',
    'notes on derivation of age': 'age_note',
    'paleomagnetics': 'paleomag',
}

# <strong> label -> canonical marker filter tags (labels are free-form on the site)
LABEL_TAGS = {
    'ammonites': ['Ammonoids'], 'ammonoids': ['Ammonoids'], 'goniatites': ['Ammonoids'],
    'conodonts': ['Conodonts'], 'graptolites': ['Graptolites'], 'trilobites': ['Trilobites'],
    'foraminifera': ['Foraminifera'], 'planktonic foraminifera': ['Foraminifera'], 'benthic foraminifera': ['Foraminifera'],
    'nannofossils': ['Nannofossils'], 'nannoplankton': ['Nannofossils'],
    'foraminifera and nannoplankton': ['Foraminifera', 'Nannofossils'],
    'acritarchs': ['Acritarchs & palynomorphs'], 'chitinozoans': ['Acritarchs & palynomorphs'],
    'dinoflagellate cysts': ['Acritarchs & palynomorphs'],
    'brachiopods': ['Brachiopods'], 'fusulinoids': ['Foraminifera'], 'fusulinaceans': ['Foraminifera'],
    'trace fossils': ['Other fossils'], 'solitary corals': ['Other fossils'],
    'tentaculites': ['Other fossils'], 'bivalves': ['Other fossils'],
    'paleomagnetics': ['Magnetostratigraphy'], 'magnetostratigraphy': ['Magnetostratigraphy'],
    'radiometric dating': ['Radiometric dating'], 'radiomentric age': ['Radiometric dating'],
    'radioisotopic dating': ['Radiometric dating'],
    'carbon isotopes': ['Carbon isotopes'], 'stable carbon isotopes': ['Carbon isotopes'],
    'strontium isotopes': ['Strontium isotopes'],
    'oxygen isotopes': ['Oxygen & other isotopes'], 'stable isotopes': ['Oxygen & other isotopes'],
    'astrocyclostratigraphy': ['Cyclostratigraphy'],
}

# Keyword fallbacks so records without <strong> labels are still filterable (approximate, documented)
TAG_KEYWORDS = [
    ('Ammonoids', r'\bammonite|\bammonoid|\bgoniatite'),
    ('Conodonts', r'\bconodonts?\b'),
    ('Graptolites', r'\bgraptolite'),
    ('Trilobites', r'\btrilobite'),
    ('Foraminifera', r'\bforaminifer|\bfusulin'),
    ('Nannofossils', r'\bnannofossil|\bnannoplankton|\bcoccolith'),
    ('Acritarchs & palynomorphs', r'\bacritarch|\bchitinozo|\bdinocyst|\bdinoflagellate|\bpalynostrat'),
    ('Brachiopods', r'\bbrachiopod'),
    ('Magnetostratigraphy', r'magnetostratig|paleomagnet|magnetic polarity|polarity (reversal|zone|chron)|magnetozone'),
    ('Radiometric dating', r'radiometric|radioisotopic|u-pb|u–pb|ar-ar|40ar/39ar|\bzircon'),
    ('Carbon isotopes', r'carbon[ -]isotop|δ13c|δ¹³c'),
    ('Strontium isotopes', r'strontium[ -]isotop|87sr|⁸⁷sr'),
    ('Oxygen & other isotopes', r'oxygen[ -]isotop|δ18o|δ¹⁸o|stable isotop|sulfur[ -]isotop|sulphur[ -]isotop'),
    ('Cyclostratigraphy', r'cyclostratig|milankovitch|astronomical (tuning|time scale)'),
]


def fix_text(s):
    """Repair double-encoded UTF-8 runs on text nodes (never URLs) and drop soft hyphens."""
    def repl(m):
        try:
            return m.group(0).encode('latin-1').decode('utf-8')
        except UnicodeError:
            return m.group(0)
    s = MOJIBAKE_RE.sub(repl, s)
    return s.replace('\xad', '')


class Sanitizer(HTMLParser):
    """Whitelist inline tags; anchors resolved to absolute http(s) URLs. Produces HTML-safe markup + plain text + URLs."""

    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.out = []
        self.text = []
        self.urls = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == 'br':
            self.out.append('<br>')
            self.text.append(' ')
        elif tag == 'a':
            href = (dict(attrs).get('href') or '').strip()
            href = urljoin(self.base, href)
            if href.startswith('http://') or href.startswith('https://'):
                self.urls.append(href)
                self.out.append('<a href="%s" target="_blank" rel="noopener">' % html.escape(href, quote=True))
                self.stack.append('a')
            else:
                self.stack.append(None)
        elif tag in ALLOWED_TAGS:
            self.out.append('<%s>' % tag)
            self.stack.append(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == 'br':
            return
        if tag not in [t for t in self.stack if t is not None]:
            if tag == 'a' and None in self.stack:
                while self.stack:
                    top = self.stack.pop()
                    if top is None:
                        break
                    self.out.append('</%s>' % top)
            return
        while self.stack:
            top = self.stack.pop()
            if top is not None:
                self.out.append('</%s>' % top)
            if top == tag:
                break

    def handle_data(self, data):
        data = fix_text(data)
        self.text.append(data)
        self.out.append(html.escape(data, quote=False))

    def result(self):
        while self.stack:
            top = self.stack.pop()
            if top is not None:
                self.out.append('</%s>' % top)
        text = re.sub(r'\s+', ' ', ''.join(self.text)).strip()
        h = re.sub(r'\s+', ' ', ''.join(self.out)).strip()
        return {'h': h, 't': text, 'u': self.urls}


BLOCK_TAGS = {'p', 'ul', 'ol', 'li', 'table', 'tr', 'td'}


class BlockSanitizer(HTMLParser):
    """Whitelist block + inline markup for full GSSP page sections (paragraphs, lists, simple tables, links)."""

    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.out = []
        self.text = []
        self.urls = []
        self.stack = []  # opened tags ('__noop' for ignored <a> so its text stays inline)

    def _emit_close(self, t):
        if t != '__noop':
            self.out.append('</%s>' % t)
        if t in ('p', 'li', 'td', 'tr'):
            self.text.append(' ')

    def _pop_until(self, tag):
        """Close open tags from top down to (and including) nearest open `tag`; no-op if absent."""
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i] == tag:
                for _ in range(len(self.stack) - i):
                    self._emit_close(self.stack.pop())
                return True
        return False

    def _last_open(self, candidates):
        for t in reversed(self.stack):
            if t in candidates:
                return t
        return None

    def _open(self, tag, attrs=None):
        if tag in ('p', 'li', 'td'):
            # auto-close unclosed paragraph / list item / cell before opening a sibling
            target = {'p': ('p',), 'li': ('li', 'p'), 'td': ('td', 'p')}[tag]
            last = self._last_open(target + ('li', 'td', 'tr', 'ul', 'ol', 'table'))
            if tag == 'p' and last == 'p':
                self._pop_until('p')
            elif tag == 'li' and last in ('li', 'p') and ('li' in self.stack):
                self._pop_until(last)
            elif tag == 'td' and last in ('td', 'p'):
                self._pop_until(last)
        if tag == 'td':
            extra = ''
            for k, v in (attrs or []):
                if k == 'colspan' and (v or '').strip().isdigit():
                    extra = ' colspan="%d"' % int(v)
            self.out.append('<td%s>' % extra)
        else:
            self.out.append('<%s>' % tag)
        self.stack.append(tag)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == 'h5':
            tag = 'p'
        if tag == 'br':
            self.out.append('<br>')
            self.text.append(' ')
        elif tag == 'a':
            href = (dict(attrs).get('href') or '').strip()
            href = urljoin(self.base, href)
            if href.startswith('http://') or href.startswith('https://'):
                self.urls.append(href)
                self.out.append('<a href="%s" target="_blank" rel="noopener">' % html.escape(href, quote=True))
                self.stack.append('a')
            else:
                self.stack.append('__noop')
        elif tag in ALLOWED_TAGS:
            self._open(tag)
        elif tag == 'p':
            self._open('p')
        elif tag in ('ul', 'ol', 'table'):
            if self._last_open(('p', 'ul', 'ol', 'table', 'li', 'td', 'tr')) == 'p':
                self._pop_until('p')
            self._open(tag)
        elif tag == 'tr':
            self._pop_until('td')
            self._open('tr')
        elif tag == 'td':
            self._open('td', attrs)
        # ignored wrappers (div, span, figure, img, ...) are not pushed: inner content is still kept

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == 'h5':
            tag = 'p'
        if tag == 'br' or tag not in BLOCK_TAGS and tag not in ALLOWED_TAGS and tag != 'a':
            return
        self._pop_until(tag)

    def handle_data(self, data):
        data = fix_text(data)
        self.text.append(data)
        self.out.append(html.escape(data, quote=False))

    def result(self):
        for t in reversed(self.stack):
            self._emit_close(t)
        self.stack = []
        h = ''.join(self.out).strip()
        # drop empty paragraphs left by wrapper whitespace
        prev = None
        while prev != h:
            prev = h
            h = re.sub(r'<p>(?:\s|<br>)*</p>', '', h)
        text = re.sub(r'\s+', ' ', ''.join(self.text)).strip()
        return {'h': h, 't': text, 'u': self.urls}


def clean_block(fragment, base_url):
    # Maastrichtian page uses <th>...</td> for its 4 header cells; normalise to <td>
    fragment = re.sub(r'</?th\b[^>]*>', lambda m: '<td>' if m.group(0).startswith('<th') else '</td>', fragment)
    p = BlockSanitizer(base_url)
    p.feed(fragment)
    p.close()
    return p.result()


def strong_labels(fragment):
    return [plain(x) for x in re.findall(r'<strong[^>]*>(.*?)</strong>', fragment, re.S)]


def label_to_tags(label):
    key = re.sub(r'\s*:\s*$', '', label.strip().lower())
    key = re.sub(r'\s+', ' ', key)
    return LABEL_TAGS.get(key, [])


def keyword_tags(text):
    tl = text.lower()
    return [tag for tag, pat in TAG_KEYWORDS if re.search(pat, tl, re.I)]


def clean(fragment, base_url):
    p = Sanitizer(base_url)
    p.feed(fragment)
    p.close()
    return p.result()


def plain(fragment):
    s = re.sub(r'<[^>]+>', ' ', fragment)
    return re.sub(r'\s+', ' ', html.unescape(s)).strip()


def norm(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def parse_index():
    """Return list of record dicts from the index page tables."""
    path = os.path.join(RAW, 'gssps.html')
    s = open(path, encoding='utf-8', errors='replace').read()
    i = s.find('id="main-content"')
    body = s[i:s.find('</main>', i)] if i >= 0 else s
    # walk headings and tables in document order
    records = []
    section, interval = '', ''
    token = re.compile(r'<h3[^>]*>(.*?)</h3>|<h4[^>]*>(.*?)</h4>|<h5[^>]*>(.*?)</h5>|<table class="ages"([^>]*)>(.*?)</table>', re.S)
    for m in token.finditer(body):
        if m.group(1) is not None:
            t = plain(m.group(1))
            if 'GSSP Tables' in t or 'GSSAs' in t:
                section = t
        elif m.group(2) is not None:
            interval = plain(m.group(2))
        elif m.group(3) is not None:
            pass
        else:
            attrs, tb = m.group(4), m.group(5)
            dm = re.search(r'data-interval="([^"]+)"', attrs)
            t_interval = dm.group(1).rstrip('/').split('/')[-1] if dm else ''
            for rm in re.finditer(r'<tr([^>]*)>(.*?)</tr>', tb, re.S):
                ra, inner = rm.group(1), rm.group(2)
                if 'class="hierarchy"' in ra or 'class="headerRow"' in ra:
                    continue
                rdm = re.search(r'data-record="([^"]+)"', ra)
                if not rdm:
                    continue
                rid = html.unescape(rdm.group(1)).rstrip('/').split('/')[-1]
                cells = re.findall(r'<td[^>]*>(.*?)</td>', inner, re.S)
                cells = (cells + [''] * 8)[:8]
                links = []
                for href, label in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', inner, re.S):
                    links.append((urljoin(SITE, html.unescape(href)), plain(label)))
                page_link = None
                for u, _l in links:
                    pm = re.match(r'^https?://stratigraphy\.org/gssps/([a-z0-9-]+)/?$', u)
                    if pm and pm.group(1) != 'dehps':
                        page_link = pm.group(1)
                        break
                ref_links = []
                for href, label in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', cells[7], re.S):
                    ref_links.append([plain(label), urljoin(SITE, html.unescape(href))])
                records.append({
                    'record_id': rid,
                    'record_key': rid.split('#')[0],
                    'name': plain(cells[0]),
                    'section': 'GSSAs & SABS' if 'GSSA' in section else 'GSSPs',
                    'list_interval': interval,
                    'table_interval': t_interval,
                    'age_text': plain(cells[1]),
                    'location': plain(cells[2]),
                    'coords_text': plain(cells[3]),
                    'boundary_level': plain(cells[4]),
                    'correlation_events': plain(cells[5]),
                    'status': plain(cells[6]),
                    'list_ref_text': plain(cells[7]),
                    'list_refs': ref_links,
                    'page_slug': page_link,
                })
    return records


def parse_page(slug):
    path = os.path.join(RAW, 'pages', slug + '.html')
    if not os.path.exists(path):
        return None
    s = open(path, encoding='utf-8', errors='replace').read()
    m = re.search(r'<main[^>]*>(.*?)</main>', s, re.S)
    if not m:
        return None
    body = m.group(1)
    # known markup defect on the Toarcian page: <h4>Heading:</b>h4>
    body = re.sub(r'<h4>([^<]*?)</b>h4>', r'<h4>\1</h4>', body)
    h2 = re.search(r'<h2[^>]*>(.*?)</h2>', body, re.S)
    title = plain(h2.group(1)) if h2 else ''
    heads = list(re.finditer(r'<h4[^>]*>(.*?)</h4>', body, re.S))
    base_url = SITE + slug
    sections = {}
    raw_frags = {}
    refs = []
    for k, hm in enumerate(heads):
        heading = plain(hm.group(1)).rstrip(':').strip()
        start = hm.end()
        end = heads[k + 1].start() if k + 1 < len(heads) else len(body)
        frag = body[start:end]
        frag = re.sub(r'^\s*</div>\s*', '', frag)  # trailing wrapper close
        if heading == 'References':
            paras = re.findall(r'<p[^>]*>(.*?)</p>', frag, re.S)
            if not paras:
                paras = [re.sub(r'<[^>]+>', ' ', frag).strip()]
            for p in paras:
                r = clean(p, base_url)
                if r['t'] or r['u']:
                    refs.append(r)
        else:
            key = SECTION_MAP.get(heading.lower())
            r = clean_block(frag, base_url)
            raw_frags[key] = frag
            if key and r['t']:
                if key in sections:
                    sections[key]['h'] += r['h']
                    sections[key]['t'] += ' ' + r['t']
                else:
                    sections[key] = r
    # Paleomagnetics h4 on Artinskian/Sakmarian is a sub-block of Secondary Markers
    if 'paleomag' in sections:
        pm = sections.pop('paleomag')
        sec = sections.get('secondary', {'h': '', 't': ''})
        sections['secondary'] = {
            'h': (sec['h'] + '<p><strong>Paleomagnetics:</strong></p>' + pm['h']) if sec['h'] or pm['h'] else '',
            't': (sec['t'] + ' Paleomagnetics: ' + pm['t']).strip(),
        }
    primary_labels = strong_labels(raw_frags.get('primary', ''))
    secondary_labels = strong_labels(raw_frags.get('secondary', '')) + strong_labels(raw_frags.get('paleomag', ''))
    ptags, mtags = set(), set()
    for lab in primary_labels:
        ptags.update(label_to_tags(lab))
    for lab in secondary_labels:
        mtags.update(label_to_tags(lab))
    # keyword fallback over primary marker prose + secondary prose for tag coverage
    p_text = sections.get('primary', {}).get('t', '')
    s_text = sections.get('secondary', {}).get('t', '')
    ptags.update(keyword_tags(p_text))
    mtags |= ptags
    mtags.update(keyword_tags(s_text))
    tag_order = sorted({t for tags in LABEL_TAGS.values() for t in tags} | {t for t, _ in TAG_KEYWORDS})
    order_idx = {t: i for i, t in enumerate(tag_order)}
    return {
        'slug': slug, 'title': title,
        'age_note': sections.get('age_note', {}).get('t', ''),
        'age_note_html': sections.get('age_note', {}).get('h', ''),
        'sections': sections, 'refs': refs,
        'primary_tags': sorted(ptags, key=lambda t: order_idx.get(t, 99)),
        'marker_tags': sorted(mtags, key=lambda t: order_idx.get(t, 99)),
    }


# CSV plain field -> (HTML field, page section key)
SEC_COL_MAP = [
    ('page_definition', 'page_definition_html', 'definition'),
    ('page_location', 'page_location_html', 'location'),
    ('primary_markers', 'primary_markers_html', 'primary'),
    ('secondary_markers', 'secondary_markers_html', 'secondary'),
    ('other_locations', 'other_locations_html', 'other_loc'),
    ('sedimentology', 'sedimentology_html', 'sed'),
    ('aux_sections', 'aux_sections_html', 'aux'),
    ('additional_comments', 'additional_comments_html', 'comments'),
    ('geochronology', 'geochronology_html', 'geochron'),
    ('page_correlation_events', 'page_correlation_events_html', 'page_events'),
]


def main():
    recs = parse_index()
    for r in recs:
        if not r['page_slug'] and r['record_id'] in FALLBACK_PAGES:
            r['page_slug'] = FALLBACK_PAGES[r['record_id']]
    units = list(csv.DictReader(open(CHART_CSV, encoding='utf-8')))
    by_norm = {}
    for u in units:
        by_norm[norm(u['name'])] = u
        by_norm[norm(u['code'])] = u
    by_norm[norm('UpperPleistocene')] = by_norm.get(norm('Upper Pleistocene'))

    # page cache
    pages = {}
    for r in recs:
        slug = r['page_slug']
        if slug and slug not in pages:
            pages[slug] = parse_page(slug)
    # page owner = first record row (primary, without '#') pointing at the slug
    page_owner = {}
    for r in recs:
        slug = r['page_slug']
        if slug and ('#' not in r['record_id']) and slug not in page_owner:
            page_owner[slug] = r['record_id']

    ref_rows = []
    page_ref_count = {}
    for r in recs:
        r['unit'] = by_norm.get(norm(r['record_key']))
        pg = pages.get(r['page_slug']) if r['page_slug'] else None
        r['page'] = pg
        r['age_note'] = pg['age_note'] if pg else ''
        r['age_note_html'] = pg['age_note_html'] if pg else ''
        r['primary_tags'] = pg['primary_tags'] if pg else []
        r['marker_tags'] = pg['marker_tags'] if pg else []
        r['secs'] = pg['sections'] if pg else {}
        r['page_title'] = pg['title'] if pg else ''
        r['page_url'] = (SITE + r['page_slug']) if r['page_slug'] else ''
        # list reference links
        for k, (label, url) in enumerate(r['list_refs'], 1):
            ref_rows.append([r['record_id'], r['record_key'], 'list', k, label, '', url])
        # page reference paragraphs (attached to the page owner record only)
        n_page = 0
        if pg and page_owner.get(r['page_slug']) == r['record_id']:
            for k, ref in enumerate(pg['refs'], 1):
                ref_rows.append([r['record_id'], r['record_key'], 'page', k, ref['t'], ref['h'], ' ; '.join(ref['u'])])
                n_page = len(pg['refs'])
        page_ref_count[r['record_id']] = n_page

    out_records = []
    diffs = []
    coord_fail = []
    for r in recs:
        u = r['unit']
        age_text = r['age_text']
        am = re.match(r'^\s*([0-9]+(?:\.[0-9]+)?)', age_text)
        pm = re.search(r'±\s*([0-9]+(?:\.[0-9]+)?)', age_text)
        age_ma = float(am.group(1)) if am else ''
        age_pm = float(pm.group(1)) if pm else ''
        lon = lat = ''
        if r['coords_text']:
            parts = [p.strip() for p in r['coords_text'].split(',')]
            try:
                lon, lat = float(parts[0]), float(parts[1])
            except (ValueError, IndexError):
                coord_fail.append((r['record_id'], r['coords_text']))
        if r['record_id'] in COORD_OVERRIDES:
            lon, lat = COORD_OVERRIDES[r['record_id']]
        base = float(u['base_ma']) if u else ''
        diff = round(base - age_ma, 4) if (u and age_ma != '') else ''
        if diff not in ('', 0):
            diffs.append((r['record_id'], base, age_ma, diff))
        st = r['status'].strip()
        stl = st.lower()
        sclass = 'proposed' if stl == 'proposed' else ('ratified' if 'ratif' in stl else 'other')
        n_list = len(r['list_refs'])
        row_out = {
            'record_id': r['record_id'], 'record_key': r['record_key'], 'name': r['name'],
            'section': r['section'], 'list_interval': r['list_interval'],
            'unit_code': u['code'] if u else '', 'unit_name': u['name'] if u else '', 'unit_rank': u['rank'] if u else '',
            'chart_base_ma': u['base_ma'] if u else '', 'db_age_text': age_text,
            'db_age_ma': age_ma, 'db_age_pm': age_pm, 'age_diff_ma': diff,
            'status': st, 'status_class': sclass,
            'location': r['location'], 'coords_text': r['coords_text'], 'longitude': lon, 'latitude': lat,
            'boundary_level': r['boundary_level'], 'correlation_events': r['correlation_events'],
            'list_ref_text': r['list_ref_text'], 'page_slug': r['page_slug'] or '', 'page_url': r['page_url'],
            'page_title': r['page_title'], 'age_derivation': r['age_note'],
            'n_list_refs': n_list, 'n_page_refs': page_ref_count.get(r['record_id'], 0),
            'primary_tags': ';'.join(r['primary_tags']), 'marker_tags': ';'.join(r['marker_tags']),
            'age_derivation_html': r['age_note_html'],
        }
        for plain_col, html_col, sec_key in SEC_COL_MAP:
            s = r['secs'].get(sec_key, {})
            row_out[plain_col] = s.get('t', '')
            row_out[html_col] = s.get('h', '')
        out_records.append(row_out)

    with open(OUT_RECORDS, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=RECORD_COLS)
        w.writeheader()
        w.writerows(out_records)
    with open(OUT_REFS, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(REF_COLS)
        w.writerows(ref_rows)

    # ---- self checks ----
    unique = {r['record_key'] for r in out_records}
    unmapped = [r['record_id'] for r in out_records if not r['unit_code']]
    print('records', len(out_records), 'unique keys', len(unique), 'pages', sum(1 for p in pages.values() if p))
    print('unmapped records', unmapped)
    print('status classes', {c: sum(1 for r in out_records if r['status_class'] == c) for c in ('ratified', 'proposed', 'other')})
    print('change-note-like statuses', [(r['record_id'], r['status']) for r in out_records if r['status_class'] == 'other'])
    print('page age notes', sum(1 for r in out_records if r['age_derivation']), 'page refs total', sum(1 for x in ref_rows if x[2] == 'page'))
    print('list refs total', sum(1 for x in ref_rows if x[2] == 'list'), 'records without list links', sum(1 for r in out_records if r['n_list_refs'] == 0))
    print('age mismatches (chart base vs DB age):', diffs)
    print('coordinate parse failures:', coord_fail)
    print('records without page slug:', [r['record_id'] for r in out_records if not r['page_slug']])
    sec_counts = {p: sum(1 for r in out_records if r[p]) for p, _, _ in SEC_COL_MAP}
    print('non-empty page sections across 98 rows:', sec_counts)
    tagged = sum(1 for r in out_records if r['marker_tags'])
    mojibake_left = sum(len(MOJIBAKE_RE.findall(r['page_location'] + r['primary_markers'] + r['secondary_markers'])) for r in out_records)
    print('records with marker tags:', tagged, 'distinct tags:', sorted({t for r in out_records for t in r['marker_tags'].split(';') if t}))
    print('residual mojibake runs:', mojibake_left)
    assert '<script' not in ''.join(r['primary_markers_html'] for r in out_records).lower()
    print('wrote', os.path.relpath(OUT_RECORDS, ROOT), 'and', os.path.relpath(OUT_REFS, ROOT))


if __name__ == '__main__':
    main()
