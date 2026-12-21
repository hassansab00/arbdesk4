"""Old markets' rules text to the archive (25 Dec): the dataset is wired the
way the other archive datasets are, and every reader the SQL file names reads
what the view assumes it reads.

The database side (which markets the view offers, the prune's guards, the
sha256 record, record_missing_market_rules, the duplicate indexes) is
tests/database/bands-markets-history.cjs."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402

SQL = (ROOT / "sql" / "ad4_bands_markets_history.sql").read_text(encoding="utf-8")
SPEC = ao.TABLES["market_rules"]


def test_the_migration_is_the_sql_file_and_installs_after_what_it_checks():
    assert SQL.encode() == (ROOT / "supabase" / "migrations" /
                            "20261226140000_bands_markets_history.sql").read_bytes()
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    for before in ("ad4_temperature_forward.sql", "ad4_original_side_retire_sealed.sql",
                   "ad4_original_side_source_parts.sql", "ad4_settlement_history.sql",
                   "ad4_call_record_history.sql", "ad4_70_archive_exemption.sql",
                   "ad4_91_database_jobs.sql"):
        assert order.index("ad4_bands_markets_history.sql") > order.index(before), before


def test_the_dataset_exports_every_column_the_view_offers_and_clears_only_the_text():
    view = SQL[SQL.index("create or replace view public.v_prunable_market_rules"):]
    view = view[:view.index("from public.markets m")]
    for col in SPEC["columns"]:
        assert col in view, col
    assert SPEC["table"] == "markets" and SPEC["read_from"] == "v_prunable_market_rules"
    assert SPEC["prune_rpc"] == "prune_market_rules" and SPEC["pk"] == "market_id"
    assert SPEC["cutoff_col"] == "resolution_date" and SPEC["cutoff_is_date"]
    assert SPEC["content_addressed"] is True
    prune = SQL[SQL.index("create or replace function public.prune_market_rules"):]
    prune = prune[:prune.index("$fn$;")]
    # The row stays: the prune updates the one column, deletes nothing.
    assert "delete from" not in prune.lower()
    assert re.search(r"update public\.markets m set rules_text=null\b", prune)
    assert "rules_text=null," not in prune


def test_the_floor_is_the_spec_s_and_the_mirror_has_every_market_first():
    # 30 when this file installed it; sql/ad4_more_payload_strips.sql restates
    # the function with the floor at 16 (27 Dec), and it installs after.
    assert SPEC["keep_days"] == SPEC["min_keep_days"] == 16
    assert "p_keep_days<30 then" in SQL
    more = (ROOT / "sql" / "ad4_more_payload_strips.sql").read_text(encoding="utf-8")
    assert "p_keep_days<16 then" in more
    m = mirror.TABLES["markets"]
    # Copied whole (rules text included) by the cutoff's own column, well
    # inside the keep.
    assert m["kind"] == "closed" and m["date"] == "resolution_date" and not m.get("via")
    assert mirror.CLOSED_AFTER_DAYS < SPEC["min_keep_days"]
    assert "current_date - 9" in SQL and "resolution_date < (now() at time zone 'UTC')::date - 9" in SQL
    assert SPEC["mirror_first"] and SPEC["mirrored_by_date"]
    assert "market_rules_archived" in mirror.NOT_MIRRORED


def test_no_job_reads_the_archived_text_back():
    """The market_rules files are the archive's copy; no job reads them, so no
    mount gates the prune (private_retirement.retirable)."""
    import private_retirement as pr
    for module, (datasets, _) in pr.archive_reads().items():
        assert "market_rules" not in datasets, module
    assert pr.retirable(["market_rules"]) == {"market_rules": None}


def test_the_readers_the_sql_file_names_read_what_it_says():
    """Each reader of markets.rules_text is where the header says, doing what
    the view relies on. If one moves or changes, this fails and the view's
    conditions must be read again."""
    wo = (ROOT / "scripts" / "weather_outcomes.py").read_text(encoding="utf-8")
    # The window read, and a city-day whose newest evidence is verified skipped
    # before its rules are read.
    assert '("select", "market_id,city_key,resolution_date,rules_text,last_seen_at")' in wo
    assert 'finalized = {key for key, row in existing.items()\n                 if row.get("record_status") == "verified"}' in wo
    assert "if key in done:\n            continue" in wo
    assert 'if prior and prior.get("record_status") == "verified":' in wo
    assert 'order="city_key.asc,for_date.asc,captured_at.asc,evidence_id.asc"' in wo

    temp = (ROOT / "sql" / "ad4_temperature_forward.sql").read_text(encoding="utf-8")
    score = temp[temp.index("create or replace function public.temperature_score()"):]
    score = score[:score.index("end $$;")]
    assert "not exists(select 1 from public.temperature_scores s where s.call_id=t.call_id)" in score
    assert "arbdesk_private.temperature_rules(t.market_id,clock_timestamp())" in score

    enc = (ROOT / "supabase" / "migrations" / "20261112133331_original_side_ladder_encoding.sql").read_text()
    assert ("select rr.* into r from public.market_rule_receipts rr where rr.market_id=b.market_id "
            "and rr.received_at<=p.frozen_at") in enc
    assert "select * into p from public.prediction_checkpoints where checkpoint_id=p_call;" in enc
    assert "jsonb_populate_record(null::public.prediction_checkpoints,d.record) x where d.call_id=p_call" in enc
    assert "select * into b from public.v_canonical_bands where band_id::text=p.top_band_id;" in enc

    retire = (ROOT / "sql" / "ad4_original_side_retire_sealed.sql").read_text(encoding="utf-8")
    assert ("union all select rules_text,rules_fetched_at from public.markets where market_id=(packet#>>'{identity,market_id}')::uuid\n"
            "    and packet#>>'{identity,rule_receipt_id}' is null") in retire

    awc = (ROOT / "supabase" / "migrations" / "20261023171236_awc_contract_observation_receipts.sql").read_text()
    assert "where m.resolution_date=(now() at time zone c.timezone)::date" in awc

    p05 = json.loads((ROOT / "n8n" / "P0.5_refresh_rules_text.template.json").read_text())
    load = next(n for n in p05["nodes"] if n["name"] == "Load open markets")
    assert "closed=eq.false" in load["parameters"]["url"]

    pe = (ROOT / "scripts" / "probability_engine.py").read_text(encoding="utf-8")
    assert 'rest("v_priceable_markets"' in pe and "contract_inputs.annotate(rows, rest)" in pe

    mr = (ROOT / "scripts" / "market_rules.py").read_text(encoding="utf-8")
    assert "if (m['city_key'],str(m['resolution_date'])) in needed" in mr


def test_every_sql_reader_of_the_column_is_named():
    """A new SQL reader of markets.rules_text must be read and named in the
    header before it ships."""
    named = {
        "20261023171236_awc_contract_observation_receipts.sql",
        "20261030170827_initial_market_rule_receipts.sql",
        "20261104171359_isolated_temperature_candidate.sql",
        "20261111214539_original_call_side_evidence.sql",
        "20261112133331_original_side_ladder_encoding.sql",
        "20261218120000_original_side_retire_sealed.sql",
        "ad4_temperature_forward.sql", "ad4_original_side_retire_sealed.sql",
        "ad4_bands_markets_history.sql", "20261226140000_bands_markets_history.sql",
        # the same prune, restated with the floor at 16 (27 Dec)
        "ad4_more_payload_strips.sql", "20261227180000_more_payload_strips.sql",
    }
    pattern = re.compile(r"\b(?:m|mk|mm)\.rules_text\b|select rules_text,rules_fetched_at from public\.markets")
    found = set()
    for path in list((ROOT / "sql").glob("*.sql")) + list((ROOT / "supabase" / "migrations").glob("*.sql")):
        text = "\n".join(l for l in path.read_text(encoding="utf-8").splitlines()
                         if not l.lstrip().startswith("--"))
        if pattern.search(text):
            found.add(path.name)
    assert found == named, sorted(found ^ named)
