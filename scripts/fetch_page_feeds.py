#!/usr/bin/env python3
"""バス協会・自治体のウェブページに並んだ GTFS の zip から、いちばん新しい版を data/raw/page/ に取る。

なぜ：秋田県バス協会は改正のたびに日付入りの新しい zip（例 bus-shuhokubus20261101.zip）をページに足す。
嶋田氏の一覧は古い固定の名前のままで、秋北バスは壊れた zip、羽後交通は 404 になり、2 社とも入っていなかった
（2026-12-10 に分かった・秋田県のバス停の約 4 割）。ページを入口にすると、名前が変わっても新しい版を拾える。

表＝scripts/page_feeds.json（手で書く）。取るたびに、ページにライセンスの文（license_text）があるかを確かめ、
無ければそのページは取らない（ライセンスが変わったのに黙って出し続けないため）。
1 ページに別々のフィードが並ぶことがある（湯沢市＝乗合タクシーとこまちシャトル）＝ファイル名から日付を外した
「幹」でまとめ、幹ごとに 1 本選ぶ：壊れていない・期限内のうち、始まりが今日以前でいちばん新しいもの
（今日以前に始まるものが無ければ、いちばん早く始まるもの）。
既に取ってあるフィード（gtfs-data.jp・ODPT・CKAN）と停留所の位置が 8 割以上重なるものは取らない。
相手のサーバーを気づかい、取りに行くたびに間をあける（2026-12-10、続けて 80 回読んで 10 分ほど断られた）。

出典の一覧は data/raw/page/catalog.json（build.py がアプリの出典表示に使う）。
使い方: python3 scripts/fetch_page_feeds.py [--wait 2]
"""
import argparse
import datetime as dt
import glob
import html
import io
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_shimada_list import read, sig  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, 'data', 'raw')
OUT = os.path.join(RAW, 'page')
UA = {'User-Agent': 'itsumono-busstop-builder/0.1'}
SKIP_DIRS = ('shimada', 'page')  # 嶋田一覧はこのあとに取る＝重なりはあちらで落とす


