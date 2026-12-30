"""The bulky jsonb of old rows in three append-only tables to the archive (26 Dec).

Every paper_activity, paper_resolution_evidence and s10_day1_inputs row stays;
paper activity's payload venue_metadata, the gamma and clob of resolution
proofs a settlement cites, and S10's day-before hourly and models leave through
the verified archive (Hassan, 21 Dec, about the activity rows: "Yes, move it
too"). The append-only guard lets those UPDATEs through only while a prune
names the table and only when they remove jsonb content.
tests/database/guarded-payload-strips.cjs runs the guard, the views and the
prunes against real Postgres (every refusal, which rows are offered, the strip,
and every column put back exactly from the archive's text). These hold the
wiring, the archive file and the readers to it."""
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

SQL = (ROOT / "sql" / "ad4_guarded_payload_strips.sql").read_text()
MIGRATION = ROOT / "supabase" / "migrations" / "20261227130000_guarded_payload_strips.sql"
# dataset: (table, view, prune, cutoff column, floor, the columns it empties)
DATASETS = {
    "paper_activity_payloads": ("paper_activity", "v_prunable_paper_activity_payloads",
                                "prune_paper_activity_payloads", "occurred_at", 7, ("payload",)),
    "resolution_payloads": ("paper_resolution_evidence", "v_prunable_resolution_payloads",
                            "prune_resolution_payloads", "captured_at", 1, ("gamma", "clob")),
    "s10_inputs_payloads": ("s10_day1_inputs", "v_prunable_s10_inputs_payloads",
                            "prune_s10_inputs_payloads", "local_date", 2, ("hourly", "models")),
}


def _code(text=SQL):
    return "\n".join(l for l in text.splitlines() if not l.strip().startswith("--"))


def _view(name):
    code = _code()
    start = code.index(f"create or replace view public.{name}")
    return code[start:code.index("comment on view", start)]


def _fn(name):
    code = _code()
    start = code.index(f"create or replace function public.{name}(")
    return code[start:code.index("$fn$;", start)]


def test_the_migration_is_the_reinstall_and_is_installed_once_after_what_it_needs():
    assert MIGRATION.read_text() == SQL
    order = [l.split("#")[0].strip() for l in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()]
    order = [l for l in order if l]
    assert order.count("ad4_guarded_payload_strips.sql") == 1
    at = order.index("ad4_guarded_payload_strips.sql")
    for before in ("ad4_70_archive_exemption.sql", "ad4_74_prune_resolution_evidence.sql",
                   "ad4_paper_ledger_history.sql"):
        assert order.index(before) < at
    versions = [p.name[:14] for p in (ROOT / "supabase" / "migrations").glob("*.sql")]
    assert versions.count("20261227130000") == 1


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_each_dataset_reads_its_view_and_prunes_through_its_function(name):
    table, view, rpc, cut, floor, _cols = DATASETS[name]
    spec = ao.TABLES[name]
    assert (spec["table"], spec["read_from"], spec["prune_rpc"], spec["cutoff_col"]) == (table, view, rpc, cut)
    assert spec["cutoff_is_date"] is (cut == "local_date")
    assert spec["content_addressed"] is True and spec["needs_feature_cache"] is False
    # S10's inputs are mirrored by fetched_at with a `through`; paper_activity
    # is a whole snapshot (its prune refuses instead); the proofs are not
    # mirrored at all.
    assert bool(spec.get("mirror_first")) is (name == "s10_inputs_payloads")
    body = _view(view)
    for col in spec["columns"]:
        assert col in body, f"{view} does not select {col}"
    if name == "s10_inputs_payloads":
        # its two-column key joined into one to page on; the columns go
        assert spec["pk_joins"] == ["city_key", "local_date"] and spec["pk"] not in spec["columns"]
        assert "jsonb_build_array(f.city_key,f.local_date)::text as input_key" in body
    else:
        assert spec["pk"] in spec["columns"] and spec["pk_is_exported_because"]
    # The floor the function refuses under is the floor the dataset declares.
    assert spec["min_keep_days"] == int(re.search(r"p_keep_days<(\d+)", _fn(rpc)).group(1)) == floor
    assert spec["keep_days"] >= floor
    wf = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert f"'{name}'" in wf


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_nothing_is_deleted_so_no_reclaim_is_asked(name):
    spec = ao.TABLES[name]
    assert spec["reclaim"] is False and "nothing deleted" in spec["reclaim_note"]
    assert "request_reclaim" not in _code(), "this change does not restate request_reclaim"
    assert not re.search(r"\bdelete\s+from\s+public\.", _code(), re.I)
    assert not re.search(r"\bdrop\s+(table|view|function)\b", _code(), re.I)
    assert not re.search(r"^\s*truncate\b", _code(), re.I | re.M)


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_each_prune_keeps_every_guard_and_claims_the_strip_only_around_its_update(name):
    table, _view_name, rpc, _cut, _floor, cols = DATASETS[name]
    body = _fn(rpc)
    for guard in ("lock_timeout','2s'", f"lock table public.{table} in share row exclusive mode",
                  "p_dry_run must be explicit", "p_expected_rows is required",
                  "proprietary_data_manifests", "archive row count mismatch", "raise exception",
                  "is distinct from", "rollback"):
        assert guard in body, f"{rpc} lost its guard: {guard}"
    assert "security definer" in body
    claim = body.index(f"set_config('arbdesk.stripping','{table}',true)")
    give_back = body.index("set_config('arbdesk.stripping','',true)")
    update = body.index(f"update public.{table}")
    for guard in ("p_keep_days<", "p_dry_run must be explicit", "p_expected_rows is required",
                  "proprietary_data_manifests", "archive row count mismatch", "if p_dry_run then"):
        assert body.index(guard) < claim, f"{guard!r} must be checked before the exemption is claimed"
    assert claim < update < give_back
    assert body.count("arbdesk.stripping") == 2 and "arbdesk.archiving" not in body
    # the update sets only the columns it empties
    sets = body[update:body.index("from v", update)]
    assigned = set(re.findall(r"(?:set|,)\s*(\w+)\s*=", sets))
    assert assigned == set(cols), f"{rpc} updates {assigned}"
    assert f"revoke all on function public.{rpc}(" in SQL and f"to service_role;" in SQL
    if name != "resolution_payloads":
        assert "rows have not reached the mirror" in body


