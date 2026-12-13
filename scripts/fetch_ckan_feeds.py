#!/usr/bin/env python3
"""自治体のオープンデータカタログ（CKAN・BODIK など）に置かれた GTFS を data/raw/ckan/ に取る。

なぜ：名古屋市営バス・鹿児島市営バスは、嶋田氏の一覧の URL が古い（期限切れ・404）ため入っていなかった
（2026-12-03 に全国の国土数値情報と突き合わせて分かった）。CKAN のデータセットを入口にすると、
改正のたびにファイル名が変わっても、いちばん新しい zip を拾える。

表＝scripts/ckan_feeds.json（手で書く）。取るたびに CKAN の license_title が表の license と同じかを確かめ、
変わっていたら取らない（ライセンスが変わったのに黙って出し続けないため）。
出典の一覧は data/raw/ckan/catalog.json（build.py がアプリの出典表示に使う）。
使い方: python3 scripts/fetch_ckan_feeds.py
"""
import datetime as dt
import io
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'raw', 'ckan')
UA = {'User-Agent': 'itsumono-busstop-builder/0.1'}


def get(url, timeout=120):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.read()
    except urllib.error.URLError as e:
        # 山口県オープンデータ（yamaguchi-opendata.jp）は TLS 1.2 の RSA 鍵交換（AES256-SHA256）しか受け付けず、
        # Python の既定の暗号の並びでは「insufficient security」で切られる（2026-12-14 実測・curl では読める）。
        # そのときだけ OpenSSL の DEFAULT の並びで 1 回やり直す（証明書の検証はそのまま）。
        if 'INSUFFICIENT_SECURITY' not in str(e):
            raise
        ctx = ssl.create_default_context()
        ctx.set_ciphers('DEFAULT')
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout, context=ctx) as r:
            return r.read()


def end_date(z):
    import csv
    ends = []
    for name, col in (('feed_info.txt', 'feed_end_date'), ('calendar.txt', 'end_date'), ('calendar_dates.txt', 'date')):
        names = [n for n in z.namelist() if n.split('/')[-1] == name]
        if not names:
            continue
        raw = z.read(names[0])
        text = None
        for enc in ('utf-8-sig', 'cp932'):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        for r in csv.DictReader(io.StringIO(text or '')):
            if name == 'calendar_dates.txt' and r.get('exception_type') != '1':
                continue
            if re.fullmatch(r'\d{8}', r.get(col) or ''):
                ends.append(r[col])
    return max(ends) if ends else None


def main():
    os.makedirs(OUT, exist_ok=True)
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y%m%d')
    table = json.load(open(os.path.join(ROOT, 'scripts', 'ckan_feeds.json'), encoding='utf-8'))
    cat, bad = [], 0
    for f in table:
        try:
            pkg = json.loads(get(f"{f['ckan']}/api/3/action/package_show?id={urllib.parse.quote(f['dataset'])}"))['result']
        except Exception as e:  # noqa: BLE001
            print(f"✗ {f['feed_name']}: カタログが読めない（{e}）"); bad += 1
            continue
        if pkg.get('license_title') != f['license']:
            print(f"✗ {f['feed_name']}: ライセンスが表と違う（{pkg.get('license_title')}）＝取らない"); bad += 1
            continue
        zips = [r for r in pkg.get('resources', []) if (r.get('url') or '').lower().endswith('.zip')]
        zips.sort(key=lambda r: r.get('last_modified') or r.get('created') or '', reverse=True)
        got = None
        for r in zips:
            try:
                data = get(r['url'])
                z = zipfile.ZipFile(io.BytesIO(data))
            except Exception:  # noqa: BLE001
                continue
            e = end_date(z)
            if e and e < today:
                continue
            got = (r, data, e)
            break
        if not got:
            print(f"✗ {f['feed_name']}: 使える zip が無い（{len(zips)} 本・期限切れか壊れている）"); bad += 1
            continue
        r, data, e = got
        with open(os.path.join(OUT, f['key'] + '.zip'), 'wb') as w:
            w.write(data)
        cat.append({'key': f['key'], 'organization_name': f['organization_name'], 'feed_name': f['feed_name'],
                    'feed_license_id': f['feed_license_id'], 'feed_license_url': f['feed_license_url'],
                    'source': f['source'], 'url': r['url'], 'file_to_date': e})
        print(f"✓ {f['feed_name']}: {r.get('name')}（{len(data):,} バイト・{e} まで）")
    with open(os.path.join(OUT, 'catalog.json'), 'w', encoding='utf-8') as w:
        json.dump(cat, w, ensure_ascii=False, indent=1)
    print(f'取った {len(cat)}・取れない {bad}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
