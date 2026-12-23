"""A trade leaves once the mirror has it, not a night later (27 Dec;
sql/ad4_trades_mirror_reach.sql, migration 20261229020000).

The private preservation job copies trades_observed a whole UTC day by
ingested_at up to the night's own midnight before private_retirement runs, so
the trades export and prune_trades take every trade ingested before the
committed mirror's reach (at most the midnight that ends the cutoff's UTC day)
where the database takes p_ingested_before; elsewhere the bound stays the
midnight that opens the cutoff's day. The traded_at cutoff is unchanged. The
database half is proved in tests/database/trades-mirror-reach.cjs.
"""

import datetime as dt
import json
import re
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402

UTC = dt.timezone.utc
SQL = (ROOT / "sql" / "ad4_trades_mirror_reach.sql").read_text(encoding="utf-8")
MIGRATION = ROOT / "supabase" / "migrations" / "20261229020000_trades_leave_at_the_mirrors_reach.sql"
SPEC = ao.TABLES["trades"]


def _order():
    return [line.strip() for line in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()
            if line.strip() and not line.strip().startswith("#")]


def test_the_migration_is_the_sql_file_and_installs_after_what_it_restates():
    assert MIGRATION.read_text(encoding="utf-8") == SQL
    order = _order()
    me = order.index("ad4_trades_mirror_reach.sql")
    for before in ("ad4_rpc.sql", "ad4_13_reconcile.sql", "ad4_65_prune_trades.sql"):
        assert order.index(before) < me, before
    assert order[-1] == "ad4_forecast_outcome_totals.sql"


def test_the_database_tests_run_the_harness():
    pkg = json.loads((ROOT / "tests" / "database" / "package.json").read_text(encoding="utf-8"))
    assert "node trades-mirror-reach.cjs" in pkg["scripts"]["test"]


def test_one_prune_trades_with_every_guard_and_the_new_bound():
    assert "drop function if exists public.prune_trades(integer, boolean, timestamptz, bigint);" in SQL
    assert len(re.findall(r"create or replace function public\.prune_trades\(", SQL)) == 1
    assert "p_ingested_before timestamptz default null" in SQL
    # the count, the presence guard, the refresh guard, the kept count and the
    # delete take one bound
    assert SQL.count("ingested_at < v_mirrored") == 5
    assert "not (traded_at < v_before and ingested_at < v_mirrored) or traded_at is null" in SQL
    # without the argument, the bound of 20260929000000
    assert "v_mirrored timestamptz := v_day_start;" in SQL
    assert "v_day_start timestamptz := (date_trunc('day', v_before at time zone 'UTC')) at time zone 'UTC';" in SQL
    # never past the end of the cutoff's day, never to come, a whole day
    assert "p_ingested_before > v_day_start + interval '1 day' or p_ingested_before > now()" in SQL
    assert "is not a UTC midnight" in SQL
    # unchanged guards
    assert "p_keep_days < 1 or p_keep_days * 24 < v_lookback" in SQL
    assert "now() - make_interval(days => p_keep_days)" in SQL
    assert "the trade ingest still reads from" in SQL
    assert "p_expected_rows is required for a committed prune" in SQL
    assert "lock table public.trades_observed in share row exclusive mode" in SQL
    assert "archive_daily_city_presence" in SQL
    assert "refresh_derived has not run since" in SQL
    assert ("revoke execute on function public.prune_trades(integer, boolean, timestamptz, bigint, timestamptz) "
            "from public, anon, authenticated;") in SQL
    assert "create or replace function public.prune_trades_takes_mirror_reach()" in SQL


def test_the_spec_names_the_function_the_sql_creates():
    assert SPEC["mirror_reach_rpc"] == "prune_trades_takes_mirror_reach"
    assert SPEC["mirrored_on"] == "ingested_at" and SPEC["mirror_first"]
    assert f"function public.{SPEC['mirror_reach_rpc']}()" in SQL
    others = [n for n, s in ao.TABLES.items() if s.get("mirror_reach_rpc") and n != "trades"]
    assert others == []


CUTOFF = dt.datetime(2026, 12, 26, 2, 41, 7, tzinfo=UTC)
OPENS = dt.datetime(2026, 12, 26, tzinfo=UTC)
ENDS = dt.datetime(2026, 12, 27, tzinfo=UTC)