def test_the_record_is_append_only_service_only_and_named_for_the_mirror():
    code = _code()
    assert "create trigger archived_guarded_payload_parts_immutable before update or delete" in code
    assert "revoke all on public.archived_guarded_payload_parts from public, anon, authenticated, service_role" in code
    assert "check (moved_keys is not null or moved_sha256 = full_sha256)" in code
    assert "archived_guarded_payload_parts" in mirror.NOT_MIRRORED
    assert "resolution_payloads" in mirror.NOT_MIRRORED["paper_resolution_evidence"]
    assert mirror.TABLES["paper_activity"]["kind"] == "snapshot"
    assert mirror.TABLES["s10_day1_inputs"] == mirror.append("fetched_at", "city_key", "local_date")


def test_a_row_in_its_desks_newest_hundred_is_never_offered():
    """The desk page reads select * of a desk's newest 100 activity rows by
    event_id (route.ts and the edge function). If that page grows, the view
    must."""
    route = (ROOT / "web" / "app" / "api" / "paper-desk" / "route.ts").read_text()
    edge = (ROOT / "supabase" / "functions" / "paper-desk" / "index.ts").read_text()
    assert ("client.from('paper_activity').select('*').eq('account_id',account)"
            ".order('event_id',{ascending:false}).limit(100)") in route
    assert "paper_activity?select=*&account_id=eq.${account}&order=event_id.desc&limit=100" in edge
    body = _view("v_prunable_paper_activity_payloads")
    assert "row_number() over (partition by x.account_id order by x.event_id desc)" in body
    assert "a.desk_rank > 100" in body
    assert "where e.key in ('venue_metadata')" in body


