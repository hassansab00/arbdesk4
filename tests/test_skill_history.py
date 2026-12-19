"""The backtest's skill row standing at an instant, as if derived_forecast_skill
had never been pruned (scripts/skill_history.py, 19 Dec).

The forecast_skill archive dataset moves superseded rows older than 14 days
out of the database; the newest row of each city, lead and evidence scope
stays. The backtest asks for the newest verified row at or before an
evaluation instant, so below the cut the answer can be an archived row.
"""
import csv
import datetime as dt
import gzip
import io
from pathlib import Path

import pytest

import archive_observations as ao
import private_capture_prepare as prep
import skill_history as sh
import weather_history as wh

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
SCOPE = "verified_outcomes_v1"
FILE = "data/archive/forecast_skill/forecast_skill-2026-10-01-to-2026-11-20-" + "a" * 64 + ".csv.gz"


def _write(root, rows):
    path = root / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=ao.TABLES["forecast_skill"]["columns"], extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: ao._cell(v) for k, v in r.items()})
    path.write_bytes(gzip.compress(buf.getvalue().encode()))


def _row(city, lead, at, mae, scope=SCOPE):
    return {"city_key": city, "computed_at": at, "lead_days": lead, "n_days": 30,
            "mae_c": mae, "bias_c": 0.25, "evidence_scope": scope}


class FakeRest:
    """The database after a prune: what rest() would answer."""

    def __init__(self, rows, cut):
        self.rows, self.cut, self.calls = rows, cut, []

    def __call__(self, path, params):
        self.calls.append(path)
        p = dict(params)
        if path == "ingest_log":
            if self.cut is None:
                return []
            return [{"finished_at": "2026-12-05T02:40:00+00:00",
                     "detail": {"archived_through": self.cut, "file": FILE}}]
        assert path == "derived_forecast_skill"
        at = dt.datetime.fromisoformat(p["computed_at"][4:])
        hits = [r for r in self.rows
                if r["city_key"] == p["city_key"][3:] and str(r["lead_days"]) == p["lead_days"][3:]
                and r["evidence_scope"] == p["evidence_scope"][3:]
                and dt.datetime.fromisoformat(r["computed_at"]) <= at]
        hits.sort(key=lambda r: r["computed_at"], reverse=True)
        return [{k: r[k] for k in sh.SELECT} for r in hits[:1]]


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.delenv("AD4_PRIVATE_ARCHIVE_READ_ROOT", raising=False)
    sh.reset()
    yield
    sh.reset()


ALL = [_row("london", 1, "2026-10-01T06:00:00+00:00", 1.5),
       _row("london", 1, "2026-11-01T06:00:00+00:00", 1.2),
       _row("london", 1, "2026-12-10T06:00:00+00:00", 0.9),
       _row("london", 1, "2026-10-20T06:00:00+00:00", 2.0, scope=None)]
# The prune at a cut of 2026-11-21: the two older verified rows were
# superseded and left; the newest of each scope stayed.
KEPT = [ALL[2], ALL[3]]
GONE = [ALL[0], ALL[1]]


def test_the_answer_is_the_one_before_the_prune(tmp_path):
    _write(tmp_path, GONE)
    before = FakeRest(ALL, None)
    after = FakeRest(KEPT, "2026-11-21T02:40:00+00:00")
    for at in ("2026-09-30T12:00:00+00:00", "2026-10-15T12:00:00+00:00", "2026-11-05T12:00:00+00:00",
               "2026-11-30T12:00:00+00:00", "2026-12-11T12:00:00+00:00"):
        t = dt.datetime.fromisoformat(at)
        sh.reset()
        want = sh.as_of("london", 1, t, scope=SCOPE, rest_fn=before, root=str(tmp_path))
        sh.reset()
        got = sh.as_of("london", 1, t, scope=SCOPE, rest_fn=after, root=str(tmp_path))
        assert got == want, at
    # The archive's numbers come back as numbers, as rest() returned them.
    sh.reset()
    got = sh.as_of("london", 1, dt.datetime(2026, 11, 5, 12, tzinfo=UTC), scope=SCOPE,
                   rest_fn=after, root=str(tmp_path))
    assert got["mae_c"] == 1.2 and got["n_days"] == 30 and got["bias_c"] == 0.25


