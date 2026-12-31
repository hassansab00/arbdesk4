#!/usr/bin/env python3
"""How much Supabase sent the Actions jobs, from their own logs.

Every process that reads Supabase through scripts/common.py ends with one
`[supabase-received]` line (bytes over the wire, compressed). This adds them up
per workflow over a window. It does NOT see what the site or n8n read.

  python3 tools/supabase_received.py --hours 24
"""
import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import json
import re
import subprocess

REPO = 'hassansab00/arbdesk4'
LINE = re.compile(r'\[supabase-received\] (\{.*\})')


def parse(text):
    return [json.loads(x) for x in LINE.findall(text)]


def add(lines):
    total, n, top = 0, 0, collections.Counter()
    for x in lines:
        total += x['bytes']
        n += x['requests']
        top.update(x['top'])
    return total, n, top


def gh(path):
    return subprocess.run(['gh', 'api', path], capture_output=True, text=True, check=True).stdout


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--hours', type=float, default=24)
    hours = p.parse_args().hours
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    jobs, page = [], 1
    while True:
        runs = json.loads(gh(f"repos/{REPO}/actions/runs?per_page=100&page={page}"
                             f"&created=>={since:%Y-%m-%dT%H:%M:%SZ}"))['workflow_runs']
        for r in runs:
            if r['status'] == 'completed' and not r['path'].endswith('tests.yml'):
                for j in json.loads(gh(f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page=100"))['jobs']:
                    jobs.append((r['path'].rsplit('/', 1)[-1], j['id'], j['conclusion']))
        if len(runs) < 100:
            break
        page += 1
    jobs = [j for j in jobs if j[2] != 'skipped']

    def read(job):
        try:
            return job[0], parse(gh(f"repos/{REPO}/actions/jobs/{job[1]}/logs")), None
        except subprocess.CalledProcessError as e:
            return job[0], [], e.stderr[:120]
    by, unread = collections.defaultdict(list), 0
    with cf.ThreadPoolExecutor(8) as pool:
        for name, lines, error in pool.map(read, jobs):
            by[name] += lines
            unread += error is not None
    grand = add([x for v in by.values() for x in v])
    print(f"{hours:g} h: {len(jobs)} jobs, {unread} logs unread")
    for name, lines in sorted(by.items(), key=lambda kv: -add(kv[1])[0]):
        total, n, _ = add(lines)
        print(f"  {total / 1e6:9.1f} MB  {n:6d} requests  {name}")
    print(f"  {grand[0] / 1e6:9.1f} MB  {grand[1]:6d} requests  TOTAL"
          f"  ({grand[0] / 1e9 * 30 * 24 / hours:.2f} GB in 30 days at this rate)")
    for k, v in grand[2].most_common(15):
        print(f"      {v / 1e6:9.1f} MB  {k}")


if __name__ == '__main__':
    main()
