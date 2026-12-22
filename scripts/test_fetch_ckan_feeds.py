"""fetch_ckan_feeds.py の「前に取れた写し」の試験（通信しない）。使い方: python3 scripts/test_fetch_ckan_feeds.py"""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_ckan_feeds as f  # noqa: E402

LIC = {x['key']: x['license'] for x in json.load(open(os.path.join(f.ROOT, 'scripts', 'ckan_feeds.json'), encoding='utf-8'))}


def gtfs(end):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('feed_info.txt', f'feed_end_date\n{end}\n')
    return b.getvalue()


class T(unittest.TestCase):
    def run_main(self, d, get):
        with mock.patch.object(f, 'OUT', os.path.join(d, 'out')), mock.patch.object(f, 'KEEP', os.path.join(d, 'keep')), \
                mock.patch.object(f, 'get', get), mock.patch('builtins.print'):
            f.main()
        return {c['key'] for c in json.load(open(os.path.join(d, 'out', 'catalog.json'), encoding='utf-8'))}

    def ok(self, lic=None, end='20991231'):
        ids = {x['dataset']: x for x in json.load(open(os.path.join(f.ROOT, 'scripts', 'ckan_feeds.json'), encoding='utf-8'))}

        def get(url, timeout=120):
            if 'package_show' in url:
                k = next(v for n, v in ids.items() if url.endswith(f.urllib.parse.quote(n)))
                return json.dumps({'result': {'license_title': lic or k['license'], 'resources': [{'url': 'https://x/a.zip', 'name': 'a'}]}}).encode()
            return gtfs(end)
        return get

    def test_写し(self):
        def timeout(url, timeout=120):
            raise urllib.error.URLError('timed out')

        def notfound(url, timeout=120):
            raise urllib.error.HTTPError(url, 404, 'Not Found', None, None)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_main(d, timeout), set())          # 写しが無ければ出さない
            self.assertEqual(self.run_main(d, self.ok()), set(LIC))      # 取れた
            self.assertEqual(self.run_main(d, timeout), set(LIC))        # 時間切れ＝写し
            zipdown = self.ok()
            self.assertEqual(self.run_main(d, lambda u, timeout=120: zipdown(u) if 'package_show' in u else (_ for _ in ()).throw(TimeoutError())), set(LIC))
            self.assertEqual(self.run_main(d, notfound), set())          # 無くなった＝使わない
            self.assertEqual(self.run_main(d, self.ok(lic='変わった')), set())  # ライセンスが変わった＝使わない

    def test_期限切れの写しは使わない(self):
        with tempfile.TemporaryDirectory() as d:
            f.keep_copy('k', {'url': 'u', 'name': 'n'}, b'x', '20200101', d)
            self.assertIsNone(f.kept('k', '20261222', d))
            self.assertIsNotNone(f.kept('k', '20191231', d))


if __name__ == '__main__':
    unittest.main()
