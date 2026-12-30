"""The archive could never delete anything, and nothing said so out loud.

ad4_69 added prune_research_captures so the archive could move cold captures
to a Release and free the space. It shipped without checking whether anything
already refused the delete. Something did:

    CREATE TRIGGER research_immutable BEFORE DELETE OR UPDATE
      ON public.research_captures FOR EACH ROW
      EXECUTE FUNCTION arbdesk_private.immutable_record()

which raises unconditionally. So every nightly run did the whole job - export
78,291 rows, gzip to 11.6 MB, upload, re-download, verify the count - and then
died on the prune with "Append-only record; write a linked correction
instead". A red workflow every night, and a database that reached 643 MB
against a 500 MB tier while the job that was meant to shrink it reported
failure nobody read.

The guard itself is correct and fifteen tables depend on it. What it lacked
was a way to tell an EDIT from a MOVE: an archive verifies the rows into a
Release before deleting them, and they stay readable there forever.

These pin the four narrowings, because an exemption that widens by accident
is worse than no archive at all.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql" / "ad4_70_archive_exemption.sql"


def _code():
    """The file with comment lines stripped.

    Every one of these files explains the bug directly above the fix, so a
    naive substring search matches the prose and passes on code that still has
    the bug. That has happened repeatedly in this repo.
    """
    return "\n".join(l for l in SQL.read_text(encoding="utf-8").splitlines()
                     if not l.strip().startswith("--"))


def _guard(text):
    start = text.index("create or replace function arbdesk_private.immutable_record()")
    return text[start:text.index("$fn$;", start) + 5]


def _branches():
    """The guard's two exemptions, each as the code between its `if` and the
    `end if;` that closes it."""
    body = _guard(_code())
    archive = body[body.index("if tg_op = 'DELETE'"):]
    archive = archive[:archive.index("end if;")]
    strip = body[body.index("if tg_op = 'UPDATE'"):]
    strip = strip[:strip.index("return new;")]
    return body, archive, strip


def test_the_archive_exemption_is_delete_only():
    """A TRUNCATE still takes rows nobody counted, and arbdesk.archiving still
    allows nothing but a DELETE."""
    body, archive, strip = _branches()
    assert "tg_op = 'DELETE'" in archive and "arbdesk.archiving" in archive, (
        "without this the archive's exemption would cover UPDATE and TRUNCATE too")
    assert "return old;" in archive
    assert "arbdesk.archiving" not in strip, "the archive's setting must not unlock an UPDATE"
    assert body.count("arbdesk.archiving") == 1
    assert body.rstrip().endswith("raise exception 'Append-only record; write a linked correction instead';\nend\n$fn$;"), (
        "every path that is not an exemption must still raise")


def test_the_strip_exemption_is_an_update_that_only_removes_jsonb():
    """26 Dec (sql/ad4_guarded_payload_strips.sql; Hassan, 21 Dec: "Yes, move
    it too"). An UPDATE passes only under arbdesk.stripping naming this table,
    row by row, and only when every non-jsonb column is unchanged and every
    jsonb column is the same type, contained in the old value and, when an
    object, has only lost top-level keys. tests/database/guarded-payload-strips.cjs
    proves each refusal against real Postgres."""
    body, archive, strip = _branches()
    assert "tg_op = 'UPDATE' and tg_level = 'ROW'" in strip
    assert "current_setting('arbdesk.stripping', true) = tg_table_name" in strip
    assert "a.atttypid = 'pg_catalog.jsonb'::pg_catalog.regtype" in strip
    assert "(v_old - v_json)::text is distinct from (v_new - v_json)::text" in strip, (
        "a non-jsonb column could change")
    assert "jsonb_typeof(v_old -> v_col) is distinct from pg_catalog.jsonb_typeof(v_new -> v_col)" in strip
    assert "not ((v_old -> v_col) @> (v_new -> v_col))" in strip
    assert "((v_old -> v_col) -> e.key)::text is distinct from e.value::text" in strip, (
        "containment alone lets a strip duplicate or reorder array elements")
    assert strip.count("raise exception 'Append-only record") == 2
    assert "arbdesk.stripping" not in archive


def test_the_guard_is_the_same_in_both_files_that_install_it():
    """ad4_70 and the strips' file both state the guard; whichever runs last
    must leave the same function."""
    strips = (ROOT / "sql" / "ad4_guarded_payload_strips.sql").read_text(encoding="utf-8")
    assert _guard(SQL.read_text(encoding="utf-8")) == _guard(strips)


def test_only_the_strip_prunes_claim_the_strip_exemption():
    """Every set_config of arbdesk.stripping in the repository is one of the
    six prunes' (three on 26 Dec, two on 27 Dec, one on 30 Dec), transaction-local, naming its own table and given back."""
    import re
    found = {}
    for path in list((ROOT / "sql").glob("*.sql")) + list((ROOT / "supabase" / "migrations").glob("*.sql")):
        for m in re.finditer(r"set_config\('arbdesk\.stripping',\s*'([^']*)',\s*(\w+)\)", path.read_text(encoding="utf-8")):
            found.setdefault(path.name, []).append((m.group(1), m.group(2)))
    want = [("paper_activity", "true"), ("", "true"), ("paper_resolution_evidence", "true"), ("", "true"),
            ("s10_day1_inputs", "true"), ("", "true")]
    # and the two of sql/ad4_more_payload_strips.sql (27 Dec)
    more = [("weather_resolution_evidence", "true"), ("", "true"), ("prediction_checkpoints", "true"), ("", "true")]
    # and the paper orders' of sql/ad4_day_max_snapshots_leave.sql (30 Dec), which the Day Max guard reads
    orders = [("paper_orders", "true"), ("", "true")]
    assert found == {"ad4_day_max_snapshots_leave.sql": orders,
                     "20270108130000_day_max_snapshots_leave.sql": orders,
                     "ad4_guarded_payload_strips.sql": want,
                     "20261227130000_guarded_payload_strips.sql": want,
                     "ad4_more_payload_strips.sql": more,
                     "20261227180000_more_payload_strips.sql": more}
    scripts = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "scripts").rglob("*.py"))
    assert not re.search(r"['\"]arbdesk\.stripping['\"]", scripts), "a script names the setting"


