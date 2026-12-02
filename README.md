# いつものバス停 時刻表データ

アプリ「いつものバス停」（公共交通オープンデータチャレンジ2026 応募作品）が読む、全国のバスの時刻表を作って公開するリポジトリです。
データそのものは git に入れず、GitHub Actions が毎週作り直して GitHub Pages に出します。

- 公開先：https://nanana03.github.io/itsumono-busstop-data/ （出典の一覧つき）
- 作り直し：毎週月曜 03:00（日本時間）・手動でも走らせられる（Actions の「build-and-publish」）

## 入れているデータ

| 入手元 | 中身 | ライセンス |
|---|---|---|
| [GTFS データリポジトリ](https://gtfs-data.jp/) | 全国の事業者・自治体のフィード（約 550） | CC BY 4.0・CC0・CC BY 2.1 JP ほか（フィードごと） |
| [公共交通オープンデータセンター](https://www.odpt.org/) | 都営バス（東京都交通局・公共交通オープンデータ協議会）・北区コミュニティバス「Kバス」 | CC BY 4.0 |
| [GTFS・標準的なバス情報フォーマット オープンデータ一覧](https://github.com/tshimada291/gtfs-jp-list-datecheck)（嶋田鉄兵 氏）に載っているもののうち、GTFS データリポジトリに無いもの | 北海道（HODaP）・仙台市営・広島・岡山・熊本・沖縄（OTTOP）・各県のオープンデータカタログなど | CC BY 4.0・CC BY 2.1・CC0 |

事業者ごとの出典は公開先の `feeds.json`（ページの表）にあります。
**公共交通オープンデータチャレンジの限定データ（国際興業・東武バス・神奈川中央交通）はここには入れません**（第三者に提供できないため）。
**公共交通オープンデータ基本ライセンスのデータ（京王・小田急・関東・西武・横浜市営・京都市営・川崎市など）も入れません**（規約第 8 条 4 項＝第三者が再利用できる形で公開できない）。`scripts/check_site.py` が混じっていたら公開を止めます。

## 形

- `tiles/<緯度×20>_<経度×20>.json` … その格子（約 5km 四方）のバス停の目録 `[名前, 緯度, 経度, "格子:時刻表のid", 行き先…]`
- `packs/<同じ格子>.json` … その格子のバス停の時刻表 `{時刻表のid: {name, lat, lon, base, days, services, lines}}`
  - `lines[].times` は `service_id → その運行日の 0:00 からの分`（24 時を超える便もある）
  - `services` は `service_id → base から days 日の運行日（'1'/'0' の列）`
  - `lines[].shape` はその乗り場・行き先で一番多い便の道の形の名前（無いこともある）
- `shapes/<feed>/<shape>.txt` … 道の形（Google の折れ線の書き方・精度 1e-5・15m 未満の点は間引き）。GTFS に道の形が無いフィードは、バス停を順に結んだ線（名前が `q` で始まる）。全国で約 1.1 万本・7.7MB（2026-12-01）
- `feeds.json` … 出典 ／ `version.json` … 作った日・範囲・件数

## 手元で作る

```bash
python3 scripts/fetch_gtfs_data_jp.py
python3 scripts/fetch_odpt_public.py
python3 scripts/build.py --out data/build
python3 scripts/check_site.py data/build
python3 scripts/query.py 35.755322 139.731094 --out data/build   # 王子本町のあたりを引いてみる
```

## アプリから取るときに伝わること

アプリは、いまいる場所の格子のファイル（約 5km 四方）を取りに来ます。GitHub には、どの格子を取ったかと IP アドレスが伝わります。
