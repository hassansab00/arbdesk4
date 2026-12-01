"""Recover only signed-zero JSON formatting proved by the original row hash.

Postgres JSONB normalizes -0.0 to 0.0. The original checksum commits to the
signs before storage. Search only float-zero signs, never other values, types,
fields, hashes or timestamps. A missing exact preimage leaves evidence intact
for the original validator to refuse. Original archive files are never changed.
"""
import datetime as dt
import copy
import hashlib
import itertools
import json
from pathlib import Path
import re

RECOVERIES = {}
MAX_ZERO_FIELDS = 12


def digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def zero_paths(value, path=()):
    if type(value) is float and value == 0.0:
        yield path
    elif isinstance(value, dict):
        for key in sorted(value):
            yield from zero_paths(value[key], (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from zero_paths(item, (*path, index))


def recover(packet):
    if not isinstance(packet, dict) or not isinstance(packet.get('row'), dict):
        return packet, None
    expected = packet.get('row_sha256')
    if not isinstance(expected, str) or not re.fullmatch('[a-f0-9]{64}', expected):
        return packet, None
    row = packet['row']
    if digest(row) == expected:
        return packet, None
    fields = list(zero_paths(row))
    if not fields or len(fields) > MAX_ZERO_FIELDS:
        return packet, None
    for count in range(1, len(fields) + 1):
        for signs in itertools.combinations(fields, count):
            restored = copy.deepcopy(row)
            for path in signs:
                node = restored
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = -0.0
            if digest(restored) == expected:
                return dict(packet, row=restored), dict(original_row_sha256=expected,
                    stored_row_sha256=digest(row), signed_zero_paths=[list(p) for p in signs],
                    numeric_values_changed=False)
    return packet, None


def payload(value, identity):
    packet = json.loads(value) if isinstance(value, str) else value
    restored, proof = recover(packet)
    if proof is None:
        return value
    proof = dict(proof, capture_identity=str(identity))
    key = digest(proof)
    RECOVERIES[key] = proof
    return json.dumps(restored, sort_keys=True, separators=(',', ':')) if isinstance(value, str) else restored


def preserve_receipt(root):
    if not RECOVERIES:
        return
    from archive_files import publish_immutable
    doc = dict(schema=1, policy='exact-original-row-sha256-signed-zero-v1',
               recoveries=[RECOVERIES[k] for k in sorted(RECOVERIES)], changes_stored_inputs=False,
               changes_numeric_values=False, changes_serving=False)
    path = Path(root) / 'data/eval/wxpredict/cycles' / ('private-input-encoding-' +
        dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    publish_immutable(path, (json.dumps(doc, sort_keys=True, indent=2) + '\n').encode())
