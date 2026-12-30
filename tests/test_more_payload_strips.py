"""Two more append-only tables' bulky jsonb of old rows to the archive (27 Dec).

Every weather_resolution_evidence and prediction_checkpoints row stays; the
station's saved reply of a finalized city-day's evidence, and three keys of a
call's predictive_context (early_forecast_audit, ensemble_early,
forecast_input), leave through the verified archive. The append-only guard's
strip exemption (26 Dec) lets those UPDATEs through. Predictive validation
reads the three keys for 30 days through scripts/checkpoint_history.py, which
now puts them back from the mirror on every database row the archive
stripped; the tests below prove the read returns what it returned before the
strip, value and key order. The same file restates prune_market_rules with
its floor at 16, and the paper ledger payloads keep 7 days (their floor).
tests/database/more-payload-strips.cjs runs the views and prunes against real
Postgres."""
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import checkpoint_history as h  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402
import private_retirement as pr  # noqa: E402

SQL = (ROOT / "sql" / "ad4_more_payload_strips.sql").read_text()
MIGRATION = ROOT / "supabase" / "migrations" / "20261227180000_more_payload_strips.sql"
KEYS = ("early_forecast_audit", "ensemble_early", "forecast_input")
# dataset: (table, view, prune, cutoff column, floor, the column it changes, the mirror's column)
DATASETS = {
    "evidence_raw_payloads": ("weather_resolution_evidence", "v_prunable_evidence_raw_payloads",
                              "prune_evidence_raw_payloads", "for_date", 15, "raw_payload", "captured_at"),
    "checkpoint_context_payloads": ("prediction_checkpoints", "v_prunable_checkpoint_contexts",
                                    "prune_checkpoint_context_payloads", "decided_at", 1, "predictive_context",
                                    "decided_at"),
}


def _code(text=SQL):
    return "\n".join(l for l in text.splitlines() if not l.strip().startswith("--"))


def _view(name):
    code = _code()
    start = code.index(f"create or replace view public.{name}")
    return code[start:code.index("comment on view", start)]


def _fn(name, text=SQL):
    code = _code(text)
    start = code.index(f"create or replace function public.{name}(")
    return code[start:code.index("$fn$;", start)]


def test_the_migration_is_the_reinstall_and_is_installed_once_after_what_it_needs():
    assert MIGRATION.read_text() == SQL
    order = [l.split("#")[0].strip() for l in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()]
    order = [l for l in order if l]
    assert order.count("ad4_more_payload_strips.sql") == 1
    at = order.index("ad4_more_payload_strips.sql")
    for before in ("ad4_70_archive_exemption.sql", "ad4_guarded_payload_strips.sql",
                   "ad4_temperature_forward.sql", "ad4_bands_markets_history.sql", "ad4_91_database_jobs.sql"):
        assert order.index(before) < at, before
    versions = [p.name[:14] for p in (ROOT / "supabase" / "migrations").glob("*.sql")]
    assert versions.count("20261227180000") == 1
    assert MIGRATION.name > "20261227130000_guarded_payload_strips.sql", "the guard's exemption is installed first"


def test_it_uses_the_guard_and_does_not_restate_it():
    assert "create or replace function arbdesk_private.immutable_record" not in _code()
    guarded = (ROOT / "sql" / "ad4_guarded_payload_strips.sql").read_text()
    assert "current_setting('arbdesk.stripping', true) = tg_table_name" in guarded
    for table, migration in (("weather_resolution_evidence", "20260913100000_phase2a_verified_outcome_truth.sql"),
                             ("prediction_checkpoints", "20260924000000_prediction_checkpoints.sql")):
        text = (ROOT / "supabase" / "migrations" / migration).read_text()
        assert re.search(rf"before update or delete on public\.{table}\s+for each row execute function "
                         r"arbdesk_private\.immutable_record\(\)", text), table


