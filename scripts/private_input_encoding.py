"""Recover only signed-zero JSON formatting proved by the original row hash.

Postgres JSONB normalizes -0.0 to 0.0. The original checksum commits to the
signs before storage. Search only float-zero signs, never other values, types,
fields, hashes or timestamps. A missing exact preimage leaves evidence intact
for the original validator to refuse. Original archive files are never changed.
"""
import datetime as dt
import copy
import hashlib
import json
from pathlib import Path
import re

RECOVERIES = {}
# Moscow noon on 30 Dec stood at 0 degrees with 13 zeros, one over the old limit of 12, and stopped the
# current-forecast check on 1 and 2 Jan. The search below shares each prefix's hash, so 2**20 stays in seconds.
MAX_ZERO_FIELDS = 20
MARK = '\x00signed-zero\x00'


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


def written(row, paths, value):
    out = copy.deepcopy(row)
    for path in paths:
        node = out
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return out


def zero_signs(row, fields, expected):
    """The zeros whose minus sign gives the row's original hash, or None. fields are in the order JSON writes them."""
    encoded = json.dumps(written(row, fields, MARK), sort_keys=True, separators=(',', ':'), allow_nan=False)
    parts = [p.encode() for p in encoded.split(json.dumps(MARK))]
    if len(parts) != len(fields) + 1:
        return None                                      # the row holds the mark itself: refuse
    wanted = bytes.fromhex(expected)

    def search(state, at):
        if at == len(fields):
            return () if state.digest() == wanted else None
        for zero in (b'0.0', b'-0.0'):
            ahead = state.copy()
            ahead.update(zero + parts[at + 1])
            found = search(ahead, at + 1)
            if found is not None:
                return found if zero == b'0.0' else (fields[at], *found)
        return None

    return search(hashlib.sha256(parts[0]), 0)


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
    signs = zero_signs(row, fields, expected)
    if signs is None:
        return packet, None
    restored = written(row, signs, -0.0)
    if digest(restored) != expected:
        return packet, None
    return dict(packet, row=restored), dict(original_row_sha256=expected,
        stored_row_sha256=digest(row), signed_zero_paths=[list(p) for p in signs],
        numeric_values_changed=False)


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
