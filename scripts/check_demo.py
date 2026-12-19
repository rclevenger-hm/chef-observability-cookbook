#!/usr/bin/env python3
"""Verify the exporter, Prometheus scrape and Grafana datasource together."""
import json
import time
from urllib.request import urlopen


def get(url):
    with urlopen(url, timeout=5) as response:
        return json.load(response)


def metric_instances(result):
    if result['status'] != 'success':
        return set()
    return {
        sample['metric']['instance']
        for sample in result['data']['result']
        if sample['metric'].get('job') == 'node' and sample['metric'].get('instance')
    }


def check_stack():
    query_path = '/api/v1/query?query=node_uname_info'
    direct = metric_instances(get('http://127.0.0.1:9090' + query_path))
    targets = get('http://127.0.0.1:9090/api/v1/targets')['data']['activeTargets']
    healthy = {
        t['labels']['instance'] for t in targets
        if t['labels'].get('job') == 'node' and t['health'] == 'up' and t['labels'].get('instance')
    }
    if not healthy:
        raise RuntimeError('Exporter is down')
    if not healthy & direct:
        raise RuntimeError('No host metrics from a healthy demo exporter')

    grafana = 'http://127.0.0.1:3000'
    dashboard = get(grafana + '/api/dashboards/uid/chef-host-overview')
    panels = dashboard['dashboard']['panels']
    if len(panels) != 6:
        raise RuntimeError('Dashboard is incomplete')
    datasource = {'type': 'prometheus', 'uid': 'prometheus'}
    if any(panel.get('datasource') != datasource for panel in panels):
        raise RuntimeError('Dashboard panels do not use the demo Prometheus datasource')

    try:
        proxied = get(grafana + '/api/datasources/proxy/uid/prometheus' + query_path)
        instances = metric_instances(proxied)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise RuntimeError(f'Grafana datasource query failed: {error}') from error
    if not healthy & direct & instances:
        raise RuntimeError('Grafana datasource returned no metrics for a healthy demo exporter')


def main():
    deadline = time.monotonic() + 120
    last_error = None
    while time.monotonic() < deadline:
        try:
            check_stack()
            print('PASS: healthy exporter, six dashboard panels, and matching host metrics through Grafana')
            return
        except Exception as error:
            last_error = error
            time.sleep(3)
    raise SystemExit(f'Demo failed: {last_error}')


if __name__ == '__main__':
    main()
