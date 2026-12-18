#!/usr/bin/env python3
"""国土数値情報「バス停留所データ」（P11・2022 年度）を、アプリの格子（0.05 度）ごとの JSON に分けて置く。

アプリは、近くのバス停のうち「時刻表を出せないもの」を黒いピンで地図に出すのに使う（時刻表のあるものはアプリの側で除く）。
ライセンス＝オープンデータ（CC BY 4.0）。出典と加工したことを site/index.html とアプリの出典に書く。
最新が 2022 年度＝もう無いバス停も残っている（アプリには「場所は 2022 年の国の資料」と書き添える）。

出力：<出力先>/ksj/<格子>.json ＝ [[停留所名, 緯度, 経度, 事業者名], …]（緯度・経度は小数 5 桁≒1m）
国のサイトから取れなかったときは、何も書かずに 0 で終わる（時刻表の公開を止めない・アプリは黒いピンを出さないだけ）。

使い方: python3 scripts/build_ksj_stops.py --out _site [--cache data/ksj]
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict

URL = 'https://nlftp.mlit.go.jp/ksj/gml/data/P11/P11-22/P11-22_{:02d}_GML.zip'
TILE = 20  # build.py と同じ（1 度を何等分するか）
MIN_STOPS = 250000  # 2022 年度版は 278,515
NS = {'ksj': 'http://nlftp.mlit.go.jp/ksj/schemas/ksj-app', 'gml': 'http://schemas.opengis.net/gml/3.2.1'}
GID = '{http://schemas.opengis.net/gml/3.2.1}id'
HREF = '{http://www.w3.org/1999/xlink}href'


def tile_of(lat, lon):
    return f'{int(lat * TILE)}_{int(lon * TILE)}'


def fetch(pref, cache):
    path = os.path.join(cache, f'P11-22_{pref:02d}_GML.zip') if cache else None
    if path and os.path.exists(path) and os.path.getsize(path) > 0:
        return open(path, 'rb').read()
    for i in range(3):
        try:
            req = urllib.request.Request(URL.format(pref), headers={'User-Agent': 'itsumono-busstop-data (+https://nanana03.github.io/itsumono-busstop-data/)'})
            raw = urllib.request.urlopen(req, timeout=120).read()
            if path:
                os.makedirs(cache, exist_ok=True)
                open(path, 'wb').write(raw)
            time.sleep(1)  # 国のサイトに負担をかけない（1 秒おき）
            return raw
        except Exception as e:  # noqa: BLE001
            print(f'  {pref:02d} 取れない（{i + 1} 回目）: {e}', file=sys.stderr)
            time.sleep(5)
    return None


def stops_of(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.endswith('.xml') and 'META' not in n)
        root = ET.parse(io.BytesIO(z.read(name))).getroot()
    pts = {p.get(GID): tuple(map(float, p.find('gml:pos', NS).text.split())) for p in root.findall('gml:Point', NS)}
    for bs in root.findall('ksj:BusStop', NS):
        lat, lon = pts[bs.find('ksj:loc', NS).get(HREF).lstrip('#')]
        ops = '・'.join(dict.fromkeys((b.text or '').strip() for b in bs.findall('ksj:boc', NS) if (b.text or '').strip()))
        yield (bs.find('ksj:bsn', NS).text or '').strip(), round(lat, 5), round(lon, 5), ops


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--cache', default='')
    a = ap.parse_args()
    # 同じ名前・同じ場所の停留所が事業者ごとに別の行で入っている（王子五丁目＝東京都・東武・国際興業の 3 行）＝1 行にまとめる
    same = {}
    n = 0
    for pref in range(1, 48):
        raw = fetch(pref, a.cache)
        if raw is None:
            print(f'⚠️ 国土数値情報の {pref:02d} が取れない＝今回は黒いピンのデータを出さない', file=sys.stderr)
            return 0
        for name, lat, lon, ops in stops_of(raw):
            if not name:
                continue
            n += 1
            row = same.setdefault((name, lat, lon), [name, lat, lon, []])
            for o in ops.split('・'):
                if o and o not in row[3]:
                    row[3].append(o)
    if n < MIN_STOPS:
        print(f'⚠️ バス停が少ない {n} < {MIN_STOPS}＝今回は出さない', file=sys.stderr)
        return 0
    tiles = defaultdict(list)
    for name, lat, lon, ops in same.values():
        tiles[tile_of(lat, lon)].append([name, lat, lon, '・'.join(ops)])
    d = os.path.join(a.out, 'ksj')
    os.makedirs(d, exist_ok=True)
    for k, v in tiles.items():
        with open(os.path.join(d, k + '.json'), 'w', encoding='utf-8') as w:
            json.dump(v, w, ensure_ascii=False, separators=(',', ':'))
    print(f'国土数値情報のバス停 {n:,}（同じ場所・同じ名前をまとめて {len(same):,}）・格子 {len(tiles):,}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
