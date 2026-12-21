#!/usr/bin/env python3
"""Do the five whole-history readers of band_probabilities return the same rows
once the marks are frozen and the rows behind them are gone? (26 Dec,
sql/ad4_band_price_marks.sql)

The live proof CLAUDE.md asks for before a live view is replaced, written as
SQL because this sandbox has no key. Run each file through the Supabase SQL
tool BEFORE the migration is applied, as one statement batch. Nothing is
written: every object is a temp object dropped at commit. Each file:

  1. opens a REPEATABLE READ snapshot, so the live views and the copies read
     the same rows;
  2. builds, as temp tables, derived_band_price_marks and
     derived_city_day_price exactly as freeze_band_price_marks would write
     them now (the migration's own SELECTs);
  3. builds a temp table named band_probabilities: the live table minus what
     the NEW v_prunable_band_probabilities (the migration's own text) offers
     for markets dated before the cut (--cut-days, default 3, the keep);
  4. builds the reader as the migration defines it, as a temp view reading
     those copies (pg_temp is searched first; the migration's public.
     names for the three tables are pointed at pg_temp);
  5. returns live_n and new_n (the live view, the new view on the copies),
     old_minus_new and new_minus_old (EXCEPT ALL both ways), and the rows
     the copy lacks.

Every old_minus_new and new_minus_old must be 0. v_trajectory_evidence takes
ANY row at a city-day's newest published instant (distinct on with no
tie-break); where those rows disagree the old view's answer is arbitrary, so
its file also reports split_city_days and compares the rest, and the new view
keeps every row of such a city-day.

  python tools/band_price_marks_proof.py --sql-dir <dir> [--cut-days 3]
"""
import argparse
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READERS = ["v_calibration_evidence", "v_city_hit_history_live", "v_hit_ladders",
           "v_probability_reliability", "v_trajectory_evidence"]
TEMP = ("band_probabilities", "derived_band_price_marks", "derived_city_day_price")


def _sql():
    with open(os.path.join(ROOT, "sql", "ad4_band_price_marks.sql"), encoding="utf-8") as fh:
        return fh.read()


def _between(text, opener, closer):
    i = text.index(opener)
    return text[i + len(opener):text.index(closer, i + len(opener))]


def _to_temp(body):
    for t in TEMP:
        body = re.sub(rf"\bpublic\.{t}\b", f"pg_temp.{t}", body)
    return body


def parts(sql):
    """The migration's own text for each piece, the readers pointed at pg_temp."""
    due = _between(sql, "create or replace view public.v_band_price_marks_due\nwith (security_invoker = true) as\n", "$view$;")
    live = _between(sql, "create or replace view public.v_city_day_price_live\nwith (security_invoker = true) as\n", "$view$;")
    day_due = _between(sql, "create or replace view public.v_city_day_price_due\nwith (security_invoker = true) as\n", "$view$;")
    freeze = _between(sql, "create or replace function public.freeze_band_price_marks()", "$body$;")
    marks_select = _between(freeze, "priced_at, priced_rows, priced_raw_probs)\n", "\n   where not exists")
    prunable = _between(sql, "create or replace view public.v_prunable_band_probabilities\nwith (security_invoker = true) as\n", "$view$;")
    readers = {r: _between(sql, f"execute $v$create or replace view public.{r} as\n", "$v$;") for r in READERS}
    return due, live, day_due, marks_select, prunable, readers


def proof_sql(reader, cut_days, sql=None):
    due, live, day_due, marks_select, prunable, readers = parts(sql or _sql())
    marks_cols = ("band_id, city_key, for_date, day_starts_at, eve_at, pre_prob_id, pre_computed_at, pre_raw_prob, "
                  "pre_calibrated_prob, pre_forecast_max_c, pre_sigma_c, pre_confidence, pre_regime_label, pre_centre_c, "
                  "eve_prob_id, eve_computed_at, eve_raw_prob, eve_calibrated_prob, priced_at, priced_rows, priced_raw_probs")
    # The due views read the live tables (public.), as they will.
    due = due.replace("public.v_city_day_price_live", "pg_temp.v_city_day_price_live")
    day_due = day_due.replace("public.v_city_day_price_live", "pg_temp.v_city_day_price_live")
    marks_select = marks_select.replace("public.v_band_price_marks_due", "pg_temp.v_band_price_marks_due")
    # The new prunable view: the live table, the temp marks.
    offered = (prunable.replace("public.derived_band_price_marks", "pg_temp.derived_band_price_marks")
                       .replace("public.derived_city_day_price", "pg_temp.derived_city_day_price")
                       .replace("public.v_band_price_marks_due", "pg_temp.v_band_price_marks_due")
                       .replace("public.v_city_day_price_due", "pg_temp.v_city_day_price_due"))
    new = _to_temp(readers[reader])
    where = ""
    split = "0"
    if reader == "v_trajectory_evidence":
        bad = ("(select l.city_key, l.for_date from pg_temp.v_city_day_price_live l "
               "where l.n_centres > 1 or l.n_widths > 1)")
        where = f" where (t.city_key, t.local_date) not in {bad}"
        split = f"(select count(*) from {bad} s)"
    return f"""set transaction isolation level repeatable read;
create or replace temp view v_band_price_marks_due as
{due};
create or replace temp view v_city_day_price_live as
{live};
create or replace temp view v_city_day_price_due as
{day_due};
create temp table derived_band_price_marks on commit drop as
select x.* from (
  select {marks_cols}
    from (
{marks_select}
    ) y({marks_cols})
) x;
create temp table derived_city_day_price on commit drop as
select u.city_key, u.for_date, u.published_at, u.centre_c, u.forecast_sigma_c, u.n_rows
  from pg_temp.v_city_day_price_due u;
create temp table _offered on commit drop as
select prob_id from (
{offered}
) v where v.resolution_date < current_date - {int(cut_days)};
create temp table band_probabilities on commit drop as
select p.* from public.band_probabilities p where p.prob_id not in (select prob_id from _offered);
create index on band_probabilities (band_id, computed_at);
analyze band_probabilities;
create or replace temp view {reader}_new as
{new};
select '{reader}' as v,
       (select count(*) from public.band_probabilities) as live_rows,
       (select count(*) from pg_temp.band_probabilities) as copy_rows,
       (select count(*) from pg_temp.derived_band_price_marks) as band_marks,
       (select count(*) from pg_temp.derived_city_day_price) as city_day_marks,
       (select count(*) from public.{reader}) as live_n,
       (select count(*) from pg_temp.{reader}_new) as new_n,
       {split} as split_city_days,
       (select count(*) from (select * from public.{reader} t{where}
                               except all select * from pg_temp.{reader}_new t{where}) d) as old_minus_new,
       (select count(*) from (select * from pg_temp.{reader}_new t{where}
                               except all select * from public.{reader} t{where}) d) as new_minus_old;
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sql-dir", required=True)
    ap.add_argument("--cut-days", type=int, default=3)
    args = ap.parse_args()
    os.makedirs(args.sql_dir, exist_ok=True)
    for i, reader in enumerate(READERS, 1):
        path = os.path.join(args.sql_dir, f"{i}_{reader}.sql")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(proof_sql(reader, args.cut_days))
        print(path)


if __name__ == "__main__":
    main()
