import os
import unittest
from unittest import mock

# The exporter reads its configuration from the environment at import time
# and exits if it is missing, so provide dummy values before importing it.
os.environ.setdefault('SABNZBD_BASEURLS', 'http://127.0.0.1:18081/sabnzbd')
os.environ.setdefault('SABNZBD_APIKEYS', 'dummy-key')

import requests  # noqa: E402

import sabnzbd_exporter as exporter  # noqa: E402

GOOD_1 = 'http://127.0.0.1:18081/sabnzbd'
GOOD_2 = 'http://127.0.0.1:18082/sabnzbd'
DOWN = 'http://127.0.0.1:18099/sabnzbd'


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def fake_get(url, **kwargs):
    if url.startswith(DOWN):
        raise requests.ConnectionError('connection refused: ' + url)
    if 'mode=server_stats' in url:
        return FakeResponse({
            'total': 100, 'day': 10, 'week': 20, 'month': 30,
            'servers': {'news.example': {'total': 100,
                                         'articles_failed': {'2026-12-29': 1}}},
        })
    return FakeResponse({'queue': {
        'noofslots_total': 1, 'kbpersec': '10', 'mbleft': '5', 'mb': '50',
        'timeleft': '0:01:00', 'paused': False,
    }})


class CollectTest(unittest.TestCase):
    def collect(self, base_urls):
        keys = ['key-%d' % i for i in range(len(base_urls))]
        with mock.patch.object(exporter, 'APIBASEURLS', base_urls), \
                mock.patch.object(exporter, 'APIKEYS', keys), \
                mock.patch.object(exporter, 'url_to_key_map',
                                  dict(zip(base_urls, keys))), \
                mock.patch.object(exporter.requests, 'get',
                                  side_effect=fake_get) as get:
            families = list(exporter.CustomCollector().collect())
        return families, get

    def test_each_metric_family_yielded_once_for_two_instances(self):
        families, _ = self.collect([GOOD_1, GOOD_2])
        names = [family.name for family in families]
        # A repeated family repeats its HELP/TYPE lines in the exposition,
        # which Prometheus rejects.
        self.assertEqual(len(names), len(set(names)))
        paused = next(f for f in families if f.name == 'sabnzbd_paused')
        self.assertEqual(
            sorted(s.labels['sabnzbd_instance'] for s in paused.samples),
            [GOOD_1, GOOD_2])

    def test_down_instance_does_not_suppress_healthy_instance(self):
        families, _ = self.collect([DOWN, GOOD_1])
        paused = next(f for f in families if f.name == 'sabnzbd_paused')
        self.assertEqual([s.labels['sabnzbd_instance'] for s in paused.samples],
                         [GOOD_1])
        downloads = next(f for f in families
                         if f.name == 'sabnzbd_download_bytes')
        self.assertEqual(len(downloads.samples), 4)

    def test_requests_have_a_timeout(self):
        _, get = self.collect([GOOD_1])
        self.assertTrue(get.call_args_list)
        for call in get.call_args_list:
            self.assertEqual(call.kwargs.get('timeout'),
                             exporter.REQUEST_TIMEOUT_SECONDS)


if __name__ == '__main__':
    unittest.main()
