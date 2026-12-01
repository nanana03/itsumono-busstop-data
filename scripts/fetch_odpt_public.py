#!/usr/bin/env python3
"""公共交通オープンデータセンター（ODPT）の、登録なしで取れて公開してよいフィードを data/raw/odpt/ に取る。

どれを取るかは scripts/odpt_feeds.json の "public": true の行だけ（出典もこの表に書く）。
都営バス（公共交通オープンデータ基本ライセンス）は、規約で再配布してよいか確かめるまで public にしない。
"""
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'raw', 'odpt')


def main():
    os.makedirs(OUT, exist_ok=True)
    feeds = json.load(open(os.path.join(ROOT, 'scripts', 'odpt_feeds.json'), encoding='utf-8'))
    ok = 0
    for f in feeds:
        if not f.get('public'):
            print('出さない:', f['key'])
            continue
        req = urllib.request.Request(f['url'], headers={'User-Agent': 'itsumono-busstop-builder/0.1'})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        if data[:2] != b'PK':
            print('zip ではない:', f['key'])
            continue
        with open(os.path.join(OUT, f['key'] + '.zip'), 'wb') as w:
            w.write(data)
        ok += 1
        print('取った:', f['key'], len(data))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
