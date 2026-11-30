"""Manual recovery must restore real labels and all station prerequisites."""
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_recovery_is_opt_in_and_runs_the_real_ingest_then_cache_then_full_fit():
    doc = yaml.safe_load((ROOT / '.github/workflows/pipeline_intraday.yml').read_text())
    steps = doc['jobs']['intraday']['steps']
    named = {s.get('id'): s for s in steps if s.get('id')}
    obs = named['recovery_observations']
    assert "refit_station_model == 'true'" in obs['if']
    assert "dry_run != 'true'" in obs['if']
    assert obs['run'] == 'python scripts/ingest_observations.py 3'
    assert "steps.recovery_observations.outcome == 'success'" in named['recovery_cache']['if']
    assert 'refresh_feature_cache(days=5)' in named['recovery_cache']['run']
    assert "steps.recovery_cache.outcome == 'success'" in named['recovery_corrections']['if']
    assert named['recovery_corrections']['run'] == 'python scripts/station_correction.py'
    assert "steps.recovery_corrections.outcome == 'success'" in named['recovery_mos']['if']
    assert named['recovery_mos']['run'] == 'python scripts/station_mos.py'
    assert [steps.index(named[k]) for k in ('recovery_observations', 'recovery_cache', 'recovery_corrections', 'recovery_mos')] == sorted(steps.index(named[k]) for k in ('recovery_observations', 'recovery_cache', 'recovery_corrections', 'recovery_mos'))
    refresh = next(s for s in steps if s.get('name') == 'Refresh early weather inputs with the existing fitted parameters')
    assert "refit_station_model != 'true'" in refresh['if']
    assert "steps.recovery_mos.outcome == 'success'" in refresh['if']
    assert not any('delete ' in s.get('run', '').lower() or 'prune' in s.get('run', '') for s in named.values())


def test_provenance_does_not_advertise_a_disabled_writer(tmp_path, monkeypatch):
    import tools.gen_provenance as gen
    folder = tmp_path / '.github/workflows'
    folder.mkdir(parents=True)
    (folder / 'preserve.yml').write_text('''name: Preserve
on:
  workflow_dispatch: {}
jobs:
  private:
    steps:
      - run: python scripts/private_archive_incremental.py
  legacy:
    if: ${{ false }}
    steps:
      - run: python scripts/station_mos.py
''')
    monkeypatch.setattr(gen, 'ROOT', str(tmp_path))
    assert gen._yaml_workflows()['preserve.yml']['scripts'] == ['private_archive_incremental']
