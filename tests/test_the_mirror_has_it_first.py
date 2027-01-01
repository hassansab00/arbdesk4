"""THE MIRROR HAS IT FIRST (plan v2 P1.6 phase 1, 28 Sep).

Hassan, 28 Sep: "yes keep trades in te mrror to, proceed."

scripts/mirror_to_repo.py copies trades_observed (by ingested_at) and
weather_forecast_features (by captured_at) into data/mirror, one whole UTC day
a night - AFTER the archive's prune, in the same workflow. With trades kept one
day, a trade ingested later than it traded could leave before the mirror had
it: on 28 Sep, 6,137 trades ingested that day had traded before the next
night's cutoff. They were in the archive file, in one copy where every other
trade has two.

So a dataset marked `mirror_first` is not archived at all while the committed
mirror manifest is behind the midnight its prune relies on, and a dataset with
`mirrored_on` exports - and prune_trades deletes - only rows that column puts
before the cutoff's UTC midnight.
"""

import datetime as dt
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402

UTC = dt.timezone.utc
MIRRORED = sorted(n for n, s in ao.TABLES.items() if s.get("mirror_first"))
# Copied a day at a time by a timestamp, or by the cutoff's own date column
# once its days close (mirror_to_repo "closed"; 19 Dec).
BY_DATE = sorted(n for n in MIRRORED if ao.TABLES[n].get("mirrored_by_date"))
BY_DAY = sorted(set(MIRRORED) - set(BY_DATE))


def test_the_datasets_the_mirror_copies_by_day_are_marked():
    assert MIRRORED == ["band_day_volume", "books", "call_record", "capacity", "checkpoint_context_payloads",
                        "checkpoint_rows", "correlation", "day_review_payloads", "evidence_raw_payloads",
                        "focus_polls", "forecast_features", "forecast_latest",
                        "forecast_models", "forecast_outcomes", "forecast_skill", "forecast_variables", "hit_forecasts",
                        "job_log", "job_log_details", "live_capture", "live_capture_superseded", "market_rule_receipts", "market_rules", "model_configs", "model_labels",
                        "model_payloads", "model_predictions", "model_skill", "probabilities",
                        "resolution_attempts", "s10_inputs_payloads", "s10_shadow", "signal_payloads",
                        "trades", "variant_shadow", "verdicts"]
    assert BY_DATE == ["band_day_volume", "day_review_payloads", "forecast_latest", "forecast_outcomes", "hit_forecasts", "market_rules"]
    assert ao.TABLES["trades"]["mirrored_on"] == "ingested_at"


# A dataset that refuses (rather than holds back) a row the mirror has not had:
# the file its prune is written in, and the column the mirror copies it by.
REFUSES_UNMIRRORED = {
    "model_skill": ("ad4_model_skill_archive.sql", "computed_at"),
    "forecast_features": ("ad4_93_prune_forecast_features.sql", "captured_at"),
    "forecast_models": ("ad4_95_prune_forecast_models.sql", "observed_at"),
    "probabilities": ("ad4_band_price_marks.sql", "computed_at"),
    "correlation": ("ad4_prune_city_correlation.sql", "computed_at"),
    "forecast_variables": ("ad4_prune_forecast_payloads.sql", "observed_at"),
    "model_payloads": ("ad4_prune_forecast_payloads.sql", "predicted_at"),
    "live_capture": ("ad4_prune_live_capture.sql", "captured_at"),
    "job_log": ("ad4_job_log_stable_cutoff.sql", "logged_at"),
    "variant_shadow": ("ad4_variant_shadow_archive.sql", "decided_at"),
    "checkpoint_rows": ("ad4_checkpoint_archive.sql", "decided_at"),
    "s10_shadow": ("ad4_s10_shadow_archive.sql", "decided_at"),
    "resolution_attempts": ("ad4_forecast_history_easy.sql", "captured_at"),
    "forecast_skill": ("ad4_forecast_history_easy.sql", "computed_at"),
    "verdicts": ("ad4_settlement_history.sql", "recorded_at"),
    "model_predictions": ("ad4_forecast_history_2.sql", "predicted_at"),
    "call_record": ("ad4_call_record_history.sql", "decided_at"),
    "job_log_details": ("ad4_payload_strips.sql", "logged_at"),
    "signal_payloads": ("ad4_payload_strips.sql", "fired_at"),
    "model_configs": ("ad4_payload_strips.sql", "created_at"),
    # labels no row names, and the paused study's questions (26 Dec)
    "model_labels": ("ad4_labels_and_polls_leave.sql", "created_at"),
    "focus_polls": ("ad4_labels_and_polls_leave.sql", "asked_at"),
    # S10's day-before inputs' bulky jsonb (26 Dec): the rows stay
    "s10_inputs_payloads": ("ad4_guarded_payload_strips.sql", "fetched_at"),
    "capacity": ("ad4_short_windows.sql", "computed_at"),
    # two more append-only tables' bulky jsonb (27 Dec): the rows stay
    "evidence_raw_payloads": ("ad4_more_payload_strips.sql", "captured_at"),
    "checkpoint_context_payloads": ("ad4_more_payload_strips.sql", "decided_at"),
    "market_rule_receipts": ("ad4_market_rule_receipts_archive.sql", "received_at"),
}