def test_no_reader_reads_venue_metadata():
    """The activity row's venue_metadata is the fill result the worker wrote;
    nothing reads it. A new reader must come with a change to this dataset."""
    allowed = {"scripts/paper_worker.py", "scripts/paper_plans.py", "sql/ad4_paper_ledger_history.sql",
               "supabase/migrations/20261226150000_paper_ledger_history.sql",
               "sql/ad4_guarded_payload_strips.sql", "supabase/migrations/20261227130000_guarded_payload_strips.sql",
               "web/tests/render/fixtures/paper-2026-10-06.json", "tests/test_paper_ledger_history.py",
               "tests/database/paper-ledger-history.cjs", "tests/test_guarded_payload_strips.py",
               "tests/database/guarded-payload-strips.cjs", "scripts/archive_observations.py",
               "sql/INSTALL_ORDER.txt",
               # 30 Dec: Day Max orders' copy leaves too
               "sql/ad4_day_max_snapshots_leave.sql",
               "supabase/migrations/20270108130000_day_max_snapshots_leave.sql",
               # 25 Dec: the same two views, without the newest-100 condition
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
    # The integrity view reads only these payload keys of activity rows.
    integrity = (ROOT / "sql" / "ad4_81_paper_desk_integrity.sql").read_text()
    assert set(re.findall(r"v\.payload(?:->>|\s*\?\s*)'(\w+)'", integrity)) == {
        "realized_pnl", "basis_written_off", "positions_cleared"}


def test_a_cited_proof_with_anything_open_on_its_band_is_never_offered():
    """The settlement sweep reads the newest stored proof of a band it holds
    and raises if it is not a final venue answer (paper_settlement.py), so a
    proof whose band still has shares or a live order keeps its payload; an
    uncited proof is the `resolution` dataset's, whole."""
    body = _view("v_prunable_resolution_payloads")
    assert "exists(select 1 from public.paper_position_settlements s where s.proof_id=e.proof_id)" in body
    assert "p.shares > 0" in body and "o.status in ('queued','working')" in body
    assert body.count("b.condition_id=e.condition_id and b.token_yes=e.token_yes and b.token_no=e.token_no") == 2
    sweep = (ROOT / "scripts" / "paper_settlement.py").read_text()
    assert "rest_all('paper_positions',{'shares':'gt.0'" in sweep
    assert "if band_id in held and str(band['condition_id']) in existing:" in sweep
    assert "'select':'proof_id,winning_token,gamma,clob'" in sweep
    old = (ROOT / "sql" / "ad4_74_prune_resolution_evidence.sql").read_text()
    assert "select 1 from public.paper_position_settlements s where s.proof_id = e.proof_id" in old


def test_the_s10_inputs_the_tick_reads_are_never_offered():
    """The tick reads each city's local today (fetch_inputs) and the dates of
    checkpoints due within 75 minutes, all on the target day itself; the
    oldest is a city's local yesterday, never before the UTC date two days
    ago."""
    body = _view("v_prunable_s10_inputs_payloads")
    assert "f.local_date < (now() at time zone 'UTC')::date - 2" in body
    tick = (ROOT / "scripts" / "tick.py").read_text()
    assert "GRACE_MIN = 75" in tick
    assert ('FIXED_LOCAL = {"day_ahead": (-1, 9, 0), "morning": (0, 9, 0), "noon": (0, 12, 0), '
            '"d1_eve": (-1, 18, 0)}') in tick
    s10 = (ROOT / "scripts" / "s10_shadow.py").read_text()
    assert 'CHECKPOINTS = ("morning", "noon", "prepeak_2h", "prepeak_1h", "postpeak_1h")' in s10
    assert s10.count('"s10_day1_inputs", [("select"') == 2


@pytest.mark.parametrize("name,row,moved", [
    ("paper_activity_payloads",
     {"event_id": 7, "account_id": "a", "order_id": None, "event_type": "execution_completed",
      "occurred_at": "2026-11-01T10:00:00+00:00", "payload_sha256": "f" * 64},
     {"payload_moved": '{"venue_metadata": {"a": [1, 2], "z": null, "volume": 0.12345678901234567890123}}'}),
    ("resolution_payloads",
     {"proof_id": "abc", "condition_id": "0x1", "token_yes": "1", "token_no": "2", "winning_token": "1",
      "captured_at": "2026-11-01T10:00:00+00:00"},
     {"gamma_moved": '{"q": "say \\"hi\\",\\nok", "closed": true}', "clob_moved": None}),
    ("s10_inputs_payloads",
     {"input_key": '["nyc", "2026-11-01"]', "city_key": "nyc", "local_date": "2026-11-01",
      "fetched_at": "2026-11-01T12:00:00+00:00"},
     {"hourly_moved": '{"9": [12.5, 40, 301.25]}', "models_moved": '{"gfs": 13.9}'}),
])
def test_the_archive_file_keeps_each_part_byte_for_byte(monkeypatch, name, row, moved):
    """PostgREST hands each part over as text (the view casts it); the file
    must hold that text unchanged, so its sha256 is the database's."""
    spec = ao.TABLES[name]
    full = dict(row)
    for col, text in moved.items():
        full[col] = text
        sha = col.replace("_moved", "_moved_sha256" if name == "paper_activity_payloads" else "_sha256")
        full[sha] = hashlib.sha256(text.encode()).hexdigest() if text is not None else None
    pages = [[full], []]
    seen = []

    def fake_rest(source, params):
        seen.append(source)
        return pages.pop(0)
    monkeypatch.setattr(ao, "rest", fake_rest)
    cutoff = dt.date(2026, 12, 1) if spec["cutoff_is_date"] else dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    blob, n, lo, hi = ao.export_cold(spec, cutoff)
    assert n == 1 and seen[0] == spec["read_from"]
    got = list(csv.DictReader(io.StringIO(gzip.decompress(blob).decode())))[0]
    assert list(got) == spec["columns"]
    for col, text in moved.items():
        if text is None:
            assert got[col] == ""
        else:
            assert got[col] == text
            json.loads(got[col])
            sha = col.replace("_moved", "_moved_sha256" if name == "paper_activity_payloads" else "_sha256")
            assert hashlib.sha256(got[col].encode()).hexdigest() == got[sha]
    assert ao.archive_asset_name(name, spec, lo, hi, blob).endswith(
        hashlib.sha256(gzip.decompress(blob)).hexdigest() + ".csv.gz")


def test_the_job_sla_rows_follow_the_archive():
    for name in DATASETS:
        assert f"('archive_{name}', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')" in SQL


def test_the_harness_runs_right_after_the_paper_ledger_one():
    pkg = json.loads((ROOT / "tests" / "database" / "package.json").read_text())["scripts"]["test"]
    chain = pkg.split(" && ")
    assert chain.index("node guarded-payload-strips.cjs") > chain.index("node paper-ledger-history.cjs")
