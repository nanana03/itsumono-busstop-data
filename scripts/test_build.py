#!/usr/bin/env python3
"""build.py の build_feed の試験（小さな GTFS を作って組み立て、時刻表の中身を見る）。

使い方: python3 scripts/test_build.py
"""
import datetime as dt
import io
import os
import sys
import tempfile
import unittest
import zipfile
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402

BASE = dt.date(2026, 12, 7)  # 月曜


def make_zip(path, stop_times):
    files = {
        'stops.txt': 'stop_id,stop_name,stop_lat,stop_lon\n'
                     'A,駅前,35.0000,139.0000\n'
                     'B,市役所,35.0100,139.0000\n'
                     'C,病院,35.0200,139.0000\n'
                     'D,団地,35.0300,139.0000\n',
        'routes.txt': 'route_id,route_short_name\nR,1系統\n',
        'trips.txt': 'trip_id,route_id,service_id,trip_headsign\n'
                     'LOOP,R,W,駅前\n'
                     'LINE,R,W,団地\n',
        'calendar.txt': 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                        'W,1,1,1,1,1,1,1,20261201,20271231\n',
        'stop_times.txt': 'trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type\n' + stop_times,
    }
    with zipfile.ZipFile(path, 'w') as z:
        for k, v in files.items():
            z.writestr(k, v)


def build_docs(stop_times):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 't.zip')
        make_zip(p, stop_times)
        tiles, packs = defaultdict(list), defaultdict(dict)
        build.build_feed(p, 't', {}, BASE, 7, tiles, packs, d)
    docs = {}
    for pk in packs.values():
        for doc in pk.values():
            docs[doc['stop_id']] = doc
    return docs


def times(doc):
    """{行き先: [分]}"""
    return {ln['headsign']: sorted(t for ts in ln['times'].values() for t in ts) for ln in doc['lines']}


class BuildFeedTest(unittest.TestCase):
    def test_loop_departure_is_kept(self):
        # 駅前 → 市役所 → 病院 → 駅前 の 1 周。出発（駅前 7:00）は乗れる。帰ってきた駅前（7:30）は終点で乗らない
        docs = build_docs(
            'LOOP,07:00:00,07:00:00,A,1,0\n'
            'LOOP,07:10:00,07:10:00,B,2,0\n'
            'LOOP,07:20:00,07:20:00,C,3,0\n'
            'LOOP,07:30:00,07:30:00,A,4,0\n')
        self.assertIn('A', docs, '循環便の出発地に時刻表が無い（出発を終点として落としている）')
        self.assertEqual(sum(times(docs['A']).values(), []), [7 * 60])

    def test_terminal_is_dropped(self):
        docs = build_docs(
            'LINE,07:00:00,07:00:00,A,1,0\n'
            'LINE,07:10:00,07:10:00,B,2,0\n'
            'LINE,07:20:00,07:20:00,D,3,0\n')
        self.assertNotIn('D', docs, '終点（団地）に時刻表がある')
        self.assertEqual(times(docs['A']), {'団地': [420]})

    def test_pickup_type_1_is_dropped(self):
        # 市役所は降車専用（pickup_type=1）＝乗れないので時刻表に入れない
        docs = build_docs(
            'LINE,07:00:00,07:00:00,A,1,0\n'
            'LINE,07:10:00,07:10:00,B,2,1\n'
            'LINE,07:15:00,07:15:00,C,3,0\n'
            'LINE,07:20:00,07:20:00,D,4,0\n')
        self.assertNotIn('B', docs, '降車専用（pickup_type=1）の停留所に時刻表がある')
        self.assertIn('C', docs)
        self.assertEqual(times(docs['C']), {'団地': [435]})

    def test_missing_pickup_column_means_boardable(self):
        # pickup_type の列が無い・空のフィードは、これまでどおり全部乗れる扱い
        docs = build_docs(
            'LINE,07:00:00,07:00:00,A,1,\n'
            'LINE,07:10:00,07:10:00,B,2,\n'
            'LINE,07:20:00,07:20:00,D,3,\n')
        self.assertEqual(sorted(docs), ['A', 'B'])


if __name__ == '__main__':
    r = unittest.main(exit=False, verbosity=1).result
    sys.exit(0 if r.wasSuccessful() else 1)