def get(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def stem(url):
    """ファイル名から日付（6〜8 桁）を外した幹。bus-shuhokubus20261101.zip → bus-shuhokubus"""
    name = url.rsplit('/', 1)[-1]
    name = re.sub(r'\.zip$', '', name, flags=re.I)
    return re.sub(r'[_-]?\d{6,8}$', '', name)


def key_of(publisher_prefix, s):
    return publisher_prefix + re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')


def dates(z):
    """(始まり, 終わり)。feed_info を先に、無ければ calendar・calendar_dates から"""
    fi = read(z, 'feed_info.txt')
    starts = [r.get('feed_start_date', '') for r in fi]
    ends = [r.get('feed_end_date', '') for r in fi]
    if not any(re.fullmatch(r'\d{8}', s or '') for s in starts):
        starts = [r.get('start_date', '') for r in read(z, 'calendar.txt')]
    ends += [r.get('end_date', '') for r in read(z, 'calendar.txt')]
    adds = [r.get('date', '') for r in read(z, 'calendar_dates.txt') if r.get('exception_type') == '1']
    starts = [s for s in starts if re.fullmatch(r'\d{8}', s or '')]
    if not starts:  # 臨時の運行日は、ほかに始まりが無いときだけ使う（羽後交通の 2025-10-12 が始まりに見えた）
        starts = [s for s in adds if re.fullmatch(r'\d{8}', s or '')]
    ends = [e for e in ends + adds if re.fullmatch(r'\d{8}', e or '')]
    return (min(starts) if starts else None, max(ends) if ends else None)


def choose(cands, today):
    """cands＝[(url, start, end)]（壊れていないものだけ）。期限内のうち、始まりが今日以前でいちばん新しいもの。
    今日以前に始まるものが無ければ、いちばん早く始まるもの。どれも期限切れなら None"""
    live = [c for c in cands if not (c[2] and c[2] < today)]
    if not live:
        return None
    started = [c for c in live if not c[1] or c[1] <= today]
    if started:
        return max(started, key=lambda c: (c[1] or '', c[0]))
    return min(live, key=lambda c: (c[1] or '', c[0]))


def zip_links(page_html, prefix):
    out = []
    for u in re.findall(r'href="([^"]+\.zip)"', page_html, flags=re.I):
        u = html.unescape(u)
        if u.startswith(prefix) and u not in out:
            out.append(u)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--wait', type=float, default=2.0, help='取りに行く間の秒数')
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    for old in glob.glob(os.path.join(OUT, '*.zip')):
        os.remove(old)  # ページから消えたフィードを残さない
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y%m%d')
    table = json.load(open(os.path.join(ROOT, 'scripts', 'page_feeds.json'), encoding='utf-8'))

    index = defaultdict(set)
    for p in glob.glob(os.path.join(RAW, '**', '*.zip'), recursive=True):
        if any(os.sep + d + os.sep in p for d in SKIP_DIRS):
            continue
        try:
            with zipfile.ZipFile(p) as z:
                for c in sig(z):
                    index[c].add(p)
        except (zipfile.BadZipFile, OSError):
            pass

    def polite_get(url):
        time.sleep(a.wait)
        return get(url)

    cat, n = [], Counter()
    for pub in table:
        prefix = 'akb_' if pub['publisher'] == '秋田県バス協会' else 'pg_'
        try:
            names_on_index = set(re.findall(r'>\s*([^<>]{2,30}?)\s*</a>', polite_get(pub['index']).decode('utf-8', 'replace')))
            missing = [x for x in names_on_index if re.search(r'(市|町|村|株式会社|マイタウン)$', x)
                       and not any(x.startswith(p['name'][:3]) for p in pub['pages'])]
            if missing:
                print(f"⚠ {pub['publisher']}: 一覧のページに表に無い名前がある＝表に足すか確かめる：{'・'.join(sorted(missing))}")
        except Exception as e:  # noqa: BLE001
            print(f"⚠ {pub['publisher']}: 一覧のページが読めない（{e}）")
        for pg in pub['pages']:
            try:
                page = polite_get(pg['url']).decode('utf-8', 'replace')
            except Exception as e:  # noqa: BLE001
                print(f"✗ {pg['name']}: ページが読めない（{e}）"); n['ページが読めない'] += 1
                continue
            if pub['license_text'] not in page:
                print(f"✗ {pg['name']}: ページに「{pub['license_text']}」が無い＝取らない"); n['ライセンスの文が無い'] += 1
                continue
            groups = defaultdict(list)
            for u in zip_links(page, pub['zip_prefix']):
                groups[stem(u)].append(u)
            if not groups:
                print(f"・{pg['name']}: zip が無い"); n['zip が無い'] += 1
                continue
            for s, urls in sorted(groups.items()):
                cands, blobs, why = [], {}, []
                for u in urls:
                    f = u.rsplit('/', 1)[-1]
                    try:
                        data = polite_get(u)
                    except Exception as e:  # noqa: BLE001
                        why.append(f'{f}＝取れない（{getattr(e, "code", e)}）')
                        continue
                    try:
                        z = zipfile.ZipFile(io.BytesIO(data))
                        if not read(z, 'stop_times.txt'):
                            why.append(f'{f}＝stop_times が無い')
                            continue
                        st, en = dates(z)
                    except Exception:  # noqa: BLE001
                        why.append(f'{f}＝壊れた zip')
                        continue
                    if en and en < today:
                        why.append(f'{f}＝期限切れ（{en}）')
                    cands.append((u, st, en))
                    blobs[u] = data
                c = choose(cands, today)
                label = pg['name'] if len(groups) == 1 else f"{pg['name']}（{s}）"
                if not c:
                    print(f"✗ {label}: 使える zip が無い（{'・'.join(why)}）"); n['使える zip が無い'] += 1
                    continue
                z = zipfile.ZipFile(io.BytesIO(blobs[c[0]]))
                sg = sig(z)
                hits = Counter(f for x in sg for f in index.get(x, ()))
                if sg and hits and hits.most_common(1)[0][1] >= 0.8 * len(sg):
                    print(f"・{label}: 既にある（{os.path.relpath(hits.most_common(1)[0][0], RAW)}）"); n['既にある'] += 1
                    continue
                key = key_of(prefix, s)
                path = os.path.join(OUT, key + '.zip')
                with open(path, 'wb') as w:
                    w.write(blobs[c[0]])
                for x in sg:
                    index[x].add(path)
                agency = (read(z, 'agency.txt') or [{}])[0].get('agency_name') or pg['name']
                cat.append({'key': key, 'organization_name': agency.strip(), 'feed_name': label,
                            'feed_license_id': pub['feed_license_id'], 'feed_license_url': pub['feed_license_url'],
                            'source': pub['source'], 'url': c[0], 'file_from_date': c[1], 'file_to_date': c[2]})
                n['取った'] += 1
                print(f"✓ {label}: {c[0].rsplit('/', 1)[-1]}（{c[1]}〜{c[2]}・停留所の位置 {len(sg)}）")
    with open(os.path.join(OUT, 'catalog.json'), 'w', encoding='utf-8') as w:
        json.dump(cat, w, ensure_ascii=False, indent=1)
    print('結果:', dict(n))
    return 0


if __name__ == '__main__':
    sys.exit(main())