def test_the_bound_is_the_mirrors_reach_at_most_the_end_of_the_cutoffs_day():
    assert ao.mirrored_before(SPEC, CUTOFF, ENDS, True) == ENDS
    assert ao.mirrored_before(SPEC, CUTOFF, ENDS + dt.timedelta(days=2), True) == ENDS
    # a mirror no further than the old bound, none, or a database not ready:
    # the old bound
    assert ao.mirrored_before(SPEC, CUTOFF, OPENS, True) == OPENS
    assert ao.mirrored_before(SPEC, CUTOFF, None, True) == OPENS
    assert ao.mirrored_before(SPEC, CUTOFF, ENDS, False) == OPENS
    # a dataset without the function never moves
    plain = {k: v for k, v in SPEC.items() if k != "mirror_reach_rpc"}
    assert ao.mirrored_before(plain, CUTOFF, ENDS, True) == OPENS


def test_ready_only_when_the_database_answers_true(monkeypatch):
    monkeypatch.setattr(ao, "_rpc", lambda fn, params=None: True)
    assert ao.mirror_reach_ready(SPEC) is True
    monkeypatch.setattr(ao, "_rpc", lambda fn, params=None: None)
    assert ao.mirror_reach_ready(SPEC) is False

    def missing(fn, params=None):
        raise RuntimeError("PGRST202")
    monkeypatch.setattr(ao, "_rpc", missing)
    assert ao.mirror_reach_ready(SPEC) is False
    assert ao.mirror_reach_ready(ao.TABLES["books"]) is False


def test_the_export_filters_on_the_bound_it_is_given(monkeypatch):
    seen = []
    monkeypatch.setattr(ao, "rest", lambda relation, params: seen.append(params) or [])
    ao.export_cold(SPEC, CUTOFF, ingested_before=ENDS)
    ao.export_cold(SPEC, CUTOFF)
    assert ("traded_at", f"lt.{CUTOFF.isoformat()}") in seen[0]
    assert ("ingested_at", f"lt.{ENDS.isoformat()}") in seen[0]
    assert ("ingested_at", f"lt.{OPENS.isoformat()}") in seen[1]


def _run_export(monkeypatch, tmp_path, have, ready):
    now = dt.datetime.now(UTC)
    calls, reads, manifests = [], [], []
    monkeypatch.setattr(ao, "_root", lambda: str(tmp_path))
    monkeypatch.setattr(ao, "effective_keep_days", lambda spec, override: (1, {"over": False}))
    monkeypatch.setattr(ao, "refresh_feature_cache", lambda *a, **k: None)
    monkeypatch.setattr(ao, "finish_stranded_export", lambda *a, **k: None)
    monkeypatch.setattr(ao, "mirrored_through", lambda table: have)
    monkeypatch.setattr(ao, "log_run", lambda *a, **k: None)

    def rpc(fn, params=None):
        calls.append((fn, params))
        if fn == SPEC["mirror_reach_rpc"]:
            if ready:
                return True
            raise RuntimeError("PGRST202")
        return {"ok": True, "would_delete": 3}
    monkeypatch.setattr(ao, "_rpc", rpc)

    def export(spec, cutoff, **kw):
        reads.append(kw.get("ingested_before"))
        return b"x", 3, "2026-12-25T01:00:00+00:00", "2026-12-26T01:00:00+00:00"
    monkeypatch.setattr(ao, "export_cold", export)
    monkeypatch.setattr(ao, "write_repo_archive", lambda name, asset, blob: str(tmp_path / "f.csv.gz"))
    monkeypatch.setattr(ao, "verify_repo_archive", lambda path, n: (n, True))
    monkeypatch.setattr(ao, "record_manifest", lambda *a, **k: manifests.append(k))
    pending = {}
    monkeypatch.setattr(ao, "load_pending", lambda: pending)
    monkeypatch.setattr(ao, "save_pending", lambda p: pending.update(p))
    rc = ao.export_one(SPEC, "trades", types.SimpleNamespace(keep_days=None))
    return rc, now, calls, reads, manifests, pending


def test_the_export_and_the_prune_take_the_mirrors_reach(monkeypatch, tmp_path):
    today = ao.utc_midnight(dt.datetime.now(UTC))
    rc, now, calls, reads, manifests, pending = _run_export(monkeypatch, tmp_path, today, True)
    assert rc == 0
    cutoff = ao.cutoff_for(SPEC, 1, now)
    want = min(ao.utc_midnight(cutoff) + dt.timedelta(days=1), today)
    assert reads == [want]
    preflight = [p for fn, p in calls if fn == "prune_trades"]
    assert len(preflight) == 1 and preflight[0]["p_ingested_before"] == want.isoformat()
    assert preflight[0]["p_dry_run"] is True
    assert manifests == [{"ingested_before": want}]
    assert pending["trades"]["ingested_before"] == want.isoformat()