def test_no_other_trigger_fires_on_an_update_of_either_table():
    """The strip is an UPDATE; a trigger on update would run on it. Every
    trigger on either table, in sql/ and the migrations, fires on insert, on
    truncate, or is the guard."""
    pattern = re.compile(r"create (?:or replace )?trigger \w+\s+(before|after)\s+([a-z ,]+?)\s+on\s+"
                         r"public\.(weather_resolution_evidence|prediction_checkpoints)\b", re.I)
    seen = []
    for path in list((ROOT / "sql").glob("*.sql")) + list((ROOT / "supabase" / "migrations").glob("*.sql")):
        for m in pattern.finditer(path.read_text(encoding="utf-8")):
            seen.append((path.name, m.group(1).lower(), m.group(2).lower()))
    assert seen
    for name, when, events in seen:
        if "update" in events:
            assert (when, events) == ("before", "update or delete"), (name, when, events)
    # and no trigger on update is made on either table from a list
    # (format('create trigger ... on public.%I') in a loop over table names)
    for path in list((ROOT / "sql").glob("*.sql")) + list((ROOT / "supabase" / "migrations").glob("*.sql")):
        text = path.read_text(encoding="utf-8")
        if re.search(r"format\('create (?:or replace )?trigger[^']*update[^']*public\.%I", text, re.I):
            assert "'prediction_checkpoints'" not in text and "'weather_resolution_evidence'" not in text, path.name


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_each_dataset_reads_its_view_and_prunes_through_its_function(name):
    table, view, rpc, cut, floor, _col, _mirrored = DATASETS[name]
    spec = ao.TABLES[name]
    assert (spec["table"], spec["read_from"], spec["prune_rpc"], spec["cutoff_col"]) == (table, view, rpc, cut)
    assert spec["cutoff_is_date"] is (cut == "for_date")
    assert spec["content_addressed"] is True and spec["needs_feature_cache"] is False
    assert spec["mirror_first"] is True and not spec.get("mirrored_by_date")
    body = _view(view)
    for col in spec["columns"]:
        assert col in body, f"{view} does not select {col}"
    assert spec["pk"] in spec["columns"] and spec["pk_is_exported_because"]
    assert spec["min_keep_days"] == int(re.search(r"p_keep_days<(\d+)", _fn(rpc)).group(1)) == floor
    assert spec["keep_days"] >= floor
    wf = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert f"'{name}'" in wf


def test_the_contexts_cutoff_is_yesterdays_utc_midnight():
    """keep 1 in whole UTC days: the cutoff is the start of yesterday, the
    newest the mirror has, so the prune's young-row refusal never fires on the
    archive's own cutoff."""
    spec = ao.TABLES["checkpoint_context_payloads"]
    assert spec["keep_days"] == spec["min_keep_days"] == 1 and spec["whole_utc_days"] is True
    now = dt.datetime(2026, 12, 27, 2, 36, tzinfo=dt.timezone.utc)
    assert ao.cutoff_for(spec, 1, now) == dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
    assert ao.mirror_needs(spec, ao.cutoff_for(spec, 1, now), now) == dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
    evidence = ao.TABLES["evidence_raw_payloads"]
    assert (evidence["keep_days"], evidence["min_keep_days"]) == (16, 15)
    assert ao.cutoff_for(evidence, 16, now) == dt.date(2026, 12, 11)


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_nothing_is_deleted_so_no_reclaim_is_asked(name):
    spec = ao.TABLES[name]
    assert spec["reclaim"] is False and "nothing deleted" in spec["reclaim_note"]
    assert "request_reclaim" not in _code()
    assert not re.search(r"\bdelete\s+from\s+public\.", _code(), re.I)
    assert not re.search(r"\bdrop\s+(table|view|function|trigger)\b", re.sub(
        r"drop trigger if exists archived_more_payload_parts_\w+ on public\.archived_more_payload_parts;", "", _code()), re.I)
    assert not re.search(r"^\s*truncate\b", _code(), re.I | re.M)


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_each_prune_keeps_every_guard_and_claims_the_strip_only_around_its_update(name):
    table, _view_name, rpc, _cut, _floor, col, mirrored = DATASETS[name]
    body = _fn(rpc)
    for guard in ("lock_timeout','2s'", f"lock table public.{table} in share row exclusive mode",
                  "p_dry_run must be explicit", "p_expected_rows is required",
                  "proprietary_data_manifests", "archive row count mismatch", "raise exception",
                  "is distinct from", "rollback", "rows have not reached the mirror",
                  f"{mirrored} >= v_unmirrored"):
        assert guard in body, f"{rpc} lost its guard: {guard}"
    assert "security definer" in body
    claim = body.index(f"set_config('arbdesk.stripping','{table}',true)")
    give_back = body.index("set_config('arbdesk.stripping','',true)")
    update = body.index(f"update public.{table}")
    for guard in ("p_keep_days<", "p_dry_run must be explicit", "p_expected_rows is required",
                  "proprietary_data_manifests", "rows have not reached the mirror",
                  "archive row count mismatch", "if p_dry_run then"):
        assert body.index(guard) < claim, f"{guard!r} must be checked before the exemption is claimed"
    assert claim < update < give_back
    assert body.count("arbdesk.stripping") == 2 and "arbdesk.archiving" not in body
    sets = body[update:body.index("from v", update)]
    assert set(re.findall(r"(?:set|,)\s*(\w+)\s*=", sets)) == {col}
    assert f"revoke all on function public.{rpc}(" in SQL
    assert "insert into public.archived_more_payload_parts" in body


