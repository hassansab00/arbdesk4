"""The paper desk ledger's bulky payload keys to the archive (26 Dec).

Every paper_orders and paper_trade_plans row stays; an order's result
venue_metadata and context quotes and signal, and a plan's evidence quotes and
signal, leave through the verified archive once the row is final, a week old
and out of its desk's newest 100. tests/database/paper-ledger-history.cjs runs
the views and the prunes against real Postgres (which rows are offered, every
guard, the strip, and every column put back exactly from the archive's text).
These hold the wiring, the archive file and the readers to it."""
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
import mirror_to_repo as mirror  # noqa: E402

SQL = (ROOT / "sql" / "ad4_paper_ledger_history.sql").read_text()
MIGRATION = ROOT / "supabase" / "migrations" / "20261226150000_paper_ledger_history.sql"
DATASETS = {"paper_order_payloads": ("paper_orders", "v_prunable_paper_order_payloads",
                                     "prune_paper_order_payloads", "requested_at"),
            "paper_plan_payloads": ("paper_trade_plans", "v_prunable_paper_plan_payloads",
                                    "prune_paper_plan_payloads", "created_at")}


# The plans' view as it stands since 26 Dec: no newest-100 rule.
SOONER = (ROOT / "sql" / "ad4_old_details_leave_sooner.sql").read_text()


def _view(name):
    head = f"create or replace view public.{name}\n"
    sql = SOONER if head in SOONER else SQL
    start = sql.index(head)
    return sql[start:sql.index("$view$;", start)]


def test_the_later_file_is_its_migration_and_the_page_says_where_old_quotes_are():
    later = ROOT / "supabase" / "migrations" / "20261231120000_old_details_leave_sooner.sql"
    assert later.read_text() == SOONER
    page = (ROOT / "web" / "components" / "PaperAutomation.tsx").read_text()
    assert "Quotes of finished plans older than 7 days are in the private archive." in page
    plan = _view("v_prunable_paper_plan_payloads")
    assert "desk_rank" not in plan
    assert "p.status in ('blocked','rejected','expired','filled','partial','canceled')" in plan
    assert "o.status in ('queued','working')" in plan


def _fn(name):
    start = SQL.index(f"create or replace function public.{name}(")
    return SQL[start:SQL.index("$fn$;", start)]


def test_the_migration_is_the_reinstall_and_is_installed_once():
    assert MIGRATION.read_text() == SQL
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    assert order.count("ad4_paper_ledger_history.sql") == 1
    # One version per migration: the name it was asked for (20261226100000)
    # is taken on main by the_tick_has_room_for_all_city_no.
    versions = [p.name[:14] for p in (ROOT / "supabase" / "migrations").glob("*.sql")]
    assert versions.count("20261226150000") == 1


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_each_dataset_reads_its_view_and_prunes_through_its_function(name):
    table, view, rpc, cut = DATASETS[name]
    spec = ao.TABLES[name]
    assert (spec["table"], spec["read_from"], spec["prune_rpc"], spec["cutoff_col"]) == (table, view, rpc, cut)
    assert spec["cutoff_is_date"] is False and spec["content_addressed"] is True
    assert spec["needs_feature_cache"] is False and not spec.get("mirror_first")
    body = _view(view)
    for col in spec["columns"]:
        assert col in body, f"{view} does not select {col}"
    # The floor the function refuses under is the floor the dataset declares.
    floor = int(re.search(r"p_keep_days<(\d+)", _fn(rpc)).group(1))
    assert spec["min_keep_days"] == floor == 7
    assert spec["keep_days"] >= floor
    wf = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert f"'{name}'" in wf


def test_the_moved_keys_are_the_ones_the_views_name_and_the_receipt_measures():
    order = _view("v_prunable_paper_order_payloads")
    plan = _view("v_prunable_paper_plan_payloads")
    assert "where e.key in ('venue_metadata')" in order
    assert "where e.key in ('quotes','signal')" in order
    assert "where j.key in ('quotes','signal')" in plan


