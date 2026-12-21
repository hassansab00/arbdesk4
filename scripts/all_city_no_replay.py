"""All-City NO Price Filter: replay a target date from the private archive's original-side receipts.

    python scripts/all_city_no_replay.py --archive ../arbdesk4-archive-001 --target 2026-12-19

Reads only archived calls, quotes and books (data/mirror/original_side_evidence), in
timestamp order, and prints the decision with its source ids. Nothing is written and
no price is fetched: a cohort the archive does not hold is reported as missing.
"""
import argparse
import csv
import glob
import gzip
import json
import os
import sys

from all_city_no import evaluate

csv.field_size_limit(10 ** 9)
ENTITIES = ('original_side_calls', 'original_side_quotes', 'original_side_books')


def load(archive):
    out = {e: [] for e in ENTITIES}
    for path in sorted(glob.glob(os.path.join(archive, 'data', 'mirror', 'original_side_evidence', '*.csv.gz'))):
        with gzip.open(path, 'rt', newline='') as handle:
            for row in csv.DictReader(handle):
                if row['entity'] in out:
                    out[row['entity']].append(json.loads(row['source_json']))
    books = {}
    for b in out['original_side_books']:
        payload = b['payload'] if isinstance(b['payload'], dict) else json.loads(b['payload'])
        books[b['snapshot_id']] = payload
    return out['original_side_calls'], out['original_side_quotes'], books


def decide_from_archive(archive, target):
    calls, quotes, books = load(archive)
    firsts = evaluate.first_calls(calls, target)
    if not firsts:
        raise SystemExit(f'the archive holds no d1_eve call for {target}')
    return evaluate.decide(target, calls, quotes, books, evidence_complete=len(firsts) >= 47)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--archive', required=True)
    p.add_argument('--target', required=True)
    args = p.parse_args(argv)
    d = decide_from_archive(args.archive, args.target)
    d = dict(d, candidates=[{k: v for k, v in c.items() if k in ('city_key', 'call_id', 'status', 'reason', 'clock',
                                                                  'edge', 'all_in', 'shares')} for c in d['candidates']])
    print(json.dumps(d, default=str, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
