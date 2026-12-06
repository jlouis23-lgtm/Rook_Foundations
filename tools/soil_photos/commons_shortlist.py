#!/usr/bin/env python3
"""Shortlist candidate Wikimedia Commons photos for the soil image register (run on a machine Commons does not block).
Standard library only. For each register ID it searches Commons (File namespace, bitmaps), keeps only files whose licence
is CC0, Public domain, CC BY or CC BY-SA (any version; NO NC/ND, no GFDL-only, no fair use), at least 800 px wide,
then downloads up to N candidates as 1280 px JPEG/PNG thumbnails and writes manifest.tsv + candidates.json.
These are CANDIDATES ONLY: identity and rights must still be signed off by a human.
Usage: python3 commons_shortlist.py queries.json OUTDIR [N=4]"""
import json, os, re, sys, time, hashlib, html, urllib.parse, urllib.request
from datetime import datetime, timezone

API = 'https://commons.wikimedia.org/w/api.php'
UA = 'FiniteGamesSoilShortlist/1.0 (educational image shortlisting; contact via repository owner)'
OK = re.compile(r'^(cc0|cc-zero|public domain|pd\b|pd-|cc by(-sa)? ?\d|cc-by(-sa)?-\d|cc by(-sa)?$|cc-by(-sa)?$)', re.I)
BAD = re.compile(r'\b(nc|nd)\b|-nc\b|-nd\b|non-?commercial|no ?deriv|gfdl only|fair use', re.I)


def get(params, tries=5):
    url = API + '?' + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            wait = 5 * (i + 1)
            print('  retry', i + 1, e, 'wait', wait); time.sleep(wait)
    return {}


def strip(t):
    return html.unescape(re.sub(r'<[^>]+>', '', t or '')).strip()


def search(q, limit=25):
    d = get({'action': 'query', 'format': 'json', 'generator': 'search', 'gsrnamespace': 6, 'gsrsearch': q + ' filetype:bitmap',
             'gsrlimit': limit, 'prop': 'imageinfo', 'iiprop': 'url|size|sha1|mime|extmetadata', 'iiurlwidth': 1280})
    pages = (d.get('query') or {}).get('pages') or {}
    return sorted(pages.values(), key=lambda p: p.get('index', 999))


def licence_ok(md):
    lic = (md.get('LicenseShortName') or {}).get('value', '')
    usage = (md.get('UsageTerms') or {}).get('value', '')
    nonfree = (md.get('NonFree') or {}).get('value', '')
    if nonfree and nonfree.lower() not in ('false', ''): return False, lic
    if BAD.search(lic) or BAD.search(usage): return False, lic
    return bool(OK.search(lic.strip())), lic


def main(qfile, out, n=4):
    Q = json.load(open(qfile)); os.makedirs(out, exist_ok=True)
    man = open(os.path.join(out, 'manifest.tsv'), 'w')
    cols = ['image_id', 'rank', 'query', 'file_title', 'file_page', 'licence', 'licence_url', 'attribution_required', 'artist', 'credit',
            'description', 'orig_width', 'orig_height', 'commons_sha1', 'local_file', 'local_sha256', 'retrieved_utc']
    man.write('\t'.join(cols) + '\n')
    allc = {}
    for iid, queries in Q.items():
        seen, cands = set(), []
        for q in queries:
            for p in search(q):
                t = p.get('title');
                if t in seen or not p.get('imageinfo'): continue
                seen.add(t); ii = p['imageinfo'][0]; md = ii.get('extmetadata') or {}
                ok, lic = licence_ok(md)
                if not ok or ii.get('width', 0) < 800 or ii.get('mime') not in ('image/jpeg', 'image/png'): continue
                cands.append({'query': q, 'title': t, 'page': ii.get('descriptionurl'), 'thumb': ii.get('thumburl'), 'licence': lic,
                              'licence_url': (md.get('LicenseUrl') or {}).get('value', ''),
                              'attribution_required': (md.get('AttributionRequired') or {}).get('value', ''),
                              'artist': strip((md.get('Artist') or {}).get('value')), 'credit': strip((md.get('Credit') or {}).get('value')),
                              'description': strip((md.get('ImageDescription') or {}).get('value'))[:300],
                              'w': ii.get('width'), 'h': ii.get('height'), 'sha1': ii.get('sha1')})
            time.sleep(1)
        allc[iid] = cands[:12]
        d = os.path.join(out, 'photos', iid); os.makedirs(d, exist_ok=True)
        got = 0
        for c in cands:
            if got >= n: break
            ext = '.png' if c['thumb'].lower().endswith('.png') else '.jpg'
            fn = os.path.join(d, f'{iid}_cand{got + 1}{ext}')
            try:
                req = urllib.request.Request(c['thumb'], headers={'User-Agent': UA})
                with urllib.request.urlopen(req, timeout=120) as r: data = r.read()
            except Exception as e:
                print('  download failed', c['title'], e); time.sleep(3); continue
            open(fn, 'wb').write(data); got += 1
            row = [iid, str(got), c['query'], c['title'], c['page'], c['licence'], c['licence_url'], c['attribution_required'], c['artist'], c['credit'],
                   c['description'], str(c['w']), str(c['h']), c['sha1'], os.path.relpath(fn, out), hashlib.sha256(data).hexdigest(),
                   datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')]
            man.write('\t'.join(x.replace('\t', ' ').replace('\n', ' ') for x in row) + '\n'); man.flush()
            time.sleep(1.5)
        print(iid, 'candidates', len(cands), 'downloaded', got, flush=True)
    json.dump(allc, open(os.path.join(out, 'candidates.json'), 'w'), indent=1, ensure_ascii=False)
    man.close()


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 4)