def test_the_record_is_append_only_service_only_and_named_for_the_mirror():
    code = _code()
    assert "create trigger archived_more_payload_parts_immutable before update or delete" in code
    assert "revoke all on public.archived_more_payload_parts from public, anon, authenticated, service_role" in code
    assert "grant select on public.archived_more_payload_parts to service_role" in code
    assert "check (moved_keys is not null or moved_sha256 = full_sha256)" in code
    assert "row_date       date        not null" in code
    assert "archived_more_payload_parts" in mirror.NOT_MIRRORED
    assert mirror.TABLES["weather_resolution_evidence"] == mirror.append("captured_at", "evidence_id")
    assert mirror.TABLES["prediction_checkpoints"] == mirror.append("decided_at", "checkpoint_id")


def test_only_finalized_city_days_without_a_temperature_call_are_offered():
    """weather_outcomes revisits 14 days and skips a city-day whose newest
    evidence is verified; temperature_export returns every evidence row of a
    city-day a temperature call is on, raw_payload included, which
    temperature_points reads."""
    body = _view("v_prunable_evidence_raw_payloads")
    assert "e.for_date < (now() at time zone 'UTC')::date - 15" in body
    assert "order by x.captured_at desc,x.evidence_id desc limit 1) newest" in body
    assert "newest.record_status='verified'" in body
    assert "newest.captured_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')" in body
    assert "not exists(select 1 from public.temperature_calls t" in body
    assert "t.city_key=e.city_key and t.target_date=e.for_date" in body
    forward = (ROOT / "sql" / "ad4_temperature_forward.sql").read_text()
    export = forward[forward.index("create or replace function public.temperature_export("):]
    export = export[:export.index("end $$;")]
    assert "jsonb_agg(to_jsonb(e))" in export and "join public.weather_resolution_evidence e using(evidence_id)" in export
    assert "where t.model_sha256=m.model_sha256 and t.city_key=v.city_key and t.target_date=v.for_date" in export
    points = (ROOT / "tools" / "wxpredict" / "temperature_points.py").read_text()
    assert "raw = evidence['raw_payload']" in points
    wo = (ROOT / "scripts" / "weather_outcomes.py").read_text()
    existing = wo[wo.index("def _existing_evidence"):wo.index("def run(")]
    assert "raw_payload" not in existing
    assert 'if row.get("record_status") == "verified"}' in wo
    daily = (ROOT / ".github" / "workflows" / "pipeline_daily.yml").read_text()
    assert "OUTCOME_DAYS: ${{ inputs.outcome_days || '14' }}" in daily