def test_the_exemption_names_one_table_at_a_time():
    """Fifteen tables share this trigger. An exemption obtained for
    research_captures must not unlock fact_band_outcome."""
    code = _code()
    assert "= tg_table_name" in code, (
        "the setting must be compared against the table being written, or one "
        "exemption unlocks every append-only table at once")


def test_the_exemption_cannot_outlive_its_transaction():
    """set_config's third argument is is_local. Without it the setting would
    survive on a pooled connection and silently disarm the guard for whatever
    ran next on that session."""
    code = _code()
    for call in ("set_config('arbdesk.archiving', 'research_captures', true)",
                 "set_config('arbdesk.archiving', '', true)"):
        assert call in code, f"expected transaction-local {call}"
    assert "set_config('arbdesk.archiving', 'research_captures', false)" not in code


def test_the_prune_still_refuses_what_it_refused_before():
    """The exemption is claimed AFTER the guards, immediately around the
    delete, so a failed guard never reaches a transaction that could delete."""
    code = _code()
    assert "p_keep_days < 2" in code
    assert "p_expected_rows is required" in code
    assert "proprietary_data_manifests" in code

    claim = code.index("set_config('arbdesk.archiving', 'research_captures'")
    for guard in ("p_keep_days < 2", "p_expected_rows is required",
                  "proprietary_data_manifests", "archive row count mismatch"):
        assert code.index(guard) < claim, (
            f"{guard!r} must be checked before the exemption is claimed")


def test_only_the_service_role_can_run_the_prune():
    code = _code()
    assert "revoke all on function public.prune_research_captures" in code
    assert "to service_role" in code
    assert "security definer" in code


# ---------------------------------------------------------------------------
# THE SECOND TABLE TO CLAIM IT, and the one where the guard matters most.
#
# paper_resolution_evidence went 31 MB -> 75 MB in three days: 11,123 rows at
# about 7 KB each, because every row carries the full Gamma and CLOB payloads
# that prove a band's winner. It is also the most valuable table on the desk -
# those payloads are what make an outcome admissible - so what may be deleted
# is narrower than "old".
# ---------------------------------------------------------------------------
import re
from pathlib import Path as _Path

_PRUNE = _Path(__file__).resolve().parents[1] / "sql" / "ad4_74_prune_resolution_evidence.sql"


def _resolution_sql():
    return "\n".join(l for l in _PRUNE.read_text().splitlines()
                     if not l.strip().startswith("--"))


def test_only_a_proof_whose_verdict_is_kept_may_go():
    """A proof may leave only once the venue's answer it carries is kept
    elsewhere for good. Since P4.5 that is resolution_verdicts, written by
    trigger at insert and never pruned - and the match has to include the
    WINNER, not just the identity, or a proof whose verdict differs from the
    ledger's could be deleted as if it were a copy (P1.6, 24 Sep)."""
    sql = _resolution_sql()
    view = sql[sql.index("create or replace view v_prunable_resolution_evidence"):]
    view = view[: view.index(";")]
    assert "resolution_verdicts" in view
    assert "v.winning_token = e.winning_token" in view
    assert "exists" in view.lower()
    assert "paper_position_settlements" in view, "a proof a settlement cites must stay"

    delete = sql[sql.rindex("delete from public.paper_resolution_evidence"):]
    assert "v_prunable_resolution_evidence" in delete[: delete.index(";")], (
        "the delete does not go through the verdict-kept view, so it can take "
        "a proof that is still the only record of its own answer")


def test_the_archive_reads_the_same_view_the_prune_deletes_from():
    """The count contract only holds if the rows uploaded ARE the rows removed.
    Two hand-written predicates would drift, and the drift shows up as a
    refused prune at best and a wider delete at worst."""
    import archive_observations as ao
    spec = ao.TABLES["resolution"]
    assert spec["read_from"] == "v_prunable_resolution_evidence"
    assert spec["prune_rpc"] == "prune_resolution_evidence"
    assert "v_prunable_resolution_evidence" in _resolution_sql()


def test_the_surrogate_key_is_not_exported():
    """proof_id pages the export and means nothing outside the database that
    issued it. The venue's own identifiers travel instead."""
    import archive_observations as ao
    spec = ao.TABLES["resolution"]
    assert spec["pk"] == "proof_id"
    assert "proof_id" not in spec["columns"]
    for venue_id in ("condition_id", "token_yes", "token_no"):
        assert venue_id in spec["columns"]


def test_it_claims_the_same_narrow_exemption():
    sql = _resolution_sql()
    assert "set_config('arbdesk.archiving', 'paper_resolution_evidence', true)" in sql, (
        "the append-only guard exempts a DELETE only when the transaction-local "
        "setting names that exact table")
    assert "set_config('arbdesk.archiving', '', true)" in sql, "the exemption is not given back"


def test_the_window_floor_is_one_day_because_the_verdict_is_kept_at_insert():
    """Three days while databank read this table; one since it reads the
    verdict ledger (P4.5). A proof captured this morning still stays while its
    settlement runs."""
    sql = _resolution_sql()
    assert "p_keep_days < 1" in sql
    assert "being settled against" in sql