def test_the_paper_ledger_file_kept_each_desks_newest_hundred():
    """The desk page reads select * of a desk's newest 100 orders and plans
    (route.ts and the edge function). If that page grows, the views must."""
    route = (ROOT / "web" / "app" / "api" / "paper-desk" / "route.ts").read_text()
    edge = (ROOT / "supabase" / "functions" / "paper-desk" / "index.ts").read_text()
    assert "client.from('paper_orders').select('*').eq('account_id',account).order('requested_at',{ascending:false}).limit(100)" in route
    assert "client.from('paper_trade_plans').select('*').eq('account_id',account).order('created_at',{ascending:false}).limit(100)" in route
    assert "paper_orders?select=*&account_id=eq.${account}&order=requested_at.desc&limit=100" in edge
    assert "paper_trade_plans?select=*&account_id=eq.${account}&order=created_at.desc&limit=100" in edge
    for view, clock in (("v_prunable_paper_order_payloads", "requested_at"),
                        ("v_prunable_paper_plan_payloads", "created_at")):
        # this file's own text; the plans lost the rule on 26 Dec (SOONER)
        body = SQL[SQL.index(f"create or replace view public.{view}\n"):]
        body = body[:body.index("$view$;")]
        assert f"rank() over (partition by x.account_id order by x.{clock} desc)" in body
        assert "desk_rank > 100" in body
        # ranked over every row of the desk before tonight, whatever its status
        ranked = body[body.index("from (select x.*"):body.index(") o" if "order" in view else ") p")]
        assert "status" not in ranked and "strategy" not in ranked


def test_day_max_orders_are_never_offered_while_their_guard_refuses_a_context_change():
    guard = (ROOT / "supabase" / "migrations" / "20261030080013_day_max_prediction_paper.sql").read_text()
    assert "(to_jsonb(old)-array['status','reason','lease_token','lease_until','result'])" in guard
    assert "o.strategy_id is distinct from 's14_day_max_prediction'" in _view("v_prunable_paper_order_payloads")


def test_day_max_orders_are_offered_only_with_the_guards_exemption():
    leave = (ROOT / "sql" / "ad4_day_max_snapshots_leave.sql").read_text()
    guard = leave[leave.index("day_max_order_guard()\nreturns trigger"):leave.index("end $guard$;")]
    assert "current_setting('arbdesk.stripping',true)='paper_orders'" in guard
    assert "old.context-array['quotes','signal']" in guard and "old.result-'venue_metadata'" in guard
    # everything the old guard refused, it still refuses
    old = (ROOT / "supabase" / "migrations" / "20261030080013_day_max_prediction_paper.sql").read_text()
    old = old[old.index("  if tg_op='UPDATE' and (old.strategy_id="):old.index("revoke all on function arbdesk_private.day_max_order_guard")]
    assert old.replace("end $$;", "").strip() in guard
    view = leave[leave.index("create or replace view"):leave.index("$view$;")]
    assert "s14_day_max_prediction" not in view and "'filled','partial','rejected','expired','canceled'" in view
    assert leave.count("set_config('arbdesk.stripping'") == 2


def test_the_strip_fires_no_status_trigger_and_deletes_nothing():
    for rpc in ("prune_paper_order_payloads", "prune_paper_plan_payloads"):
        body = _fn(rpc)
        assert not re.search(r"\bdelete\s+from\b", body, re.I)
        assert "arbdesk.archiving" not in body
        update = body[body.index("update public."):]
        update = update[:update.index("returning")]
        assert not re.search(r"\bstatus\s*=", update), "the strip may not touch status"
        for guard in ("lock_timeout", "lock table public.", "p_dry_run must be explicit",
                      "p_expected_rows is required", "proprietary_data_manifests",
                      "rows have not reached the mirror", "archive row count mismatch",
                      "raise exception", "is distinct from"):
            assert guard in body, f"{rpc} lost its guard: {guard}"
    assert not re.search(r"\bdelete\s+from\b", SQL, re.I)
    assert not re.search(r"\bdrop\s+(table|view|function)\b", SQL, re.I)


