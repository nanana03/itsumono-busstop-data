#!/usr/bin/env python3
"""check_site.py の「減りすぎ」の試験（通信はしない）。使い方: python3 scripts/test_check_site.py"""
import unittest

import check_site as c

F = lambda org, stops, to='20271231', key=None: {'key': key or org, 'organization': org, 'stops': stops, 'to': to}  # noqa: E731
OLD = [F('A', 9000), F('B', 900), F('C', 50)]


class Lost(unittest.TestCase):
    def test_大きな会社が消えたら止める(self):
        self.assertIn('減りすぎ', c.check_lost(OLD, [OLD[0], OLD[2]], '20261222'))

    def test_同じなら通す(self):
        self.assertEqual(c.check_lost(OLD, OLD, '20261222'), '')

    def test_小さな会社だけなら通す(self):
        self.assertEqual(c.check_lost(OLD, OLD[:2], '20261222'), '')

    def test_期限が切れて消えたのは数えない(self):
        self.assertEqual(c.check_lost([F('A', 9000), F('B', 900, '2026-12-21')], [OLD[0]], '20261222'), '')

    def test_入手元が変わってキーが変わっても会社が残れば通す(self):
        self.assertEqual(c.check_lost(OLD, [OLD[0], F('B', 900, key='sl_new'), OLD[2]], '20261222'), '')


if __name__ == '__main__':
    unittest.main()
