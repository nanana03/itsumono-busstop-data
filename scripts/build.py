#!/usr/bin/env python3
"""GTFS のフィードを読んで、アプリが取るファイルに組み立てる。

出力（--out・既定 data/build/）:
- tiles/<ty>_<tx>.json … その格子にあるバス停の目録 [名前, 緯度, 経度, "格子:時刻表のid", 行き先…]。格子＝緯度 1/20 度×経度 1/20 度（約 5.5km×4.5km）
- packs/<ty>_<tx>.json … その格子のバス停の時刻表をまとめたもの {時刻表のid: 時刻表}（全国で gzip 約 11MB・ファイル約 7,200）
  1 つの時刻表＝1 つのバス停。行き先ごとの発車時刻（分）を service_id ごとに持ち、
  先 DAYS 日の「その日に動く service_id」をビット列で持つ＝端末にしまえば電波なしで何日先でも引ける
- feeds.json … 出典（事業者・フィード名・ライセンス）＝アプリの出典表示に使う

使い方: python3 scripts/build.py [--base 20261201] [--days 120] [--only <feedキーの一部>] <zip ...>
  zip を省くと data/raw/**/*.zip を全部読む。
"""
import argparse
import csv
import datetime as dt
import glob
import io
import json
import os
import re
import sys
import zipfile
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, 'data', 'raw')
OUT = os.path.join(ROOT, 'data', 'build')
TILE = 20  # 1 度を何等分するか


def tile_of(lat, lon):
    return f'{int(lat * TILE)}_{int(lon * TILE)}'


def safe(s):
    return re.sub(r'[^0-9A-Za-z_.-]', '_', s)[:80]


def read_csv(z, name):
    try:
        raw = z.read(name)
    except KeyError:
        names = [n for n in z.namelist() if n.endswith('/' + name)]
        if not names:
            return []
        raw = z.read(names[0])
    for enc in ('utf-8-sig', 'cp932'):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode('utf-8', 'replace')
    return csv.DictReader(io.StringIO(text))


def to_min(t):
    try:
        h, m, *_ = t.strip().split(':')
        return int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None


def active_days(z, base, days):
    """service_id → 先 days 日のうち動く日（'1'/'0' の列）"""
    dates = [base + dt.timedelta(d) for d in range(days)]
    wk = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
    on = defaultdict(lambda: [False] * days)
    for r in read_csv(z, 'calendar.txt'):
        sid = r.get('service_id')
        try:
            s, e = dt.datetime.strptime(r['start_date'], '%Y%m%d').date(), dt.datetime.strptime(r['end_date'], '%Y%m%d').date()
        except (KeyError, ValueError):
            continue
        for i, d in enumerate(dates):
            if s <= d <= e and r.get(wk[d.weekday()]) == '1':
                on[sid][i] = True
    for r in read_csv(z, 'calendar_dates.txt'):
        try:
            d = dt.datetime.strptime(r['date'], '%Y%m%d').date()
        except (KeyError, ValueError):
            continue
        i = (d - base).days
        if 0 <= i < days:
            on[r['service_id']][i] = r.get('exception_type') == '1'
    return {k: ''.join('1' if x else '0' for x in v) for k, v in on.items()}


