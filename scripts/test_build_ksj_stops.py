#!/usr/bin/env python3
"""build_ksj_stops.py の試験（小さな P11 の zip を作って、格子とまとめ方を見る）。

使い方: python3 scripts/test_build_ksj_stops.py
"""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import build_ksj_stops as k  # noqa: E402

XML = '''<?xml version="1.0" encoding="UTF-8"?>
<ksj:Dataset xmlns:ksj="http://nlftp.mlit.go.jp/ksj/schemas/ksj-app" xmlns:gml="http://schemas.opengis.net/gml/3.2.1" xmlns:xlink="http://www.w3.org/1999/xlink">
<gml:Point gml:id="p1"><gml:pos>35.765291 139.735794</gml:pos></gml:Point>
<gml:Point gml:id="p2"><gml:pos>35.765291 139.735794</gml:pos></gml:Point>
<gml:Point gml:id="p3"><gml:pos>35.7 139.7</gml:pos></gml:Point>
<ksj:BusStop gml:id="b1"><ksj:loc xlink:href="#p1"/><ksj:bsn>王子五丁目</ksj:bsn><ksj:busRouteInformation/><ksj:boc>東京都</ksj:boc></ksj:BusStop>
<ksj:BusStop gml:id="b2"><ksj:loc xlink:href="#p2"/><ksj:bsn>王子五丁目</ksj:bsn><ksj:boc>国際興業（株）</ksj:boc><ksj:boc>東京都</ksj:boc></ksj:BusStop>
<ksj:BusStop gml:id="b3"><ksj:loc xlink:href="#p3"/><ksj:bsn>別の停留所</ksj:bsn><ksj:boc>東京都</ksj:boc></ksj:BusStop>
</ksj:Dataset>'''


def make_zip(path):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('P11-22_13.xml', XML)
        z.writestr('KS-META-P11-22_13.xml', '<x/>')


class T(unittest.TestCase):
    def test_tile_same_as_build(self):
        for lat, lon in ((35.765291, 139.735794), (26.21, 127.68), (45.52, 141.93)):
            self.assertEqual(k.tile_of(lat, lon), build.tile_of(lat, lon))

    def test_stops_of(self):
        with tempfile.TemporaryDirectory() as d:
            make_zip(os.path.join(d, 'a.zip'))
            rows = list(k.stops_of(open(os.path.join(d, 'a.zip'), 'rb').read()))
        self.assertEqual(rows[0], ('王子五丁目', 35.76529, 139.73579, '東京都'))
        self.assertEqual(rows[1][3], '国際興業（株）・東京都')
        self.assertEqual(len(rows), 3)

    def test_main_merges_same_place(self):
        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, 'c')
            os.makedirs(cache)
            for p in range(1, 48):
                make_zip(os.path.join(cache, f'P11-22_{p:02d}_GML.zip'))
            out = os.path.join(d, 'o')
            old = k.MIN_STOPS
            k.MIN_STOPS = 1
            sys.argv = ['x', '--out', out, '--cache', cache]
            try:
                self.assertEqual(k.main(), 0)
            finally:
                k.MIN_STOPS = old
            rows = json.load(open(os.path.join(out, 'ksj', k.tile_of(35.765291, 139.735794) + '.json'), encoding='utf-8'))
            oji = [r for r in rows if r[0] == '王子五丁目']
            self.assertEqual(len(oji), 1)  # 47 県ぶん同じ行＝1 行
            self.assertEqual(oji[0][3], '東京都・国際興業（株）')

    def test_too_few_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, 'c')
            os.makedirs(cache)
            for p in range(1, 48):
                make_zip(os.path.join(cache, f'P11-22_{p:02d}_GML.zip'))
            out = os.path.join(d, 'o')
            sys.argv = ['x', '--out', out, '--cache', cache]
            self.assertEqual(k.main(), 0)
            self.assertFalse(os.path.exists(os.path.join(out, 'ksj')))


if __name__ == '__main__':
    unittest.main()
