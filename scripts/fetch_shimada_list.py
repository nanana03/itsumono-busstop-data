#!/usr/bin/env python3
"""「GTFS・標準的なバス情報フォーマット オープンデータ一覧」（旭川高専 嶋田鉄兵 氏・GitHub）から、
GTFS データリポジトリに無い CC BY / CC0 のフィードを data/raw/shimada/ に取る。

なぜ：gtfs-data.jp は地方が中心で、札幌（北海道中央バス）・仙台市営・広島（広電・広島バス）・岡山・熊本・
沖縄バスなどが入っていない（2026-12-02 に大きな駅の 600m 以内を数えて分かった）。一覧にはライセンスと URL がある。

取る：ライセンスが CC BY 4.0 / CC BY 2.1 / CC 0 の行
取らない：
  - api.gtfs-data.jp（fetch_gtfs_data_jp.py が取る）
  - api.odpt.org（公共交通オープンデータ基本ライセンス＝鍵が要り、公開の置き場に出せない＝規約第 8 条 4 項）
  - GTFS-RU・ライセンスの書いていない行・odpt_feeds.json で取っているもの
  - 期限切れ（feed_end_date / calendar の終わりが今日より前）
  - 既に取ってあるフィードと同じもの（停留所の位置の 8 割以上が 1 つのフィードと重なる）
一覧の同じ名前の行（Ver 1/2/3）は同じフィードの写し＝取れた最初の 1 つだけ。

出典の一覧は data/raw/shimada/catalog.json（build.py がアプリの出典表示に使う）。
使い方: python3 scripts/fetch_shimada_list.py [--jobs 6]
"""
import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import glob
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, 'data', 'raw')
OUT = os.path.join(RAW, 'shimada')
LIST_URL = 'https://raw.githubusercontent.com/tshimada291/gtfs-jp-list-datecheck/main/GTFS_fixedURL_LastModified.csv'
UA = {'User-Agent': 'itsumono-busstop-builder/0.1'}
LICENSES = {
    'CC BY 4.0': 'https://creativecommons.org/licenses/by/4.0/deed.ja',
    'CC BY 2.1': 'https://creativecommons.org/licenses/by/2.1/jp/',
    'CC 0': 'https://creativecommons.org/publicdomain/zero/1.0/deed.ja',
}
KEEP = os.path.join(ROOT, 'data', 'keep', 'shimada')  # 前に取れた写し（自動更新では actions/cache で持ち越す・公開はしない）
SKIP_HOSTS = ('api.gtfs-data.jp', 'api.odpt.org')
LIMITED = ('国際興業', '東武バス', '神奈川中央交通')  # チャレンジ限定データは公開の置き場に出さない


def get(url, timeout=90):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def gone(e):
    """無くなった・見せてもらえない＝やり直しても同じ失敗か（429 と 408 は混んでいるだけ）"""
    return isinstance(e, urllib.error.HTTPError) and 400 <= e.code < 500 and e.code not in (408, 429)


def fetch_group(rows, timeout=90):
    """写しを順に試す。戻り値＝(行, 中身, 失敗の理由, やり直す値打ちがあるか)"""
    why, again = [], False
    for r in rows:
        try:
            data = get(r['url'], timeout)
        except Exception as e:  # noqa: BLE001 — 写しのどれかが取れればよい
            why.append(f"{host(r['url'])}: {str(e)[:80] or type(e).__name__}")
            again = again or not gone(e)
            continue
        if data[:2] == b'PK':
            return r, data, '', False
        why.append(f"{host(r['url'])}: zip でない")
    return None, None, ' / '.join(why), again


def fetch_all(groups, jobs, waits=(20, 60)):
    """全部を取り、一時的な失敗だけを間を空けてやり直す。
    2026-12-18・12-20 の自動更新で埼玉県のサイトの 3 本（春日部市・杉戸町・本庄市）だけ取れず、黙って消えていた。"""
    done = {}
    todo = sorted(groups)
    for n, wait in enumerate((0, *waits)):
        if n:
            todo = [k for k in todo if done[k][3]]
            if not todo:
                break
            print(f'やり直し {n} 回目: {len(todo)} 本（{wait} 秒あけて）', flush=True)
            time.sleep(wait)
        with cf.ThreadPoolExecutor(jobs if not n else min(jobs, 4)) as ex:
            for k, v in zip(todo, ex.map(lambda k: fetch_group(groups[k], 90 if not n else 40), todo)):
                done[k] = v
    return done


def kept(rows, why, keep):
    """取れなかったとき、前に取れた写しを使う。戻り値＝(行, 中身) か (None, None)。
    埼玉県のサイトは GitHub の機械の場所によって 403 を返す（2026-12-22）。404・410＝無くなったものには使わない。
    期限が切れた写しは、このあとの期限の確かめで落ちる"""
    if re.search(r'HTTP Error (404|410)', why):
        return None, None
    for r in rows:
        p = os.path.join(keep, hashlib.sha1(r['url'].encode()).hexdigest() + '.zip')
        if os.path.exists(p):
            with open(p, 'rb') as f:
                return r, f.read()
    return None, None


def keep_copy(r, data, keep):
    os.makedirs(keep, exist_ok=True)
    with open(os.path.join(keep, hashlib.sha1(r['url'].encode()).hexdigest() + '.zip'), 'wb') as f:
        f.write(data)


