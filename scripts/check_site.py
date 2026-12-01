#!/usr/bin/env python3
"""公開する前の見張り。壊れた・足りないデータを出さない（落ちれば Pages は前の版のまま残る）。

使い方: python3 scripts/check_site.py <出力先>
"""
import json
import os
import sys

MIN_FEEDS = 400       # 2026-12-01 は 548
MIN_STOPS = 60000     # 2026-12-01 は 98,034
# 毎回かならず引ける見本（北区 Kバス・王子本町交番）
PROBE_TILE = '715_2794'
PROBE_NAME = '王子本町交番'
LIMITED_ORGS = {'国際興業', '国際興業株式会社', '東武バス', '東武バス株式会社', '神奈川中央交通', '神奈川中央交通株式会社'}
LIMITED_KEY_PREFIXES = ('kokusai_kogyo', 'tobu_bus', 'kanachu', 'limited_', 'odpt_kokusai', 'odpt_tobu', 'odpt_kanachu')


def main():
    out = sys.argv[1]
    errs = []
    v = json.load(open(os.path.join(out, 'version.json'), encoding='utf-8'))
    if v['feeds'] < MIN_FEEDS:
        errs.append(f'フィードが少ない {v["feeds"]} < {MIN_FEEDS}')
    if v['stops'] < MIN_STOPS:
        errs.append(f'バス停が少ない {v["stops"]} < {MIN_STOPS}')
    tiles = set(os.listdir(os.path.join(out, 'tiles')))
    packs = set(os.listdir(os.path.join(out, 'packs')))
    if tiles != packs:
        errs.append(f'目録とまとめの格子が食い違う（目録だけ {len(tiles - packs)}・まとめだけ {len(packs - tiles)}）')
    rows = json.load(open(os.path.join(out, 'tiles', PROBE_TILE + '.json'), encoding='utf-8'))
    hit = [r for r in rows if r[0] == PROBE_NAME]
    if not hit:
        errs.append(f'見本の {PROBE_NAME} が目録に無い')
    else:
        pack = json.load(open(os.path.join(out, 'packs', PROBE_TILE + '.json'), encoding='utf-8'))
        doc = pack.get(hit[0][3].split(':', 1)[1])
        if not doc or not any(ts for ln in doc['lines'] for ts in ln['times'].values()):
            errs.append(f'見本の {PROBE_NAME} の時刻表が空')
    # チャレンジ限定データ（国際興業・東武バス・神奈中）を公開の置き場に出さない
    feeds = json.load(open(os.path.join(out, 'feeds.json'), encoding='utf-8'))
    for f in feeds:
        # 事業者名は完全一致、キーは ODPT の組織名・限定データの置き場の名前の頭で見る
        # （部分一致だと guruttomatsumotobus の tobu や高知東部交通 kochi-tobu-kotsu に当たった＝2026-12-01）
        org = (f.get('organization') or '').strip()
        if org in LIMITED_ORGS or f['key'].lower().startswith(LIMITED_KEY_PREFIXES):
            errs.append(f'限定データらしいフィードが混じっている: {f["key"]}')
        if not f.get('license'):
            errs.append(f'ライセンスが分からないフィード: {f["key"]}')
    if errs:
        print('出さない:\n  ' + '\n  '.join(errs))
        return 1
    print(f'公開してよい：フィード {v["feeds"]}・バス停 {v["stops"]}・格子 {len(tiles)}・見本 {PROBE_NAME} あり')
    return 0


if __name__ == '__main__':
    sys.exit(main())
