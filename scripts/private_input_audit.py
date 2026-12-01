"""Diagnose frozen-input integrity without modifying or fitting any record."""
import collections
import datetime as dt
import json
import os
from pathlib import Path
import sys

import private_candidate as candidate
import private_model_store as store
from archive_files import publish_immutable


def audit(root):
    candidate.activate(root)
    from wxpredict import arrival_dataset as arrival, current_calls as calls, current_cycle
    night = str(dt.datetime.now(dt.timezone.utc).date())
    p = current_cycle.window(night)
    first, last = p['train_first'], p['evaluation_last']
    through = calls.inputs.unix(night + 'T00:00:00Z')
    start = calls.inputs.unix(first + 'T00:00:00Z') - 2 * 86400
    source = arrival.first_calls(arrival.mirrored_rows('prediction_checkpoints', start, through),
                                 first, last, calls.CHECKPOINTS)
    keys = {c.get('input_key') for c in source if c.get('input_key')}
    versions = collections.defaultdict(list)
    for row in arrival.mirrored_rows('live_capture', start, through,
            where=lambda r:r['kind'] == calls.inputs.KIND and r['key'] in keys):
        versions[row['key']].append(row)
    counts = collections.Counter()
    mismatches = []
    for call in source:
        if not call.get('frozen_at') or not call.get('input_key') or not call.get('raw_probs'):
            counts['missing_frozen_lineage'] += 1
            continue
        eligible = [r for r in versions[call['input_key']] if r.get('written_at')
                    and calls.inputs.unix(r['written_at']) <= calls.inputs.unix(call['frozen_at'])]
        if not eligible:
            counts['missing_packet'] += 1
            continue
        selected = max(eligible, key=lambda r:(calls.inputs.unix(r['captured_at']), int(r['capture_id'])))
        packet = calls.object_of(selected['payload'])
        if packet.get('policy') != calls.INPUT_POLICY:
            counts['different_policy'] += 1
            continue
        row = packet['row']
        self_ok = calls.digest(row) == packet['row_sha256']
        call_ok = packet['row_sha256'] == call.get('input_sha256')
        if self_ok and call_ok:
            counts['matching_hashes'] += 1
            continue
        matches = []
        for other in eligible:
            payload = calls.object_of(other['payload'])
            if (payload.get('policy') == calls.INPUT_POLICY and payload.get('row_sha256') == call.get('input_sha256')
                    and calls.digest(payload['row']) == payload['row_sha256']):
                matches.append(other['capture_id'])
        zeroes = [k for k,v in row.items() if type(v) is float and v == 0]
        # Diagnostic only: test signed-zero formatting loss. No transformed
        # row is written or returned to training, and original hashes remain.
        signed_zero_matches = []
        for k in zeroes:
            copy = dict(row);copy[k] = -0.0
            if calls.digest(copy) == packet['row_sha256']:
                signed_zero_matches.append(k)
        counts['hash_mismatches'] += 1
        counts['packet_self_mismatch'] += not self_ok
        counts['call_packet_mismatch'] += not call_ok
        counts['has_exact_on_time_alternative'] += bool(matches)
        counts['single_signed_zero_loss'] += bool(signed_zero_matches)
        mismatches.append(dict(checkpoint_id=call['checkpoint_id'], input_key=call['input_key'],
            capture_id=selected['capture_id'], packet_self_hash_matches=self_ok, call_packet_hash_matches=call_ok,
            packet_sha256=packet['row_sha256'], call_sha256=call.get('input_sha256'), stored_row_sha256=calls.digest(row),
            exact_on_time_versions=matches, float_zero_fields=zeroes, signed_zero_matches=signed_zero_matches))
    doc = dict(schema=1, counts=dict(counts), first=first, last=last, mismatches=mismatches,
               changes_inputs=False, changes_serving=False)
    path = Path(root) / 'data/eval/wxpredict/cycles' / ('private-input-audit-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    publish_immutable(path, (json.dumps(doc, sort_keys=True, indent=2) + '\n').encode())
    store.publish(root, os.environ['AD4_PRIVATE_ARCHIVE_TOKEN'], stage='input_integrity_audit')
    print(json.dumps(dict(ok=True, counts=dict(counts), changes_inputs=False, changes_serving=False)))


if __name__ == '__main__':
    audit(sys.argv[1])
