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
import hashlib
import io
import json
import math
import os
import re
import unicodedata
import sys
import zipfile
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, 'data', 'raw')
OUT = os.path.join(ROOT, 'data', 'build')
TILE = 20  # 1 度を何等分するか


def tile_of(lat, lon):
    return f'{int(lat * TILE)}_{int(lon * TILE)}'


# 系統名が「市 10番線 高齢者福祉センター伊敷～中央高校前～鴨池港」のような説明文のときは「市 10番線」だけにする。
# 鹿児島市営バス（2026-12-03 追加）が route_long_name と stop_headsign にこの形を入れている。
# 2026-12-03 の公開データ（761 フィード）でこの形に当たるものは 0 件＝ほかのフィードは変わらない。
ROUTE_DESC = re.compile(r'^(\S+\s+\S*(?:番線|系統))\s+\S*[～〜]')


def route_label(s):
    m = ROUTE_DESC.match(s or '')
    return m.group(1) if m else s


def safe(s):
    return re.sub(r'[^0-9A-Za-z_.-]', '_', s)[:80]


def short_names(ids):
    """元の番号 → ファイル名やキーに使える番号（safe）。
    safe にすると同じになる番号どうしにだけ、元の番号から作った印を付ける。
    2026-12-25：羽後交通（停留所の番号が「羽川入口」のような日本語）で全部「_」になって番号が重なり、
    後から書いた別のバス停の時刻表で上書きされていた。重ならない番号は変えない（登録したバス停の参照が切れるため）"""
    same = defaultdict(set)
    for x in ids:
        same[safe(x)].add(x)
    return {x: k if len(v) == 1 else f'{k[:71]}-{hashlib.md5(x.encode()).hexdigest()[:8]}' for k, v in same.items() for x in v}


def encode_polyline(pts):
    """Google の折れ線の書き方（精度 1e-5）。アプリの src/polyline.js が読む"""
    out, plat, plon = [], 0, 0
    for lat, lon in pts:
        ilat, ilon = round(lat * 1e5), round(lon * 1e5)
        for v in (ilat - plat, ilon - plon):
            v = ~(v << 1) if v < 0 else (v << 1)
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1f)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        plat, plon = ilat, ilon
    return ''.join(out)


def thin(pts, min_m=15):
    """15m 未満の点を間引く（最後の点は残す）"""
    if len(pts) < 3:
        return pts
    keep = [pts[0]]
    for q in pts[1:-1]:
        a = keep[-1]
        if math.hypot((q[0] - a[0]) * 111000, (q[1] - a[1]) * 111000 * math.cos(math.radians(a[0]))) >= min_m:
            keep.append(q)
    keep.append(pts[-1])
    return keep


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


