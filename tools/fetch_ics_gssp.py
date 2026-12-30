#!/usr/bin/env python3
"""Fetch the ICS GSSP database (https://stratigraphy.org/gssps/) raw HTML.

Writes:
  data/raw/ics-gssp-db/gssps.html         index page (all 17 interval tables)
  data/raw/ics-gssp-db/pages/<slug>.html  one page per GSSP record (75 pages)
  data/raw/ics-gssp-db/manifest.csv       url, file, http status, bytes, sha256, fetched_at

Standard library only. Polite delay between requests.
"""
import csv
import datetime
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'raw', 'ics-gssp-db')
LIST_URL = 'https://stratigraphy.org/gssps/'
BASE = 'https://stratigraphy.org/gssps/'
UA = 'Mozilla/5.0 (compatible; ICS-chart-archive/1.0; research data snapshot)'
DELAY = 0.4
# 'dehps' is a project page (Deciphering Earth's History) linked from the index, not a boundary record.
SKIP_SLUGS = {'dehps'}


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def main():
    os.makedirs(os.path.join(OUT, 'pages'), exist_ok=True)
    rows = []

    status, body = fetch(LIST_URL)
    if status != 200:
        sys.exit('list page HTTP %d' % status)
    with open(os.path.join(OUT, 'gssps.html'), 'wb') as f:
        f.write(body)
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows.append([LIST_URL, 'gssps.html', status, len(body), sha256(body), now])
    print('gssps.html', len(body))

    html = body.decode('utf-8', 'replace')
    hrefs = re.findall(r'href="https://stratigraphy\.org/gssps/([a-z0-9-]+)"', html)
    slugs = sorted(set(hrefs) - SKIP_SLUGS)
    print('page slugs', len(slugs))
    fail = []
    for i, slug in enumerate(slugs):
        time.sleep(DELAY)
        url = BASE + slug
        status, body = fetch(url)
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        if status != 200 or not body:
            fail.append((slug, status))
            print('FAIL', slug, status)
        else:
            with open(os.path.join(OUT, 'pages', slug + '.html'), 'wb') as f:
                f.write(body)
        rows.append([url, 'pages/%s.html' % slug, status, len(body), sha256(body), now])
        if (i + 1) % 10 == 0:
            print('fetched', i + 1, '/', len(slugs))

    with open(os.path.join(OUT, 'manifest.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['url', 'file', 'http_status', 'bytes', 'sha256', 'fetched_at'])
        w.writerows(rows)
    print('manifest rows', len(rows), 'failures', fail)


if __name__ == '__main__':
    main()
