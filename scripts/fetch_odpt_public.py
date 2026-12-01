#!/usr/bin/env python3
"""公共交通オープンデータセンター（ODPT）の、登録なしで取れて公開してよいフィードを data/raw/odpt/ に取る。

どれを取るかは scripts/odpt_feeds.json の "public": true の行だけ（出典もこの表に書く）。
都営バス（公共交通オープンデータ基本ライセンス）は、規約で再配布してよいか確かめるまで public にしない。

⚠️ api-public の zip は「?date=YYYYMMDD」を付けないと 404（2026-12-01 に Actions で踏んだ）。
   そこで ODPT の目録（ckan.odpt.org のデータセットのページ）から版の日付を全部拾い、
   きょう以前で一番新しい版を取る（きょう以前が無ければ一番古い版）。
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'raw', 'odpt')
UA = {'User-Agent': 'itsumono-busstop-builder/0.1'}


def get(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def versions(dataset, base_url):
    """データセットのページ→リソースのページをたどって、base_url?date=YYYYMMDD の日付を集める"""
    page = get(f'https://ckan.odpt.org/dataset/{dataset}').decode('utf-8', 'replace')
    res = sorted(set(re.findall(rf'/dataset/{re.escape(dataset)}/resource/([0-9a-f-]{{36}})', page)))
    dates = set()
    pat = re.compile(re.escape(base_url) + r'\?date=(\d{8})')
    for r in res:
        rp = html.unescape(get(f'https://ckan.odpt.org/dataset/{dataset}/resource/{r}').decode('utf-8', 'replace'))
        dates.update(pat.findall(rp))
    return sorted(dates)


def pick(dates, today):
    past = [d for d in dates if d <= today]
    return (past or dates)[-1] if dates else None


def main():
    os.makedirs(OUT, exist_ok=True)
    feeds = json.load(open(os.path.join(ROOT, 'scripts', 'odpt_feeds.json'), encoding='utf-8'))
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y%m%d')
    ok = 0
    for f in feeds:
        if not f.get('public'):
            print('出さない:', f['key'])
            continue
        ds = versions(f['ckan_dataset'], f['url'])
        d = pick(ds, today)
        if not d:
            print('版が見つからない:', f['key'])
            continue
        data = get(f'{f["url"]}?date={d}')
        if data[:2] != b'PK':
            print('zip ではない:', f['key'], d)
            continue
        with open(os.path.join(OUT, f['key'] + '.zip'), 'wb') as w:
            w.write(data)
        ok += 1
        print(f'取った: {f["key"]} 版 {d}（ある版 {", ".join(ds)}）{len(data)} バイト')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
