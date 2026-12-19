import contextlib
import io
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import urlopen

import check_demo


def sample(instance):
    return {'status': 'success', 'data': {'result': [
        {'metric': {'job': 'node', 'instance': instance}, 'value': [1700000000, '1']},
    ]}}


class DemoCheckTest(unittest.TestCase):
    def run_demo(self, proxied, *, datasource='prometheus'):
        requests = []
        responses = {
            '/api/v1/query?query=node_uname_info': sample('exporter:9100'),
            '/api/v1/targets': {'data': {'activeTargets': [
                {'labels': {'job': 'node', 'instance': 'exporter:9100'}, 'health': 'up'},
            ]}},
            '/api/dashboards/uid/chef-host-overview': {'dashboard': {'panels': [
                {'datasource': {'uid': datasource, 'type': 'prometheus'}} for _ in range(6)
            ]}},
            '/api/datasources/proxy/uid/prometheus/api/v1/query?query=node_uname_info': proxied,
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                if self.path not in responses:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(responses[self.path]).encode())

            def log_message(self, _format, *_args):
                pass

        output = io.StringIO()
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def local_open(url, **kwargs):
                    parsed = urlsplit(url)
                    endpoint = parsed.path + (f'?{parsed.query}' if parsed.query else '')
                    return urlopen(f'http://127.0.0.1:{server.server_port}{endpoint}', **kwargs)

                # Exercise the documented entry point, but allow only one attempt.
                with (patch.object(check_demo, 'urlopen', local_open),
                      patch.object(check_demo.time, 'monotonic', side_effect=[0, 0, 121]),
                      patch.object(check_demo.time, 'sleep'),
                      contextlib.redirect_stdout(output)):
                    check_demo.main()
            finally:
                server.shutdown()
                thread.join(timeout=2)
        return output.getvalue(), requests

    def test_requires_the_same_healthy_exporter_through_grafana(self):
        for proxied in ({'status': 'success', 'data': {'result': []}}, sample('other:9100')):
            with self.subTest(proxied=proxied):
                with self.assertRaisesRegex(SystemExit, 'Grafana datasource returned no metrics for a healthy demo exporter'):
                    self.run_demo(proxied)

    def test_requires_the_dashboard_to_use_the_checked_datasource(self):
        with self.assertRaisesRegex(SystemExit, 'Dashboard panels do not use the demo Prometheus datasource'):
            self.run_demo(sample('exporter:9100'), datasource='other')

    def test_real_http_demo_check_passes_with_matching_data(self):
        output, requests = self.run_demo(sample('exporter:9100'))
        self.assertTrue(any(path.startswith('/api/datasources/proxy/') for path in requests))
        self.assertIn('PASS:', output)


if __name__ == '__main__':
    unittest.main()