def host(u):
    m = re.match(r'https?://([^/]+)', u or '')
    return m.group(1) if m else ''


def read(z, name):
    names = [n for n in z.namelist() if n.split('/')[-1] == name]
    if not names:
        return []
    raw = z.read(names[0])
    for enc in ('utf-8-sig', 'cp932'):
        try:
            return list(csv.DictReader(io.StringIO(raw.decode(enc))))
        except UnicodeDecodeError:
            continue
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8', 'replace'))))


def sig(z):
    """停留所の位置（小数 4 桁＝約 10m）の集合"""
    out = set()
    for s in read(z, 'stops.txt'):
        try:
            out.add((round(float(s['stop_lat']), 4), round(float(s['stop_lon']), 4)))
        except (KeyError, ValueError):
            pass
    return out


def end_date(z):
    ends = [r.get('feed_end_date', '') for r in read(z, 'feed_info.txt')]
    ends += [r.get('end_date', '') for r in read(z, 'calendar.txt')]
    ends += [r.get('date', '') for r in read(z, 'calendar_dates.txt') if r.get('exception_type') == '1']
    ends = [e for e in ends if re.fullmatch(r'\d{8}', e or '')]
    return max(ends) if ends else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=6)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    for old in glob.glob(os.path.join(OUT, '*.zip')):
        os.remove(old)  # 前回取って今回取らなかった zip を残さない（出典が分からないまま組み立てに入る＝2026-12-10 手元で 4 本）
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y%m%d')
    rows = list(csv.DictReader(io.StringIO(get(LIST_URL).decode('utf-8-sig'))))
    odpt = json.load(open(os.path.join(ROOT, 'scripts', 'odpt_feeds.json'), encoding='utf-8'))
    taken_urls = {f['url'] for f in odpt}
    groups = defaultdict(list)
    for r in rows:
        u = (r.get('url') or '').strip()
        lic = (r.get('license_name') or '').strip()
        if lic not in LICENSES or not u or host(u) in SKIP_HOSTS or u.split('?')[0] in taken_urls:
            continue
        if any(x in (r.get('label', '') + r.get('feed_publisher_name', '')) for x in LIMITED):
            continue
        groups[r['label'].strip()].append(r)
    print(f'一覧 {len(rows)} 行 → 候補 {len(groups)} フィード', flush=True)

    # 既に取ってあるフィード（gtfs-data.jp・ODPT）の停留所の位置の索引
    index = defaultdict(set)
    for p in glob.glob(os.path.join(RAW, '**', '*.zip'), recursive=True):
        if os.sep + 'shimada' + os.sep in p:
            continue
        try:
            with zipfile.ZipFile(p) as z:
                for c in sig(z):
                    index[c].add(p)
        except (zipfile.BadZipFile, OSError):
            pass
    print(f'既にある停留所の位置 {len(index)}', flush=True)

    cat, n_ok = [], Counter()
    for label, (r, data, why, again) in sorted(fetch_all(groups, a.jobs).items()):
        if data:
            keep_copy(r, data, KEEP)
        else:
            r, data = kept(groups[label], why, KEEP)
            if data:
                n_ok['前の写し'] += 1
                print(f'△ {label}: 取れないので前に取れた写しを使う（{why}）')
        if not data:
            n_ok['取れない'] += 1
            print(f"✗ {label}: {'一時的な失敗のまま' if again else '無い'}（{why}）")
            continue
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            if not read(z, 'stop_times.txt'):
                n_ok['GTFS でない'] += 1
                continue
            e = end_date(z)
            if e and e < today:
                n_ok['期限切れ'] += 1
                continue
            s = sig(z)
            if not s:
                n_ok['停留所なし'] += 1
                continue
            hits = Counter(f for c in s for f in index.get(c, ()))
            if hits and hits.most_common(1)[0][1] >= 0.8 * len(s):
                n_ok['既にある'] += 1
                continue
            agency = (read(z, 'agency.txt') or [{}])[0].get('agency_name') or r.get('feed_publisher_name') or label
        except zipfile.BadZipFile:
            n_ok['壊れた zip'] += 1
            continue
        key = 'sl_' + hashlib.sha1(r['url'].encode()).hexdigest()[:12]
        path = os.path.join(OUT, key + '.zip')
        with open(path, 'wb') as w:
            w.write(data)
        for c in s:
            index[c].add(path)
        lic = r['license_name'].strip()
        name = re.sub(r'^[\[［(（][^\]］)）]*[\]］)）]\s*', '', label).strip()
        cat.append({'key': key, 'organization_name': agency.strip(), 'feed_name': name, 'feed_license_id': lic,
                    'feed_license_url': LICENSES[lic], 'source': '嶋田鉄兵「GTFS・標準的なバス情報フォーマット オープンデータ一覧」',
                    'url': r['url'], 'file_to_date': e})
        n_ok['取った'] += 1
    with open(os.path.join(OUT, 'catalog.json'), 'w', encoding='utf-8') as w:
        json.dump(cat, w, ensure_ascii=False, indent=1)
    print('結果:', dict(n_ok))
    return 0


if __name__ == '__main__':
    sys.exit(main())