def test_above_the_cut_the_database_alone_answers(tmp_path):
    """A database row measured after the cut's day cannot be beaten by an
    archived one: no file is opened, and none need be in the checkout."""
    rest = FakeRest(KEPT, "2026-11-21T02:40:00+00:00")
    got = sh.as_of("london", 1, dt.datetime(2026, 12, 11, tzinfo=UTC), scope=SCOPE,
                   rest_fn=rest, root=str(tmp_path))
    assert got["mae_c"] == 0.9 and sh.stats["files_opened"] == 0


def test_never_pruned_is_the_database_read(tmp_path):
    rest = FakeRest(ALL, None)
    got = sh.as_of("london", 1, dt.datetime(2026, 10, 15, tzinfo=UTC), scope=SCOPE,
                   rest_fn=rest, root=str(tmp_path))
    assert got["mae_c"] == 1.5 and sh.stats["files_opened"] == 0


def test_a_checkout_without_the_cuts_file_refuses(tmp_path):
    """Reading on would answer with no row, or an older one, without saying so."""
    rest = FakeRest(KEPT, "2026-11-21T02:40:00+00:00")
    with pytest.raises(wh.StaleCheckout):
        sh.as_of("london", 1, dt.datetime(2026, 11, 5, tzinfo=UTC), scope=SCOPE,
                 rest_fn=rest, root=str(tmp_path))


def test_a_prune_during_the_run_stops_the_date(tmp_path):
    _write(tmp_path, GONE)
    rest = FakeRest(KEPT, "2026-11-21T02:40:00+00:00")
    sh.as_of("london", 1, dt.datetime(2026, 11, 5, tzinfo=UTC), scope=SCOPE,
             rest_fn=rest, root=str(tmp_path))
    rest.cut = "2026-11-22T02:40:00+00:00"
    with pytest.raises(wh.StaleCheckout):
        sh.confirm_cut(rest)
    sh.confirm_cut(rest)  # nothing read since: nothing to confirm


def test_the_backtest_reads_skill_through_it():
    runner = (ROOT / "scripts" / "backtest" / "runner.py").read_text()
    assert 'skill_history.as_of(city_key, lead_days, as_of,' in runner
    assert 'scope="verified_outcomes_v1"' in runner
    assert 'rest("derived_forecast_skill"' not in runner
    assert "skill_history.confirm_cut(rest)" in runner


def test_the_jobs_that_run_the_backtest_mount_the_dataset():
    """backtest.yml runs queued backtests; pipeline_daily's daily job does too."""
    assert prep.HISTORY["forecast_skill"] == ao.TABLES["forecast_skill"]["table"]
    for wf in ("backtest.yml", "pipeline_daily.yml"):
        text = (ROOT / ".github" / "workflows" / wf).read_text()
        assert "scripts/backtest/runner.py" in text
        line = next(l for l in text.splitlines() if "private_capture_prepare.py" in l)
        assert "forecast_skill" in line.split("--with-history", 1)[1].split()[0]


def test_a_dataset_not_archived_yet_mounts_nothing_and_others_still_must_exist():
    """Before the first prune the private index has no forecast_skill entry:
    the mount goes on without it (the reader reads the database alone).
    Any other missing dataset still refuses."""
    src = (ROOT / "scripts" / "private_capture_prepare.py").read_text()
    # Later datasets (model_predictions, hit_forecasts; 22 Dec) join it.
    assert "forecast_skill" in prep.NOT_YET_ARCHIVED
    assert prep.NOT_YET_ARCHIVED <= set(prep.HISTORY)
    body = src[src.index("def history_paths"):src.index("def prepare(")]
    assert "if name not in index and name in NOT_YET_ARCHIVED:" in body
