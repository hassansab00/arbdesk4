"""The archive's receipts and the paused paper desk's venue details leave
(25 Dec, sql/ad4_archive_receipts_leave.sql); the paired records seal by day."""
import re
from pathlib import Path

import archive_observations as ao

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql/ad4_archive_receipts_leave.sql").read_text()
RECEIPTS = {"payload_receipts": "archived_payload_parts", "guarded_payload_receipts": "archived_guarded_payload_parts"}


def _view(text, name):
    start = text.index(f"execute $view$create or replace view public.{name}")
    return text[start:text.index("$view$;", start)]


def test_the_migration_is_the_file_and_is_installed_after_what_it_restates():
    assert (ROOT / "supabase/migrations/20261231040000_archive_receipts_leave.sql").read_text() == SQL
    order = [l for l in (ROOT / "sql/INSTALL_ORDER.txt").read_text().splitlines() if l and not l.startswith("#")]
    for before in ("ad4_70_archive_exemption.sql", "ad4_payload_strips.sql", "ad4_guarded_payload_strips.sql",
                   "ad4_paper_ledger_history.sql"):
        assert order.index(before) < order.index("ad4_archive_receipts_leave.sql")


def test_each_receipt_is_exported_whole():
    for name, table in RECEIPTS.items():
        spec = ao.TABLES[name]
        assert spec["table"] == table and spec["whole_utc_days"] and spec["content_addressed"]
        source = "ad4_payload_strips.sql" if name == "payload_receipts" else "ad4_guarded_payload_strips.sql"
        body = (ROOT / "sql" / source).read_text().split(f"create table if not exists public.{table}", 1)[1]
        body = body[:body.index("\n);")]
        assert set(re.findall(r"^\s+([a-z0-9_]+)\s+(?:text|integer|bigint|timestamptz)", body, re.M)) == set(spec["columns"])


def test_no_program_reads_the_receipts_that_leave():
    """checkpoint_history.py reads archived_more_payload_parts, which stays."""
    found = set()
    for top in ("scripts", "web", "tools", "supabase/functions"):
        for path in (ROOT / top).rglob("*"):
            if path.suffix in (".py", ".ts", ".tsx", ".js", ".cjs", ".mjs") and not {"node_modules", ".next", ".route-test"} & set(path.parts):
                text = path.read_text(encoding="utf-8")
                if any(re.search(rf"\b{t}\b", text) for t in RECEIPTS.values()):
                    found.add(str(path.relative_to(ROOT)))
    assert found <= {"scripts/archive_observations.py", "scripts/mirror_to_repo.py", "web/lib/sqlOwner.ts", "web/lib/provenance.ts"}
    assert "archived_more_payload_parts" not in ao.TABLES and "delete from public.archived_more" not in SQL


def test_the_two_paper_views_change_only_their_newest_hundred_rule():
    for name, source in (("v_prunable_paper_order_payloads", "ad4_paper_ledger_history.sql"),
                         ("v_prunable_paper_activity_payloads", "ad4_guarded_payload_strips.sql")):
        old, new = _view((ROOT / "sql" / source).read_text(), name), _view(SQL, name)
        old = re.sub(r",(?:rank|row_number)\(\) over \([^)]*\) as desk_rank", "", old)
        old = re.sub(r"where \w\.desk_rank > 100\n   and ", "where ", old)
        assert re.sub(r"\s+", " ", old) == re.sub(r"\s+", " ", new)
    # the desk page prints a plan's evidence, so plans keep their rule
    assert "v_prunable_paper_plan_payloads" not in SQL
    page = (ROOT / "web/components/PaperAutomation.tsx").read_text()
    assert "evidence:p.evidence" in page and "venue_metadata" not in page
