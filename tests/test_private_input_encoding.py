"""Storage recovery requires the original checksum, including every zero sign."""
import copy
import json
import math
from pathlib import Path
import sys

import pytest

import private_input_encoding as encoding


def test_multiple_signed_zeroes_are_recovered_only_with_exact_original_hash():
    original = dict(a=-0.0, b=0.0, c=-0.0, d=3.5, unchanged='original')
    stored = dict(a=0.0, b=0.0, c=0.0, d=3.5, unchanged='original')
    packet = dict(row=stored, row_sha256=encoding.digest(original), timestamp='original')
    before = json.dumps(packet)
    restored, proof = encoding.recover(packet)
    assert encoding.digest(restored['row']) == packet['row_sha256']
    assert proof['signed_zero_paths'] == [['a'], ['c']] and proof['numeric_values_changed'] is False
    assert math.copysign(1, restored['row']['a']) == -1 and math.copysign(1, restored['row']['b']) == 1
    assert restored['row'] == stored and restored['timestamp'] == packet['timestamp']
    assert json.dumps(packet) == before


@pytest.mark.parametrize('problem', ['different_value', 'different_type', 'different_hash', 'too_many_zeroes'])
def test_corruption_is_never_repaired_or_accepted(problem):
    original = dict(a=-0.0, b=2.5)
    packet = dict(row=dict(a=0.0, b=2.5), row_sha256=encoding.digest(original))
    if problem == 'different_value':packet['row']['b'] = 2.6
    if problem == 'different_type':packet['row']['a'] = 0
    if problem == 'different_hash':packet['row_sha256'] = 'f' * 64
    if problem == 'too_many_zeroes':
        packet['row'] = {str(k):0.0 for k in range(encoding.MAX_ZERO_FIELDS+1)}
    before = copy.deepcopy(packet)
    restored, proof = encoding.recover(packet)
    assert restored is packet and proof is None and packet == before


def test_already_valid_input_is_unchanged_and_recovery_receipts_do_not_rewrite_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(encoding, 'RECOVERIES', {})
    row = dict(a=-0.0)
    packet = dict(row=row, row_sha256=encoding.digest(row))
    assert encoding.recover(packet) == (packet, None)
    raw = json.dumps(dict(packet, row=dict(a=0.0)))
    result = encoding.payload(raw, 'synthetic-capture')
    assert encoding.digest(json.loads(result)['row']) == packet['row_sha256']
    encoding.preserve_receipt(tmp_path)
    doc = json.loads(next(tmp_path.rglob('*.json')).read_text())
    assert not doc['changes_stored_inputs'] and not doc['changes_numeric_values']
    assert doc['recoveries'][0]['capture_identity'] == 'synthetic-capture'


def test_the_unchanged_frozen_input_validator_requires_and_accepts_the_exact_preimage():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
    from test_current_forecast_cycle import case
    from wxpredict import current_calls as calls
    call, original, outcome = case()
    original['row'].update(t_0600_c=-0.0, precip_3h_in=-0.0)
    original['row_sha256'] = encoding.digest(original['row'])
    call['input_sha256'] = original['row_sha256']
    stored = copy.deepcopy(original)
    stored['row'].update(t_0600_c=0.0, precip_3h_in=0.0)
    def attach(packet):
        return calls.attach(call, packet, '2026-10-24T12:00:01Z', '2026-10-24T12:00:01Z', outcome,
                            calls.inputs.unix('2026-10-26T00:00:00Z'))
    with pytest.raises(ValueError, match='hash mismatch'):
        attach(stored)
    recovered, proof = encoding.recover(stored)
    assert proof['signed_zero_paths'] == [['precip_3h_in'], ['t_0600_c']]
    assert attach(recovered) == attach(original)


def test_nested_authority_input_encoding_is_part_of_the_same_original_checksum():
    original = dict(rmax_c=-0.0, authority_input=dict(rmax_c=-0.0, rmax_unit=0), series=[-0.0,0.0])
    stored = dict(rmax_c=0.0, authority_input=dict(rmax_c=0.0, rmax_unit=0), series=[0.0,0.0])
    packet = dict(row=stored, row_sha256=encoding.digest(original))
    recovered, proof = encoding.recover(packet)
    assert encoding.digest(recovered['row']) == encoding.digest(original)
    assert proof['signed_zero_paths'] == [['authority_input','rmax_c'], ['rmax_c'], ['series',0]]
    assert stored['authority_input']['rmax_c'] == 0.0 and math.copysign(1,stored['authority_input']['rmax_c']) == 1


def test_a_call_at_zero_degrees_with_more_than_twelve_zeros_is_recovered():
    """Moscow noon on 30 Dec held 13 zeros, was refused, and stopped the check on 1 and 2 Jan."""
    for count in (13, encoding.MAX_ZERO_FIELDS):
        original = {f'zero{i:02}': -0.0 if i % 3 == 0 else 0.0 for i in range(count)} | dict(t=7.25, name='moscow')
        packet = dict(row={k: 0.0 if v == 0 else v for k, v in original.items() if k != 'name'} | dict(name='moscow'),
                      row_sha256=encoding.digest(original))
        recovered, proof = encoding.recover(packet)
        assert encoding.digest(recovered['row']) == packet['row_sha256']
        assert proof['signed_zero_paths'] == [[f'zero{i:02}'] for i in range(0, count, 3)]


def test_a_row_that_holds_the_search_mark_is_refused():
    original = dict(a=-0.0, b=encoding.MARK)
    packet = dict(row=dict(a=0.0, b=encoding.MARK), row_sha256=encoding.digest(original))
    assert encoding.recover(packet) == (packet, None)