def test_no_reader_reads_venue_metadata():
    """The key that is most of the weight is written in two places and read
    nowhere. A new reader must come with a change to this dataset."""
    allowed = {"sql/ad4_day_max_snapshots_leave.sql",
               "supabase/migrations/20270108130000_day_max_snapshots_leave.sql",
               "scripts/paper_worker.py", "scripts/paper_plans.py", "sql/ad4_paper_ledger_history.sql",
               "supabase/migrations/20261226150000_paper_ledger_history.sql",
               "web/tests/render/fixtures/paper-2026-10-06.json", "tests/test_paper_ledger_history.py",
               "tests/database/paper-ledger-history.cjs", "scripts/archive_observations.py", "sql/INSTALL_ORDER.txt",
               # the activity rows' copy of the key, archived by the next change (26 Dec)
               "sql/ad4_guarded_payload_strips.sql", "supabase/migrations/20261227130000_guarded_payload_strips.sql",
               "tests/test_guarded_payload_strips.py", "tests/database/guarded-payload-strips.cjs",
               # 25 Dec: the same views without the newest-100 condition
               "sql/ad4_archive_receipts_leave.sql", "supabase/migrations/20261231040000_archive_receipts_leave.sql",
               "tests/database/archive-receipts.cjs", "tests/test_archive_receipts_leave.py"}
    found = set()
    for top in ("scripts", "sql", "supabase", "web", "tools", "n8n", "tests"):
        for path in (ROOT / top).rglob("*"):
            if "node_modules" in path.parts or not path.is_file() or path.suffix in (".gz", ".png", ".ico", ".md"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if "venue_metadata" in text:
                found.add(str(path.relative_to(ROOT)))
    assert found <= allowed, f"venue_metadata is read in {sorted(found - allowed)}"
    worker = (ROOT / "scripts" / "paper_worker.py").read_text()
    assert worker.count("venue_metadata") == 1 and "result['venue_metadata'] = " in worker


def test_the_reclaim_allow_list_is_ad4_66s_plus_the_two_open_ones():
    """The list on main (ad4_66) plus archive_daily_city_presence and markets,
    which the three pull requests before this one add, and this one's two."""
    def listed(text):
        body = text[text.index("v_allowed constant text[] := array["):]
        return re.findall(r"'([a-z0-9_]+)'", body[:body.index("];")])
    ours = listed(SQL)
    ad4_66 = listed((ROOT / "sql" / "ad4_66_reclaim_archived_tables.sql").read_text())
    assert len(ours) == len(set(ours))
    # derived_capacity (26 Dec, sql/ad4_short_windows.sql) gets ad4_66's
    # autovacuum settings but asks for no receipt, so it is not on this list.
    assert set(ours) == set(ad4_66) | {"archive_daily_city_presence", "markets"}
    assert {"paper_orders", "paper_trade_plans"} <= set(ad4_66)


def test_the_record_is_append_only_service_only_and_named_for_the_mirror():
    assert "for each row execute function arbdesk_private.immutable_record()" in SQL
    assert "revoke all on public.paper_ledger_payloads_archived from public, anon, authenticated, service_role" in SQL
    assert "paper_ledger_payloads_archived" in mirror.NOT_MIRRORED
    for t in ("paper_orders", "paper_trade_plans"):
        assert mirror.TABLES[t]["kind"] == "snapshot"


def test_the_archive_file_keeps_each_part_byte_for_byte(monkeypatch, tmp_path):
    """PostgREST hands the part over as text (the view casts it); the file
    must hold that text unchanged, so its sha256 is the database's."""
    moved = '{"venue_metadata": {"a": [1, 2], "z": null, "volume": 0.12345678901234567890123, "q": "say \\"hi\\",\\nok"}}'
    row = {"order_id": "00000000-0000-0000-0000-000000000001", "account_id": "a", "strategy_id": None,
           "status": "filled", "requested_at": "2026-11-01T10:00:00+00:00",
           "expires_at": "2026-11-01T10:05:00+00:00", "result_sha256": "f" * 64,
           "result_moved": moved, "result_moved_sha256": hashlib.sha256(moved.encode()).hexdigest(),
           "context_sha256": "e" * 64, "context_moved": None, "context_moved_sha256": None}
    pages = [[row], []]
    seen = []

    def fake_rest(source, params):
        seen.append(source)
        return pages.pop(0)
    monkeypatch.setattr(ao, "rest", fake_rest)
    spec = ao.TABLES["paper_order_payloads"]
    blob, n, lo, hi = ao.export_cold(spec, dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc))
    assert n == 1 and seen[0] == "v_prunable_paper_order_payloads"
    got = list(csv.DictReader(io.StringIO(gzip.decompress(blob).decode())))
    assert got[0]["result_moved"] == moved
    assert hashlib.sha256(got[0]["result_moved"].encode()).hexdigest() == row["result_moved_sha256"]
    assert got[0]["context_moved"] == ""
    assert json.loads(got[0]["result_moved"])["venue_metadata"]["z"] is None
    assert ao.archive_asset_name("paper_order_payloads", spec, lo, hi, blob).endswith(
        hashlib.sha256(gzip.decompress(blob)).hexdigest() + ".csv.gz")


def test_the_harness_runs_right_after_the_bands_markets_one():
    pkg = json.loads((ROOT / "tests" / "database" / "package.json").read_text())["scripts"]["test"]
    assert "node bands-markets-history.cjs && node paper-ledger-history.cjs &&" in pkg
