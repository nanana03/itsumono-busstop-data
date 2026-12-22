#!/usr/bin/env python3
"""fetch_shimada_list.py のやり直しの試験（通信はしない）。使い方: python3 scripts/test_fetch_shimada_list.py"""
import tempfile
import unittest
import urllib.error

import fetch_shimada_list as f


class Retry(unittest.TestCase):
    def run_with(self, plan, waits=(0, 0)):
        """plan＝URL → 1 回ごとの結果（例外か bytes）"""
        calls = []

        def fake(url, timeout=90):
            calls.append(url)
            r = plan[url].pop(0) if len(plan[url]) > 1 else plan[url][0]
            if isinstance(r, Exception):
                raise r
            return r
        old, f.get = f.get, fake
        try:
            return f.fetch_all({u: [{'url': u}] for u in plan}, 2, waits), calls
        finally:
            f.get = old

    def test_一時的な失敗はやり直して取れる(self):
        u = 'https://a.example/1'
        done, calls = self.run_with({u: [urllib.error.URLError('timed out'), TimeoutError('x'), b'PK..']})
        self.assertEqual(done[u][1], b'PK..')
        self.assertEqual(len(calls), 3)

    def test_やり直さないと消える(self):  # 負の対照＝直す前の動き
        u = 'https://a.example/1'
        done, _ = self.run_with({u: [urllib.error.URLError('timed out'), b'PK..']}, waits=())
        self.assertIsNone(done[u][1])

    def test_無くなったものはやり直さない(self):
        u = 'https://a.example/1'
        done, calls = self.run_with({u: [urllib.error.HTTPError(u, 404, 'Not Found', {}, None)]})
        self.assertIsNone(done[u][1])
        self.assertEqual(len(calls), 1)

    def test_混雑と_5xx_はやり直す(self):
        for code in (429, 503):
            u = 'https://a.example/1'
            done, calls = self.run_with({u: [urllib.error.HTTPError(u, code, 'x', {}, None), b'PK..']})
            self.assertEqual(done[u][1], b'PK..', code)

    def test_取れなかった理由が残る(self):
        u = 'https://a.example/1'
        done, _ = self.run_with({u: [b'<html>']})
        self.assertIn('zip でない', done[u][2])

    def test_403_なら前の写しを使い_404_なら使わない(self):
        rows = [{'url': 'https://a.example/1'}]
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(f.kept(rows, 'a: HTTP Error 403: Forbidden', d), (None, None))  # 写しが無いとき
            f.keep_copy(rows[0], b'PK..', d)
            self.assertEqual(f.kept(rows, 'a: HTTP Error 403: Forbidden', d)[1], b'PK..')
            self.assertEqual(f.kept(rows, 'a: timed out', d)[1], b'PK..')
            self.assertEqual(f.kept(rows, 'a: HTTP Error 404: Not Found', d), (None, None))


if __name__ == '__main__':
    unittest.main()