def test_no_job_runs_the_review_or_recovery_of_saved_replies():
    """The modules that read raw_payload of a stored row are run by hand: no
    script, tool or workflow calls them."""
    callers = set()
    for top in ("scripts", "tools", ".github", "n8n"):
        for path in (ROOT / top).rglob("*"):
            if not path.is_file() or path.suffix not in (".py", ".yml", ".json", ".sh"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat in (r"weather_evidence_recovery", r"weather_evidence_review\.(?:review|dispute|_retained_payload)",
                        r"review\._retained_payload", r"rpc\(\s*['\"]temperature_export"):
                if re.search(pat, text):
                    callers.add(str(path.relative_to(ROOT)))
    assert callers == {"scripts/weather_evidence_recovery.py"}, sorted(callers)


def test_an_unregistered_first_call_keeps_its_context():
    """original_side_source rebuilds an unregistered first call from its live
    row and reads forecast_input there; a call that is not first raises before
    it reads the context; a registered one is read from its stored row."""
    body = _view("v_prunable_checkpoint_contexts")
    assert "where e.key in ('early_forecast_audit','ensemble_early','forecast_input')" in body
    assert "(e.decided_at,e.checkpoint_id)<(p.decided_at,p.checkpoint_id)" in body
    assert "exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=p.checkpoint_id)" in body
    src = (ROOT / "supabase" / "migrations" / "20261112133331_original_side_ladder_encoding.sql").read_text()
    source = src[src.index("create or replace function arbdesk_private.original_side_source"):]
    first = source.index("raise exception 'not_first_original_call'")
    assert first < source.index("ctx:=coalesce(p.predictive_context,'{}')")
    assert "(ctx#>>'{forecast_input,run_at}')::timestamptz>p.frozen_at" in source
    projection = (ROOT / "supabase" / "migrations" / "20261111214539_original_call_side_evidence.sql").read_text()
    projection = projection[projection.index("create or replace function arbdesk_private.original_side_projection"):]
    assert "select * into c from arbdesk_private.original_side_calls where call_id=p_call;\n if not found then" in projection


def test_every_reader_of_the_three_keys_is_named():
    """Each file that names one of the three keys was read for this change
    (sql/ad4_more_payload_strips.sql says how each reads them). A new one must
    be read too."""
    named = {
        # writers and readers of a call being frozen now, or built in memory
        "scripts/tick.py", "scripts/ensemble_early.py", "scripts/predictive_product.py",
        "scripts/predictive_primary.py", "scripts/probability_engine.py", "scripts/product_policy.py",
        "scripts/day_max_prediction.py",
        # 30 days through checkpoint_history (put back from the mirror), and its fits
        "scripts/predictive_validation.py", "scripts/early_city_adaptation.py",
        # the mirror's files
        "tools/wxpredict/pre_day_hourly.py", "tools/wxpredict/pre_day_pairs.py",
        "tools/wxpredict/pre_day_rich_study.py", "tools/wxpredict/pre_day_weather_data.py",
        # calls of the last 5 minutes
        "tools/wxpredict/shared_weather_live.py",
        # predictive validation's published report
        "web/components/CityPredictionValidation.tsx", "web/lib/cityValidation.ts",
        # SQL: the forward trials' 5 minutes, the Day Max desk's fresh calls,
        # original_side_source (registered or not first), the insert trigger
        "sql/ad4_temperature_forward.sql", "supabase/migrations/20261104171359_isolated_temperature_candidate.sql",
        "supabase/migrations/20261030080013_day_max_prediction_paper.sql",
        "supabase/migrations/20261030170828_day_max_original_early_calls.sql",
        "supabase/migrations/20261112071521_day_max_v1_source_identity.sql",
        "supabase/migrations/20261111214539_original_call_side_evidence.sql",
        "supabase/migrations/20261112133331_original_side_ladder_encoding.sql",
        "supabase/migrations/20261111152417_validated_product_releases.sql",
        # this change
        "sql/ad4_more_payload_strips.sql", "supabase/migrations/20261227180000_more_payload_strips.sql",
        "scripts/archive_observations.py", "scripts/checkpoint_history.py", "sql/INSTALL_ORDER.txt",
        # the same view, offering a call in a registered source part too (29 Dec)
        "sql/ad4_call_contexts_leave_in_two_days.sql",
        "supabase/migrations/20270108110000_call_contexts_leave_in_two_days.sql",
    }
    # a view of another table's columns that share a name (model input freshness)
    unrelated = {"supabase/migrations/20261005110000_the_model_inputs_have_their_own_freshness.sql",
                 "sql/ad4_98_ui_health.sql", "web/lib/provenance.ts", "web/lib/sqlOwner.ts",
                 "web/components/CityForecastInputs.tsx"}
    pattern = re.compile(r"\b(early_forecast_audit|ensemble_early|forecast_input)\b")
    found = set()
    for top in ("scripts", "sql", "supabase", "web", "tools", "n8n"):
        for path in (ROOT / top).rglob("*"):
            if ("node_modules" in path.parts or ".next" in path.parts or not path.is_file()
                    or path.suffix not in (".py", ".sql", ".ts", ".tsx", ".js", ".cjs", ".json", ".txt")):
                continue
            if pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
                found.add(str(path.relative_to(ROOT)))
    found -= unrelated
    # web/tests and tools that only test or import modules named above
    found = {f for f in found if not f.startswith("web/tests/")}
    assert found <= named, sorted(found - named)
    for f in ("scripts/tick.py", "scripts/predictive_validation.py", "scripts/day_max_prediction.py"):
        assert f in found


def test_predictive_validation_reads_the_context_through_checkpoint_history():
    pv = (ROOT / "scripts" / "predictive_validation.py").read_text()
    read = pv[pv.index("p=checkpoint_history.read('prediction_checkpoints'"):]
    read = read[:read.index("\n    outcomes=")]
    assert "predictive_context" in read and "rest_fn=rest,rest_all_fn=rest_all" in read
    assert not re.search(r"rest(?:_all)?\(\s*'prediction_checkpoints'", pv), (
        "every database read of the calls goes through checkpoint_history")
    dmp = (ROOT / "scripts" / "day_max_prediction.py").read_text()
    assert "MAX_AGE_MIN = 90" in dmp and "if now-frozen > dt.timedelta(minutes=MAX_AGE_MIN):" in dmp


def test_the_market_rules_floor_is_restated_and_nothing_else():
    old = _fn("prune_market_rules", (ROOT / "sql" / "ad4_bands_markets_history.sql").read_text())
    new = _fn("prune_market_rules")
    assert new == old.replace("p_keep_days<30", "p_keep_days<16").replace(
        "keep_days must be at least 30:", "keep_days must be at least 16:")
    assert ao.TABLES["market_rules"]["keep_days"] == ao.TABLES["market_rules"]["min_keep_days"] == 16
    assert mirror.CLOSED_AFTER_DAYS < 16


def test_the_paper_ledger_payloads_keep_their_floor():
    for name in ("paper_order_payloads", "paper_plan_payloads"):
        spec = ao.TABLES[name]
        assert spec["keep_days"] == spec["min_keep_days"] == 7
    ledger = (ROOT / "sql" / "ad4_paper_ledger_history.sql").read_text()
    plans = ledger[ledger.index("create or replace view public.v_prunable_paper_plan_payloads"):]
    plans = plans[:plans.index("comment on view")]
    # a plan waiting for approval is never offered; queue_plan reads only those
    assert "p.status in ('blocked','rejected','expired','filled','partial','canceled')" in plans
    assert "pending_approval" not in plans


def test_the_labels_prune_before_anything_that_frees_one():
    """26 Dec, run 51922325803: 14,733 labels exported, 14,936 free once the
    prices naming the other 203 had gone, and the prune refused."""
    order = pr.prune_order(sorted(ao.TABLES))
    assert order[0] == "model_labels"
    assert sorted(order) == sorted(ao.TABLES)
    assert pr.prune_order(["edges", "probabilities"]) == ["probabilities", "edges"]


def test_the_contexts_prune_before_the_whole_rows():
    order = pr.prune_order(sorted(ao.TABLES))
    assert order.index("checkpoint_context_payloads") < order.index("checkpoint_rows")
    assert sorted(order) == sorted(ao.TABLES)


@pytest.mark.parametrize("name,row,moved", [
    ("evidence_raw_payloads",
     {"evidence_id": "e1", "city_key": "nyc", "for_date": "2026-11-01", "record_status": "verified",
      "parser_version": "weather-outcomes-v6", "captured_at": "2026-11-02T10:00:00+00:00", "payload_sha256": "f" * 64},
     ("raw_moved", "raw_sha256", '{"a": [2, 1], "n": 0.10000000000000000000001, "data": "QUJD", "encoding": "gzip+base64"}')),
    ("checkpoint_context_payloads",
     {"checkpoint_id": "00000000-0000-4000-8000-000000000001", "city_key": "nyc", "target_date": "2026-11-01",
      "checkpoint": "d1_eve", "decided_at": "2026-10-31T23:00:00+00:00", "context_sha256": "e" * 64},
     ("context_moved", "context_moved_sha256", '{"forecast_input": {"run_at": "x"}, "early_forecast_audit": {"q": "say \\"hi\\",\\nok"}}')),
])
def test_the_archive_file_keeps_each_part_byte_for_byte(monkeypatch, name, row, moved):
    spec = ao.TABLES[name]
    col, sha, text = moved
    full = dict(row, **{col: text, sha: hashlib.sha256(text.encode()).hexdigest()})
    pages = [[full], []]
    seen = []
    monkeypatch.setattr(ao, "rest", lambda source, params: seen.append(source) or pages.pop(0))
    cutoff = dt.date(2026, 12, 1) if spec["cutoff_is_date"] else dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    blob, n, lo, hi = ao.export_cold(spec, cutoff)
    assert n == 1 and seen[0] == spec["read_from"]
    got = list(csv.DictReader(io.StringIO(gzip.decompress(blob).decode())))[0]
    assert list(got) == spec["columns"]
    assert got[col] == text and hashlib.sha256(got[col].encode()).hexdigest() == got[sha]
    json.loads(got[col])
    assert ao.archive_asset_name(name, spec, lo, hi, blob).endswith(
        hashlib.sha256(gzip.decompress(blob)).hexdigest() + ".csv.gz")


def test_the_job_sla_rows_follow_the_archive():
    for name in DATASETS:
        assert f"('archive_{name}', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')" in SQL


def test_the_harness_runs_right_after_the_guarded_one():
    pkg = json.loads((ROOT / "tests" / "database" / "package.json").read_text())["scripts"]["test"]
    chain = pkg.split(" && ")
    assert chain.index("node more-payload-strips.cjs") == chain.index("node guarded-payload-strips.cjs") + 1


# --------------------------------------------------------------------------
# checkpoint_history puts the stripped keys back: the read is the same
# --------------------------------------------------------------------------

NOW = dt.datetime(2026, 12, 27, 3, 0, tzinfo=dt.timezone.utc)
SELECT = ("checkpoint_id,city_key,target_date,checkpoint,station,inputs_ok,decided_at,frozen_at,"
          "priced_from,probs,predictive_context")


def _uuid(n):
    return f"{(n * 2654435761) % (16 ** 8):08x}-0000-4000-8000-{n:012x}"


def _context(n):
    # jsonb's own key order (shorter first, then bytes), as PostgREST returns it
    ctx = {"band_ids": ["b1", "b2"], "clim_peak_hour": 15.5 + n / 1000, "raw_model_version": f"rm{n % 3}"}
    if n % 4:
        ctx["forecast_input"] = {"run_at": "2026-12-01T06:00:00+00:00", "sigma_c": 1.2,
                                 "station_combination": {"sources": {"gfs": 13.9, "ecmwf": 14.2}}}
    if n % 3:
        ctx["ensemble_early"] = {"policy": "ens", "w": [3, 1, 2], "production_reference_probs": {"b2": 1}}
        ctx["early_forecast_audit"] = {"policy": "efa", "raw_centre_probs": {"b1": 0.2, "b2": 0.8}, "z": None}
    return h.jsonb_order(ctx)


def _calls():
    """40 days of calls, two cities, two checkpoints, decided from 19 hours
    before to 24 hours after the target date's UTC midnight."""
    out, n = [], 0
    for back in range(40, -2, -1):
        day = NOW.date() - dt.timedelta(days=back)
        for city in ("london", "nyc"):
            for cp, hours in (("d1_eve", -19), ("morning", 24)):
                n += 1
                decided = dt.datetime.combine(day, dt.time(), dt.timezone.utc) + dt.timedelta(hours=hours)
                out.append({"checkpoint_id": _uuid(n), "city_key": city, "target_date": day.isoformat(),
                            "checkpoint": cp, "station": "KNYC", "inputs_ok": True,
                            "decided_at": decided.isoformat(), "frozen_at": decided.isoformat(),
                            "priced_from": "v1", "probs": {"b1": 0.25, "b2": 0.75},
                            "predictive_context": None if n % 11 == 0 else _context(n)})
    return out


class FakeDb:
    """PostgREST over lists: the calls and archived_more_payload_parts."""

    def __init__(self, rows, parts_table=True):
        self.rows = [json.loads(json.dumps(r)) for r in rows]
        self.parts = [] if parts_table else None
        self.after_read = None

    @staticmethod
    def _keep(row, params):
        for k, v in params:
            if k in ("select", "order", "limit", "offset"):
                continue
            op, _, arg = v.partition(".")
            x = row[k]
            if not {"eq": x == arg, "gte": x >= arg, "gt": x > arg, "lt": x < arg, "lte": x <= arg}[op]:
                return False
        return True

    def rest(self, table, params):
        rows = sorted(self.rows, key=lambda r: r["target_date"])[:1]
        return [{"target_date": r["target_date"]} for r in rows]

    def rest_all(self, table, params, *, order, page_size=500):
        cols = dict(params)["select"].split(",")
        if table == h.PARTS:
            if self.parts is None:
                err = RuntimeError("404 Not Found")
                err.response = type("R", (), {"status_code": 404})()
                raise err
            return [{c: p[c] for c in cols} for p in sorted(self.parts, key=lambda p: p["row_key"])
                    if self._keep(p, params)]
        assert table == "prediction_checkpoints"
        out = [{c: json.loads(json.dumps(r[c])) for c in cols}
               for r in sorted(self.rows, key=lambda r: r["checkpoint_id"]) if self._keep(r, params)]
        if self.after_read:
            self.after_read()
        return out

    def prune(self, keep_days):
        cutoff = (NOW.date() - dt.timedelta(days=keep_days)).isoformat()
        self.rows = [r for r in self.rows if r["target_date"] >= cutoff]

    def strip(self, ids=None):
        """What prune_checkpoint_context_payloads does to the rows it is
        offered: every call decided before yesterday's UTC midnight with any
        of the three keys (here also any `ids` given), and the record."""
        young = (NOW.replace(hour=0) - dt.timedelta(days=1)).isoformat()
        for r in self.rows:
            ctx = r["predictive_context"]
            if not isinstance(ctx, dict) or r["decided_at"] >= young or (ids and r["checkpoint_id"] not in ids):
                continue
            keys = sorted(k for k in KEYS if k in ctx)
            if not keys:
                continue
            r["predictive_context"] = {k: v for k, v in ctx.items() if k not in keys}
            self.parts.append({"dataset": "checkpoint_context_payloads", "row_key": r["checkpoint_id"],
                               "row_date": r["target_date"], "column_name": "predictive_context",
                               "moved_keys": keys})


def _mirror(root, rows, through=None):
    """data/mirror/prediction_checkpoints as mirror_to_repo writes it, before
    any strip: one file per UTC day of decided_at, cells as _cell writes them
    (sorted keys)."""
    through = through or NOW.replace(hour=0)
    folder = root / "data" / "mirror" / "prediction_checkpoints"
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    day = dt.datetime(2026, 11, 10, tzinfo=dt.timezone.utc)
    while day < through:
        nxt = day + dt.timedelta(days=1)
        part = [r for r in rows if day.isoformat() <= r["decided_at"] < nxt.isoformat()]
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        for r in part:
            w.writerow({k: ao._cell(v) for k, v in r.items()})
        blob = gzip.compress(buf.getvalue().encode(), mtime=0)
        name = f"prediction_checkpoints-{day.date()}-to-{nxt.date()}.csv.gz"
        (folder / name).write_bytes(blob)
        files.append({"file": name, "from": day.isoformat(), "to": nxt.isoformat(), "rows": len(part),
                      "sha256": hashlib.sha256(blob).hexdigest()})
        day = nxt
    manifest = root / h.MANIFEST
    manifest.write_text(json.dumps({"tables": {"prediction_checkpoints": {
        "kind": "append", "through": through.isoformat(), "files": files}}}))


def _read(db, root, first_days=30, verify=None):
    params = [("select", SELECT), ("target_date", "gte." + (NOW.date() - dt.timedelta(days=first_days)).isoformat())]
    return h.read("prediction_checkpoints", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
                  order="checkpoint_id.asc", page_size=1000, now=NOW, root=root, commit="c",
                  verify=verify or (lambda *a: None))


ALL = _calls()


def _same(a, b):
    """Equal as values, and as JSON text with no key sorting: the same key
    order at every depth, as the database read returned it."""
    assert a == b
    assert json.dumps(a) == json.dumps(b)


@pytest.mark.parametrize("pruned", [False, True])
def test_a_read_after_the_strip_is_the_read_before_it(tmp_path, pruned):
    _mirror(tmp_path, ALL)
    before_db = FakeDb(ALL)
    if pruned:
        before_db.prune(7)
    before = _read(before_db, tmp_path)
    db = FakeDb(ALL)
    if pruned:
        db.prune(7)
    db.strip()
    assert db.parts, "the strip took something"
    stripped = {p["row_key"] for p in db.parts}
    live = {r["checkpoint_id"]: r for r in db.rows}
    assert all(not any(k in (live[i]["predictive_context"] or {}) for k in KEYS) for i in stripped)
    after = _read(db, tmp_path)
    _same(after, before)
    # ... and the same values as the whole history read from the database
    # alone (the mirror's own older rows carry its sorted key order)
    assert _read(FakeDb(ALL), tmp_path) == before
    # the three keys are what predictive validation reads
    got = {r["checkpoint_id"]: r["predictive_context"] for r in after}
    read = stripped & set(got)
    assert read, "the read reached stripped calls"
    assert any("early_forecast_audit" in (got[i] or {}) for i in read)
    assert any("forecast_input" in (got[i] or {}) for i in read)


def test_a_read_that_does_not_select_the_context_does_not_read_the_record(tmp_path):
    _mirror(tmp_path, ALL)
    db = FakeDb(ALL)
    db.strip()
    db.parts = None   # any read of the record would fail as a missing table
    params = [("select", "checkpoint_id,city_key,target_date,probs"),
              ("target_date", "gte." + (NOW.date() - dt.timedelta(days=3)).isoformat())]
    rows = h.read("prediction_checkpoints", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
                  order="checkpoint_id.asc", now=NOW)
    assert rows and all("predictive_context" not in r for r in rows)


def test_before_the_record_exists_nothing_was_stripped(tmp_path):
    db = FakeDb(ALL, parts_table=False)
    params = [("select", SELECT), ("target_date", "gte." + (NOW.date() - dt.timedelta(days=3)).isoformat())]
    rows = h.read("prediction_checkpoints", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
                  order="checkpoint_id.asc", now=NOW)
    want = [{c: r[c] for c in SELECT.split(",")} for r in sorted(ALL, key=lambda r: r["checkpoint_id"])
            if r["target_date"] >= (NOW.date() - dt.timedelta(days=3)).isoformat()]
    _same(rows, want)


def test_a_stripped_row_with_no_mirror_mounted_refuses(monkeypatch):
    monkeypatch.delenv(h.ROOT_ENV, raising=False)
    db = FakeDb(ALL)
    db.strip()
    params = [("select", SELECT), ("target_date", "gte." + (NOW.date() - dt.timedelta(days=3)).isoformat())]
    with pytest.raises(h.HistoryUnavailable, match="no private mirror is mounted"):
        h.read("prediction_checkpoints", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
               order="checkpoint_id.asc", now=NOW)


def test_a_stripped_row_the_mirror_lacks_refuses(tmp_path):
    db = FakeDb(ALL)
    db.strip()
    gone = db.parts[-1]["row_key"]
    _mirror(tmp_path, [r for r in ALL if r["checkpoint_id"] != gone])
    with pytest.raises(h.HistoryUnavailable, match="not in the private mirror"):
        _read(db, tmp_path)


def test_a_context_that_differs_from_the_mirror_beyond_the_keys_refuses(tmp_path):
    _mirror(tmp_path, ALL)
    db = FakeDb(ALL)
    db.strip()
    target = next(r for r in db.rows if r["checkpoint_id"] == db.parts[-1]["row_key"])
    target["predictive_context"]["raw_model_version"] = "changed"
    with pytest.raises(h.HistoryUnavailable, match="not the mirror's less"):
        _read(db, tmp_path)


def test_a_record_naming_another_column_or_key_refuses(tmp_path):
    _mirror(tmp_path, ALL)
    db = FakeDb(ALL)
    db.strip()
    db.parts[-1]["moved_keys"] = ["band_ids"]
    with pytest.raises(h.HistoryUnavailable, match="not predictive_context keys"):
        _read(db, tmp_path)


def test_a_call_stripped_between_the_read_and_the_record_reads_the_same(tmp_path):
    _mirror(tmp_path, ALL)
    before = _read(FakeDb(ALL), tmp_path)
    db = FakeDb(ALL)
    db.after_read = lambda: db.strip()   # the prune commits after the rows were read
    _same(_read(db, tmp_path), before)
    assert db.parts


def test_the_mirror_wrote_sorted_keys_and_the_read_gives_jsonbs_order_back():
    ctx = {"forecast_input": {"run_at": "x", "sigma_c": 1}, "band_ids": [{"zz": 1, "a": 2}], "w": 1}
    assert list(h.jsonb_order(ctx)) == ["w", "band_ids", "forecast_input"]
    assert list(h.jsonb_order(ctx)["band_ids"][0]) == ["a", "zz"]
    assert list(h.jsonb_order(ctx)["forecast_input"]) == ["run_at", "sigma_c"]
    # Postgres orders by length in bytes, then bytes
    assert list(h.jsonb_order({"é": 1, "ab": 2, "b": 3})) == ["b", "ab", "é"]
