#!/usr/bin/env python3
"""fetch_page_feeds.py の試験（ファイル名の幹のまとめ方と、版の選び方）。

使い方: python3 scripts/test_fetch_page_feeds.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_page_feeds import choose, key_of, stem, zip_links  # noqa: E402

P = 'https://www.akita-bus.or.jp/~akita-gtfs/'


class StemTest(unittest.TestCase):
    def test_dates_are_removed(self):
        # 2026-12-10 の秋北バスのページに並んでいた 3 本は同じフィード
        self.assertEqual({stem(P + n) for n in ('bus-shuhokubus.zip', 'bus-shuhokubus202203.zip', 'bus-shuhokubus20261101.zip')},
                         {'bus-shuhokubus'})
        self.assertEqual(stem(P + 'ugo-bus-jp_20261001.zip'), 'ugo-bus-jp')

    def test_different_feeds_stay_apart(self):
        # 湯沢市＝乗合タクシー（yuzawa01）とこまちシャトル（yuzawa02-komachi）は別のフィード
        self.assertNotEqual(stem(P + 'bus-city-yuzawa01.zip'), stem(P + 'bus-city-yuzawa02-komachi.zip'))

    def test_key(self):
        self.assertEqual(key_of('akb_', 'bus-city-yuzawa02-komachi'), 'akb_bus_city_yuzawa02_komachi')


class ChooseTest(unittest.TestCase):
    TODAY = '20261210'

    def test_latest_started(self):
        c = [('old', '20220301', '20271231'), ('oct', '20261001', '20271028'), ('nov', '20261101', '20271028')]
        self.assertEqual(choose(c, self.TODAY)[0], 'nov')

    def test_future_is_not_taken_while_current_is_live(self):
        c = [('now', '20261001', '20270331'), ('next', '20270401', '20280331')]
        self.assertEqual(choose(c, self.TODAY)[0], 'now')

    def test_only_future(self):
        c = [('a', '20270401', '20280331'), ('b', '20270101', '20280331')]
        self.assertEqual(choose(c, self.TODAY)[0], 'b')

    def test_expired_is_never_taken(self):
        self.assertIsNone(choose([('old', '20250401', '20260331')], self.TODAY))
        c = [('old', '20250401', '20260331'), ('now', '20261001', '20270331')]
        self.assertEqual(choose(c, self.TODAY)[0], 'now')

    def test_empty(self):
        self.assertIsNone(choose([], self.TODAY))


class LinksTest(unittest.TestCase):
    def test_only_prefix_and_unique(self):
        h = (f'<a href="{P}a.zip">1</a><a href="{P}a.zip">2</a>'
             '<a href="https://example.com/x.zip">3</a><a href="/files/y.pdf">4</a>')
        self.assertEqual(zip_links(h, P), [P + 'a.zip'])


if __name__ == '__main__':
    unittest.main()
