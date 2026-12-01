#!/usr/bin/env python3
"""GTFS データリポジトリ（gtfs-data.jp）の全国のフィードを data/raw/gtfsdatajp/ に取る。

- 目録＝api.gtfs-data.jp/v2/files?pref=1..47（登録不要・CC BY / CC0）
- 取ったものの一覧と出典（事業者・ライセンス）を data/raw/gtfsdatajp/catalog.json に残す（アプリの出典表示の元）
- 既に同じ file_uid を取ってあれば取り直さない

使い方: python3 scripts/fetch_gtfs_data_jp.py [--pref 13] [--jobs 4]
"""
import argparse
import concurrent.futures as cf
import gzip
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'raw', 'gtfsdatajp')
UA = {'User-Agent': 'itsumono-busstop-builder/0.1', 'Accept-Encoding': 'gzip'}


def get(url, timeout=120):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return gzip.decompress(raw)
    except OSError:
        return raw


def catalog(prefs):
    feeds = {}
    for p in prefs:
        body = json.loads(get(f'https://api.gtfs-data.jp/v2/files?pref={p}')).get('body', [])
        for f in body:
            feeds.setdefault(f'{f["organization_id"]}__{f["feed_id"]}', f)
    return feeds


def fetch(key, f):
    dst = os.path.join(OUT, key + '.zip')
    mark = dst + '.uid'
    if os.path.exists(dst) and os.path.exists(mark) and open(mark).read() == f.get('file_uid', ''):
        return key, 'skip', os.path.getsize(dst)
    for attempt in range(3):
        try:
            data = get(f['file_url'])
            if data[:2] != b'PK':
                raise ValueError('zip ではない')
            with open(dst, 'wb') as w:
                w.write(data)
            with open(mark, 'w') as w:
                w.write(f.get('file_uid', ''))
            return key, 'ok', len(data)
        except Exception as e:  # noqa: BLE001 — 取れなかったものは一覧に残して続ける
            err = str(e)
            time.sleep(2 * (attempt + 1))
    return key, 'fail: ' + err, 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pref', type=int, action='append')
    ap.add_argument('--jobs', type=int, default=4)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    feeds = catalog(a.pref or range(1, 48))
    print(f'目録 {len(feeds)} フィード', flush=True)
    res = {}
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for key, st, size in ex.map(lambda kv: fetch(*kv), feeds.items()):
            res[key] = st
            if not st.startswith(('ok', 'skip')):
                print(key, st, flush=True)
    cat = [{'key': k, 'status': res[k], **{x: f.get(x) for x in (
        'organization_name', 'feed_name', 'feed_pref_id', 'feed_license_id', 'feed_license_url',
        'organization_web_url', 'file_uid', 'file_from_date', 'file_to_date')}} for k, f in feeds.items()]
    with open(os.path.join(OUT, 'catalog.json'), 'w', encoding='utf-8') as w:
        json.dump(cat, w, ensure_ascii=False, indent=1)
    n_ok = sum(1 for v in res.values() if v in ('ok', 'skip'))
    print(f'取れた {n_ok} / {len(res)}', flush=True)
    return 0 if n_ok else 1


if __name__ == '__main__':
    sys.exit(main())
