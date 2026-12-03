"""Scheduled model workers cannot publish proprietary files to public source."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def workflow(name):
    return yaml.safe_load((ROOT / '.github/workflows' / name).read_text())


def test_candidate_writer_is_serialized_private_and_keeps_fit_gates():
    job = workflow('pipeline_daily.yml')['jobs']['candidate']
    assert job['permissions']['contents'] == 'read'
    assert 'runner.' not in str(job['env'])
    assert job['concurrency'] == dict(group='ad4-private-archive-writer', **{'cancel-in-progress':False})
    steps = {s['id']:s for s in job['steps'] if 'id' in s}
    assert "steps.plan.outputs.fit == 'true'" in steps['fit']['if']
    assert "steps.bootstrap_plan.outputs.fit != 'true'" in steps['fit']['if']
    assert "steps.current_plan.outputs.fit == 'true'" in steps['current_fit']['if']
    runs = '\n'.join(s.get('run','') for s in job['steps'])
    assert 'git push' not in runs and 'GITHUB_TOKEN' not in str(job)
    assert '--stage city' in runs and '--stage current_plan' in runs and '--seed' in runs


def test_live_workers_require_private_model_preparation_and_refuse_public_fallback():
    for name, jobname in (('tick.yml','tick'), ('pipeline_intraday.yml','intraday')):
        job = workflow(name)['jobs'][jobname]
        assert job['env']['AD4_PRIVATE_MODEL_COMMIT'] == 'unavailable'
        prep = next(s for s in job['steps'] if 'private_capture_prepare.py' in s.get('run',''))
        assert '--with-models' in prep['run']
        runs = '\n'.join(s.get('run','') for s in job['steps'])
        assert 'private_model_runner.py' in runs
    # Intraday delegates its 02:36 score receipt to Archive Observations. The
    # private preservation job must actually own it, not the disabled job.
    job = workflow('archive_observations.yml')['jobs']['private_preservation']
    runs = '\n'.join(s.get('run','') for s in job['steps'])
    assert 'private_model_runner.py scripts/predictive_validation.py --score-only' in runs
    assert 'scripts/storage_acceptance.py' in runs


def test_provenance_tracks_real_city_learning_and_excludes_prediction_rehearsals():
    from tools.gen_provenance import build
    owners = build()
    assert any(o['file']=='pipeline_daily.yml' and o['how']=='scripts/predictive_validation.py'
               for o in owners['derived_city_prediction_validation'])
    assert all(o['file']!='private_candidate_proof.yml' for o in owners['prediction_checkpoints'])
    assert all(o['file'] not in ('archive_observations.yml','pipeline_intraday.yml')
               for o in owners['derived_wx_city_calibration'])
