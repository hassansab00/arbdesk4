"""A banked band's prices leave; the marks the whole-history readers use stay,
frozen (26 Dec, sql/ad4_band_price_marks.sql).

tests/database/band-price-marks.cjs runs the migration against real Postgres:
the five readers return exactly the old rows (EXCEPT ALL both ways) before any
freeze, after the prune that freezes and deletes, and for a band banked late;
which rows are offered; every guard and rollback. These hold the wiring, the
text the proof rests on, and the archive's call of the freeze."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402

SQL = (ROOT / "sql" / "ad4_band_price_marks.sql").read_text(encoding="utf-8")
MIGRATION = ROOT / "supabase" / "migrations" / "20261227150000_band_price_marks.sql"
READERS = ("v_calibration_evidence", "v_city_hit_history_live", "v_hit_ladders",
           "v_probability_reliability", "v_trajectory_evidence")


def _between(text, opener, closer):
    i = text.index(opener)
    return text[i:text.index(closer, i + len(opener)) + len(closer)]


def _reader(name):
    return _between(SQL, f"execute $v$create or replace view public.{name} as", "$v$;")


def _fn(name):
    return _between(SQL, f"create or replace function public.{name}(", "end;\n$")


def test_the_migration_is_the_reinstall_and_is_installed_once():
    assert MIGRATION.read_text(encoding="utf-8") == SQL
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    assert order.count("ad4_band_price_marks.sql") == 1
    # After every file whose objects it replaces.
    for before in ("ad4_18_databank.sql", "ad4_75_probability_reliability.sql", "ad4_85_city_hit_history.sql",
                   "ad4_86_trajectory.sql", "ad4_88_hit_tournament.sql", "ad4_89_page_cache.sql",
                   "ad4_96_prune_band_probabilities.sql"):
        assert order.index(before) < order.index("ad4_band_price_marks.sql"), before
    versions = [p.name[:14] for p in (ROOT / "supabase" / "migrations").glob("*.sql")]
    assert versions.count("20261227150000") == 1


def test_the_harness_runs_in_the_database_suite():
    scripts = json.loads((ROOT / "tests" / "database" / "package.json").read_text())["scripts"]["test"]
    assert "node band-price-marks.cjs" in scripts.split(" && ")


def test_the_dataset_keeps_three_days_and_freezes_first():
    spec = ao.TABLES["probabilities"]
    assert (spec["table"], spec["read_from"], spec["prune_rpc"], spec["freeze_rpc"]) == (
        "band_probabilities", "v_prunable_band_probabilities", "prune_band_probabilities",
        "freeze_band_price_marks")
    assert spec["keep_days"] == spec["min_keep_days"] == 3
    assert "if p_keep_days < 3 then" in _fn("prune_band_probabilities")
    assert spec["mirror_first"] is True


def test_the_view_never_offers_a_newest_row_an_edges_row_or_an_unmarked_rule():
    view = _between(SQL, "create or replace view public.v_prunable_band_probabilities", "$view$;")
    assert "where r.newest > 1" in view, "a band's newest row is v_latest_prob - it is never offered"
    assert "not exists (select 1 from public.edges e where e.prob_id = p.prob_id)" in view
    # The band rules give way only to a frozen or due band, the ladder only to
    # a frozen or due city-day; neither reads anything that the freeze writes
    # and the due views do not already list.
    assert "select d.band_id from public.derived_band_price_marks d\n  union\n  select u.band_id from public.v_band_price_marks_due u" in view
    assert "select d.city_key, d.for_date from public.derived_city_day_price d\n  union\n  select u.city_key, u.for_date from public.v_city_day_price_due u" in view
    assert re.search(r"and \(bm\.band_id is not null\s+or \(not \(r\.computed_at < r\.day_starts_at and r\.newest_before_day = 1\)"
                     r"\s+and not \(r\.computed_at <= r\.eve_at and r\.newest_by_eve = 1\)"
                     r"\s+and not exists \(select 1 from public\.fact_band_outcome f", view)
    assert re.search(r"and \(dm\.city_key is not null\s+or not \(r\.published and r\.computed_at = r\.city_day_published_at\)\)", view)
    # Due does not read the marks tables: the export and the prune count alike.
    for due in ("v_band_price_marks_due", "v_city_day_price_due", "v_city_day_price_live"):
        body = _between(SQL, f"create or replace view public.{due}", "$view$;")
        assert "derived_band_price_marks" not in body and "derived_city_day_price" not in body, due


def test_a_band_is_due_only_once_banked_and_a_city_day_only_when_its_ladder_agrees():
    band = _between(SQL, "create or replace view public.v_band_price_marks_due", "$view$;")
    assert "from public.fact_band_outcome f" in band
    # Only where the city has a timezone: v_hit_ladders has no cutoff without
    # one, so a mark frozen at UTC would answer for a cutoff no reader took.
    assert "join public.cities c on c.city_key = f.city_key" in band and "left join" not in band
    assert "and c.timezone is not null" in band and "coalesce(c.timezone" not in band
    assert "< now() - interval '6 hours'" in band
    day = _between(SQL, "create or replace view public.v_city_day_price_due", "$view$;")
    assert "l.for_date < current_date - 1" in day and "l.n_centres = 1" in day and "l.n_widths = 1" in day


def test_the_prune_keeps_its_guards_and_freezes_before_it_deletes():
    fn = _fn("prune_band_probabilities")
    for guard in ("lock table public.band_probabilities in share row exclusive mode",
                  "p_expected_rows is required for a committed prune", "v_doomed <> p_expected_rows",
                  "computed_at >= v_unmirrored", "get diagnostics v_gone = row_count", "if v_gone <> v_doomed then"):
        assert guard in fn, guard
    lock, count = fn.index("lock table public.band_probabilities"), fn.index("into v_doomed, v_young")
    dry, freeze = fn.index("if p_dry_run then"), fn.index("v_freeze := public.freeze_band_price_marks();")
    check, delete = fn.index("into v_unmarked;"), fn.index("delete from public.band_probabilities")
    assert lock < count < dry < freeze < check < delete
    assert "if v_unmarked > 0 then\n    raise exception" in fn


def test_a_mark_is_written_once_and_never_edited():
    fn = _between(SQL, "create or replace function public.freeze_band_price_marks()", "$body$;")
    assert fn.count("on conflict (band_id) do nothing") == 1
    assert fn.count("on conflict (city_key, for_date) do nothing") == 1
    assert "do update" not in fn and not re.search(r"\bupdate\s+public\.", fn) and "delete from" not in fn
    # The readers' order, ties included.
    assert fn.count("order by bp.computed_at desc, bp.prob_id desc") == 2
    assert "array_agg(bp.raw_prob order by bp.prob_id)" in fn
    for t in ("derived_band_price_marks", "derived_city_day_price"):
        assert f"before update or delete on public.{t}" in SQL
        assert f"before truncate on public.{t}" in SQL
    # Supabase's default privileges give service_role every privilege on a new
    # table; the triggers do not stop an insert. Only the freeze writes.
    assert ("revoke all on public.derived_band_price_marks, public.derived_city_day_price "
            "from public, anon, authenticated, service_role;") in SQL
    assert ("grant select on public.derived_band_price_marks, public.derived_city_day_price "
            "to anon, authenticated, service_role;") in SQL
    assert "language plpgsql\nsecurity definer\nset search_path = public, pg_temp\nas $body$" in fn


def test_each_reader_takes_a_bands_mark_by_band_and_the_table_otherwise():
    """A cutoff comes from today's cities.timezone; a mark matched on it would
    be lost the day a timezone is set or corrected, its rows already pruned.
    So a band's mark is taken by band_id alone, at the cutoff it was frozen
    at (tests/database/band-price-marks.cjs changes a timezone after the
    prune)."""
    calib, hist, lad, rel, traj = (_reader(r) for r in READERS)
    assert re.search(r"left join public\.derived_band_price_marks k\s+on k\.band_id = l\.band_id\n", calib)
    assert "and k.band_id is null" in calib
    assert re.search(r"left join public\.derived_band_price_marks bm\s+on bm\.band_id = l\.band_id\n", hist)
    assert "and bm.band_id is null" in hist
    assert re.search(r"left join public\.derived_band_price_marks bm\s+on bm\.band_id = o\.band_id\$v\$;$", lad)
    for body in (calib, hist, lad):
        assert "day_starts_at = l.day_starts_at" not in body and "eve_at = d.cutoff_at" not in body
    assert "case when bm.band_id is not null then coalesce(bm.eve_calibrated_prob, bm.eve_raw_prob)" in lad
    assert "on k.band_id = o.band_id and k.priced_at = o.priced_at" in rel
    assert "from unnest(k.priced_raw_probs) as x(raw_prob)" in rel and "and k.band_id is null" in rel
    assert "and not exists (select 1 from public.derived_city_day_price k" in traj
    assert "from public.derived_city_day_price k" in traj
    # The published baseline is still the forecast's own width (sql/ad4_86).
    assert "q.forecast_sigma_c" in traj and "coalesce(q.forecast_sigma_c" not in traj


@pytest.mark.parametrize("name", READERS)
def test_each_reader_keeps_its_options_and_only_replaces_what_exists(name):
    block = SQL[SQL.index(f"-- {name}:"):]
    block = block[:block.index("end $mig$;")]
    assert f"if to_regclass('public.{name}') is null" in block
    assert f"select c.reloptions into opts from pg_class c where c.oid = 'public.{name}'::regclass;" in block
    assert f"execute format('alter view public.{name} set (%s)', array_to_string(opts, ', '));" in block


def test_the_marks_are_mirrored_the_night_after_they_are_frozen():
    assert mirror.TABLES["derived_band_price_marks"] == {"kind": "append", "time": "frozen_at", "pk": ["band_id"]}
    assert mirror.TABLES["derived_city_day_price"] == {"kind": "append", "time": "frozen_at",
                                                       "pk": ["city_key", "for_date"]}


def test_the_export_freezes_first_and_goes_on_if_that_fails(monkeypatch):
    """The view does not depend on the freeze, so a failure only leaves it to
    the prune; the export reads the view either way."""
    spec = ao.TABLES["probabilities"]
    calls = []
    monkeypatch.setattr(ao, "finish_stranded_export", lambda *a: None)
    monkeypatch.setattr(ao, "mirrored_through", lambda table: dt.datetime(2100, 1, 1, tzinfo=dt.timezone.utc))
    monkeypatch.setattr(ao, "log_run", lambda *a, **k: calls.append(("log", a[1], a[3] if len(a) > 3 else None)))
    monkeypatch.setattr(ao, "export_cold", lambda s, cutoff: calls.append(("export", ao.read_source(s))) or (b"", 0, None, None))

    class Args:
        keep_days = None

    def rpc_ok(fn, params=None):
        calls.append(("rpc", fn))
        return {"ok": True, "bands_frozen": 0}
    monkeypatch.setattr(ao, "_rpc", rpc_ok)
    assert ao.export_one(spec, "probabilities", Args()) == 0
    assert [c for c in calls if c[0] != "log"] == [("rpc", "freeze_band_price_marks"),
                                                    ("export", "v_prunable_band_probabilities")]
    assert calls[-1][2]["freeze"] == {"ok": True, "bands_frozen": 0}

    calls.clear()

    def rpc_fails(fn, params=None):
        calls.append(("rpc", fn))
        raise RuntimeError("statement timeout")
    monkeypatch.setattr(ao, "_rpc", rpc_fails)
    assert ao.export_one(spec, "probabilities", Args()) == 0
    assert ("export", "v_prunable_band_probabilities") in calls
    assert calls[-1][2]["freeze"]["ok"] is False

    # One other dataset has the hook: the skill totals fold before model_predictions (22 Dec).
    assert {n: s["freeze_rpc"] for n, s in ao.TABLES.items() if s.get("freeze_rpc")} == {
        "probabilities": "freeze_band_price_marks", "model_predictions": "fold_model_skill"}


@pytest.mark.parametrize("name", READERS)
def test_the_live_proof_reads_the_migrations_own_text_on_copies(name):
    """tools/band_price_marks_proof.py is the REPEATABLE READ proof to run on
    the live database before the migration: the new reader, the marks and the
    offered rows are the migration's own text, every write a temp object."""
    sys.path.insert(0, str(ROOT / "tools"))
    import band_price_marks_proof as proof
    sql = proof.proof_sql(name, 3)
    assert sql.startswith("set transaction isolation level repeatable read;")
    new = sql[sql.index(f"create or replace temp view {name}_new as"):sql.index(f"select '{name}' as v,")]
    assert "public.band_probabilities" not in new
    assert "public.derived_band_price_marks" not in new and "public.derived_city_day_price" not in new
    assert "pg_temp.derived_band_price_marks" in sql and "pg_temp.derived_city_day_price" in sql
    assert "where v.resolution_date < current_date - 3" in sql
    assert re.search(r"\b(insert|update|delete)\b\s+(into\s+)?public\.", sql) is None
    assert "except all" in sql