def build_feed(path, key, meta, base, days, tiles, packs, out):
    z = zipfile.ZipFile(path)
    needed, pseudo = set(), {}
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
    routes = {r['route_id']: route_label((r.get('route_short_name') or r.get('route_long_name') or '').strip())
              for r in read_csv(z, 'routes.txt')}
    trips = {r['trip_id']: (routes.get(r.get('route_id'), ''), (r.get('trip_headsign') or '').strip(), r.get('service_id'),
                            (r.get('shape_id') or '').strip())
             for r in read_csv(z, 'trips.txt')}
    svc = active_days(z, base, days)
    used_svc = {k for k, v in svc.items() if '1' in v}

    rows = []  # (trip, seq, stop, minutes, stop_headsign)
    last = {}  # trip → (seq, stop)＝終点。終点かどうかは順番（seq）で見る（停留所で見ると、出発地に戻る循環便の出発まで落ちる）
    trip_stops = defaultdict(list)  # trip → [(seq, stop)]＝道の形が無いときの線（バス停を順に結ぶ）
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
        if sid in stops:
            trip_stops[tid].append((seq, sid))
        if m is None or sid not in stops:
            continue
        if (r.get('pickup_type') or '').strip() == '1':
            continue  # 乗れない停留所（降車専用）。終点・道の形の判定には上で使っている
        rows.append((tid, seq, sid, m, (r.get('stop_headsign') or '').strip()))

    # 便ごとの線の名前：道の形（shape_id）があればそれ、無ければ停留所の並びから作る（'q' で始まる）
    trip_shape = {}
    for tid, lst in trip_stops.items():
        sh = trips[tid][3]
        if not sh:
            seqids = tuple(x[1] for x in sorted(lst))
            sh = 'q' + hashlib.md5('|'.join(seqids).encode()).hexdigest()[:12]
            pseudo.setdefault(sh, seqids)
        trip_shape[tid] = sh

    # 1 周して出発地に戻る便（循環）は、行き先の名前が出発地と同じで「どこへ行くか」が分からない。
    # いちばん遠い停留所を「〜経由」として足す（2026-12-01 北区 Kバス：平日は JR王子駅→…→JR駒込駅→…→JR王子駅 の 1 周で
    # 行き先「JR王子駅」、土休日は JR駒込駅止まりで行き先「JR駒込駅」＝アプリで「JR駒込駅ゆきは土曜から」に見えた）
    loop_label = {}
    for tid, lst in trip_stops.items():
        srt = sorted(lst)
        seqids = [x[1] for x in srt]
        if len(seqids) < 3:
            continue
        a0, a1 = stops[seqids[0]], stops[seqids[-1]]
        if a0['name'] != a1['name'] and math.hypot((a0['lat'] - a1['lat']) * 111000, (a0['lon'] - a1['lon']) * 91000) > 300:
            continue  # 出発地に戻らない便
        fi = max(range(len(seqids)), key=lambda i: math.hypot((stops[seqids[i]]['lat'] - a0['lat']) * 111000, (stops[seqids[i]]['lon'] - a0['lon']) * 91000))
        if stops[seqids[fi]]['name'] != a0['name']:
            loop_label[tid] = (stops[seqids[fi]]['name'], srt[fi][0])  # （折り返しの停留所の名前, その順番）

    per_stop = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))  # stop → (line, headsign) → service → [min]
    shape_cnt = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))  # stop → line → shape → 便の数
    for tid, seq, sid, m, shs in rows:
        if last.get(tid, (None, None))[0] == seq:
            continue  # 終点では乗らない（循環便の出発地は終点と同じ停留所だが、順番が違うので残る）
        route, hs, service, _ = trips[tid]
        if shs and hs and ROUTE_DESC.match(shs) and unicodedata.normalize('NFKC', route_label(shs)) == unicodedata.normalize('NFKC', route):
            shs = ''  # 乗り場ごとの行き先に系統の説明文（「市 10番線 鴨池港～…～伊敷」）が入っている＝便の行き先を使う
        if not (shs or hs) and tid in last:
            hs = stops[last[tid][1]]['name']  # 行き先が書かれていない便は終点の名前
        # 折り返しより前で乗るときだけ「〜経由」（帰り道で乗る人には、もう通り過ぎた所なので付けない）
        if tid in loop_label and seq < loop_label[tid][1] and (shs or hs) and loop_label[tid][0] not in (shs or hs):
            if shs:
                shs = f'{loop_label[tid][0]}経由 {shs}'
            else:
                hs = f'{loop_label[tid][0]}経由 {hs}'
        per_stop[sid][(route, shs or hs)][service].append(m)
        if tid in trip_shape:
            shape_cnt[sid][(route, shs or hs)][trip_shape[tid]] += 1

    # 番号が重なるかは格子ごとに見る（参照は「格子:フィード/番号」）。便の無い停留所も入れて数える＝週ごとの便の増減で番号が変わらない
    by_tile = defaultdict(list)
    for sid, s in stops.items():
        by_tile[tile_of(s['lat'], s['lon'])].append(sid)
    stop_name = {}
    for ids in by_tile.values():
        stop_name.update(short_names(ids))
    shape_name = short_names(set(trip_shape.values()))

    n = 0
    for sid, lines in per_stop.items():
        s = stops[sid]
        used = sorted({sv for ln in lines.values() for sv in ln})
        doc = {
            'feed': safe(key), 'stop_id': sid, 'name': s['name'], 'lat': s['lat'], 'lon': s['lon'], 'platform': s['platform'],
            'base': base.strftime('%Y%m%d'), 'days': days,
            'services': {sv: svc[sv] for sv in used},
            'lines': [],
        }
        for (rt, hs), byv in sorted(lines.items()):
            ln = {'route': rt, 'headsign': hs, 'times': {sv: sorted(set(ts)) for sv, ts in byv.items()}}
            cnt = shape_cnt[sid][(rt, hs)]
            if cnt:
                best = max(cnt.items(), key=lambda kv: kv[1])[0]  # この乗り場・行き先で一番多い道の形
                needed.add(best)
                ln['shape'] = shape_name[best]  # shapes/<feed>/<shape>.txt の名前（ファイル名に使える字に置き換えたもの）
            doc['lines'].append(ln)
        t = tile_of(s['lat'], s['lon'])
        doc_id = f'{safe(key)}/{stop_name[sid]}'
        if doc_id in packs[t]:
            raise SystemExit(f'時刻表の番号が重なった（別のバス停の時刻表で上書きされる）: {t}:{doc_id}')
        packs[t][doc_id] = doc
        tiles[t].append([s['name'], round(s['lat'], 6), round(s['lon'], 6), f'{t}:{doc_id}',
                         sorted({hs for (_, hs) in lines})[:6]])
        n += 1

    # 道の形を書き出す：shapes/<feed>/<shape>.txt（折れ線の文字列）。アプリは乗り場に一番近い点から先だけを描く
    real = defaultdict(list)
    want = {x for x in needed if not x.startswith('q')}
    if want:
        for r in read_csv(z, 'shapes.txt'):
            sh = (r.get('shape_id') or '').strip()
            if sh in want:
                try:
                    real[sh].append((int(float(r['shape_pt_sequence'])), float(r['shape_pt_lat']), float(r['shape_pt_lon'])))
                except (KeyError, ValueError):
                    pass
    sdir = os.path.join(out, 'shapes', safe(key))
    os.makedirs(sdir, exist_ok=True)
    written = 0
    for sh in needed:
        if sh.startswith('q'):
            pts = [(stops[x]['lat'], stops[x]['lon']) for x in pseudo.get(sh, ()) if x in stops]
        else:
            pts = [(a, b) for _, a, b in sorted(real.get(sh, []))]
        if len(pts) < 2:
            continue
        with open(os.path.join(sdir, shape_name[sh] + '.txt'), 'w', encoding='ascii') as w:
            w.write(encode_polyline(thin(pts)))
        written += 1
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
    sl = os.path.join(a.raw, 'shimada', 'catalog.json')  # 嶋田先生の一覧から取ったフィードの出典（fetch_shimada_list.py）
    if os.path.exists(sl):
        meta.update({c['key']: c for c in json.load(open(sl, encoding='utf-8'))})
    ck = os.path.join(a.raw, 'ckan', 'catalog.json')  # 自治体の CKAN（BODIK など）から取ったフィードの出典（fetch_ckan_feeds.py）
    if os.path.exists(ck):
        meta.update({c['key']: c for c in json.load(open(ck, encoding='utf-8'))})
    pg = os.path.join(a.raw, 'page', 'catalog.json')  # バス協会・自治体のページから取ったフィードの出典（fetch_page_feeds.py）
    if os.path.exists(pg):
        meta.update({c['key']: c for c in json.load(open(pg, encoding='utf-8'))})
    hb = os.path.join(a.raw, 'hub', 'catalog.json')  # 公共交通データHUB（ジョルダン）から取ったフィードの出典（いつものバス停の scripts/hub/fetch_hub.py・公開の置き場には出さない）
    if os.path.exists(hb):
        meta.update({c['key']: c for c in json.load(open(hb, encoding='utf-8'))})
    odpt = os.path.join(ROOT, 'scripts', 'odpt_feeds.json')  # ODPT から取ったフィードの出典（手で書いた表）
    if os.path.exists(odpt):
        meta.update({c['key']: c for c in json.load(open(odpt, encoding='utf-8'))})
    tiles = defaultdict(list)
    packs = defaultdict(dict)
    feeds, fails = [], []
    for p in zips:
        key = os.path.splitext(os.path.basename(p))[0]
        try:
            n = build_feed(p, key, meta.get(key, {}), base, a.days, tiles, packs, a.out)
        except (zipfile.BadZipFile, KeyError, csv.Error) as e:
            fails.append((key, str(e)))
            continue
        m = meta.get(key, {})
        feeds.append({'key': safe(key), 'stops': n, 'organization': m.get('credit') or m.get('organization_name'), 'feed': m.get('feed_name'),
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