@pytest.mark.parametrize("name", BY_DATE)
def test_a_table_copied_by_date_is_copied_by_the_cutoffs_own_column(name):
    """The mirror holds every row dated on or before its `through`; the prune
    takes rows dated before the cutoff. Copied by another column, the check
    would protect nothing."""
    spec = ao.TABLES[name]
    m = mirror.TABLES[spec["table"]]
    assert m["kind"] == "closed" and m["date"] == spec["cutoff_col"] and spec["cutoff_is_date"]
    assert not m.get("via")
    # The mirror closes a day well inside the keep, so a night's mirror covers it.
    assert (m.get("after_days") or mirror.CLOSED_AFTER_DAYS) < spec["min_keep_days"]


@pytest.mark.parametrize("name", BY_DAY)
def test_the_mirror_copies_that_table_by_the_column_the_prune_bounds(name):
    """If the mirror copied by another column, the bound would protect
    nothing."""
    spec = ao.TABLES[name]
    if spec.get("mirror_table") == "book_snapshots_full":
        # THE RAW-BOOK MIRROR (21 Dec): every book, a whole UTC day by
        # observed_at, before the retirement runs (private_raw_books). The
        # prune refuses any book observed since the start of yesterday.
        import private_raw_books as raw
        assert "observed_at" in raw.FIELDS
        sql = (ROOT / "sql" / "ad4_books_prices_edges_history.sql").read_text(encoding="utf-8")
        assert "observed_at >= v_unmirrored" in sql
        return
    m = mirror.TABLES[spec["table"]]
    assert m["kind"] == "append", f"{spec['table']} is not mirrored a day at a time"
    if spec.get("mirrored_on"):
        assert m["time"] == spec["mirrored_on"]
        assert not spec["cutoff_is_date"], "the midnight is taken from a timestamp cutoff"
        if name == "live_capture_superseded":
            sql = (ROOT / "sql" / "ad4_superseded_live_capture.sql").read_text(encoding="utf-8")
            assert sql.count("captured_at < v_mirrored") == 2, "the count and the delete take the mirror's bound"
            return
        sql = (ROOT / "sql" / "ad4_65_prune_trades.sql").read_text(encoding="utf-8")
        assert sql.count(f"{spec['mirrored_on']} < v_mirrored") == 4, (
            "the count, the presence guard, the kept count and the delete must all take "
            "the mirror's bound")
        assert "not (traded_at < v_before and ingested_at < v_mirrored)" in sql, "the kept count"
    else:
        sql_file, column = REFUSES_UNMIRRORED[name]
        assert m["time"] == column
        sql = (ROOT / "sql" / sql_file).read_text(encoding="utf-8")
        assert f"{column} >= v_unmirrored" in sql


def test_the_export_takes_only_what_the_mirror_has(monkeypatch):
    seen = []
    monkeypatch.setattr(ao, "rest", lambda relation, params: seen.append(params) or [])
    cutoff = dt.datetime(2026, 9, 28, 2, 41, 7, tzinfo=UTC)
    ao.export_cold(ao.TABLES["trades"], cutoff)
    assert ("traded_at", f"lt.{cutoff.isoformat()}") in seen[0]
    assert ("ingested_at", "lt.2026-09-28T00:00:00+00:00") in seen[0]


def test_a_dataset_without_the_bound_gets_no_extra_filter(monkeypatch):
    seen = []
    monkeypatch.setattr(ao, "rest", lambda relation, params: seen.append(params) or [])
    ao.export_cold(ao.TABLES["book_evidence"], dt.datetime(2026, 9, 28, 2, 41, tzinfo=UTC))
    assert not any(k == "ingested_at" for k, _ in seen[0])


