"""Smaller files, not one row removed (25 Dec): what the file may and may not do."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql/ad4_shrink_without_removing.sql").read_text()
CODE = "\n".join(l for l in SQL.splitlines() if not l.lstrip().startswith("--"))
OUTSIDE_PRUNE = CODE[:CODE.index("$fn$")] + CODE[CODE.index("end $fn$;"):]


def _prune(text):
    body = text[text.index("create or replace function public.prune_resolution_verdicts("):]
    return body[:body.index("end $fn$;")]


def test_the_migration_is_the_installed_file():
    assert (ROOT / "supabase/migrations/20261231080000_shrink_without_removing.sql").read_text() == SQL


def test_nothing_but_the_prune_deletes_a_row():
    assert not re.search(r"\b(delete from|truncate|drop table)\b", OUTSIDE_PRUNE, re.I)


def test_the_prune_changes_only_the_tallys_key():
    old = _prune((ROOT / "sql/ad4_settlement_history.sql").read_text())
    old = old.replace("as t (condition_id,band_id,settled_yes,captured_ats)", "as t (band_id,settled_yes,captured_ats)")
    old = old.replace("  select p.condition_id,\n         (select b.band_id", "  select (select b.band_id")
    old = old.replace("on conflict (condition_id,band_id,settled_yes)", "on conflict (band_id,settled_yes)")
    assert _prune(SQL) == old


def test_every_view_is_compared_both_ways_before_the_change_stands():
    for view, copy in (("v_venue_band_resolution", "shrink_before_band"),
                       ("v_venue_market_resolution", "shrink_before_market"),
                       ("v_proven_conditions", "shrink_before_proven")):
        assert f"(select * from public.{view} except all select * from {copy})" in CODE
        assert f"(select * from {copy} except all select * from public.{view})" in CODE
        assert f"{view} differs in % rows" in CODE
    assert CODE.index("a tally''s condition is not its band''s") < CODE.index("drop column condition_id")


def test_the_catalog_jobs_are_dated_cleaned_up_and_avoid_the_clock():
    names = re.findall(r"format\('(ad4_\w+?)%", CODE)
    assert names and all(n.startswith("ad4_rewrite_dec_cat") for n in names)
    assert CODE.count("between 30 and 49 loop") == 2
    assert "not c.relisshared" in CODE and "<> current_user" in CODE
    assert "v_at > timestamptz '2026-12-27 20:00:00+00'" in CODE
