#!/usr/bin/env python3
"""組み立てたファイルを、アプリと同じ引き方で引いて確かめる。

使い方: python3 scripts/query.py <緯度> <経度> [--date 20261201] [--time 13:32] [--radius 300]
  近いバス停を出し、それぞれの「つぎのバス」を 3 本出す。
"""
import argparse
import datetime as dt
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'build')
TILE = 20


def dist_m(a, b, c, d):
    return math.hypot((c - a) * 111000, (d - b) * 111000 * math.cos(math.radians(a)))


def nearby(lat, lon, radius):
    ty, tx = int(lat * TILE), int(lon * TILE)
    found = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            p = os.path.join(OUT, 'tiles', f'{ty + dy}_{tx + dx}.json')
            if os.path.exists(p):
                for name, la, lo, ref, heads in json.load(open(p, encoding='utf-8')):
                    m = dist_m(lat, lon, la, lo)
                    if m <= radius:
                        found.append((m, name, ref, heads))
    return sorted(found)


def next_buses(doc, day, now_min, n=3):
    i = (day - dt.datetime.strptime(doc['base'], '%Y%m%d').date()).days
    out = []
    for ln in doc['lines']:
        ts = sorted({t for sv, times in ln['times'].items() if 0 <= i < doc['days'] and doc['services'][sv][i] == '1' for t in times})
        nxt = [t for t in ts if t >= now_min][:n]
        out.append((ln['route'], ln['headsign'], len(ts), nxt))
    return out


def hhmm(m):
    return f'{m // 60:02d}:{m % 60:02d}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('lat', type=float)
    ap.add_argument('lon', type=float)
    ap.add_argument('--date', default=dt.date.today().strftime('%Y%m%d'))
    ap.add_argument('--time', default=dt.datetime.now().strftime('%H:%M'))
    ap.add_argument('--radius', type=float, default=300)
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()
    globals()['OUT'] = a.out
    day = dt.datetime.strptime(a.date, '%Y%m%d').date()
    h, m = map(int, a.time.split(':'))
    hits = nearby(a.lat, a.lon, a.radius)
    if not hits:
        print('近くにバス停なし')
        return 1
    packs = {}
    for d, name, ref, _ in hits:
        tile, doc_id = ref.split(':', 1)
        if tile not in packs:
            packs[tile] = json.load(open(os.path.join(OUT, 'packs', tile + '.json'), encoding='utf-8'))
        doc = packs[tile][doc_id]
        print(f'{int(d):4d}m {name} [{ref}]')
        for route, hs, cnt, nxt in next_buses(doc, day, h * 60 + m):
            print(f'      {route} → {hs}：この日 {cnt} 本・つぎ {" ".join(hhmm(t) for t in nxt) or "なし"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