def test_the_midnight_each_prune_relies_on():
    cutoff = dt.datetime(2026, 9, 28, 2, 41, tzinfo=UTC)
    now = dt.datetime(2026, 9, 29, 2, 41, tzinfo=UTC)
    assert ao.mirror_needs(ao.TABLES["trades"], cutoff, now) == dt.datetime(2026, 9, 28, tzinfo=UTC)
    assert ao.mirror_needs(ao.TABLES["forecast_features"], cutoff.date(), now) == dt.datetime(2026, 9, 28, tzinfo=UTC)
    assert ao.mirror_needs(ao.TABLES["forecast_models"], cutoff.date(), now) == dt.datetime(2026, 9, 28, tzinfo=UTC)
    assert ao.mirror_needs(ao.TABLES["probabilities"], cutoff.date(), now) == dt.datetime(2026, 9, 28, tzinfo=UTC)


def test_the_manifest_is_read_from_the_checkout(monkeypatch, tmp_path):
    (tmp_path / "data" / "mirror").mkdir(parents=True)
    (tmp_path / "data" / "mirror" / "manifest.json").write_text(json.dumps(
        {"tables": {"trades_observed": {"kind": "append", "through": "2026-09-28T00:00:00+00:00"}}}))
    monkeypatch.setattr(ao, "_root", lambda: str(tmp_path))
    assert ao.mirrored_through("trades_observed") == dt.datetime(2026, 9, 28, tzinfo=UTC)
    assert ao.mirrored_through("weather_forecast_features") is None


def test_no_manifest_means_not_mirrored(monkeypatch, tmp_path):
    monkeypatch.setattr(ao, "_root", lambda: str(tmp_path))
    assert ao.mirrored_through("trades_observed") is None


def _export(monkeypatch, name, through, older=True):
    logged = []
    monkeypatch.setattr(ao, "rows_older_than", lambda spec, cutoff: older)
    monkeypatch.setattr(ao, "effective_keep_days", lambda spec, override: (spec["keep_days"], {"over": False}))
    monkeypatch.setattr(ao, "refresh_feature_cache", lambda *a, **k: None)
    monkeypatch.setattr(ao, "finish_stranded_export", lambda *a, **k: None)
    monkeypatch.setattr(ao, "mirrored_through", lambda table: through)
    monkeypatch.setattr(ao, "log_run", lambda job, status, rows, detail: logged.append((status, detail)))
    reads = []
    monkeypatch.setattr(ao, "export_cold", lambda spec, cutoff: reads.append(cutoff) or (b"", 0, None, None))
    rc = ao.export_one(ao.TABLES[name], name, types.SimpleNamespace(keep_days=None))
    return rc, reads, logged


@pytest.mark.parametrize("name", BY_DAY)
def test_a_mirror_that_is_behind_stops_the_dataset(monkeypatch, capsys, name):
    """Last night's mirror did not reach the midnight: nothing is read,
    written or deleted, and the log says why."""
    yesterday = ao.utc_midnight(dt.datetime.now(UTC)) - dt.timedelta(days=1)
    # Its cutoff is today's midnight, so a mirror a day behind stops it too.
    same_night = name == "live_capture_superseded"
    need = yesterday + dt.timedelta(days=1) if same_night else yesterday
    rc, reads, logged = _export(monkeypatch, name, yesterday if same_night else yesterday - dt.timedelta(days=1))
    assert rc == 1
    assert reads == [], "the export ran with the mirror behind"
    assert logged and logged[0][0] == "attention"
    assert logged[0][1]["mirror_needed"] == need.isoformat()
    assert "THE MIRROR IS BEHIND" in capsys.readouterr().err


@pytest.mark.parametrize("name", MIRRORED)
def test_no_manifest_entry_stops_the_dataset(monkeypatch, name):
    rc, reads, logged = _export(monkeypatch, name, None)
    assert rc == 1 and reads == []
    assert logged[0][1]["mirror_through"] is None


@pytest.mark.parametrize("name", MIRRORED)
def test_a_mirror_that_has_caught_up_lets_the_export_run(monkeypatch, name):
    today = ao.utc_midnight(dt.datetime.now(UTC))
    rc, reads, logged = _export(monkeypatch, name, today)
    assert rc == 0 and len(reads) == 1
    assert logged[0][0] == "ok"