def build_feed(path, key, meta, base, days, tiles, packs):
    z = zipfile.ZipFile(path)
    stops = {}
    for r in read_csv(z, 'stops.txt'):
        if r.get('location_type', '0') not in ('', '0'):
            continue
        try:
            lat, lon = float(r['stop_lat']), float(r['stop_lon'])
        except (KeyError, ValueError):
            continue
        stops[r['stop_id']] = {'name': (r.get('stop_name') or '').strip(), 'lat': lat, 'lon': lon,
                               'platform': (r.get('platform_code') or '').strip()}
    routes = {r['route_id']: (r.get('route_short_name') or r.get('route_long_name') or '').strip()
              for r in read_csv(z, 'routes.txt')}
    trips = {r['trip_id']: (routes.get(r.get('route_id'), ''), (r.get('trip_headsign') or '').strip(), r.get('service_id'))
             for r in read_csv(z, 'trips.txt')}
    svc = active_days(z, base, days)
    used_svc = {k for k, v in svc.items() if '1' in v}

    rows = []  # (trip, seq, stop, minutes, stop_headsign)
    last = {}  # trip → (seq, stop)
    for r in read_csv(z, 'stop_times.txt'):
        tid = r.get('trip_id')
        if tid not in trips or trips[tid][2] not in used_svc:
            continue
        try:
            seq = int(r.get('stop_sequence') or 0)
        except ValueError:
            seq = 0
        m = to_min(r.get('departure_time') or r.get('arrival_time'))
        sid = r.get('stop_id')
        if sid in stops and (tid not in last or seq > last[tid][0]):
            last[tid] = (seq, sid)
        if m is None or sid not in stops:
            continue
        rows.append((tid, seq, sid, m, (r.get('stop_headsign') or '').strip()))

    per_stop = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))  # stop → (line, headsign) → service → [min]
    for tid, seq, sid, m, shs in rows:
        if last.get(tid, (None, None))[1] == sid:
            continue  # 終点では乗らない
        route, hs, service = trips[tid]
        if not (shs or hs) and tid in last:
            hs = stops[last[tid][1]]['name']  # 行き先が書かれていない便は終点の名前
        per_stop[sid][(route, shs or hs)][service].append(m)

    n = 0
    for sid, lines in per_stop.items():
        s = stops[sid]
        used = sorted({sv for ln in lines.values() for sv in ln})
        doc = {
            'feed': safe(key), 'stop_id': sid, 'name': s['name'], 'lat': s['lat'], 'lon': s['lon'], 'platform': s['platform'],
            'base': base.strftime('%Y%m%d'), 'days': days,
            'services': {sv: svc[sv] for sv in used},
            'lines': [{'route': rt, 'headsign': hs, 'times': {sv: sorted(set(ts)) for sv, ts in byv.items()}}
                      for (rt, hs), byv in sorted(lines.items())],
        }
        t = tile_of(s['lat'], s['lon'])
        doc_id = f'{safe(key)}/{safe(sid)}'
        packs[t][doc_id] = doc
        tiles[t].append([s['name'], round(s['lat'], 6), round(s['lon'], 6), f'{t}:{doc_id}',
                         sorted({hs for (_, hs) in lines})[:6]])
        n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=dt.date.today().strftime('%Y%m%d'))
    ap.add_argument('--days', type=int, default=120)
    ap.add_argument('--only')
    ap.add_argument('--raw', default=RAW, help='元データ（zip と catalog.json）の場所')
    ap.add_argument('--out', default=OUT, help='出力先')
    ap.add_argument('zips', nargs='*')
    a = ap.parse_args()
    base = dt.datetime.strptime(a.base, '%Y%m%d').date()
    zips = a.zips or sorted(glob.glob(os.path.join(a.raw, '**', '*.zip'), recursive=True))
    if a.only:
        zips = [z for z in zips if a.only in z]
    meta = {}
    cat = os.path.join(a.raw, 'gtfsdatajp', 'catalog.json')
    if os.path.exists(cat):
        meta = {c['key']: c for c in json.load(open(cat, encoding='utf-8'))}
    odpt = os.path.join(ROOT, 'scripts', 'odpt_feeds.json')  # ODPT から取ったフィードの出典（手で書いた表）
    if os.path.exists(odpt):
        meta.update({c['key']: c for c in json.load(open(odpt, encoding='utf-8'))})
    tiles = defaultdict(list)
    packs = defaultdict(dict)
    feeds, fails = [], []
    for p in zips:
        key = os.path.splitext(os.path.basename(p))[0]
        try:
            n = build_feed(p, key, meta.get(key, {}), base, a.days, tiles, packs)
        except (zipfile.BadZipFile, KeyError, csv.Error) as e:
            fails.append((key, str(e)))
            continue
        m = meta.get(key, {})
        feeds.append({'key': safe(key), 'stops': n, 'organization': m.get('organization_name'), 'feed': m.get('feed_name'),
                      'license': m.get('feed_license_id'), 'license_url': m.get('feed_license_url'),
                      'from': m.get('file_from_date'), 'to': m.get('file_to_date')})
    for sub, data in (('tiles', tiles), ('packs', packs)):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
        for k, v in data.items():
            with open(os.path.join(a.out, sub, k + '.json'), 'w', encoding='utf-8') as w:
                json.dump(v, w, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(a.out, 'feeds.json'), 'w', encoding='utf-8') as w:
        json.dump(feeds, w, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, 'version.json'), 'w', encoding='utf-8') as w:
        json.dump({'base': a.base, 'days': a.days, 'built_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                   'feeds': len(feeds), 'stops': sum(f['stops'] for f in feeds)}, w, ensure_ascii=False)
    print(f'フィード {len(feeds)}（失敗 {len(fails)}）・バス停 {sum(f["stops"] for f in feeds)}・格子 {len(tiles)}')
    for k, e in fails[:20]:
        print('  失敗', k, e)
    return 0 if feeds else 1


if __name__ == '__main__':
    sys.exit(main())
