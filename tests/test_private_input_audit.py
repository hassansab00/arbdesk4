"""The audit explains integrity failures without repairing or fitting inputs."""
import copy
import json
import sys
from pathlib import Path

import private_input_audit as audit
import private_archive_snapshot as archive
sys.path.insert(0, str(archive.SOURCE_ROOT / 'tools'))
from test_current_forecast_cycle import case
from wxpredict import arrival_dataset, current_calls


def test_signed_zero_diagnosis_never_changes_stored_vectors(tmp_path, monkeypatch):
    call, packet, _ = case()
    original = dict(packet['row'], clim_peak_hour=-0.0)
    packet['row_sha256'] = current_calls.digest(original)
    call['input_sha256'] = packet['row_sha256']
    packet['row']['clim_peak_hour'] = 0.0
    capture = dict(kind=current_calls.inputs.KIND, key=call['input_key'], capture_id='1',
                   captured_at='2026-10-24T12:00:01Z', written_at='2026-10-24T12:00:01Z', payload=packet)
    before = json.dumps([call, capture], sort_keys=True)
    monkeypatch.setattr(audit.candidate, 'activate', lambda root: 'a'*40)
    monkeypatch.setenv('AD4_PRIVATE_ARCHIVE_TOKEN', 'fixture')
    def rows(table, *args, **kwargs):
        return [call] if table == 'prediction_checkpoints' else [capture]
    monkeypatch.setattr(arrival_dataset, 'mirrored_rows', rows)
    monkeypatch.setattr(audit.store, 'publish', lambda *a, **k: 1)
    audit.audit(tmp_path)
    doc = json.loads(next((tmp_path / 'data/eval/wxpredict/cycles').glob('*.json')).read_text())
    assert doc['counts']['packet_self_mismatch'] == 1
    assert doc['counts']['single_signed_zero_loss'] == 1
    assert doc['mismatches'][0]['signed_zero_matches'] == ['clim_peak_hour']
    assert doc['changes_inputs'] is False and doc['changes_serving'] is False
    assert json.dumps([call, capture], sort_keys=True) == before