@pytest.mark.parametrize("name", BY_DAY)
def test_a_new_table_with_nothing_old_enough_is_not_a_fault(monkeypatch, name):
    """A dataset's first night (live_capture, 11 Oct): the mirror copies it
    only after the archive, so the manifest cannot have it, and nothing is old
    enough to go. Nothing is read or deleted, and it is not an alarm; with a
    row old enough, it stops as before, and so does a mirror that is behind."""
    rc, reads, logged = _export(monkeypatch, name, None, older=False)
    assert rc == 0 and reads == []
    assert logged[0][0] == "ok" and logged[0][1]["mirror_through"] is None
    rc, reads, logged = _export(monkeypatch, name, None, older=True)
    assert rc == 1 and reads == [] and logged[0][0] == "attention"
    behind = ao.utc_midnight(dt.datetime.now(UTC)) - dt.timedelta(days=3)
    rc, reads, logged = _export(monkeypatch, name, behind, older=False)
    assert rc == 1 and logged[0][0] == "attention", "an established table's lagging mirror still stops it"


def test_the_probe_asks_for_one_row_older_than_the_cutoff(monkeypatch):
    seen = []
    monkeypatch.setattr(ao, "rest", lambda relation, params: seen.append((relation, params)) or [])
    cutoff = dt.datetime(2026, 10, 10, 2, 40, tzinfo=UTC)
    assert ao.rows_older_than(ao.TABLES["live_capture"], cutoff) is False
    (relation, params), = seen
    assert relation == "live_capture"
    assert ("captured_at", f"lt.{cutoff.isoformat()}") in params and ("limit", "1") in params


def test_the_books_mirror_check_reads_the_raw_book_mirror(tmp_path, monkeypatch):
    """book_snapshots' own mirror entry copies only the kept books, 16 days
    late; the raw-book mirror copies every book through last midnight. The
    books dataset waits on that one (21 Dec)."""
    manifest = tmp_path / ao.MIRROR_MANIFEST
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"tables": {
        "book_snapshots": {"through": "2026-12-02"},
        "book_snapshots_full": {"through": "2026-12-21T00:00:00+00:00"}}}))
    monkeypatch.setenv("AD4_PRIVATE_ARCHIVE_ROOT", str(tmp_path))
    spec = ao.TABLES["books"]
    assert spec["mirror_table"] == "book_snapshots_full"
    have = ao.mirrored_through(spec.get("mirror_table") or spec["table"])
    assert have == dt.datetime(2026, 12, 21, tzinfo=UTC)
    now = dt.datetime(2026, 12, 21, 2, 40, tzinfo=UTC)
    assert have >= ao.mirror_needs(spec, ao.cutoff_for(spec, 3, now), now)


def test_a_closed_tables_date_reads_as_the_midnight_after_it(monkeypatch, tmp_path):
    """mirror_to_repo writes a closed table's `through` as a date: every row
    dated on or before it. Read as a naive datetime it could not even be
    compared with the midnight a prune needs."""
    (tmp_path / "data" / "mirror").mkdir(parents=True)
    (tmp_path / "data" / "mirror" / "manifest.json").write_text(json.dumps(
        {"tables": {"derived_forecast_latest": {"kind": "closed", "through": "2026-11-10"}}}))
    monkeypatch.setattr(ao, "_root", lambda: str(tmp_path))
    assert ao.mirrored_through("derived_forecast_latest") == dt.datetime(2026, 11, 11, tzinfo=UTC)


@pytest.mark.parametrize("name", BY_DATE)
def test_a_table_copied_by_date_needs_the_day_before_the_cutoff(monkeypatch, capsys, name):
    """The prune takes rows dated before the cutoff: the mirror must have
    closed the day before it. One day short stops the dataset; at it, or a
    newer night, the export runs."""
    spec = ao.TABLES[name]
    cutoff = ao.cutoff_for(spec, spec["keep_days"])
    need = dt.datetime.combine(cutoff, dt.time(), UTC)
    assert ao.mirror_needs(spec, cutoff) == need
    rc, reads, logged = _export(monkeypatch, name, need - dt.timedelta(days=1))
    assert rc == 1 and reads == []
    assert logged[0][0] == "attention" and logged[0][1]["mirror_needed"] == need.isoformat()
    assert "THE MIRROR IS BEHIND" in capsys.readouterr().err
    for have in (need, need + dt.timedelta(days=30)):
        rc, reads, logged = _export(monkeypatch, name, have)
        assert rc == 0 and reads == [cutoff]
    rc, reads, logged = _export(monkeypatch, name, None, older=False)
    assert rc == 0 and reads == []
    rc, reads, logged = _export(monkeypatch, name, None, older=True)
    assert rc == 1 and reads == []