def test_a_database_without_the_reach_keeps_the_old_call(monkeypatch, tmp_path):
    today = ao.utc_midnight(dt.datetime.now(UTC))
    rc, now, calls, reads, manifests, pending = _run_export(monkeypatch, tmp_path, today, False)
    assert rc == 0
    assert reads == [None], "the export took a bound the database does not apply"
    preflight = [p for fn, p in calls if fn == "prune_trades"]
    assert "p_ingested_before" not in preflight[0]
    assert "ingested_before" not in pending["trades"]
    assert manifests == [{"ingested_before": None}]


def test_a_mirror_at_the_old_bound_asks_nothing_new(monkeypatch, tmp_path):
    now = dt.datetime.now(UTC)
    opens = ao.utc_midnight(ao.cutoff_for(SPEC, 1, now))
    rc, now, calls, reads, manifests, pending = _run_export(monkeypatch, tmp_path, opens, True)
    assert rc == 0 and reads == [None]
    assert not [fn for fn, _ in calls if fn == SPEC["mirror_reach_rpc"]]


def test_the_prune_takes_the_bound_the_export_recorded(monkeypatch, tmp_path):
    seen = []
    entry = {"file": "f.csv.gz", "asset": "a", "rows": 3, "cutoff": CUTOFF.isoformat(),
             "keep_days": 1, "ingested_before": ENDS.isoformat()}
    monkeypatch.setattr(ao, "_root", lambda: str(tmp_path))
    monkeypatch.setattr(ao, "load_pending", lambda: {"trades": dict(entry)})
    monkeypatch.setattr(ao, "save_pending", lambda p: None)
    monkeypatch.setattr(ao, "verify_repo_archive", lambda path, n: (3, True))
    monkeypatch.setattr(ao, "is_committed", lambda rel: (True, None))
    monkeypatch.setattr(ao, "log_run", lambda *a, **k: None)
    monkeypatch.setattr(ao, "request_reclaim", lambda table: {})
    monkeypatch.setattr(ao, "_rpc", lambda fn, params=None: seen.append(params) or {"ok": True, "deleted": 3})
    assert ao.prune_one(SPEC, "trades", types.SimpleNamespace()) == 0
    assert seen[0]["p_ingested_before"] == ENDS.isoformat() and seen[0]["p_dry_run"] is False
    seen.clear()
    del entry["ingested_before"]
    assert ao.prune_one(SPEC, "trades", types.SimpleNamespace()) == 0
    assert "p_ingested_before" not in seen[0]


def test_a_stranded_export_is_probed_with_its_own_bound(monkeypatch, tmp_path):
    seen, queued = [], {}
    last = {"asset": "a", "rows": 3, "archived_through": CUTOFF.isoformat(),
            "archived_at": "2026-12-27T02:50:00+00:00", "ingested_before": ENDS.isoformat()}
    monkeypatch.setattr(ao, "_root", lambda: str(tmp_path))
    monkeypatch.setattr(ao, "newest_archive", lambda name: dict(last))
    monkeypatch.setattr(ao, "prune_was_recorded", lambda name, asset: False)
    monkeypatch.setattr(ao, "_rpc", lambda fn, params=None: seen.append(params) or {"ok": True, "would_delete": 3})
    monkeypatch.setattr(ao, "repo_archive_path", lambda name, asset: str(tmp_path / "f.csv.gz"))
    monkeypatch.setattr(ao, "verify_repo_archive", lambda path, n: (3, True))
    monkeypatch.setattr(ao, "is_committed", lambda rel: (True, None))
    monkeypatch.setattr(ao, "load_pending", lambda: queued)
    monkeypatch.setattr(ao, "save_pending", lambda p: None)
    assert ao.finish_stranded_export(SPEC, "trades", 1) == 0
    assert seen[0]["p_ingested_before"] == ENDS.isoformat()
    assert queued["trades"]["ingested_before"] == ENDS.isoformat()
    seen.clear()
    queued.clear()
    del last["ingested_before"]
    assert ao.finish_stranded_export(SPEC, "trades", 1) == 0
    assert "p_ingested_before" not in seen[0] and "ingested_before" not in queued["trades"]


def test_the_index_records_the_bound(monkeypatch, tmp_path):
    monkeypatch.setattr(ao, "_root", lambda: str(tmp_path))
    ao.record_manifest("trades", SPEC, "a1", 3, 10, "2026-12-25", "2026-12-26", CUTOFF, ingested_before=ENDS)
    ao.record_manifest("trades", SPEC, "a2", 3, 10, "2026-12-26", "2026-12-27", CUTOFF)
    index = json.loads((tmp_path / ao.MANIFEST).read_text(encoding="utf-8"))
    assets = {a["asset"]: a for a in index["datasets"]["trades"]["assets"]}
    assert assets["a1"]["ingested_before"] == ENDS.isoformat()
    assert "ingested_before" not in assets["a2"]
