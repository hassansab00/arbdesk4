"""
Move cold rows out of Postgres and into a GitHub Release.

THREE TABLES NOW. The archive covered the two weather tables and grew stale
against its own database: at 436 MB of a 500 MB tier, the 180-day window it
defaulted to had nothing left to take, and the table that had overtaken both
was not in the set at all.

    trades_observed         91 MB   156,008 rows    90,640 older than 90 days
    weather_observations    57 MB   239,617 rows   114,283 older than 90 days
    weather_forecasts       33 MB    81,693 rows    31,787 older than 90 days

    (at 180 days those same three give 0, 2,522 and 700 - which is why the
     default is ninety. The window has to be shorter than the history.)

trades_observed is the one that matters most and was the last to be covered.
All 91 MB of it is LIVE rows - n_dead_tup is 0, nothing ever updates or
deletes a trade - and 55 MB of that is indexes. So there is no bloat to
reclaim there, only rows nothing reads: v_band_volume and v_city_volume, its
only two consumers, both cut at settings.volume_thresholds.lookback_hours,
which is 24.

WHY IT SHRINKS SO FAR. A Postgres row carries a 24-byte header, per-column
length bytes, and an entry in every index on the table. Indexes are 78 MB of
weather_forecasts' 124 and 59 MB of weather_observations' 121, so removing 79%
of the rows returns far more than the heap figure alone suggests. The same
data as gzipped CSV is a few megabytes.

  python scripts/archive_observations.py --keep-days 90 --dry-run
  python scripts/archive_observations.py --keep-days 90 --table trades --commit

WHERE IT GOES. A GitHub Release asset on this repo: free, 2 GB per asset,
unlimited assets, durable, versioned, and already inside the pipeline that
produced the data. No new account, no new credential, no new bill.

(The idea of hiding data in YouTube uploads is real and people do it. It is
also against their terms, unqueryable, and takes minutes per megabyte. The
instinct - cold storage somewhere free - is right; this is the version that
works.)

WHAT MAKES IT SAFE, in order and without exception:

  1 refresh the feature cache, so every city-day about to lose its raw rows
    exists as a derived row first
  2 export the cold rows to gzipped CSV
  3 upload, then RE-DOWNLOAD and count the rows back
  4 only then prune

Step 3 is the one that matters. An upload that returns 201 and stores a
truncated file would otherwise be discovered months later, by a model with a
hole in it. prune_observations() independently refuses if step 1 did not cover
the range, so the guard exists on both sides.

Loading an archive back into local PostgreSQL: docs/local_archive.md.
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import sys
import traceback

import requests

from common import rest, log_run, rpc, refresh_feature_cache, _cfg, _headers

API = "https://api.github.com"
PAGE = 50000

# --- WHAT CAN BE ARCHIVED, AND HOW EACH ONE IS PAGED ----------------------
#
# weather_forecasts is now the LARGER of the two - 124 MB against 121 MB, and
# 79% of it is older than six months - so archiving only observations left the
# bigger half behind. Both follow the identical four steps; only the key, the
# cutoff column and the prune guard differ, so they are data rather than a
# second copy of the script.
#
# `pk` must be the PRIMARY KEY. Keyset paging on it is what makes the export
# safe: the cutoff columns are nowhere near unique (37 cities x 2 sources
# share a timestamp), Postgres gives no order among ties, and OFFSET paging
# over a non-unique order silently skips rows the prune then deletes anyway.
TABLES = {
    "model_skill": {
        "table": "derived_forecast_skill_model",
        "read_from": "v_prunable_model_skill",
        "pk": "skill_key",
        "pk_joins": ["city_key", "model", "computed_at", "lead_days"],
        "cutoff_col": "computed_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_model_skill",
        "tag": "model-skill-archive",
        "columns": ["city_key", "model", "computed_at", "lead_days", "n_days", "mae_c", "bias_c",
                    "p90_abs_err_c", "mae_bands", "pct_within_one_band", "band_width_c", "evidence_scope", "captured_at"],
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        "bytes_per_row": 345,
        "content_addressed": True,
    },
    # THE JOB LOG (12 Dec; Hassan chose the Supabase free plan on 11 Dec).
    # ingest_log was never pruned. v_prunable_ingest_log offers only rows no
    # reader asks for again: never the newest per job and status, never an
    # archive receipt that prune_boundary, observation_cut or
    # prune_was_recorded reads, never the trade ingest mark. Nine days stay
    # whole; the view holds refresh_page_cache rows 7 days more, for
    # v_outcome_pipeline (15 days from midnight). A newer run can make an older row prunable inside an
    # archived range, so the file name carries its content.
    "job_log": {
        "table": "ingest_log",
        "read_from": "v_prunable_ingest_log",
        "pk": "log_id",
        # Not logged_at: prunable_after is when a row superseding it under
        # every protecting order had itself been logged, so the rows offered
        # at one cutoff never change between the export and the prune
        # (sql/ad4_job_log_stable_cutoff.sql).
        "cutoff_col": "prunable_after",
        "cutoff_is_date": False,
        "prune_rpc": "prune_ingest_log",
        "tag": "job-log-archive",
        "columns": ["log_id", "job", "started_at", "finished_at", "status", "rows_written",
                    "detail", "rows", "logged_at", "prunable_after"],
        "keep_days": 9,
        "min_keep_days": 9,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 100.7 MiB over about 38,600 rows on 12 Dec is the
        # table with its indexes, not the row.
        "bytes_per_row": None,
        "content_addressed": True,
        "pk_is_exported_because": "readers order ties in logged_at by log_id (prune_trades' "
                                  "ingest mark, page cache receipts), and the mirror's copy "
                                  "of ingest_log carries it",
    },
    # THE SCHEDULER'S RUN HISTORY (16 Dec; Hassan chose the Supabase free
    # plan on 11 Dec). pg_cron writes a row into cron.job_run_details for
    # every run and never removes one: 22.6 MiB on 16 Dec. Nothing in the
    # platform reads it (sessions read it by hand, hours after a night's run),
    # so a run leaves a week after it started. start_time never changes once
    # written and new runs start now, so what one cutoff offers is the same at
    # the export and the prune (sql/ad4_scheduler_run_archive.sql).
    "scheduler_runs": {
        "table": "cron.job_run_details",
        "read_from": "v_prunable_scheduler_runs",
        "pk": "runid",
        "cutoff_col": "start_time",
        "cutoff_is_date": False,
        "prune_rpc": "prune_scheduler_runs",
        "tag": "scheduler-runs-archive",
        # runid pages the export and is not exported: pg_cron's own counter.
        "columns": ["jobid", "jobname", "status", "start_time", "end_time",
                    "return_message", "command"],
        "keep_days": 7,
        "min_keep_days": 7,
        "needs_feature_cache": False,
        # NOT MEASURED: 22.6 MiB on 16 Dec is the table with its indexes, and
        # the row count is not known here.
        "bytes_per_row": None,
        # request_reclaim covers the public tables the archive prunes; this
        # one is pg_cron's own, and routine autovacuum keeps it.
        "reclaim": False,
        "reclaim_note": "pg_cron's own table: routine autovacuum, no receipt",
        # a second run on one day exports the same dates again: the name
        # carries the content, so it never meets the first run's file (29 Dec)
        "content_addressed": True,
    },
    # THE ENGINE VARIANTS' SHADOW CALLS (13 Dec; Hassan chose the Supabase
    # free plan on 11 Dec). variant_shadow_checkpoints was append-only and
    # never pruned. forward_audit reads 35 days by target_date, the older
    # days from the private mirror since 15 Dec (scripts/checkpoint_history.py;
    # Hassan, 15 Dec: "the platform reads history from the archive"); the
    # widest database reader left is v_prediction_lineup (the /predictive
    # page), from current_date-7; the rest a day or less, and the research
    # tools read the mirror. v_prunable_variant_shadow never offers a
    # call a decision names. target_date never changes, so what one cutoff
    # offers is the same at the export and the prune.
    "variant_shadow": {
        "table": "variant_shadow_checkpoints",
        "read_from": "v_prunable_variant_shadow",
        "pk": "shadow_id",
        "cutoff_col": "target_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_variant_shadow",
        "tag": "variant-shadow-archive",
        "columns": ["shadow_id", "city_key", "target_date", "checkpoint", "variant",
                    "variant_version", "decided_at", "engine_version", "day_ahead_centre_c",
                    "day_ahead_sigma_c", "day_ahead_priced_at", "day_ahead_lead_days", "floor_c",
                    "q_down", "q_up", "served_centre_c", "served_sigma_c", "served_calibrated",
                    "unit", "probs", "top_band_id", "top_prob", "station", "corrected_centre_c",
                    "corrected_width_c", "corrected_version", "corrected_width_version",
                    "corrected_computed_at", "corrected_lead_days", "corrected_n_sources"],
        # 7, wanted and floor: v_prediction_lineup reads target_date from
        # current_date-7 and the prune keeps every date from current_date-7;
        # prune_variant_shadow refuses under 7 (20261215120000).
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 53.2 MiB over about 51,856 rows on 12 Dec is the table
        # with its indexes, not the row.
        "bytes_per_row": None,
        "pk_is_exported_because": "decisions.prediction_id names a call by it, and the mirror's "
                                  "copy of variant_shadow_checkpoints carries it",
    },
    # THE FULL CHECKPOINT ROWS (13 Dec; Hassan chose the Supabase free plan on
    # 11 Dec). prediction_checkpoints was append-only and never pruned. Every
    # whole-history reader now reads checkpoint_call_record, which keeps every
    # call's keys, ladder and market (from 23 Dec its banked calls leave
    # through the call_record dataset below, once their full row is gone
    # from here; checkpoint_call_summary keeps their other columns); forward_audit (35 days by
    # target_date) and predictive_validation (30) read the days before the
    # database's from the private mirror since 15 Dec
    # (scripts/checkpoint_history.py), so the widest database reader left is
    # v_prediction_lineup, from current_date-7. prune_prediction_checkpoints holds a committed prune while a doomed
    # call is missing from the record, a foreign key still points here, or a
    # first call has no original-side record yet; none of these changes which
    # rows a cutoff offers, so the export and the prune count the same rows.
    "checkpoint_rows": {
        "table": "prediction_checkpoints",
        "read_from": "v_prunable_prediction_checkpoints",
        "pk": "checkpoint_id",
        "cutoff_col": "target_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_prediction_checkpoints",
        "tag": "checkpoint-rows-archive",
        "columns": ["checkpoint_id", "city_key", "target_date", "checkpoint", "decided_at", "local_decision_time",
                    "engine_version", "model_path", "probs", "top_band_id", "top_prob", "second_prob",
                    "centre_c", "sigma_c", "running_max_c", "reading_at", "reading_source", "forecast_issued_at",
                    "forecast_model", "market", "market_top_band_id", "inputs_ok", "block_reason", "priced_from",
                    "raw_forecast_c", "station", "frozen_at", "input_as_of", "input_key", "input_sha256",
                    "raw_probs", "baseline_probs", "baseline_model", "calibration", "predictive_context"],
        # 7, wanted and floor: v_prediction_lineup reads target_date from
        # current_date-7 and the prune keeps every date from current_date-7;
        # prune_prediction_checkpoints refuses under 7 (20261215120000).
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 105.5 MiB over about 19,802 rows on 13 Dec is the table
        # with its indexes, not the row.
        "bytes_per_row": None,
        "pk_is_exported_because": "fact_checkpoint_outcome, checkpoint_call_record and the "
                                  "original-side records name a call by it, and the mirror's "
                                  "copy of prediction_checkpoints carries it",
    },
    # S10'S SHADOW CALLS (17 Dec; Hassan, 15 Dec: "Supabase keeps recent data
    # only, full history in the private archive"; 17 Dec: "Move all five").
    # s10_shadow_checkpoints was append-only and never pruned: 45.6 MiB in the
    # 17 Dec storage receipt. Its one whole-history reader, strategy_learn
    # (every rd1 row before today), reads the days before the database's from
    # the private mirror (scripts/checkpoint_history.py); the widest database
    # reader left is v_prediction_lineup, from current_date-7; the tick's
    # read-back, the replay (yesterday), v_decision_prediction (a live
    # decision's call; decisions keep 3 days) and record_model_versions (2
    # days) read less. prune_s10_shadow holds a committed prune while a live
    # decision names a doomed call; that never changes which rows a cutoff
    # offers. target_date never changes, so what one cutoff offers is the same
    # at the export and the prune (sql/ad4_s10_shadow_archive.sql).
    "s10_shadow": {
        "table": "s10_shadow_checkpoints",
        "read_from": "v_prunable_s10_shadow",
        "pk": "checkpoint_id",
        "cutoff_col": "target_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_s10_shadow",
        "tag": "s10-shadow-archive",
        "columns": ["checkpoint_id", "city_key", "target_date", "checkpoint", "decided_at",
                    "local_decision_time", "model_hour", "model_version", "contract", "probs",
                    "top_band_id", "top_prob", "median_c", "q10_c", "q90_c", "running_max_c",
                    "inputs", "frozen_at"],
        # 7, wanted and floor: v_prediction_lineup reads target_date from
        # current_date-7 and the prune keeps every date from current_date-7;
        # prune_s10_shadow refuses under 7 (20261217110000).
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 45.6 MiB on 17 Dec is the table with its indexes, and
        # the row count is not read here.
        "bytes_per_row": None,
        "pk_is_exported_because": "decisions.prediction_id names an S10 call by it, and the "
                                  "mirror's copy of s10_shadow_checkpoints carries it",
    },
    # THE CALL RECORD'S LADDERS AND BOOKS (23 Dec; Hassan, 15 Dec: "Supabase
    # keeps recent data only, full history in the private archive"; 18 Dec:
    # all history out of Supabase before 28 Dec). checkpoint_call_record kept
    # every call whole for good. Its readers, read one by one, are in
    # sql/ad4_call_record_history.sql and docs/PLAN_PROGRESS.md (23 Dec): the
    # scoreboard and calibration views read every call's other columns from
    # checkpoint_call_summary (never pruned) and the favourite's quote of a
    # removed call from checkpoint_call_market_top, which the prune writes;
    # banking reads unbanked calls, which stay; prune_prediction_checkpoints
    # reads calls still in prediction_checkpoints, which stay; strategy_learn
    # and tools/belief_report.py read every ladder, the older ones from these
    # files (scripts/call_record_history.py). The view offers a call banked
    # before today's UTC midnight whose full row has left
    # prediction_checkpoints, so what one cutoff offers is the same at the
    # export and the prune; a call banked late is offered on a later night,
    # inside a date range already archived, so the file name carries its
    # content. The mirror copies the table by decided_at (mirror_to_repo);
    # prune_call_record refuses a call decided since yesterday's UTC midnight.
    "call_record": {
        "table": "checkpoint_call_record",
        "read_from": "v_prunable_call_record",
        "pk": "checkpoint_id",
        "cutoff_col": "target_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_call_record",
        "tag": "call-record-archive",
        "columns": ["checkpoint_id", "city_key", "target_date", "checkpoint", "decided_at",
                    "local_decision_time", "engine_version", "top_band_id", "top_prob", "centre_c",
                    "sigma_c", "running_max_c", "probs", "market", "inputs_ok", "priced_from"],
        # 7, wanted and floor: the same window as prediction_checkpoints, whose
        # calls keep their record row anyway; prune_call_record refuses under 7.
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 37.1 MiB on 18 Dec is the table with its indexes, and
        # the row count is not read here.
        "bytes_per_row": None,
        "pk_is_exported_because": "fact_checkpoint_outcome, checkpoint_call_summary and the mirror's "
                                  "copies of prediction_checkpoints and checkpoint_call_record name a "
                                  "call by it; the archived ladder rejoins its call by it",
        "content_addressed": True,
    },
    # THE PAPER DESK LEDGER'S BULKY PAYLOAD KEYS (26 Dec; Hassan, 15 Dec:
    # "Supabase keeps recent data only, full history in the private archive";
    # 18 Dec: all history out of Supabase before 28 Dec). Every order and plan
    # row stays (the desk's record is never deleted, and the integrity view
    # sums whole histories); only the keys no reader reads leave: an order's
    # result venue_metadata and context quotes and signal, a plan's evidence
    # quotes and signal. Offered once a row is final, made before today's UTC
    # midnight with 100 or more rows of its desk made after it (the desk page
    # reads the newest 100), and not a Day Max order (its guard refuses any
    # change but status and result). Each part is exported as Postgres's own
    # text with its sha256 and the whole column's sha256;
    # paper_ledger_payloads_archived keeps both, and the prune rolls back
    # unless column || part hashes to the column as it was. Every reader, one
    # by one, is in sql/ad4_paper_ledger_history.sql and docs/PLAN_PROGRESS.md
    # (26 Dec). The mirror snapshots both tables whole every night
    # (mirror_to_repo, "snapshot"), so its earlier files hold every row as it
    # was; a snapshot has no `through`, so these prunes refuse a row that
    # became final since yesterday's UTC midnight instead of `mirror_first`.
    # A row can become offered later inside an archived range (its desk's
    # newer rows push it out of the newest 100), so the file name carries
    # its content.
    "paper_order_payloads": {
        "table": "paper_orders",
        "read_from": "v_prunable_paper_order_payloads",
        "pk": "order_id",
        "cutoff_col": "requested_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_paper_order_payloads",
        "tag": "paper-order-payloads-archive",
        "columns": ["order_id", "account_id", "strategy_id", "status", "requested_at", "expires_at",
                    "result_sha256", "result_moved", "result_moved_sha256",
                    "context_sha256", "context_moved", "context_moved_sha256"],
        # 7, wanted and floor (27 Dec; 30 asked for before): no reader reads the
        # moved keys at any age; orders expire within minutes, and the newest
        # 100 per desk are never offered. prune_paper_order_payloads refuses
        # under 7.
        "keep_days": 7,
        "min_keep_days": 7,
        "needs_feature_cache": False,
        # NOT MEASURED in Postgres: 15.3 MiB on the 19 Dec storage receipt is
        # the table with its indexes; paper_ledger_receipt() reads what the
        # moved keys take.
        "bytes_per_row": None,
        "pk_is_exported_because": "the order row stays in Postgres, and order_id is how the archived "
                                  "parts rejoin it (and paper_ledger_payloads_archived's sha256 checks them)",
        "content_addressed": True,
    },
    "paper_plan_payloads": {
        "table": "paper_trade_plans",
        "read_from": "v_prunable_paper_plan_payloads",
        "pk": "plan_id",
        "cutoff_col": "created_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_paper_plan_payloads",
        "tag": "paper-plan-payloads-archive",
        "columns": ["plan_id", "account_id", "strategy_id", "status", "created_at", "expires_at",
                    "evidence_sha256", "evidence_moved", "evidence_moved_sha256"],
        # 7, wanted and floor (27 Dec; 30 asked for before): a plan's evidence
        # is read only while it waits for approval (queue_plan), and a waiting
        # plan is never offered; prune_paper_plan_payloads refuses under 7.
        "keep_days": 7,
        "min_keep_days": 7,
        "needs_feature_cache": False,
        # NOT MEASURED in Postgres: 12.0 MiB on the 19 Dec storage receipt.
        "bytes_per_row": None,
        "pk_is_exported_because": "the plan row stays in Postgres, and plan_id is how the archived "
                                  "part rejoins it (and paper_ledger_payloads_archived's sha256 checks it)",
        "content_addressed": True,
    },
    # FIVE TABLES' BULKY COLUMNS OF OLD ROWS (26 Dec; Hassan, 15 Dec:
    # "Supabase keeps recent data only, full history in the private archive";
    # 18 Dec: all history out of Supabase before 28 Dec). Every row stays;
    # only a column no reader reads at that age leaves, as Postgres's own text
    # with its sha256 and the whole column's sha256. archived_payload_parts
    # keeps both, and each prune rolls back unless column || part hashes to
    # the column as it was. Every reader, one by one, is in
    # sql/ad4_payload_strips.sql and docs/PLAN_PROGRESS.md (26 Dec). Nothing is
    # deleted, so request_reclaim is not asked: the space comes back at the
    # table rewrites (20261219110000). A row can become offered later inside
    # an archived range (superseded, banked, pushed out of its city's newest
    # seven, or rewritten by its writer), so each file name carries its
    # content.
    #
    # The job log's detail, 3 days after logged_at: never the newest row of a
    # job and status, an archive receipt (archived_through, asset), the trade
    # ingest mark (since), a row in the pipeline panel's newest 400, or a row
    # the job_log dataset deletes whole (prunable_after more than 15 days
    # before today's midnight; job_log's cutoff is 16 days at least).
    # v_run_arrivals reads 7 days of the clock's detail. The detail becomes
    # '{}', which leaves v_prunable_ingest_log's set and cutoffs unchanged.
    "job_log_details": {
        "table": "ingest_log",
        "read_from": "v_prunable_job_log_details",
        "pk": "log_id",
        "cutoff_col": "logged_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_job_log_details",
        "tag": "job-log-details-archive",
        "columns": ["log_id", "job", "status", "logged_at", "prunable_after",
                    "detail_sha256", "detail_moved", "detail_moved_sha256"],
        # 3, wanted and floor (26 Dec; 7 before): v_run_arrivals reads the
        # clock's last 7 days, and the view keeps those rows 8 days itself.
        "keep_days": 3,
        "min_keep_days": 3,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 16.7 MiB on the 21 Dec storage receipt is the table
        # with its indexes; payload_strips_receipt() reads what detail takes.
        "bytes_per_row": None,
        "pk_is_exported_because": "the job log row stays in Postgres, and log_id is how the archived "
                                  "detail rejoins it (and archived_payload_parts' sha256 checks it)",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays, nothing deleted; the space comes back at the table rewrites",
    },
    # A banked signal's payload, 7 days after it fired, but band_ids and
    # basket_group (the strategy board's v_signal_mark) and the
    # decision_inputs_in_repo marker. Only once signal_inputs has taken
    # decision_inputs (its prune runs first: private_retirement PRUNE_BEFORE),
    # and only once the databank has banked the signal (or it names no band):
    # the databank reads decision_snapshot when it banks, and never again.
    # Research capture is off for the strip's transaction.
    "signal_payloads": {
        "table": "signals",
        "read_from": "v_prunable_signal_payloads",
        "pk": "signal_id",
        "cutoff_col": "fired_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_signal_payloads",
        "tag": "signal-payloads-archive",
        "columns": ["signal_id", "strategy_id", "band_id", "fired_at",
                    "payload_sha256", "payload_moved", "payload_moved_sha256"],
        # 7, wanted and floor: the databank banks the last 7 days of signals;
        # prune_signal_payloads refuses under 7.
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 7.4 MiB on the 21 Dec storage receipt.
        "bytes_per_row": None,
        "pk_is_exported_because": "the signal row stays in Postgres, and signal_id is how the archived "
                                  "keys rejoin it (and archived_payload_parts' sha256 checks them)",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays, nothing deleted; the space comes back at the table rewrites",
    },
    # The labels no row names any more, 7 days after they were made (26 Dec).
    # Before "probabilities" and "band_price_marks": pruning a price can free
    # its label, and the count must be the one the export saw.
    "model_labels": {
        "table": "model_versions",
        "read_from": "v_prunable_model_labels",
        "pk": "version_id",
        "cutoff_col": "created_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_model_labels",
        "tag": "model-labels-archive",
        "columns": ["version_id", "kind", "label", "created_at", "record"],
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "pk_is_exported_because": "archived prices name their label by version_id",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "the dated rewrite rounds and routine autovacuum",
    },
    # The station-report study's questions (26 Dec). focus_obs_day() reads one
    # day; focus_obs_reports, the reports themselves, stay.
    "focus_polls": {
        "table": "focus_obs_polls",
        "read_from": "v_prunable_focus_polls",
        "pk": "request_id",
        "cutoff_col": "asked_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_focus_polls",
        "tag": "focus-polls-archive",
        "columns": ["request_id", "source", "stations", "asked_at", "answered_at", "status_code", "timed_out",
                    "error", "n_reports", "n_new", "read_at", "n_asked", "books_error"],
        "keep_days": 2,
        "min_keep_days": 2,
        "mirror_first": True,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "pk_is_exported_because": "focus_obs_reports.first_request_id names the question that first saw a report",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "the dated rewrite rounds and routine autovacuum",
    },
    # A model version's config, 2 days after it was made. Nothing reads config
    # (the lookup and the views read kind and label, which stay); the mirror
    # copies the table by created_at the night after. Research capture is off
    # for the strip's transaction.
    "model_configs": {
        "table": "model_versions",
        "read_from": "v_prunable_model_configs",
        "pk": "version_id",
        "cutoff_col": "created_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_model_configs",
        "tag": "model-configs-archive",
        "columns": ["version_id", "kind", "label", "created_at",
                    "config_sha256", "config_moved", "config_moved_sha256"],
        # 2, wanted and floor: no reader reads config at any age; the mirror
        # has a version the night after. prune_model_configs refuses under 2.
        "keep_days": 2,
        "min_keep_days": 2,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 13.0 MiB on the 21 Dec storage receipt.
        "bytes_per_row": None,
        "pk_is_exported_because": "the model version row stays in Postgres (band_probabilities and "
                                  "decisions refer to it), and version_id is how the archived config rejoins it",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays, nothing deleted; the space comes back at the table rewrites",
    },
    # A station MOS forecast's calibration and inputs, 2 days after
    # computed_at, for a date before yesterday. The engine reads rows computed
    # within settings.station_mos_pricing.max_age_hours (36);
    # prune_mos_payloads refuses while that exceeds 48. The mirror snapshots
    # the table whole every night (mirror_to_repo, "snapshot"), so its earlier
    # files hold every row as it was; a snapshot has no `through`, so the
    # prune refuses a row computed since yesterday's UTC midnight instead of
    # `mirror_first`.
    "mos_payloads": {
        "table": "derived_mos_forecast",
        "read_from": "v_prunable_mos_payloads",
        "pk": "mos_key",
        # the table's composite primary key, which the view joins into `pk`
        "pk_joins": ["city_key", "for_date"],
        "cutoff_col": "computed_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_mos_payloads",
        "tag": "mos-payloads-archive",
        "columns": ["city_key", "for_date", "lead_days", "version", "computed_at",
                    "calibration_sha256", "calibration_moved", "calibration_moved_sha256",
                    "inputs_sha256", "inputs_moved", "inputs_moved_sha256"],
        # 2, wanted and floor: the engine's window is 36 hours (48 at most).
        "keep_days": 2,
        "min_keep_days": 2,
        "needs_feature_cache": False,
        # NOT MEASURED: 6.5 MiB on the 21 Dec storage receipt.
        "bytes_per_row": None,
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays, nothing deleted; the space comes back at the table rewrites",
    },
    # A day review's calls, afternoon and models 10 days after target_date,
    # its surprises 31 days after (predictive_validation reads 30 days of
    # them); never a review among its city's newest 7 (the city popup). The
    # mirror copies a target_date once it is 9 days old (mirror_to_repo
    # "closed"), so it must have reached the day before the cutoff.
    "day_review_payloads": {
        "table": "derived_day_review",
        "read_from": "v_prunable_day_review_payloads",
        "pk": "day_review_key",
        # the table's composite primary key, which the view joins into `pk`
        "pk_joins": ["city_key", "target_date"],
        "cutoff_col": "target_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_day_review_payloads",
        "tag": "day-review-payloads-archive",
        "columns": ["city_key", "target_date", "version", "computed_at",
                    "calls_sha256", "calls_moved", "calls_moved_sha256",
                    "afternoon_sha256", "afternoon_moved", "afternoon_moved_sha256",
                    "models_sha256", "models_moved", "models_moved_sha256",
                    "surprises_sha256", "surprises_moved", "surprises_moved_sha256"],
        # 31, wanted and floor: predictive validation reads 30 days of
        # surprises, and all four parts move together so a row's parts never
        # change once offered (Codex on #618); prune_day_review_payloads
        # refuses under 31. The mirror copies a review 9 days after its date.
        "keep_days": 31,
        "min_keep_days": 31,
        "mirror_first": True,
        "mirrored_by_date": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 5.4 MiB on the 21 Dec storage receipt.
        "bytes_per_row": None,
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays, nothing deleted; the space comes back at the table rewrites",
    },
    # THE BULKY JSON OF OLD ROWS IN THREE APPEND-ONLY TABLES (26 Dec; Hassan,
    # 15 Dec: "Supabase keeps recent data only, full history in the private
    # archive"; 18 Dec: all history out of Supabase before 28 Dec; 21 Dec,
    # about the paper desk activity rows: "Yes, move it too"). Every row stays;
    # only jsonb no reader reads leaves: paper_activity's payload
    # venue_metadata (the fill's venue record, the same as the order's), the
    # gamma and clob of resolution proofs a settlement cites (the ones the
    # `resolution` dataset never takes), and S10's day-before hourly and
    # models. Each part is exported as Postgres's own text with its sha256 and
    # the whole column's; archived_guarded_payload_parts keeps both, and each
    # prune rolls back unless column || part hashes to the column as it was.
    # The append-only guard lets these UPDATEs through only while the prune
    # names the table in arbdesk.stripping and only when they remove jsonb
    # content (sql/ad4_guarded_payload_strips.sql, where every reader is cited,
    # and docs/PLAN_PROGRESS.md, 26 Dec). Nothing is deleted, so no reclaim
    # request: the table rewrites return the space. A row can become offered
    # later inside an archived range (a desk's newer rows, a settled band), so
    # the file name carries its content.
    "paper_activity_payloads": {
        "table": "paper_activity",
        "read_from": "v_prunable_paper_activity_payloads",
        "pk": "event_id",
        "cutoff_col": "occurred_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_paper_activity_payloads",
        "tag": "paper-activity-payloads-archive",
        "columns": ["event_id", "account_id", "order_id", "event_type", "occurred_at",
                    "payload_sha256", "payload_moved", "payload_moved_sha256"],
        # 30 wanted, 7 the floor: no reader reads venue_metadata at any age, and
        # each desk's newest 100 (the desk page) are never offered;
        # prune_paper_activity_payloads refuses under 7. The mirror snapshots
        # the table whole every night (no `through`), so the prune refuses a
        # row made since yesterday's UTC midnight instead of `mirror_first`.
        "keep_days": 30,
        "min_keep_days": 7,
        "needs_feature_cache": False,
        # NOT MEASURED in Postgres: 10.3 MiB on the 21 Dec storage receipt is
        # the table with its indexes; guarded_payload_receipt() reads what the
        # moved key takes.
        "bytes_per_row": None,
        "pk_is_exported_because": "the activity row stays in Postgres, and event_id is how the archived "
                                  "part rejoins it (and archived_guarded_payload_parts' sha256 checks it)",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays: the payload key is stripped, nothing deleted; "
                        "the space returns at the table rewrites",
    },
    "resolution_payloads": {
        "table": "paper_resolution_evidence",
        "read_from": "v_prunable_resolution_payloads",
        "pk": "proof_id",
        "cutoff_col": "captured_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_resolution_payloads",
        "tag": "resolution-payloads-archive",
        "columns": ["proof_id", "condition_id", "token_yes", "token_no", "winning_token", "captured_at",
                    "gamma_sha256", "gamma_moved", "clob_sha256", "clob_moved"],
        # 1, wanted and floor, as `resolution`: a cited proof's band is paid,
        # and the view offers none whose band has shares or a live order;
        # prune_resolution_payloads refuses under 1. The table is not mirrored,
        # so this file is the only copy of what it strips.
        "keep_days": 1,
        "min_keep_days": 1,
        "needs_feature_cache": False,
        # NOT MEASURED in Postgres: 23.8 MiB on the 21 Dec storage receipt is
        # the table with its indexes.
        "bytes_per_row": None,
        "pk_is_exported_because": "the proof row stays in Postgres and its settlements cite it by "
                                  "proof_id; the archived payloads rejoin it by it (and "
                                  "archived_guarded_payload_parts' sha256 checks them)",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays: gamma and clob are emptied, nothing deleted; "
                        "the space returns at the table rewrites",
    },
    "s10_inputs_payloads": {
        "table": "s10_day1_inputs",
        "read_from": "v_prunable_s10_inputs_payloads",
        # The key's two columns joined into one to page on; the columns are
        # exported, the joined key is not.
        "pk": "input_key",
        "pk_joins": ["city_key", "local_date"],
        "cutoff_col": "local_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_s10_inputs_payloads",
        "tag": "s10-inputs-payloads-archive",
        "columns": ["city_key", "local_date", "fetched_at",
                    "hourly_sha256", "hourly_moved", "models_sha256", "models_moved"],
        # 2, wanted and floor: the tick reads a city's local today, and just
        # after local midnight its yesterday, which can be the UTC date two
        # days ago; prune_s10_inputs_payloads refuses under 2 and the view
        # never offers that date. The mirror appends the table by fetched_at.
        "keep_days": 2,
        "min_keep_days": 2,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED in Postgres: 5.5 MiB on the 21 Dec storage receipt is
        # the table with its indexes.
        "bytes_per_row": None,
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays: hourly and models are emptied, nothing deleted; "
                        "the space returns at the table rewrites",
    },
    # TWO MORE APPEND-ONLY TABLES' BULKY JSON OF OLD ROWS (27 Dec; Hassan,
    # 15 Dec: "Supabase keeps recent data only, full history in the private
    # archive"; 18 Dec: all history out of Supabase before 28 Dec). Every row
    # stays; only jsonb no database reader reads at that age leaves: the
    # station's saved reply of a finalized city-day's weather evidence (no
    # temperature call on it; temperature_export returns those whole), and
    # predictive_context's early_forecast_audit, ensemble_early and
    # forecast_input of calls decided before yesterday's UTC midnight (never an
    # unregistered first call, which original_side_source rebuilds from the
    # live row). Predictive validation reads 30 days of the three keys through
    # scripts/checkpoint_history.py, which puts them back from the mirror on
    # every row this strips. The strip exemption of the append-only guard lets
    # these UPDATEs through (sql/ad4_more_payload_strips.sql, where every
    # reader is cited, and docs/PLAN_PROGRESS.md, 27 Dec). Nothing is deleted,
    # so no reclaim request. A row can become offered later inside an archived
    # range (a city-day verified later, a call registered later), so the file
    # name carries its content.
    "evidence_raw_payloads": {
        "table": "weather_resolution_evidence",
        "read_from": "v_prunable_evidence_raw_payloads",
        "pk": "evidence_id",
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_evidence_raw_payloads",
        "tag": "evidence-raw-payloads-archive",
        "columns": ["evidence_id", "city_key", "for_date", "record_status", "parser_version", "captured_at",
                    "payload_sha256", "raw_sha256", "raw_moved"],
        # 16 wanted, 15 the floor: weather_outcomes revisits 14 days of evidence
        # (and reads no raw_payload); the review and recovery modules that do
        # are run by hand, on a city-day still being collected, which the view
        # never offers. prune_evidence_raw_payloads refuses under 15. The mirror
        # appends the table by captured_at.
        "keep_days": 16,
        "min_keep_days": 15,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: more_payload_receipt() reads what the column takes.
        "bytes_per_row": None,
        "pk_is_exported_because": "the evidence row stays in Postgres, and evidence_id is how the archived "
                                  "reply rejoins it (and archived_more_payload_parts' sha256 checks it)",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays: raw_payload is emptied, nothing deleted; "
                        "the space returns at the table rewrites",
    },
    "checkpoint_context_payloads": {
        "table": "prediction_checkpoints",
        "read_from": "v_prunable_checkpoint_contexts",
        "pk": "checkpoint_id",
        "cutoff_col": "decided_at",
        "cutoff_is_date": False,
        # the cutoff is yesterday's UTC midnight, the newest the mirror has
        "whole_utc_days": True,
        "prune_rpc": "prune_checkpoint_context_payloads",
        "tag": "checkpoint-context-payloads-archive",
        "columns": ["checkpoint_id", "city_key", "target_date", "checkpoint", "decided_at",
                    "context_sha256", "context_moved", "context_moved_sha256"],
        # 1, wanted and floor: the tick, the Day Max desk and the forward
        # trials read the three keys of calls made in the last 90 minutes;
        # predictive validation reads them back from the mirror
        # (checkpoint_history). prune_checkpoint_context_payloads refuses under
        # 1 and any call decided since yesterday's UTC midnight.
        "keep_days": 1,
        "min_keep_days": 1,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: more_payload_receipt() reads what the keys take.
        "bytes_per_row": None,
        "pk_is_exported_because": "the call row stays in Postgres until checkpoint_rows takes it whole, and "
                                  "checkpoint_id is how the archived keys rejoin it (and "
                                  "archived_more_payload_parts' sha256 checks them)",
        "content_addressed": True,
        "reclaim": False,
        "reclaim_note": "every row stays: three predictive_context keys are stripped, nothing deleted; "
                        "the space returns at the table rewrites",
    },
    # OLD MARKETS' RULES TEXT (25 Dec; Hassan, 15 Dec: "Supabase keeps recent
    # data only, full history in the private archive"; 18 Dec: all history out
    # of Supabase before 28 Dec). The market row stays (foreign keys and every
    # settlement view read it); only rules_text is cleared, and only for a
    # closed market no database reader reads it for again: the city-day's
    # newest weather evidence is verified (weather_outcomes skips it), every
    # temperature call on it is scored, and every original-side call reaching
    # it has a rule receipt by its freeze. Every reader, one by one, is in
    # sql/ad4_bands_markets_history.sql and docs/PLAN_PROGRESS.md (25 Dec).
    # market_rules_archived keeps each cleared text's sha256 and length. The
    # mirror copies every market whole 9 days after its date (mirror_to_repo
    # "markets", closed by resolution_date); research reads it there. A market
    # can become clearable later inside an archived date range (a late score or
    # verified evidence), so the file name carries its content.
    "market_rules": {
        "table": "markets",
        "read_from": "v_prunable_market_rules",
        "pk": "market_id",
        "cutoff_col": "resolution_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_market_rules",
        "tag": "market-rules-archive",
        "columns": ["market_id", "city_key", "resolution_date", "event_slug", "rules_text",
                    "rules_fetched_at", "rules_changed_at", "rules_sha256"],
        # 16, wanted and floor (27 Dec; 30 before): weather_outcomes revisits
        # 14 days and skips a verified city-day before it reads the rules, the
        # mirror copies a market 9 days after its date; prune_market_rules
        # refuses under 16 (sql/ad4_more_payload_strips.sql).
        "keep_days": 16,
        "min_keep_days": 16,
        "mirror_first": True,
        "mirrored_by_date": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 13.5 MiB on 18 Dec is the table with its indexes;
        # identity_tables_receipt() reads what the text takes.
        "bytes_per_row": None,
        "pk_is_exported_because": "the market row stays in Postgres, and market_id is how the archived "
                                  "text rejoins it (and market_rules_archived's sha256 checks it)",
        "content_addressed": True,
    },
    # SUPERSEDED CAPACITY COMPUTATIONS (26 Dec; Hassan, 15 Dec: "Supabase
    # keeps recent data only, full history in the private archive"; 18 Dec:
    # the database under 425 MiB before 28 Dec). recompute_capacity_city
    # inserts one row per city and UTC hour a day and nothing removed the old
    # ones. Every reader takes the newest computation per city (v_city_stats,
    # distinct on city_key by computed_at) or the 500 newest rows
    # (signal_engine._context, scripts/signal_engine.py:388-390);
    # v_prunable_capacity never offers a city's newest computation nor a row
    # at or after the 500th-newest, and prune_capacity rolls back if either
    # set moves (sql/ad4_short_windows.sql). The mirror copies the table by
    # computed_at a whole UTC day a night, after the prune (mirror_to_repo,
    # "append"); prune_capacity refuses a row computed since yesterday's UTC
    # midnight. A later computation can make an older row prunable inside an
    # archived range, so the file name carries its content.
    "capacity": {
        "table": "derived_capacity",
        "read_from": "v_prunable_capacity",
        "pk": "capacity_key",
        # the table's composite primary key, which the view joins into `pk`
        "pk_joins": ["city_key", "computed_at", "hour_utc"],
        "cutoff_col": "computed_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_capacity",
        "tag": "capacity-archive",
        "columns": ["city_key", "computed_at", "hour_utc", "usd_at_2c", "usd_at_5c", "usd_at_10c",
                    "usd_full", "live_bands"],
        # TWO DAYS, WANTED AND FLOOR: no reader reads a superseded
        # computation by age, and two days back is always before the midnight
        # the mirror has reached; prune_capacity refuses under 2.
        "keep_days": 2,
        "min_keep_days": 2,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 5.8 MiB on the 21 Dec storage receipt is the table
        # with its indexes; the row count and what this frees are not read here.
        "bytes_per_row": None,
        "content_addressed": True,
        # No receipt: request_reclaim's live list is re-stated by other open
        # changes, so this dataset does not ask it. Routine autovacuum is set
        # by sql/ad4_short_windows.sql, and the files' space comes back with
        # the table rewrites (20261219110000), not a receipt.
        "reclaim": False,
        "reclaim_note": "routine autovacuum (sql/ad4_short_windows.sql); the table rewrites return the "
                        "files' space; request_reclaim is not asked",
    },
    # FOUR FORECAST-HISTORY TABLES (19 Dec; Hassan, 15 Dec: "Supabase keeps
    # recent data only, full history in the private archive"; 18 Dec: move
    # all history out of Supabase before 28 Dec). Their readers, read one by
    # one, are in sql/ad4_forecast_history_easy.sql and docs/PLAN_PROGRESS.md
    # (19 Dec); each keep is the widest window a database reader reads, or
    # more, and each prune refuses under it.
    #
    # Band-day traded volume, by trade_date. No page reads it. 16: the trade
    # backfill can still add to a band-day 14 days old, and refresh_derived
    # would re-create a pruned one short; prune_band_day_volume also refuses
    # while trades_observed holds a trade dated before the cutoff. The mirror
    # copies it by trade_date once a day is 9 days old (mirror_to_repo,
    # "closed"), so it must have reached the day before the cutoff.
    "band_day_volume": {
        "table": "derived_band_day_volume",
        "read_from": "v_prunable_band_day_volume",
        "pk": "band_day_key",
        "pk_joins": ["band_id", "trade_date"],
        "cutoff_col": "trade_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_band_day_volume",
        "tag": "band-day-volume-archive",
        "columns": ["band_id", "city_key", "trade_date", "volume_usd", "n_trades", "computed_at"],
        "keep_days": 16,
        "min_keep_days": 16,
        "mirror_first": True,
        "mirrored_by_date": True,
        "needs_feature_cache": False,
        # NOT MEASURED: neither the row count nor the size is read here.
        "bytes_per_row": None,
    },
    # Outcome-collection attempts, by for_date. Append-only; the prune runs
    # under the archive exemption. 15: the outcome collector reads 14 days of
    # attempts by default (weather_outcomes.run). A manual pipeline run with a
    # wider outcome_days sees only the attempts the database still holds.
    "resolution_attempts": {
        "table": "weather_resolution_attempts",
        "read_from": "v_prunable_resolution_attempts",
        "pk": "attempt_id",
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_resolution_attempts",
        "tag": "resolution-attempts-archive",
        "columns": ["attempt_id", "market_id", "city_key", "for_date", "source_authority", "station_id",
                    "source_url", "outcome_status", "observed_max_c", "payload_sha256", "parser_version",
                    "detail", "captured_at"],
        "keep_days": 15,
        "min_keep_days": 15,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: neither the row count nor the size is read here.
        "bytes_per_row": None,
        "pk_is_exported_because": "a later attempt's detail names the first attempt it repeats "
                                  "by it, and the mirror's copy carries it",
        # A manual run with a wider outcome_days can add an attempt for a day
        # already archived, so the file name carries its content.
        "content_addressed": True,
    },
    # Frozen forecasts standing at each lead, by for_date. 31: the convergence
    # views read v_forecast_latest from current_date-30 (45 until 29 Dec). The days it held stay
    # in derived_forecast_latest_days for backtest_readiness. The mirror copies
    # it by for_date once a day is 9 days old ("closed").
    "forecast_latest": {
        "table": "derived_forecast_latest",
        "read_from": "v_prunable_forecast_latest",
        "pk": "forecast_latest_key",
        "pk_joins": ["city_key", "for_date", "model", "lead_days"],
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_forecast_latest",
        "tag": "forecast-latest-archive",
        "columns": ["city_key", "for_date", "model", "lead_days", "forecast_max_c", "run_at", "frozen_at"],
        "keep_days": 31,
        "min_keep_days": 31,
        "mirror_first": True,
        "mirrored_by_date": True,
        "needs_feature_cache": False,
        # NOT MEASURED: neither the row count nor the size is read here.
        "bytes_per_row": None,
    },
    # Superseded forecast skill, by computed_at; the newest row per city, lead
    # and evidence scope always stays. 14: signal_engine reads 14 days. The
    # backtest's row standing at an instant comes from the private archive
    # below the cut (scripts/skill_history.py). A later measurement can make
    # an older row prunable inside an archived range, so the file name
    # carries its content.
    "forecast_skill": {
        "table": "derived_forecast_skill",
        "read_from": "v_prunable_forecast_skill",
        "pk": "forecast_skill_key",
        "pk_joins": ["city_key", "computed_at", "lead_days"],
        "cutoff_col": "computed_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_forecast_skill",
        "tag": "forecast-skill-archive",
        "columns": ["city_key", "computed_at", "lead_days", "n_days", "mae_c", "bias_c", "p90_abs_err_c",
                    "mae_bands", "pct_within_one_band", "band_width_c", "evidence_scope"],
        "keep_days": 14,
        "min_keep_days": 14,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: neither the row count nor the size is read here.
        "bytes_per_row": None,
        "content_addressed": True,
    },
    # FORECAST HISTORY PART 2 (22 Dec; Hassan, 15 Dec: "Supabase keeps recent
    # data only, full history in the private archive"; 18 Dec: all history
    # out of Supabase before 28 Dec). The readers, read one by one, are in
    # sql/ad4_forecast_history_2.sql and docs/PLAN_PROGRESS.md (22 Dec).
    #
    # The weather model's forward predictions, by for_date. Every column, the
    # payload too (a row the model_payloads strip has not reached yet leaves
    # with it). 3: v_model_forecast_current and the probability engine read
    # from yesterday. model_promotion, which reads every row, reads the older
    # ones from these files (scripts/forecast_history.py); the skill view
    # reads what it needs of them from derived_model_forecast_scored, which the
    # prune writes. The mirror copies the table by predicted_at;
    # prune_model_predictions refuses a row predicted since yesterday's UTC
    # midnight. weather_model writes only for_date >= today, so a cutoff
    # offers the same rows at the export and the prune. model_payloads (2
    # days, rows stay) prunes before this in name order.
    "model_predictions": {
        "table": "derived_model_forecast",
        "read_from": "v_prunable_model_predictions",
        "pk": "model_prediction_key",
        "pk_joins": ["city_key", "for_date", "run_at"],
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_model_predictions",
        # days 14 old leave derived_model_forecast_scored for the skill view's totals
        "freeze_rpc": "fold_model_skill",
        "tag": "model-predictions-archive",
        "columns": ["city_key", "for_date", "run_at", "lead_days", "predicted_max_c", "nws_max_c",
                    "prev_max_c", "prev_source", "contributions", "inputs", "model_mae_c",
                    "persistence_mae_c", "beats_persistence", "predicted_at", "model_version"],
        "keep_days": 3,
        "min_keep_days": 3,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 28.8 MiB on 18 Dec is the table with its indexes, and
        # the row count is not read here.
        "bytes_per_row": None,
    },
    # The hit tournament's frozen forecasts, by for_date. 11 (41 until
    # 29 Dec): the mirror copies a day by for_date once it is 9 days old (mirror_to_repo,
    # "closed"), and must have reached the day before the cutoff. The one
    # reader of older days, hit_tournament (120 days), reads them from these
    # files (scripts/forecast_history.py). prune_hit_forecasts refuses while
    # either forecast table holds a day before the cutoff (freeze_hit_forecasts
    # would write it back) and a row frozen since yesterday's UTC midnight.
    "hit_forecasts": {
        "table": "derived_hit_forecasts",
        "read_from": "v_prunable_hit_forecasts",
        "pk": "hit_forecast_key",
        "pk_joins": ["city_key", "for_date", "lane", "model", "known_at"],
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_hit_forecasts",
        "tag": "hit-forecasts-archive",
        "columns": ["city_key", "for_date", "lane", "model", "forecast_max_c", "known_at", "frozen_at",
                    "source_table"],
        "keep_days": 11,
        "min_keep_days": 11,
        "mirror_first": True,
        "mirrored_by_date": True,
        "needs_feature_cache": False,
        # NOT MEASURED: neither the row count nor the size is read here.
        "bytes_per_row": None,
    },
    # FORECAST HISTORY PART 3 (24 Dec; Hassan, 15 Dec: "Supabase keeps recent
    # data only, full history in the private archive"; 18 Dec: all history out
    # of Supabase before 28 Dec). The readers, read one by one, are in
    # sql/ad4_forecast_history_3.sql and docs/PLAN_PROGRESS.md (24 Dec).
    #
    # The Data Bank's per-day city presence, by day. 91: v_archive_daily reads
    # the last 90 days. v_archive_by_city, which counts every observed day,
    # adds the days the prune removes (archive_city_presence_pruned, written in
    # the same transaction); prune_trades reads the presence of the trades it
    # deletes, and prune_city_presence refuses while trades_observed holds a
    # trade dated before the cutoff. The table is not mirrored: this file is
    # its copy. A late reading can write a row for a day already archived, and
    # a later night exports it again, so the file name carries its content.
    "city_presence": {
        "table": "archive_daily_city_presence",
        "read_from": "v_prunable_city_presence",
        "pk": "presence_key",
        "pk_joins": ["dataset", "day", "city_key"],
        "cutoff_col": "day",
        "cutoff_is_date": True,
        "prune_rpc": "prune_city_presence",
        "tag": "city-presence-archive",
        "columns": ["dataset", "day", "city_key"],
        "keep_days": 91,
        "min_keep_days": 91,
        "needs_feature_cache": False,
        # NOT MEASURED: neither the row count nor the size is read here.
        "bytes_per_row": None,
        "content_addressed": True,
    },
    # FORECAST OUTCOMES (26 Dec; Hassan, 15 Dec: "Supabase keeps recent data
    # only, full history in the private archive"; 18 Dec: all history out of
    # Supabase before 28 Dec). The readers, read one by one, are in
    # sql/ad4_forecast_outcome_totals.sql and docs/PLAN_PROGRESS.md (26 Dec).
    #
    # Every forecast against its outcome, by for_date. 46: the convergence
    # views read the last 45 days; databank rewrites 7. The whole-history
    # views read fact_forecast_outcome_compact beside the table (the columns
    # they read of every removed row, written by the prune in the same
    # transaction); forecast_postprocess reads its 365 days through
    # scripts/forecast_outcome_history.py (the database's rows plus these
    # files). The numbers are exported as Postgres's own text. The mirror
    # copies the table by for_date once a day is 9 days old ("closed");
    # prune_forecast_outcomes refuses a row captured since yesterday's UTC
    # midnight. A databank run over a wider window can bank a key never banked
    # before for a day already archived, and a later night exports it, so the
    # file name carries its content.
    "forecast_outcomes": {
        "table": "fact_forecast_outcome",
        "read_from": "v_prunable_forecast_outcomes",
        "pk": "forecast_outcome_key",
        "pk_joins": ["city_key", "for_date", "model", "lead_days"],
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_forecast_outcomes",
        "tag": "forecast-outcomes-archive",
        "columns": ["city_key", "for_date", "model", "lead_days", "run_at", "forecast_max_c",
                    "observed_max_c", "error_c", "abs_error_c", "obs_source", "n_obs", "captured_at"],
        "keep_days": 46,
        "min_keep_days": 46,
        "mirror_first": True,
        "mirrored_by_date": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 17.8 MiB on 21 Dec is the table with its indexes, and
        # the row count is not read here.
        "bytes_per_row": None,
        # request_reclaim is not re-stated for this table
        # (sql/ad4_forecast_outcome_totals.sql sets its routine autovacuum).
        "reclaim": False,
        "reclaim_note": "routine autovacuum (sql/ad4_forecast_outcome_totals.sql); no receipt asked for",
        "content_addressed": True,
    },
    "observations": {
        "table": "weather_observations",
        "pk": "obs_id",
        "cutoff_col": "valid_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_observations",
        # THREE DAYS, WANTED AND FLOOR (Fresh Supabase, part 2b, 9 Oct; 32
        # since 29 Sep). Hassan, 8 Oct: offload the database to the repository
        # every night. Part 2a moved the month-long readers (the climb profile,
        # the city climate, the peak hour, the correlation, the model's recent
        # days, the databank) onto the caches refresh_city_day_hours keeps for
        # every whole day (derived_city_day_features, _hours, _peak,
        # derived_station_day_sources) or onto the repository
        # (scripts/weather_history.py); the live readers take the last 48
        # hours. prune_observations refuses under 3, and refuses to delete a
        # day any of those caches has not kept.
        "keep_days": 3,
        "min_keep_days": 3,
        "tag": "observations-archive",
        "columns": ["city_key", "station", "valid_at", "temp_c", "temp_f",
                    "dewpoint_c", "humidity", "wind_speed", "wind_dir_deg",
                    "precip", "cloud_cover", "pressure_hpa", "source"],
        "bytes_per_row": 272,
        # a second run on one day exports the same dates again: the name
        # carries the content, so it never meets the first run's file (29 Dec)
        "content_addressed": True,
    },
    "forecasts": {
        "table": "weather_forecasts",
        "pk": "forecast_id",
        "cutoff_col": "for_date",
        # for_date is a DATE, so the cutoff is sent as one. Passing a
        # timestamp would compare a date to a timestamp and shift the boundary
        # by the time of day the job happened to run.
        "cutoff_is_date": True,
        "prune_rpc": "prune_forecasts",
        # THREE DAYS, WANTED AND FLOOR (Fresh Supabase, part 2b, 9 Oct; 30
        # since 29 Sep). The long readers read the repository (weather_history:
        # skill, regime, the backtest, the databank, the correlation, the
        # ingest's gap check) or what the nightly freeze kept (v_hit_forecasts,
        # v_forecast_latest). Three, not two: ingest_forecasts refills only the
        # days the table still holds (first_held_date), and on 12-14 Sep an
        # outage's catch-up wrote 378 forecasts three days after their day.
        # prune_forecasts refuses under 3.
        "keep_days": 3,
        "min_keep_days": 3,
        "tag": "forecasts-archive",
        "columns": ["city_key", "model", "run_at", "observed_at", "for_date",
                    "lead_days", "forecast_max_c", "variables", "source"],
        "bytes_per_row": 140,
    },
    # THE LARGEST TABLE IN THE DATABASE, and until now the archive did not
    # know it existed. 91 MB of 436, 156,008 rows, 90,640 of them older than
    # ninety days, and never vacuumed once - not by hand, not by autovacuum.
    #
    # Nothing live reads a trade older than a day. v_band_volume and
    # v_city_volume both cut at settings.volume_thresholds.lookback_hours,
    # which is 24. What is permanent is archive_daily_city_presence, written
    # by a trigger on every insert, and prune_trades refuses unless it already
    # covers every city-day being removed.
    "trades": {
        "table": "trades_observed",
        "pk": "trade_id",
        "cutoff_col": "traded_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_trades",
        # ONE DAY, WANTED AND FLOOR ALIKE (plan v2 P1.6 phase 1, 28 Sep;
        # Hassan approved it on condition that no collected trade is lost -
        # every one is exported, read back and committed first). Two from
        # earlier that day, fourteen from 24 Sep. Since the trade prints moved
        # into the tick (P6.2, 24-25 Sep) the table takes 23,000-56,500 a day,
        # and its readers look back 24 hours; prune_trades refuses any window
        # shorter than that, and any cutoff past the trade ingest's own mark.
        # keep_days is stated, not left to the 90-day default: below the
        # high-water mark every dataset gets what it WANTS, and 90 days of
        # trades would refill the tier within days. The floor is parsed from
        # the SQL by a test: on 23 Sep the function said 30 while this said
        # 14, and the run exported 36,945 rows, had them refused, and failed.
        "keep_days": 1,
        "min_keep_days": 1,
        # THE MIRROR HAS IT FIRST (Hassan, 28 Sep: "yes keep trades in te
        # mrror to"). mirror_to_repo.py copies trades by ingested_at, a whole
        # UTC day a night, AFTER the prune. So only trades ingested before the
        # cutoff's UTC day began leave (the export filters on it and so does
        # prune_trades), and only while the committed mirror manifest has
        # reached that midnight. On 28 Sep 6,137 trades ingested that day had
        # traded before the next night's cutoff.
        "mirrored_on": "ingested_at",
        "mirror_first": True,
        "tag": "trades-archive",
        # transaction_hash from 20261010190000 (R46 part 2): part of the
        # dedupe key where present, NULL on the prints stored before it.
        "columns": ["band_id", "condition_id", "traded_at", "price", "size",
                    "side", "proxy_wallet", "ingested_at", "city_key",
                    "token_id", "observed_at", "transaction_hash"],
        "bytes_per_row": 583,
    },
    # THE FASTEST-GROWING TABLE, and the one the 90-day default cannot touch.
    #
    # 78,291 rows and 92 MB in FIVE DAYS - about 18 MB a day, on a 500 MB tier
    # with 46 MB left. Every other table here has months of history and a
    # ninety-day window takes a third of it; research_captures has no row
    # older than the 12th, so ninety days, or thirty, or even seven, archives
    # exactly nothing. That is why keep_days is per table now.
    #
    # It is not duplication - payload_hash already dedupes, and all 78,291
    # payloads are distinct. It is one capture per row of each source
    # relation, six times a day: band_probabilities alone is 30,914 of them.
    # The evidence is real, it just does not need to sit in Postgres to be
    # evidence. It goes to the Release like everything else here and is read
    # back from there.
    #
    # THE GUARD IS DIFFERENT because nothing derived survives this one. There
    # is no feature cache and no presence rollup to check against - what makes
    # a prune safe is the verified round-trip upload, enforced by
    # p_expected_rows, plus a refusal to delete any row a stored integrity
    # manifest has already hashed. See prune_research_captures.
    "research": {
        "table": "research_captures",
        "pk": "capture_id",
        "cutoff_col": "captured_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_research_captures",
        "tag": "research-archive",
        "columns": ["command_key", "captured_at", "engine_version", "provenance",
                    "source_relation", "source_key", "payload", "payload_hash"],
        "bytes_per_row": 1230,
        # TWO DAYS, which is the floor prune_research_captures allows, and the
        # arithmetic is why. The recent rate is ~25,000 rows a day, about
        # 29 MB: 12,259 on the 12th, then 25,808 on the 15th and 24,510 on the
        # 16th as the board grew. Four days of that is 116 MB steady state
        # against 46 MB of headroom; two days is ~58 MB and holds.
        #
        # Two days is also the shortest window that is still honest - a
        # capture written this morning is still being read - so there is
        # deliberately no room left to tighten it further. If this table needs
        # to be smaller than two days hold, the answer is capturing less, not
        # keeping less: band_probabilities is 30,914 of the 78,291 rows
        # because every band is captured on every one of the six cycles a day,
        # and that is the number to change.
        "keep_days": 2,
        # NO ROOM BELOW TWO, as the paragraph above says - and until 23 Sep
        # the floor under it said 1, which prune_research_captures refuses.
        # Under storage pressure that turned a working two-day archive into a
        # refused one-day export: 19,127 rows read, nothing archived.
        "min_keep_days": 2,
        # The other three exist so a model has history to train on, and
        # refresh_feature_cache is what preserves it. This one has no derived
        # form - the capture IS the artefact - so the cache step is not a
        # precondition for it.
        "needs_feature_cache": False,
        # a second run on one day exports the same dates again: the name
        # carries the content, so it never meets the first run's file (29 Dec)
        "content_addressed": True,
    },
    # 31 MB TO 75 MB IN THREE DAYS. 11,123 rows at about 7 KB each, because
    # every row carries the full Gamma and CLOB payloads that prove a band's
    # winner. At ~2,200 rows a day that is 15 MB a day - enough on its own to
    # fill a 500 MB tier inside a month.
    #
    # It is also the most valuable table here: those payloads are what make an
    # outcome admissible, and the whole of Phase 2A was about a running
    # maximum not being a settlement. So the read is from a VIEW, not the
    # table. v_prunable_resolution_evidence is only the proofs whose verdict
    # (identity and winner) is already kept in resolution_verdicts, and that
    # no settlement cites (the `verdicts` dataset below never takes a verdict
    # whose proof is still here): a proof a settlement paid out
    # on is never offered, at any age (sql/ad4_74, 24 Sep; it was "outcome
    # frozen in fact_band_outcome" before resolution_verdicts existed).
    #
    # Reading the same view the prune deletes from is what makes the count
    # contract hold: the rows uploaded ARE the rows removed, by construction,
    # rather than by two hand-written predicates that would drift apart.
    "resolution": {
        "table": "paper_resolution_evidence",
        "read_from": "v_prunable_resolution_evidence",
        "pk": "proof_id",
        "cutoff_col": "captured_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_resolution_evidence",
        "tag": "resolution-archive",
        # proof_id pages the export and is deliberately NOT exported: a
        # surrogate key means nothing outside the database that issued it. The
        # row is identified by condition_id plus the two token ids, which are
        # the venue's own identifiers and survive anywhere.
        "columns": ["condition_id", "token_yes", "token_no",
                    "winning_token", "captured_at", "gamma", "clob", "source_urls"],
        "bytes_per_row": 7000,
        # ONE DAY, the floor prune_resolution_evidence allows since 24 Sep
        # (plan v2 P1.6). It was three while databank read this table; since
        # P4.5 the verdict lives in resolution_verdicts from the moment of
        # insert, databank reads that, and the payload here is evidence at
        # rest. At ~2,200 proofs a day of ~6 KB, three days held ~40 MB.
        "keep_days": 1,
        "min_keep_days": 1,
        "needs_feature_cache": False,
        # a second run on one day exports the same dates again: the name
        # carries the content, so it never meets the first run's file (29 Dec)
        "content_addressed": True,
    },
    # THE VENUE'S VERDICTS (20 Dec; Hassan, 15 Dec: "Supabase keeps recent
    # data only, full history in the private archive"; 18 Dec: move all
    # history out of Supabase before 28 Dec). resolution_verdicts was the one
    # settlement table never pruned: 63,192 rows and 50.8 MiB with its
    # indexes in the 18 Dec storage receipt. A verdict older than the keep
    # leaves only after prune_resolution_verdicts has counted its capture time
    # in resolution_verdict_tallies, in the same transaction; the two
    # resolution views and v_proven_conditions read the ledger and the tallies
    # together, so every reader gets the answer the whole ledger gave
    # (sql/ad4_settlement_history.sql, tests/database/settlement-history.cjs).
    # Never offered: a verdict no band carries, one whose proof is still in
    # paper_resolution_evidence (the evidence prune checks the ledger for it),
    # and the newest (the freshness check reads it). A band listed later, or
    # a proof leaving later, can make an older verdict prunable inside an
    # archived range, so the file name carries its content.
    "verdicts": {
        "table": "resolution_verdicts",
        "read_from": "v_prunable_resolution_verdicts",
        "pk": "verdict_key",
        "pk_joins": ["condition_id", "token_yes", "token_no", "captured_at"],
        "cutoff_col": "captured_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_resolution_verdicts",
        "tag": "verdicts-archive",
        "columns": ["condition_id", "token_yes", "token_no", "winning_token", "captured_at",
                    "proof_id", "source", "recorded_at"],
        # 14 wanted, 7 the floor. No reader reads the ledger's rows by age any
        # more: what each reader asks is answered from ledger and tallies
        # alike. The floor keeps a week of verdicts whole for the settlement
        # sweep and the confirmation queue, which revisit recent markets.
        "keep_days": 14,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
        # NOT MEASURED: 50.8 MiB over 63,192 rows on 18 Dec is the table with
        # its indexes, not the row.
        "bytes_per_row": None,
        "content_addressed": True,
    },
    # THE LARGEST TABLE ON THE DESK, and the only big one the archive never
    # covered: 204,322 rows, 78 MB, growing 2.76 MB a day. It could not be
    # pruned by AGE like the other five, because scripts/backtest/runner.py
    # asks for the newest book per band at an arbitrary as_of and
    # v_backtest_window bounds every backtest by min(observed_at) - so an age
    # window would silently shorten what can be backtested.
    #
    # What IS redundant is intra-day. The collector writes ~7.7 snapshots per
    # band-day; the backtest reads ONE. So the read is from a view of exactly
    # the rows neither reader touches: not their band-day's closing book, not
    # their band's newest. Verified against the live table before anything was
    # removed - 40,986 rows prunable, band-days 26,513 before and after, and
    # min(observed_at) identical to the microsecond.
    # edges is an append-only log: one row per band, per side, per intraday
    # run, four times a day. 121,644 of its 136,184 rows have already been
    # superseded, and nothing reads the table directly - every consumer goes
    # through v_latest_edge, which takes the newest row per band and side.
    # So what leaves is a pricing that a later pricing replaced.
    #
    # AND THE NEWEST PRICING TOO (21 Dec). Until now every band and side kept
    # its newest row forever. v_prunable_edges (ad4_books_prices_edges_history)
    # also takes it once the market's date is two days past and
    # fact_band_outcome has banked the band (databank.py reads v_latest_edge
    # for a band it has not banked, up to 30 days late), and still never a
    # mark derived_edge_marks does not hold yet. The mirror's
    # v_mirror_edge_latest is its exact complement.
    "edges": {
        "table": "edges",
        "read_from": "v_prunable_edges",
        "pk": "edge_id",
        "cutoff_col": "computed_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_edges",
        "tag": "edges-archive",
        "columns": [
            "band_id", "computed_at", "side", "model_prob", "market_price",
            "quoted_price", "edge_pp", "edge_net_pp", "edge_per_dollar",
            "fillable_usd_2c", "fillable_usd_5c", "fillable_usd_10c",
            "est_fee", "est_slippage", "book_snapshot_id", "prob_id",
            "confidence", "regime_label", "tradeable", "block_reason",
        ],
        "bytes_per_row": 290,
        # TWO DAYS, prune_edges' floor as prune_edge_history's was (plan v2
        # P1.6 phase 3, step 3.1, 29 Sep). The longest live window is the readiness views' twelve
        # hours; the two readers of older rows take one row a band, frozen into
        # derived_edge_marks, and v_prunable_edges never offers a mark
        # not frozen yet. Measured 29 Sep: 54,428 of 97,414 rows older than two
        # days, and with them cut both readers return the same rows
        # (tools/p16_step31_proof.py).
        "keep_days": 2,
        "min_keep_days": 2,
        "needs_feature_cache": False,
    },
    # BOOK PROOF (plan v2 P1.6 phase 1, step 2, 28 Sep; Hassan approved it on
    # condition that no collected data is lost). The order book behind every
    # paper fill, ~6.4 KB a row, ~340 a day, 13 MB and never archived. Its
    # readers - complete_paper_order and queue_automatic_paper_exit - take a
    # proof no older than 900 s (120 by default), so one day is evidence at
    # rest. The table is append-only; prune_book_evidence claims the same
    # single-table archive exemption prune_research_captures does.
    "book_evidence": {
        "table": "paper_book_evidence",
        "pk": "snapshot_id",
        "cutoff_col": "captured_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_book_evidence",
        "tag": "book-evidence-archive",
        # snapshot_id IS EXPORTED: it is not a surrogate but a sha256 of the
        # book itself, and paper_orders cite their proof by it
        # (result->>snapshot_id), so it is what joins an order to its book.
        "pk_is_exported_because": "paper_orders cite their proof by it (result->>snapshot_id), and it is a hash of the book, not a surrogate",
        "columns": ["snapshot_id", "token_id", "observed_at", "captured_at", "payload"],
        "bytes_per_row": 6400,
        "keep_days": 1,
        "min_keep_days": 1,
        "needs_feature_cache": False,
    },
    # PAST FORECAST FEATURES (plan v2 P1.6 phase 1, step 3, 28 Sep; approved
    # on condition that no collected data is lost). Each forecast run's
    # conditions for a city-day, ~3,300 rows a day, 14 MB, never archived.
    # Readers: v_forecast_features for for_date >= today (weather_model's
    # forward predictions; its fit reads derived_city_day_features), plus the
    # inventory and freshness views. The table's key is (city_key, for_date,
    # run_at), so the export reads v_forecast_features_export, which joins
    # them into one fixed-width text key to page on; the key itself is not
    # exported. Two days, not one: scripts/mirror_to_repo.py copies this table
    # by capture day AFTER the prune, and a for_date can be a day before its
    # capture day (588 rows, measured 28 Sep), so a row leaves only once the
    # mirror has it too. The prune refuses any row captured since yesterday.
    "forecast_features": {
        "table": "weather_forecast_features",
        "read_from": "v_forecast_features_export",
        "pk": "feature_key",
        # the table's composite primary key, which the view joins into `pk`
        "pk_joins": ["city_key", "for_date", "run_at"],
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_forecast_features",
        "tag": "forecast-features-archive",
        "columns": ["city_key", "for_date", "run_at", "source", "lead_days",
                    "forecast_max_c", "forecast_min_c", "apparent_max_c",
                    "morning_temp_c", "morning_dewpoint_c", "dewpoint_depression_c",
                    "morning_humidity", "cloud_mean", "cloud_max", "wind_mean",
                    "wind_max", "precip_total", "precip_probability", "n_hours",
                    "captured_at", "morning_pressure_hpa", "pressure_change_24h_hpa",
                    "wind_u_mean", "wind_v_mean"],
        "bytes_per_row": 230,
        "keep_days": 2,
        "min_keep_days": 2,
        # prune_forecast_features refuses a row captured since yesterday's
        # midnight; this refuses to start while the mirror is behind it.
        "mirror_first": True,
        "needs_feature_cache": False,
    },
    # EACH MODEL'S PAST FORECASTS (plan v2 P1.6 phase 2, step 4, 29 Sep;
    # Hassan: "Do phase 2 as planned"). Every Open-Meteo model's maximum for
    # every city, day and lead: 99,292 rows from for_date 20 Aug, 24 MB (250
    # bytes a row with its indexes, 125 in the heap), never pruned until now
    # (measured 29 Sep). Pruned by for_date like weather_forecasts, and kept as
    # long: 90 days, 60 under storage pressure; phase 2 step 5 sets the
    # window. Readers below the keep: station_correction (75 days) reads the
    # archive through weather_history, whose dataset name this is; the hit
    # tournament's v_hit_forecasts is SQL and sees only what the table keeps.
    # The key is four columns, so the export pages on
    # v_forecast_models_export's joined text key. mirror_to_repo copies the
    # table by observed_at after the prune; prune_forecast_models refuses a row
    # observed since yesterday's midnight and this refuses to start while the
    # mirror is behind it.
    "forecast_models": {
        "table": "weather_forecast_models",
        "read_from": "v_forecast_models_export",
        "pk": "model_key",
        # the table's composite primary key, which the view joins into `pk`
        "pk_joins": ["city_key", "model", "run_at", "for_date"],
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_forecast_models",
        "tag": "forecast-models-archive",
        "columns": ["city_key", "model", "run_at", "for_date", "lead_days",
                    "forecast_max_c", "source", "observed_at"],
        "bytes_per_row": 250,
        # 30 DAYS, as weather_forecasts (plan v2 P1.6 phase 2, step 5): station
        # correction reads 75 days through weather_history, the hit tournament
        # its frozen rows; prune_forecast_models refuses under 30.
        # A WEEK (WXPredict build 2.A, 7 Oct): 60,305 of 95,059 rows were
        # dated over 7 days back (7 Oct 16:5xZ). The hit forecasts now take
        # each table's own oldest day (v_hit_forecasts, freeze_hit_forecasts),
        # so weather_forecasts' rows stay live for its 30 days; the ingest's
        # window follows weather_forecasts and writes no model row below this
        # table's oldest day (ingest_forecasts.models_first_held_date). Since
        # 26 Sep every row was written within a day of its date (51,061 rows).
        # TWO DAYS (Fresh Supabase, Hassan 8 Oct: what a day's runs do not need
        # goes to the repository every night): every live reader takes for_date
        # from yesterday on; two keeps a row written a day late until the
        # mirror has it (migration 20261008190000).
        "keep_days": 2,
        "min_keep_days": 2,
        "mirror_first": True,
        # The refresh freezes the hit tournament's forecasts, which read this
        # table (plan v2 P1.6 phase 2, step 6); prune_forecast_models refuses
        # a day whose rows are not frozen.
        "needs_feature_cache": True,
    },
    # EVERY PRICE A READER USES STAYS (plan v2 P1.6 phase 2, step 6, 29 Sep).
    # band_probabilities' long-history readers each take one row per band,
    # city-day or edge - the newest, the newest before the local day, the
    # newest by the eve, the row a fact was priced at, the newest published
    # one of the city-day, the one an edge cites. v_prunable_band_probabilities
    # offers every other row with its market's resolution_date; a market 30
    # days past its date sheds them here. Proven: at a 7-day cut the nine
    # views that read the table return the same rows (sql/ad4_96). The key is
    # exported because edges.prob_id - and so the edges archive - cites it.
    # mirror_to_repo copies the table by computed_at after the prune;
    # prune_band_probabilities refuses a row computed since yesterday's
    # midnight.
    # A BANKED BAND'S MARKS ARE FROZEN, THEN ITS ROWS GO (26 Dec,
    # sql/ad4_band_price_marks.sql): once fact_band_outcome holds a band, its
    # pre-day, eve and priced rows are copied into derived_band_price_marks,
    # and a city-day's published ladder into derived_city_day_price, and the
    # readers take them from there; the view then offers every row of such a
    # band but its newest and one an edge cites. Which rows it offers does not
    # depend on whether the marks are frozen yet, so the export and the prune
    # count the same rows. prune_band_probabilities freezes them itself before
    # it deletes; `freeze_rpc` does it once before the export too, so the
    # prune's own transaction has little left to copy.
    # Hassan, 23 Dec: the research panels are archived. Each call leaves with its score.
    "temperature_calls": {
        "table": "temperature_calls",
        "read_from": "v_prunable_temperature_calls",
        "pk": "call_id",
        "cutoff_col": "frozen_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_temperature_calls",
        "tag": "temperature-calls-archive",
        "pk_is_exported_because": "it is the call's identity, and its score in the same row names it",
        "columns": ["call_id", "model_sha256", "city_key", "target_date", "market_id", "checkpoint", "decided_at", "frozen_at", "record", "prediction", "comparisons", "score"],
        "keep_days": 7,
        "min_keep_days": 7,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "autovacuum truncates a table the prune empties",
    },
    "shared_weather_calls": {
        "table": "shared_weather_calls",
        "read_from": "v_prunable_shared_weather_calls",
        "pk": "call_id",
        "cutoff_col": "frozen_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_shared_weather_calls",
        "tag": "shared-weather-calls-archive",
        "pk_is_exported_because": "it is the call's identity, and its score in the same row names it",
        "columns": ["call_id", "model_sha256", "city_key", "target_date", "checkpoint", "source_checkpoint_id", "decided_at", "frozen_at", "probs", "incumbent", "market", "top_band_id", "incumbent_top", "context", "score"],
        "keep_days": 7,
        "min_keep_days": 7,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "autovacuum truncates a table the prune empties",
    },
    # Hassan, 29 Dec: "keep going until its under 477". One rule text per market;
    # the view keeps every receipt a saved call in the database still reaches.
    "market_rule_receipts": {
        "table": "market_rule_receipts",
        "read_from": "v_prunable_market_rule_receipts",
        "pk": "receipt_id",
        "cutoff_col": "received_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_market_rule_receipts",
        "tag": "market-rule-receipts-archive",
        "pk_is_exported_because": "a saved call names its rule by it (identity.rule_receipt_id)",
        "columns": ["receipt_id", "market_id", "event_slug", "received_at", "rules_text", "source_url"],
        "keep_days": 14,
        "min_keep_days": 14,
        "mirror_first": True,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "routine autovacuum, set in its own file, and the daily compaction",
    },
    # Hassan, 24 Dec: the calibration history and reliability chart keep 30 days.
    # Hassan, 25 Dec: the receipts of payloads the archive already holds; the
    # archived files carry the same sha256s, and no reader reads these tables.
    "payload_receipts": {
        "table": "archived_payload_parts",
        "read_from": "v_prunable_payload_receipts",
        "pk": "receipt_id",
        "pk_joins": ["dataset", "row_key", "column_name", "archived_at"],
        "cutoff_col": "archived_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_payload_receipts",
        "tag": "payload-receipts-archive",
        "columns": ["dataset", "row_key", "column_name", "moved_keys", "full_sha256", "moved_sha256", "moved_bytes", "archived_at"],
        "keep_days": 1,
        "min_keep_days": 1,
        "whole_utc_days": True,
        "content_addressed": True,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "routine autovacuum, set in its own file, and the dated rewrite rounds",
    },
    "guarded_payload_receipts": {
        "table": "archived_guarded_payload_parts",
        "read_from": "v_prunable_guarded_payload_receipts",
        "pk": "receipt_id",
        "pk_joins": ["dataset", "row_key", "column_name"],
        "cutoff_col": "archived_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_guarded_payload_receipts",
        "tag": "guarded-payload-receipts-archive",
        "columns": ["dataset", "row_key", "column_name", "moved_keys", "full_sha256", "moved_sha256", "moved_bytes", "archived_at"],
        "keep_days": 1,
        "min_keep_days": 1,
        "whole_utc_days": True,
        "content_addressed": True,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "routine autovacuum, set in its own file, and the dated rewrite rounds",
    },
    "more_payload_receipts": {
        "table": "archived_more_payload_parts",
        "read_from": "v_prunable_more_payload_receipts",
        "pk": "receipt_id",
        "pk_joins": ["dataset", "row_key", "column_name"],
        "cutoff_col": "archived_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_more_payload_receipts",
        "tag": "more-payload-receipts-archive",
        "columns": ["dataset", "row_key", "column_name", "row_date", "moved_keys", "full_sha256", "moved_sha256", "moved_bytes", "archived_at"],
        "keep_days": 1,
        "min_keep_days": 1,
        "whole_utc_days": True,
        "content_addressed": True,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "routine autovacuum, set in its own file, and the dated rewrite rounds",
    },
    "band_price_marks": {
        "table": "derived_band_price_marks",
        "read_from": "v_prunable_band_price_marks",
        "pk": "band_id",
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_band_price_marks",
        "tag": "band-price-marks-archive",
        "pk_is_exported_because": "it is the band the mark belongs to",
        "columns": ["band_id", "city_key", "for_date", "day_starts_at", "eve_at", "pre_prob_id", "pre_computed_at", "pre_raw_prob", "pre_calibrated_prob", "pre_forecast_max_c", "pre_sigma_c", "pre_confidence", "pre_regime_label", "pre_centre_c", "eve_prob_id", "eve_computed_at", "eve_raw_prob", "eve_calibrated_prob", "priced_at", "priced_rows", "priced_raw_probs", "frozen_at"],
        "keep_days": 32,
        "min_keep_days": 32,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "routine autovacuum and the dated rewrite rounds",
    },
    # Hassan, 23 Dec: Predictive may show 30 days; older history is archived.
    "edge_marks": {
        "table": "derived_edge_marks",
        "read_from": "v_prunable_edge_marks",
        "pk": "mark_key",
        "pk_joins": ["band_id", "mark"],
        "cutoff_col": "cutoff_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_edge_marks",
        "tag": "edge-marks-archive",
        "columns": ["band_id", "mark", "cutoff_at", "computed_at", "market_price",
                    "edge_id", "source", "frozen_at"],
        "keep_days": 32,
        "min_keep_days": 32,
        "needs_feature_cache": False,
        "bytes_per_row": None,
        "reclaim": False,
        "reclaim_note": "routine autovacuum and the dated rewrite rounds",
    },
    "probabilities": {
        "table": "band_probabilities",
        "read_from": "v_prunable_band_probabilities",
        "pk": "prob_id",
        "cutoff_col": "resolution_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_band_probabilities",
        "freeze_rpc": "freeze_band_price_marks",
        "tag": "probabilities-archive",
        "columns": ["prob_id", "band_id", "computed_at", "forecast_version", "calibration_version",
                    "raw_prob", "calibrated_prob", "input_forecast_run", "input_book_snapshot",
                    "forecast_max_c", "bias_applied_c", "sigma_c", "lead_days", "lattice_applied",
                    "confidence", "regime_label", "skill_lead_days", "skill_proxy", "skill_source",
                    "pricing_eligible", "pricing_block_reason", "observed_floor_c", "centre_c",
                    "forecast_sigma_c", "station_width_c", "resolution_date"],
        "pk_is_exported_because": "edges.prob_id cites it, and so does the edges archive",
        # 30 MB over 102,678 rows, heap 20 MB (29 Sep)
        "bytes_per_row": 300,
        # 18 DAYS (WXPredict build 2.A, group A): station_width_score reads
        # every price of the markets resolved in the last 14 days, priced
        # from 3 days before; prune_band_probabilities refuses under 18.
        # THREE DAYS (Fresh Supabase, Hassan 8 Oct): every live reader takes
        # the markets of yesterday on, or one row a band this never offers;
        # station_width_score reads older prices from the archive's committed
        # files (archived_prices). Migration 20261008190000.
        "keep_days": 3,
        "min_keep_days": 3,
        "mirror_first": True,
        "needs_feature_cache": False,
    },
    # EVERY CORRELATION BUT EACH PAIR'S NEWEST (WXPredict build 2.A, group B;
    # Hassan, 7 Oct: "proceed with the correlation cuts"). recompute_correlation
    # appends one row per city pair a day and nothing removed the old ones:
    # 63,640 rows of 1,375 pairs, 8,944 kB (7 Oct). Its readers take the
    # newest row per pair (signal_engine._correlations) or the newest
    # computation's rows (signal_engine._context), which are each pair's
    # newest; v_prunable_city_correlation never offers one, and
    # prune_city_correlation rolls back if the pair count moves. The key is
    # three columns, so the export pages on the view's joined text key.
    # mirror_to_repo copies the table by computed_at after the prune.
    "correlation": {
        "table": "derived_city_correlation",
        "read_from": "v_prunable_city_correlation",
        "pk": "correlation_key",
        # the table's composite primary key, which the view joins into `pk`
        "pk_joins": ["city_a", "city_b", "computed_at"],
        "cutoff_col": "computed_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_city_correlation",
        "tag": "correlation-archive",
        "columns": ["city_a", "city_b", "computed_at", "n_days", "err_corr"],
        # 8,944 kB over 63,640 rows with its indexes (7 Oct)
        "bytes_per_row": 144,
        # TWO DAYS, WANTED AND FLOOR: no reader reads a superseded row, and
        # two days back is always before the midnight the mirror has reached;
        # prune_city_correlation refuses under 2.
        "keep_days": 2,
        "min_keep_days": 2,
        "mirror_first": True,
        "needs_feature_cache": False,
    },
    # THE LIVE RECORD (WXPredict WP3; Hassan, 11 Oct: "go ahead with live
    # capture"). Every input the hourly tick had, as it arrived: station
    # reports, the hourly `_previous_day1` forecast, every open bucket's book
    # (scripts/live_capture.py). Its readers are the WXPredict live reader and
    # parity test and live shadow, which join verified repository copies.
    # Kept to the mirrored UTC boundary; export covers the whole table before the
    # cutoff, keyed by capture_id, which is not exported (the rows carry their
    # own kind, key and time). The mirror copies it by captured_at after the
    # prune; prune_live_capture refuses a row captured since yesterday's
    # midnight.
    "live_capture": {
        "table": "live_capture",
        "pk": "capture_id",
        "cutoff_col": "captured_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_live_capture",
        "tag": "live-capture-archive",
        "columns": ["kind", "key", "captured_at", "payload", "written_at"],
        # NOT MEASURED YET: the first night's rows say. A books row carries
        # every open bucket (869 on 11 Oct), a report or hourly row one value set.
        "bytes_per_row": None,
        # One whole UTC day behind today, bounded to midnight: every reader
        # reads the repository. The committed mirror and exact-count guards
        # still apply; a rolling 24-hour cutoff would enter an unmirrored day.
        "keep_days": 1,
        "min_keep_days": 1,
        "whole_utc_days": True,
        "mirror_first": True,
        "needs_feature_cache": False,
    },
    # YESTERDAY'S REPLACED INPUTS, THE SAME NIGHT (1 Jan). A run reads only the
    # newest value of each kind and key, so what a later capture replaced by
    # 18:00 UTC, and the books and packets nothing reads here, need not wait a
    # second day (sql/ad4_superseded_live_capture.sql names every reader).
    # keep_days 0: the cutoff is today's UTC midnight, and mirrored_on makes
    # the export wait until the private mirror has reached it, which
    # private_preservation does just before this. The rest of the day leaves
    # the next night through live_capture.
    "live_capture_superseded": {
        "table": "live_capture",
        "read_from": "v_superseded_live_capture",
        "pk": "capture_id",
        "cutoff_col": "captured_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_superseded_live_capture",
        "tag": "live-capture-superseded-archive",
        "columns": ["kind", "key", "captured_at", "payload", "written_at"],
        "bytes_per_row": None,
        "keep_days": 0,
        "min_keep_days": 0,
        "whole_utc_days": True,
        "mirror_first": True,
        "mirrored_on": "captured_at",
        "content_addressed": True,
        "needs_feature_cache": False,
    },
    # A WEEK-OLD FORECAST'S PAYLOAD (WXPredict build 2.A; Hassan, 7 Oct:
    # "proceed to the next storage cut"). The rows and their numbers stay, as
    # with signal_inputs below; what goes is a jsonb payload nothing opens
    # once the row is a week old. weather_forecasts.variables is 13.59 MiB of
    # the table's 24.08 MiB of row data, 8.07 MiB of it on 53,364 rows dated
    # over 7 days back; no view, function, script or page reads inside it
    # (v_forecast_issued passes the column through; every reader of the view
    # selects named columns). The export is keyed by the table's natural key
    # (city_key, model, run_at, for_date), not forecast_id; the strip marks
    # the row {"variables_in_repo": true}. The mirror copies the table by
    # observed_at after the prune; prune_forecast_variables refuses a row
    # observed since yesterday's midnight.
    "forecast_variables": {
        "table": "weather_forecasts",
        "read_from": "v_forecast_variables_export",
        "pk": "forecast_id",
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_forecast_variables",
        # The rows and their numbers stay; only the payload leaves (weather_history
        # reads rows, so it still reads them from the table and the forecasts archive).
        "rows_stay": True,
        "tag": "forecast-variables-archive",
        "columns": ["city_key", "model", "run_at", "observed_at", "for_date", "source", "variables"],
        # 8.07 MiB of payload over 53,364 rows (7 Oct)
        "bytes_per_row": 160,
        "keep_days": 7,
        "min_keep_days": 7,
        "mirror_first": True,
        "needs_feature_cache": False,
    },
    # THE WEATHER MODEL'S EXPLANATIONS (WXPredict build 2.A, 7 Oct).
    # derived_model_forecast is never pruned and grows about 1,600 rows a
    # day; contributions and inputs are 10.47 of its 14.90 MiB of row data.
    # Their one reader, v_model_forecast_current, reads yesterday on; the
    # skill page, the learning state and the engine read the numbers. The
    # strip leaves contributions null and inputs {"payload_in_repo": true};
    # the key is three columns, so the export pages on the view's joined
    # key. The mirror copies the table by predicted_at after the prune;
    # prune_model_payloads refuses a row predicted since yesterday's midnight.
    "model_payloads": {
        "table": "derived_model_forecast",
        "read_from": "v_model_payloads_export",
        "pk": "payload_key",
        # the table's composite primary key, which the view joins into `pk`
        "pk_joins": ["city_key", "for_date", "run_at"],
        "cutoff_col": "for_date",
        "cutoff_is_date": True,
        "prune_rpc": "prune_model_payloads",
        # The rows and their numbers stay; only the payload leaves (weather_history
        # reads rows, so it still reads them from the table and the forecasts archive).
        "rows_stay": True,
        "tag": "model-payloads-archive",
        "columns": ["city_key", "for_date", "run_at", "predicted_at", "contributions", "inputs"],
        # 3.62 MiB of payload over 11,665 rows (7 Oct)
        "bytes_per_row": 330,
        # The sole payload reader starts yesterday; retain two full days.
        # Forecast numbers/rows remain, and every stripped payload is archived.
        "keep_days": 2,
        "min_keep_days": 2,
        "mirror_first": True,
        "needs_feature_cache": False,
    },
    # A WEEK-OLD SIGNAL'S DECISION INPUTS (plan v2 P1.6 phase 1, step 4,
    # 28 Sep; approved on condition that no collected data is lost). The rows
    # stay - four tables hold foreign keys to them and the board reads every
    # settled one. What goes is payload.decision_inputs, 40 MB of the 42 MB of
    # payload in signals older than 7 days (uncompressed, measured 28 Sep).
    # Its readers need 16 minutes (paper_plans: 15; decision_snapshot on a
    # fill: the longest order lived 16 after its signal); the keys the board
    # (band_ids, basket_group) and the databank (decision_snapshot) read stay.
    # The "prune" strips the key, marks the payload decision_inputs_in_repo
    # and switches research capture off for its transaction.
    "signal_inputs": {
        "table": "signals",
        "read_from": "v_signal_inputs_export",
        "pk": "signal_id",
        "cutoff_col": "fired_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_signal_inputs",
        "tag": "signal-inputs-archive",
        "columns": ["signal_id", "fired_at", "strategy_id", "decision_inputs"],
        "pk_is_exported_because": "the signal row stays in Postgres, and signal_id is how the archived key rejoins it",
        # 16 MB of stored payload on 5,797 signals, ~95% of it decision_inputs
        "bytes_per_row": 3300,
        "keep_days": 7,
        "min_keep_days": 7,
        "needs_feature_cache": False,
    },
    # THE DECISION LOG (plan v2 P5.11): one row per run, strategy and
    # city-day, about 2,600 a day at 48 city-days, 9 strategies and six runs
    # (measured 25 Sep). 3 DAYS, 2 UNDER PRESSURE (WXPredict build 2.A, group
    # A; Hassan, 6 Oct: offload to the repository): the longest reader of a
    # stored decision needs one day (engine_replay_live.py, yesterday; the
    # paper-desk API, 24 h). data/archive/decisions keeps every one.
    # prune_decisions refuses under 2.
    "decisions": {
        "table": "decisions",
        "pk": "decision_id",
        "cutoff_col": "decided_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_decisions",
        "tag": "decisions-archive",
        "pk_is_exported_because": "an engine plan cites it (evidence.decision_id, publish_engine_plan) and so does "
                                  "paper_positions.entry_decision_id; the repo mirror keys decisions by it",
        # Every column of the table, the key included: a paper order names its
        # decision_id, and a decision names the call it acted on
        # (prediction_id, prediction_source; P2.2 part 3). An archive without
        # them could not link a pruned decision to either.
        "columns": ["decision_id", "run_id", "decided_at", "tick_id", "checkpoint_id", "strategy_id",
                    "city_key", "resolution_date", "action", "reason_code", "g_now", "g_wait",
                    "binding", "target_usd", "held_usd", "n_signals", "params_version",
                    "prediction_id", "prediction_source"],
        # Measured 4 Oct: 301 bytes a row for the columns before P2.2 (4,070
        # rows of the last two days); the three it adds are about 67 more.
        "bytes_per_row": 368,
        "keep_days": 3,
        "min_keep_days": 2,
        "needs_feature_cache": False,
    },
    # THE LADDERS, BEFORE THE HOURLY PRUNE EMPTIES THEM (plan v2 P5.13).
    # prune_dead_book_detail nulls raw_book / no_book at 6 h (decided bands)
    # or 48 h (trading ones), so "books" above, at 7 days, has only ever
    # archived empty ladders: 0 raw_book values in its 7 files (27 Sep). The
    # replay's taker fills (P5.12) walk exactly those ladders. This exports
    # every tradeable snapshot whose ladder the archive does not hold yet
    # (a DEAD_LOSER / DEAD_WINNER book keeps its 6-hour prune: ~500 an hour,
    # a wall at 0.001 or 0.999, and too many MB to hold a day), nightly, and
    # its "prune" is mark_ladders_archived: a stamp, not a delete. The hourly
    # prune now nulls only stamped ladders (20260927100000). One day: the
    # nightly run takes every ladder older than a day, so a ladder waits at
    # most about two days in Postgres. About 2-4 MB of ladder JSON a day
    # before gzip (26 Sep: 3.8 MB LIVE, 0.4 MB WIDE and ONE_SIDED).
    # AND A DECIDED BAND'S LAST BOOK (WXPredict build 2.A, 7 Oct). The hourly
    # prune never touched a band's newest snapshot, so a closed market's
    # decided bands kept their last ladder forever: 10,268 on 7 Oct, 8.77 MiB
    # in the 8,145 over three days old, about 510 a day (16 market dates). The view now
    # takes each once its market's date is two days past, and the prune nulls
    # it once stamped (20261007190000). The first run carries the backlog,
    # 9,012 books (17.8 MiB of ladder text before gzip, 7 Oct).
    "ladders": {
        "table": "book_snapshots",
        "read_from": "v_unarchived_ladders",
        "pk": "snapshot_id",
        "cutoff_col": "observed_at",
        "cutoff_is_date": False,
        "prune_rpc": "mark_ladders_archived",
        "tag": "ladders-archive",
        "columns": ["snapshot_id", "band_id", "observed_at", "market_state", "best_bid", "best_ask",
                    "no_best_bid", "no_best_ask", "raw_book", "no_book"],
        "bytes_per_row": 1100,
        "keep_days": 1,
        "min_keep_days": 1,
        # THE ONE DATASET THAT EXPORTS ITS KEY, because P5.13 asks for it: the
        # edges archive carries book_snapshot_id, and a ladder is joined to the
        # pricing that used it through exactly this id.
        "pk_is_exported_because": "edges.book_snapshot_id refers to it (plan v2 P5.13)",
        "needs_feature_cache": False,
        # A stamp frees no space, so there is nothing to VACUUM for; the space
        # comes back when the hourly prune nulls the ladders.
        "reclaim": False,
        # a second run on one day exports the same dates again: the name
        # carries the content, so it never meets the first run's file (29 Dec)
        "content_addressed": True,
    },
    #
    # AND THE CLOSING BOOKS TOO (21 Dec). Until now every band-day's closing
    # book stayed in Postgres forever. v_prunable_books
    # (ad4_books_prices_edges_history) takes any book older than the keep
    # except one an edge or signal cites, its market's first book (has_book,
    # v_backtest_window and v_archive_inventory read only whether and since
    # when a market has books), its band's newest while the market's date is
    # under two days past (v_latest_book), and a ladder data/archive/ladders
    # does not hold yet. book_history.as_of() reads any band's newer row from
    # the archive. The raw-book mirror (book_snapshots_full) has every book
    # through last midnight before this runs, so the mirror check reads that.
    "books": {
        "table": "book_snapshots",
        "read_from": "v_prunable_books",
        "pk": "snapshot_id",
        "cutoff_col": "observed_at",
        "cutoff_is_date": False,
        "prune_rpc": "prune_books",
        "tag": "books-archive",
        "mirror_first": True,
        "mirror_table": "book_snapshots_full",
        # The ladder a decided band's book lost to data/archive/ladders comes
        # back by snapshot_id (book_history.with_ladder), and only on a row
        # stamped ladder_archived_at - so an archived book carries both.
        "pk_is_exported_because": "book_history.with_ladder() restores a stamped ladder by it",
        "columns": ["snapshot_id", "ladder_archived_at", "band_id", "observed_at", "snapshot_hour_utc", "market_state",
                    "tradeable", "best_bid", "best_ask", "mid", "spread",
                    "bid_levels", "ask_levels",
                    "ask_usd_1c", "bid_usd_1c", "ask_usd_2c", "bid_usd_2c",
                    "ask_usd_5c", "bid_usd_5c", "ask_usd_10c", "bid_usd_10c",
                    "ask_usd_25c", "bid_usd_25c", "ask_total_usd", "bid_total_usd",
                    "band_volume", "band_volume_24hr", "raw_book",
                    "no_best_bid", "no_best_ask", "no_book"],
        "bytes_per_row": 400,
        # TWO DAYS AT FULL RESOLUTION (26 Dec; three from 29 Sep, P1.6 phase
        # 3, step 3.2). The intra-day readers in Postgres read 48 hours at
        # most (v_band_price_history, sql/ad4_26_temp_trend.sql:345;
        # v_opportunity_context, sql/ad4_22_opportunity_context.sql:111-128;
        # checked again 26 Dec), and the cutoff is an instant, now() minus the
        # keep (cutoff_for), which prune_books clamps to its own now(): a book
        # leaves only once it is older than 48 hours at the prune, whatever
        # the hour, and every later 48-hour read starts after that. Two days
        # is the shortest prune_books accepts (sql/ad4_short_windows.sql).
        # The one reader further back is the backtest, at 12:00 UTC on the
        # day before each date, and it reads the pruned rows back from
        # data/archive/books (scripts/book_history.py). Edges and signals
        # still pin the books they cite until their own prune.
        "keep_days": 2,
        "min_keep_days": 2,
        "needs_feature_cache": False,
    },
}


def effective_keep_days(spec, override=None):
    """The window this run uses, and why.

    Each dataset declares the window it WANTS and the shortest one it can
    survive on. While the database is under its high-water mark every dataset
    gets what it wants; over it, every dataset drops to its floor until the
    size comes back down.

    THE PROBLEM THIS SOLVES IS NOT A BROKEN PRUNE. Measured 2026-09-22 the
    archive cycle was working and caught up - everything eligible came out on
    the next run, about 25 MB, and two days later the database was back over
    the tier. Seven datasets each held a window chosen on its own merits, and
    the sum of seven reasonable local decisions was a database slightly larger
    than the plan it runs on. Nobody decided that, so nobody was going to
    notice it either.

    An explicit --keep-days always wins. An operator who names a number is
    answering a question this function is guessing at.

    A FAILURE TO READ THE PRESSURE KEEPS THE FULL WINDOW, never the floor.
    Shortening retention because a health check was unreachable is how you
    lose history to a network blip.
    """
    want = spec.get("keep_days", 90)
    if override is not None:
        return override, {"source": "--keep-days", "over": None}

    floor = spec.get("min_keep_days")
    if not floor or floor >= want:
        return want, {"source": "declared", "over": None}

    try:
        p = _rpc("storage_pressure") or {}
    except Exception as e:
        print(f"  storage_pressure unavailable ({e}); keeping the full {want}-day window",
              file=sys.stderr)
        return want, {"source": "declared (pressure unreadable)", "over": None}

    if isinstance(p, list):
        p = p[0] if p else {}
    if p.get("over"):
        print(f"  {p.get('verdict')} - {want}d -> {floor}d for this dataset")
        return floor, {"source": "floor", "over": True,
                       "pct_of_tier": p.get("pct_of_tier"), "db_mb": p.get("db_mb")}
    return want, {"source": "declared", "over": False,
                  "pct_of_tier": p.get("pct_of_tier"), "db_mb": p.get("db_mb")}


def rest_asset_name(name, spec, lo, hi, blob):
    """The name of a stranded file's remainder (resume_stranded_by_key)."""
    return archive_asset_name(f"{name}-rest", spec, lo, hi, blob)


def archive_asset_name(name, spec, lo, hi, blob):
    # Every name carries its content, for every dataset: a second run on one day,
    # or rows that become old enough later, meet a file already written for the
    # same dates, and an archived file is never overwritten (29 Dec: nine
    # datasets named by date alone refused). A spec's content_addressed says a
    # dataset needs it; the name no longer depends on it.
    digest = hashlib.sha256(gzip.decompress(blob)).hexdigest()
    return f"{name}-{str(lo)[:10]}-to-{str(hi)[:10]}-{digest}.csv.gz"


def read_source(spec):
    """The relation the export reads - the view when one is declared.

    A dataset whose prune cannot be written as a PostgREST filter declares
    `read_from`. Anything else reads its own table.
    """
    return spec.get("read_from") or spec["table"]


def _rpc(fn, params=None):
    # common.rpc, so a Postgres error reaches the log instead of being replaced
    # by "500 Server Error for url: ...".
    return rpc(fn, params, timeout=600)


def _cell(value):
    """A value as the archive should STORE it, not as Python happens to print it.

    csv.DictWriter stringifies with str(), and rest() hands a jsonb column
    back as a parsed dict - so every archived payload was written as a PYTHON
    REPR rather than as JSON:

        {'band_hi': 28, 'sigma_c': None, 'open_low': False}

    Single quotes, None where JSON needs null, False where it needs false. It
    still round-trips through ast.literal_eval so nothing was lost, but no
    JSON parser will touch it - which makes it useless to /api/archive and to
    the browser, and being readable is the entire reason the archive exists.
    78,291 research captures were written that way before a test actually
    tried to parse one back.

    Only dicts and lists are touched. Everything else keeps exactly the
    rendering it had, including None, which csv already writes as an empty
    field rather than the string "None" - a distinction test_weather_model
    pins deliberately.
    """
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return value


def export_cold(spec, cutoff):
    """Every observation strictly older than the cutoff, as a gzipped CSV.

    KEYSET PAGING ON THE PRIMARY KEY, and that is the whole point of this
    function. It used to page with OFFSET over `order=valid_at.asc`, and
    valid_at is nowhere near unique - 37 cities times two sources share every
    timestamp. Postgres gives no order among ties, so rows at a page boundary
    could be returned twice or not at all, and OFFSET would then walk past the
    ones it skipped.

    That is not a slow query, it is silent data loss: a skipped row is never
    written to the archive, and the prune below deletes by DATE, so it deletes
    that row anyway. The round-trip check downstream cannot catch it either,
    because it compares the uploaded file against this same short list. The
    one failure the design cannot survive, reintroduced by the paging that was
    written to prevent it.

    obs_id is the primary key, so `order=obs_id.asc` is a total order and
    `obs_id=gt.<last>` cannot skip or repeat. It is also O(1) per page instead
    of O(offset), which matters at 600k rows.

    Streams into the CSV rather than accumulating a list of dicts: the same
    export held ~600 MB of Python objects before being copied into a string and
    then gzipped.

    READS `read_from` WHEN THE SPEC DECLARES ONE, and that is not a detail.
    A dataset whose prune carries a predicate PostgREST cannot express names
    the view that carries it, and the count contract downstream only holds if
    the rows uploaded ARE the rows removed. Reading the base table instead
    exports a WIDER set than the prune would delete, and the preflight then
    refuses every night - which is what happened to `resolution` from 19 Sep:
    4,540 rows exported against 3,853 prunable, nothing uploaded, nothing
    deleted, and the fastest-growing table on the desk left to grow.

    The 687-row difference was old proofs whose band outcome is not yet frozen
    in fact_band_outcome. Those are the only copy of their own answer, which
    is exactly why the view excludes them and exactly why the guard held.

    Returns (gzip blob, row count, earliest valid_at, latest valid_at).
    """
    source = read_source(spec)
    cols, pk, cut_col = spec["columns"], spec["pk"], spec["cutoff_col"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()

    n, after, lo, hi = 0, None, None, None
    while True:
        params = [
            ("select", ",".join([pk] + [c for c in cols if c != pk])),
            (cut_col, f"lt.{cutoff.isoformat()}"),
            ("order", f"{pk}.asc"),
            ("limit", str(PAGE)),
        ]
        # Only what the repo mirror already has - the same bound the prune
        # applies, from the same cutoff, so the counts still agree.
        if spec.get("mirrored_on"):
            params.append((spec["mirrored_on"], f"lt.{utc_midnight(cutoff).isoformat()}"))
        if after is not None:
            params.append((pk, f"gt.{after}"))
        rows = rest(source, params)
        if not rows:
            break
        for r in rows:
            w.writerow({k: _cell(v) for k, v in r.items()})
            v = r.get(cut_col)
            if v:
                if lo is None or v < lo:
                    lo = v
                if hi is None or v > hi:
                    hi = v
        n += len(rows)
        next_after = rows[-1][pk]
        if next_after == after:
            raise RuntimeError(
                f"{source} archive pagination made no progress at {after}"
            )
        after = next_after
        # PostgREST can silently cap a requested page below PAGE. Keep walking
        # until an empty page proves the keyset is exhausted.
        if n % 25000 < len(rows):
            print(f"  ... {n:,} rows")

    return gzip.compress(buf.getvalue().encode(), 9), n, lo, hi


REPO_ARCHIVE = "data/archive"
PENDING = os.path.join(REPO_ARCHIVE, ".pending.json")
MIRROR_MANIFEST = os.path.join("data", "mirror", "manifest.json")


def utc_midnight(ts):
    """The UTC midnight that opens the day `ts` falls on."""
    return ts.astimezone(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def mirrored_through(table):
    """How far scripts/mirror_to_repo.py has copied `table` into data/mirror,
    read from its manifest in this checkout - what the previous night's
    mirror committed, since tonight's runs after the prune. None when the
    manifest or the table's entry is missing."""
    try:
        with open(os.path.join(_root(), MIRROR_MANIFEST), encoding="utf-8") as fh:
            entry = (json.load(fh).get("tables") or {}).get(table) or {}
    except (OSError, ValueError):
        return None
    through = entry.get("through")
    if not through:
        return None
    if len(through) == 10:
        # A table copied by date once its days close ("closed" in
        # mirror_to_repo) has every row dated on or before `through`: that is
        # every row before the next UTC midnight.
        day = dt.date.fromisoformat(through) + dt.timedelta(days=1)
        return dt.datetime.combine(day, dt.time(), dt.timezone.utc)
    return dt.datetime.fromisoformat(through)


def mirror_needs(spec, cutoff, now=None):
    """The midnight the mirror must have reached before this dataset's prune
    may run: the cutoff's own UTC midnight where the export and the prune take
    only rows the mirror had by then (`mirrored_on`), else the start of
    yesterday, which is the newest row the prune itself lets go
    (prune_forecast_features refuses anything captured since)."""
    if spec.get("mirrored_on"):
        return utc_midnight(cutoff)
    if spec.get("mirrored_by_date"):
        # Copied by the cutoff's own date column: every day before the cutoff
        # must be in the mirror (mirrored_through reads a closed table's date).
        return dt.datetime.combine(cutoff, dt.time(), dt.timezone.utc)
    return utc_midnight(now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=1)


def rows_older_than(spec, cutoff):
    """Whether the relation the export reads holds any row older than the cutoff."""
    return bool(rest(read_source(spec), [("select", spec["pk"]),
                                         (spec["cutoff_col"], f"lt.{cutoff.isoformat()}"),
                                         ("limit", "1")]))


def _root():
    # An opt-in private snapshot lives outside the public source checkout.
    # main() validates that destination before any database work and refuses
    # retirement there until the private readers have been implemented.
    return os.path.abspath(os.environ.get("AD4_PRIVATE_ARCHIVE_ROOT") or
                           os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def repo_archive_path(name, asset_name):
    """Where a dataset's archive file lives IN THE REPOSITORY.

    data/archive/<dataset>/<range>.csv.gz - committed, pushed, clonable, and
    visible on GitHub without a token or an API call.

    A GitHub Release is attached to a repository; it is not IN it. You cannot
    clone it, grep it, or see it in the tree, and reading one back needs the
    API and a token. Every row this desk has ever archived went there and
    nowhere else, so the only copy of thirteen months of observations lived
    somewhere the repository could not see. That is the difference between
    data you own and data you have to ask for.
    """
    return os.path.join(_root(), REPO_ARCHIVE, name, asset_name)


def write_repo_archive(name, asset_name, blob):
    from archive_files import publish_immutable
    path = repo_archive_path(name, asset_name)
    publish_immutable(path, blob)
    return path


def verify_repo_archive(path, expect_rows):
    """Read the file back OFF DISK and count what is in it.

    This is the gate the prune opens on, and it is deliberately not the blob
    still in memory: the question is whether the bytes that reached the
    filesystem - and by the time the prune runs, the bytes that reached the
    repository - decompress and parse into the rows we are about to delete.
    """
    try:
        with open(path, "rb") as fh:
            got = count_rows(fh.read())
    except (OSError, ValueError, EOFError) as e:
        print(f"cannot read back {path}: {e}", file=sys.stderr)
        return 0, False
    return got, got == expect_rows


def load_pending():
    try:
        with open(os.path.join(_root(), PENDING), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_pending(pending):
    path = os.path.join(_root(), PENDING)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(pending, fh, indent=2, sort_keys=True)


def count_rows(blob):
    """Rows in a gzipped CSV, header excluded. Used to verify a round trip.

    Parsed rather than counted by newline: a line count is wrong the day any
    exported field contains one, and this number is the only thing standing
    between a truncated upload and a permanent delete.
    """
    text = gzip.decompress(blob).decode()
    # Original source/log fields can exceed csv's 128 KiB default. The text
    # is already in memory; no field can be longer than this verified input.
    # Retain CSV parsing (quoted newlines are not extra rows) and restore the
    # process-wide parser setting even if verification fails.
    previous_limit = csv.field_size_limit()
    csv.field_size_limit(max(previous_limit, len(text)))
    try:
        return max(0, sum(1 for _ in csv.reader(io.StringIO(text))) - 1)
    finally:
        csv.field_size_limit(previous_limit)


def gh(repo, token, method, path, **kw):
    r = requests.request(method, f"{API}/repos/{repo}{path}",
                         headers={"Authorization": f"Bearer {token}",
                                  "Accept": "application/vnd.github+json"},
                         timeout=300, **kw)
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    # NO GLOBAL DEFAULT ANY MORE. Ninety days is right for three tables with
    # months of history and useless for research_captures, whose entire
    # history is five days - the same flag either archives nothing from it or
    # takes far too much from the others. Each table carries its own window;
    # this flag, when given, overrides every one of them.
    ap.add_argument("--keep-days", type=int, default=None,
                    help="override every table's own window (default: each "
                         "table's own - 90 days, or 4 for research captures)")
    ap.add_argument("--commit", action="store_true",
                    help="actually upload and prune (default is a dry run)")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    # "both" predates trades_observed and still means every table, because a
    # saved workflow_dispatch and anything scripted against it still send it.
    ap.add_argument("--table", choices=sorted(TABLES) + ["all", "both"], default="all",
                    help="which archive to run (default: all)")
    # THE TWO PHASES, AND WHY THEY ARE TWO.
    #
    # Between them the workflow commits and pushes data/archive, so the rows
    # are in the repository before the database is told to drop them. Run as
    # one step, a job that dies after the delete and before the commit loses
    # the only copy - which is not hypothetical: the index was written onto
    # the runner and destroyed with it six runs in a row.
    ap.add_argument("--export-only", action="store_true",
                    help="write the archive files into the repo and stop (no delete)")
    ap.add_argument("--prune-only", action="store_true",
                    help="delete only rows whose archive file is already committed")
    ap.add_argument("--pull-releases", action="store_true",
                    help="one-time: copy existing Release assets into data/archive")
    args = ap.parse_args()

    if os.environ.get("AD4_PRIVATE_ARCHIVE_ROOT"):
        if not args.export_only or args.commit or args.prune_only or args.pull_releases:
            print("Private archive roots are snapshot/export-only here. Live-copy "
                  "retirement into the private archive runs through "
                  "scripts/private_retirement.py, behind its switch.", file=sys.stderr)
            return 1
        from private_archive_snapshot import validate_destination
        validate_destination(_root(), args.repo,
                             os.environ.get("AD4_PRIVATE_ARCHIVE_TOKEN", ""),
                             os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             require_clean=False)

    if args.export_only and args.prune_only:
        print("--export-only and --prune-only are the two halves; pass one", file=sys.stderr)
        return 1

    if args.pull_releases:
        return pull_releases(args)

    if args.keep_days is not None and args.keep_days < 1:
        print("--keep-days must be at least 1", file=sys.stderr)
        return 1

    names = sorted(TABLES) if args.table in ("all", "both") else [args.table]
    worst = 0
    failed = []
    for name in names:
        print(f"\n=== {name} ===")
        # ONE TABLE MUST NOT COST THE OTHER SIX THEIR RUN.
        #
        # run_one returns an rc for every refusal it anticipates - a failed
        # verify, a count mismatch, a stale feature cache - and main took
        # max() of those, so a refusal on one table never stopped the rest.
        # An EXCEPTION was a different story: it unwound straight through
        # this loop to sys.exit, and whatever had not run yet did not run.
        #
        # On 21 Sep prune_book_redundancy raised HTTP 500 (statement timeout)
        # and `books` sorts first of seven, so forecasts, observations,
        # research, resolution and trades were never attempted - on a
        # database already at 111% of its tier. The run before that had
        # archived five tables; this one archived none, and the only
        # difference was which table happened to fail.
        #
        # An archive is seven independent jobs that share a script. They fail
        # independently now, and the exit code still carries the worst of
        # them, so CI stays red until the broken one is fixed.
        try:
            if args.export_only:
                rc = export_one(TABLES[name], name, args)
            elif args.prune_only:
                rc = prune_one(TABLES[name], name, args)
            else:
                rc = run_one(TABLES[name], name, args)
        except Exception as e:                       # noqa: BLE001 - see above
            traceback.print_exc()
            print(f"{name}: FAILED with {type(e).__name__}: {e}. "
                  f"Continuing with the remaining tables.", file=sys.stderr)
            log_run(f"archive_{name}", "attention", 0,
                    {"error": f"{type(e).__name__}: {e}"[:500]})
            failed.append(name)
            rc = 1
        worst = max(worst, rc)

    if failed:
        print(f"\ntables that failed: {', '.join(failed)}", file=sys.stderr)
    return worst


def reconcile_index(name=None):
    """Make the index say what the FILES say, and report what it changed.

    THE INDEX IS A CLAIM AND THE FILE IS THE EVIDENCE. Every row count in
    web/public/archive/index.json is written by the export that produced the
    file - so any path where a file can be replaced without the index being
    rewritten is a path where the two drift, and a reader is told a number
    no file backs.

    That happened: --pull-releases overwrote a 51,504-row export with a
    55,203-row Release asset and left the index on the old number. This runs
    after every pull and re-counts what is actually on disk, so the drift
    cannot survive a single run whatever caused it.

    Files the index does not mention are left alone - pulling an asset for a
    dataset the index has never recorded is a separate question from keeping
    an existing entry honest.
    """
    path = os.path.join(_root(), MANIFEST)
    try:
        with open(path, encoding="utf-8") as fh:
            index = json.load(fh)
    except (OSError, ValueError):
        return []

    changed = []
    for ds_name, ds in (index.get("datasets") or {}).items():
        if name and ds_name != name:
            continue
        for entry in ds.get("assets", []):
            f = repo_archive_path(ds_name, entry.get("asset", ""))
            if not os.path.exists(f):
                continue
            try:
                with open(f, "rb") as fh:
                    blob = fh.read()
                rows = count_rows(blob)
            except (OSError, ValueError, EOFError):
                continue
            if rows != entry.get("rows") or len(blob) != entry.get("gzip_bytes"):
                changed.append((entry["asset"], entry.get("rows", 0), rows))
                entry["rows"] = rows
                entry["gzip_bytes"] = len(blob)
        ds["rows_archived"] = sum(a.get("rows", 0) for a in ds.get("assets", []))

    if changed:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(index, fh, indent=2, sort_keys=True)
    return changed


def pull_releases(args):
    """Copy every asset already in a Release into data/archive. Run once.

    658,993 rows were archived before the repository held any of them. They
    are not lost - each one is a Release asset with a recorded sha256 - but
    they are reachable only through the API, with a token, which is not what
    owning your data looks like. This walks the Releases and writes the files
    into the tree so the back-history sits beside everything written from now
    on.

    Idempotent: an asset already on disk with the right byte count is skipped,
    so it can be re-run after a partial download without re-fetching 3 MB of
    observations.
    """
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token or not args.repo:
        print("GITHUB_TOKEN and GITHUB_REPOSITORY are required.", file=sys.stderr)
        return 1

    pulled, skipped, missing = 0, 0, []
    for name in sorted(TABLES):
        spec = TABLES[name]
        # gh() HANDS BACK A RAW Response, NOT PARSED JSON - check
        # .status_code and call .json(); the first draft of this function
        # did neither. A missing release came back as a 404 Response
        # rather than an exception, the try/except never fired, and the run
        # died on `'Response' object has no attribute 'get'` before a single
        # byte was pulled.
        r = gh(args.repo, token, "GET", f"/releases/tags/{spec['tag']}")
        if r.status_code != 200:
            print(f"{name}: no release {spec['tag']} (HTTP {r.status_code})")
            missing.append(name)
            continue
        rel = r.json()
        for asset in rel.get("assets", []):
            path = repo_archive_path(name, asset["name"])
            # THE REPOSITORY WINS, ALWAYS.
            #
            # This used to re-download whenever the sizes differed, treating
            # the Release as the authority. It is not: the export phase wrote
            # the repo copy, read it back off disk, counted it, and the prune
            # deleted exactly those rows from Postgres against it. A Release
            # asset of the same name is whatever an older run happened to
            # upload.
            #
            # On 21 Sep that ordering silently replaced a verified 51,504-row
            # books export with a 55,203-row Release asset, and the index -
            # written by the export - no longer described the file sitting
            # next to it. Nothing was lost, because the replacement was the
            # larger set, but "nothing was lost" was luck rather than design.
            #
            # So this fills in history the repository does not have, and
            # never overwrites history it does.
            if os.path.exists(path):
                skipped += 1
                continue
            r = requests.get(asset["url"],
                             headers={"Authorization": f"Bearer {token}",
                                      "Accept": "application/octet-stream"},
                             timeout=600)
            r.raise_for_status()
            # Count before writing: a truncated download must not land in the
            # repository looking like an archive.
            rows = count_rows(r.content)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(r.content)
            print(f"  {name}/{asset['name']}  {rows:,} rows  {len(r.content)/1e6:.2f} MB")
            pulled += 1

    drifted = reconcile_index()
    print(f"\npulled {pulled} asset(s) into {REPO_ARCHIVE}, {skipped} already present")
    if drifted:
        print(f"index corrected to match {len(drifted)} file(s): "
              + ", ".join(f"{a} {was:,}->{now:,}" for a, was, now in drifted))
    if missing:
        print("no release yet for:", ", ".join(missing))
    log_run("archive_pull_releases", "ok", pulled,
            {"pulled": pulled, "skipped": skipped, "no_release": missing,
             "index_corrected": [a for a, _w, _n in drifted]})
    return 0


def newest_archive(name):
    """The index entry with the latest cutoff for this dataset, or None."""
    try:
        with open(os.path.join(_root(), MANIFEST), encoding="utf-8") as fh:
            index = json.load(fh)
    except (OSError, ValueError):
        return None
    assets = [a for a in ((index.get("datasets") or {}).get(name) or {}).get("assets", [])
              if a.get("asset") and a.get("archived_through")]
    # On equal cutoffs the original file wins over a remainder written for it
    # by resume_stranded_by_key, so a retry settles the same original again.
    return max(assets, key=lambda a: (str(a["archived_through"]),
                                      f"{name}-rest-" not in a["asset"])) if assets else None


def prune_was_recorded(name, asset):
    """Did a prune of exactly this file report success?

    ingest_log is the record: prune_one logs `ok` with the asset name only
    after the database confirms the delete, and the job_log archive keeps
    every archive_* ok row that names an asset. An
    export is recorded in the index the moment its file verifies, so the index
    alone cannot tell an archive that finished from one whose prune never ran.
    """
    return bool(rest("ingest_log", [
        ("select", "log_id"), ("job", f"eq.archive_{name}"), ("status", "eq.ok"),
        ("detail->>asset", f"eq.{asset}"), ("limit", "1"),
    ]))


def finish_stranded_export(spec, name, keep_days):
    """Finish an earlier run's export whose prune never ran. None means carry on.

    WHAT HAPPENED ON 23 SEP. Three datasets refused their export, the export
    step failed, and the workflow skipped the commit and the prune for all
    seven. Books, edges, forecasts and observations had already exported
    cleanly, and the step that always runs committed those four files - so
    138,152 rows sat in the repository AND in the database, and the index
    counted them as archived.

    The next export reads every row older than a later cutoff, which includes
    all of those. Left alone, that exports them a second time: the same rows
    in two files, counted twice in the index, for as long as anything reads it.

    So before exporting, this asks the database whether the newest archived
    range is still there. The file already in HEAD is the proof the prune
    needs, so it goes into the pending record exactly as a fresh export would,
    with ITS cutoff and ITS row count, and this run exports nothing new for
    the dataset. Tomorrow starts from a clean cutoff.

    Only when the numbers agree exactly. A database holding a different
    number of rows older than that cutoff than the file does is not a state
    this can resolve by itself: exporting would duplicate, pruning would
    delete rows the file does not hold. It refuses, and says which.
    """
    job = f"archive_{name}"
    last = newest_archive(name)
    if not last or prune_was_recorded(name, last["asset"]):
        return None

    through = last["archived_through"]
    probe = _rpc(spec["prune_rpc"], {"p_keep_days": keep_days, "p_before": through,
                                     "p_expected_rows": None, "p_dry_run": True})
    if isinstance(probe, list):
        probe = probe[0] if probe else {}
    if not (probe or {}).get("ok"):
        print(f"CANNOT TELL whether {last['asset']} was pruned: {probe}. Not exporting "
              f"{name} - a new export could repeat its rows.", file=sys.stderr)
        log_run(job, "attention", 0, {"stranded_asset": last["asset"],
                                      "archived_through": through, "probe": probe})
        return 1

    left = int(probe.get("would_delete") or 0)
    if left == 0:
        return None     # pruned before this record existed, or the log was lost

    rel = os.path.relpath(repo_archive_path(name, last["asset"]), _root())
    got, ok = verify_repo_archive(os.path.join(_root(), rel), last.get("rows"))
    committed, why = is_committed(rel)
    if ok and committed and left == got:
        pending = load_pending()
        pending[name] = {
            "file": rel, "asset": last["asset"], "rows": got, "cutoff": through,
            "keep_days": keep_days, "resumed": True,
            "exported_at": last.get("archived_at"),
        }
        save_pending(pending)
        print(f"{got:,} rows archived to {rel} at {last.get('archived_at')} are still in "
              f"the database - that run's prune never ran. Queued for this run's "
              f"prune; nothing new is exported for {name} until it has.")
        return 0

    if ok and committed and (spec.get("pk_is_exported_because") or spec.get("pk_joins")):
        resumed = resume_stranded_by_key(spec, name, last, rel, got, left, through, keep_days)
        if resumed is not None:
            return resumed

    print(f"STRANDED EXPORT DOES NOT MATCH: {rel} holds {got:,} rows "
          f"({'committed' if committed else why}) and the database has {left:,} older "
          f"than {through}. Not exporting {name} - it would repeat those rows.",
          file=sys.stderr)
    log_run(job, "attention", left, {"stranded_asset": last["asset"], "archived_through": through,
                                     "still_in_database": left, "file_rows": got,
                                     "committed": committed})
    return 1


def _keys_in(blob, pk, joins=None):
    """The primary keys a gzipped CSV export holds, as the strings it stores,
    or None for a file written before its dataset exported the key (books
    before 21 Dec).

    A dataset whose key joins several columns (pk_joins) does not export the
    joined key; its key is then the tuple of those columns as the file stores
    them. The live side is read by the same exporter, so both sides spell each
    value the same way (Codex on #618: a capacity export stranded by a later
    recomputation could otherwise never settle)."""
    reader = csv.DictReader(io.StringIO(gzip.decompress(blob).decode()))
    fields = reader.fieldnames or []
    if pk in fields:
        return {row[pk] for row in reader}
    if joins and all(c in fields for c in joins):
        return {tuple(row[c] for c in joins) for row in reader}
    return None


def _parse_cutoff(spec, through):
    if spec.get("cutoff_is_date"):
        return dt.date.fromisoformat(str(through)[:10])
    return dt.datetime.fromisoformat(str(through))


def resume_stranded_by_key(spec, name, last, rel, got, left, through, keep_days):
    """A stranded file whose prune set moved, settled by primary key.

    WHAT HAPPENED ON 14 DEC. The first retirement night exported every
    dataset, pushed the files, then pruned them in name order. Two prunes
    moved another dataset's set in between: the books prune deleted
    book_snapshots rows the ladders file already held (61,635 exported, 33,121
    left to stamp), and the edges prune freed band_probabilities rows that
    edges had held (2,948 exported, 27,412 prunable). Both prunes refused, as
    they should, and every night since the stranded check refused again.

    The counts cannot settle it, but the keys can. Only for a dataset that
    exports its primary key, and only when one set holds the other:

      every live row is in the committed file - the prune takes exactly the
        live rows, each already archived; the rest left with another
        dataset's prune, and their copy is this file.
      every file row is still live - the rows the file lacks are exported
        into a new file, and the prune takes both files' rows together.

    Anything else returns None and the caller refuses, as before. So does a
    stranded remainder: newest_archive prefers the original on equal cutoffs,
    and settling a remainder alone would copy the original's rows again.
    """
    if f"{name}-rest-" in str(last.get("asset", "")):
        print(f"{name}: the newest archive is a remainder ({last.get('asset')}); "
              f"not resuming by key.", file=sys.stderr)
        return None
    pk = spec["pk"]
    with open(os.path.join(_root(), rel), "rb") as fh:
        file_keys = _keys_in(fh.read(), pk, spec.get("pk_joins"))
    if file_keys is None:
        print(f"{name}: {rel} was written without {pk}; not resuming by key.", file=sys.stderr)
        return None
    cutoff = _parse_cutoff(spec, through)
    blob, n_rows, _lo, _hi = export_cold(spec, cutoff)
    if n_rows != left:
        print(f"{name}: the live set older than {through} moved while it was read "
              f"({left:,} then {n_rows:,}); not resuming by key.", file=sys.stderr)
        return None
    live_keys = _keys_in(blob, pk, spec.get("pk_joins"))
    base = {"asset": last["asset"], "cutoff": through, "keep_days": keep_days,
            "resumed": True, "prune_rows": left,
            "exported_at": last.get("archived_at")}

    if live_keys <= file_keys:
        pending = load_pending()
        pending[name] = {**base, "file": rel, "rows": got, "resumed_by_key": "live rows in file"}
        save_pending(pending)
        print(f"{name}: all {left:,} rows still live older than {through} are in {rel} "
              f"({got:,} rows; the rest left with another dataset's prune). Queued for "
              f"this run's prune; nothing new is exported for {name} until it has.")
        return 0

    if file_keys <= live_keys:
        text = gzip.decompress(blob).decode()
        reader = csv.DictReader(io.StringIO(text))
        out = io.StringIO()
        w = csv.DictWriter(out, fieldnames=reader.fieldnames)
        w.writeheader()
        n_rest, lo, hi = 0, None, None
        cut_col = spec["cutoff_col"]
        joins = spec.get("pk_joins")
        for row in reader:
            key = row[pk] if pk in row else tuple(row[c] for c in joins)
            if key in file_keys:
                continue
            w.writerow(row)
            n_rest += 1
            v = row.get(cut_col)
            if v:
                lo = v if lo is None or v < lo else lo
                hi = v if hi is None or v > hi else hi
        # Same bytes on every retry (rows in key order, no gzip timestamp), so a
        # run that stopped after publishing this file can publish it again:
        # publish_immutable refuses only different bytes.
        rest_blob = gzip.compress(out.getvalue().encode(), 9, mtime=0)
        # "-rest-" goes before the dates so every reader that finds archive
        # files by their -<from>-to-<to>.csv.gz ending still finds this one.
        asset_name = rest_asset_name(name, spec, lo, hi, rest_blob)
        path = write_repo_archive(name, asset_name, rest_blob)
        n_back, ok = verify_repo_archive(path, n_rest)
        rest_rel = os.path.relpath(path, _root())
        if not ok or n_rest + got != left:
            print(f"{name}: the rest file {rest_rel} read back {n_back:,} of {n_rest:,} rows "
                  f"(file {got:,} + rest must be {left:,}). Nothing will be pruned.",
                  file=sys.stderr)
            return 1
        print(f"{n_rest:,} rows -> {rest_rel}  ({len(rest_blob)/1e6:.1f} MB gzipped), verified on disk; "
              f"with {rel} ({got:,}) it holds all {left:,} live rows older than {through}")
        record_manifest(name, spec, asset_name, n_rest, len(rest_blob), lo, hi, cutoff)
        pending = load_pending()
        pending[name] = {**base, "asset": asset_name, "file": rest_rel, "rows": n_rest,
                         "also": [{"file": rel, "rows": got}],
                         "resumed_by_key": "file rows still live"}
        save_pending(pending)
        return 0

    print(f"{name}: neither {rel} nor the live set older than {through} holds the other "
          f"({len(file_keys - live_keys):,} only in the file, {len(live_keys - file_keys):,} "
          f"only live).", file=sys.stderr)
    return None


def cutoff_for(spec, keep_days, now=None):
    """The instant (or date) older than which this dataset's rows go tonight."""
    stamp = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=keep_days)
    if spec.get("whole_utc_days"):
        stamp = utc_midnight(stamp)
    # A date column needs a date cutoff; comparing it to a timestamp shifts the
    # boundary by whatever time of day this happened to run.
    return stamp.date() if spec["cutoff_is_date"] else stamp


def export_one(spec, name, args):
    """Export this table's cold rows to a FILE IN THE REPOSITORY. Delete nothing.

    Phase one of two. The prune is a separate call, and between them the
    workflow commits and pushes what this wrote - so by the time anything is
    removed from Postgres the rows are in git, on GitHub, in the clone on
    your laptop the next time you pull.

    That ordering is the whole point. Before this, one process exported,
    uploaded and deleted inside a single job: if the job died between the
    upload and the commit, the rows were gone from the database and the only
    record of where they went died with the runner. Which is exactly what
    happened to the index for six consecutive runs.
    """
    job = f"archive_{name}"
    keep_days, pressure = effective_keep_days(spec, args.keep_days)
    cutoff = cutoff_for(spec, keep_days)

    # 1 - the cache must cover what is about to go
    if spec.get("needs_feature_cache", True):
        try:
            refresh_feature_cache()
        except Exception as e:
            print(f"refresh_feature_cache failed ({e}). Not archiving - the derived "
                  f"rows are what survives the prune.", file=sys.stderr)
            log_run(job, "attention", 0, {"error": str(e)})
            return 1

    # 1b - an earlier export whose prune never ran is finished first
    stranded = finish_stranded_export(spec, name, keep_days)
    if stranded is not None:
        return stranded

    # 1c - THE MIRROR HAS IT FIRST (Hassan, 28 Sep). mirror_to_repo.py runs
    # after the prune, so what it has is what last night's run committed. If
    # that run did not reach the midnight this prune relies on, the rows in
    # between would leave with no mirror copy: nothing is exported or deleted
    # tonight, and the next night, the mirror having caught up, takes both days.
    if spec.get("mirror_first"):
        need = mirror_needs(spec, cutoff)
        have = mirrored_through(spec.get("mirror_table") or spec["table"])
        # A TABLE THE MIRROR HAS NEVER COPIED, WITH NOTHING OLD ENOUGH TO GO.
        # A new dataset's first night (live_capture, 11 Oct): the mirror copies
        # it only after this step, so the manifest cannot have it yet, and no
        # row is old enough to export, so nothing is at risk. An established
        # table whose mirror is behind still stops below.
        if have is None and not rows_older_than(spec, cutoff):
            print(f"{spec['table']} is not in {MIRROR_MANIFEST} yet and has nothing older than "
                  f"{cutoff.isoformat()} - nothing to archive.")
            log_run(job, "ok", 0, {"keep_days": keep_days, "storage": pressure, "mirror_through": None,
                                   "note": "not mirrored yet; nothing older than the cutoff"})
            return 0
        if have is None or have < need:
            print(f"THE MIRROR IS BEHIND: {MIRROR_MANIFEST} has {spec['table']} through "
                  f"{have.isoformat() if have else 'nothing'}, and this prune needs "
                  f"{need.isoformat()}. Nothing exported or deleted for {name}.",
                  file=sys.stderr)
            log_run(job, "attention", 0, {"mirror_through": have.isoformat() if have else None,
                                          "mirror_needed": need.isoformat(),
                                          "keep_days": keep_days, "storage": pressure})
            return 1

    # 1d - MARKS FROZEN BEFORE THE EXPORT (26 Dec). Idempotent, and the rows
    # the view offers do not depend on it: it only leaves the prune less to
    # copy inside its own transaction, which freezes whatever is still due
    # before it deletes. A failure here is logged and the export goes on.
    freeze = None
    if spec.get("freeze_rpc"):
        try:
            freeze = _rpc(spec["freeze_rpc"])
            print(f"{spec['freeze_rpc']}: {freeze}")
        except Exception as e:
            freeze = {"ok": False, "error": str(e)[:300]}
            print(f"  ! {spec['freeze_rpc']} failed ({e}); the export goes on",
                  file=sys.stderr)

    # 2 - export
    print(f"reading {read_source(spec)} older than {cutoff.isoformat()} ...")
    blob, n_rows, lo, hi = export_cold(spec, cutoff)
    if not n_rows:
        print(f"nothing older than {cutoff} - nothing to archive.")
        log_run(job, "ok", 0, {"keep_days": keep_days, "storage": pressure,
                               **({"freeze": freeze} if freeze is not None else {})})
        return 0

    asset_name = archive_asset_name(name, spec, lo, hi, blob)

    # 3 - THE SAME INSTANT, both phases. Letting the database recompute its own
    # cutoff deletes the minutes that passed while this ran - unarchived. The
    # cutoff is carried to the prune in the pending record rather than
    # recomputed there, which matters more now that a commit and a push happen
    # in between.
    prune_args = {
        "p_keep_days": keep_days,
        "p_before": cutoff.isoformat(),
        "p_expected_rows": n_rows,
    }

    # The database must independently agree with the exported row count BEFORE
    # a file claiming that range lands in the repository. This catches silent
    # PostgREST page caps, and it is the check that stopped the resolution
    # archive from turning a 4,540-row export into a 3,853-row delete.
    preflight = _rpc(spec["prune_rpc"], {**prune_args, "p_dry_run": True})
    # A REFUSAL IS NOT A MISMATCH (plan v2 P1.3). On 23 Sep the prune
    # functions refused keep_days below their floors, and this reported it as
    # "ARCHIVE COUNT MISMATCH" with status attention - the one wording that
    # sends a reader looking for lost rows. The database said no, and why.
    if not (preflight or {}).get("ok"):
        reason = (preflight or {}).get("error") or "no reason returned"
        print(f"PRUNE PREFLIGHT REFUSED: {reason}. Nothing written or deleted.",
              file=sys.stderr)
        log_run(job, "error", 0, {"refused": reason, "rows": n_rows, "preflight": preflight,
                                  "keep_days": keep_days, "cutoff": cutoff.isoformat()})
        return 1
    if preflight.get("would_delete") != n_rows:
        print(f"ARCHIVE COUNT MISMATCH: exported {n_rows:,} rows but prune "
              f"preflight returned {preflight}. Nothing written or deleted.",
              file=sys.stderr)
        log_run(job, "attention", n_rows,
                {"rows": n_rows, "preflight": preflight, "cutoff": cutoff.isoformat()})
        return 1

    # 4 - write it into the repository, then READ IT BACK OFF DISK
    path = write_repo_archive(name, asset_name, blob)
    got, ok = verify_repo_archive(path, n_rows)
    rel = os.path.relpath(path, _root())
    if not ok:
        print(f"VERIFY FAILED: wrote {n_rows:,} rows to {rel}, read back {got:,}. "
              f"Nothing will be pruned.", file=sys.stderr)
        log_run(job, "attention", 0, {"file": rel, "rows": n_rows, "read_back": got})
        return 1
    print(f"{n_rows:,} rows -> {rel}  ({len(blob)/1e6:.1f} MB gzipped), verified on disk")

    record_manifest(name, spec, asset_name, n_rows, len(blob), lo, hi, cutoff)

    pending = load_pending()
    pending[name] = {
        "file": rel, "asset": asset_name, "rows": n_rows,
        "cutoff": prune_args["p_before"], "keep_days": keep_days, "storage": pressure,
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    if freeze is not None:
        pending[name]["freeze"] = freeze
    save_pending(pending)
    return 0


def prune_one(spec, name, args):
    """Delete only what is already committed, and only as much of it.

    Phase two. It re-reads the archive file from the working tree - which the
    commit step has by now pushed - and counts the rows in it. That count,
    not the exporter's memory of it, is what the database is told to delete.
    If the file is missing or short, nothing is deleted.
    """
    job = f"archive_{name}"
    entry = load_pending().get(name)
    if not entry:
        print(f"no export pending for {name} - nothing to prune.")
        return 0

    path = os.path.join(_root(), entry["file"])
    got, ok = verify_repo_archive(path, entry["rows"])
    if not ok:
        print(f"REFUSING TO PRUNE {name}: {entry['file']} holds {got:,} rows, "
              f"the export recorded {entry['rows']:,}.", file=sys.stderr)
        log_run(job, "attention", 0,
                {"file": entry["file"], "expected": entry["rows"], "found": got})
        return 1

    committed, why = is_committed(entry["file"])
    if not committed:
        print(f"REFUSING TO PRUNE {name}: {entry['file']} is not committed ({why}). "
              f"The rows would leave the database with no copy in the repository.",
              file=sys.stderr)
        log_run(job, "attention", 0, {"file": entry["file"], "not_committed": why})
        return 1

    # A stranded file resumed by key (resume_stranded_by_key) prunes a set
    # that is not this file's row count: the live rows it holds, or its rows
    # plus a rest file's. Every file it rests on is checked the same way.
    expected = got
    if "prune_rows" in entry:
        held = got
        for other in entry.get("also", []):
            n_other, ok_other = verify_repo_archive(os.path.join(_root(), other["file"]), other["rows"])
            committed_other, why_other = is_committed(other["file"])
            if not (ok_other and committed_other):
                print(f"REFUSING TO PRUNE {name}: {other['file']} holds {n_other:,} rows of "
                      f"{other['rows']:,} ({'committed' if committed_other else why_other}).",
                      file=sys.stderr)
                log_run(job, "attention", 0, {"file": other["file"], "expected": other["rows"],
                                              "found": n_other})
                return 1
            held += n_other
        expected = int(entry["prune_rows"])
        if (held != expected) if entry.get("also") else (expected > held):
            print(f"REFUSING TO PRUNE {name}: the files hold {held:,} rows and the prune "
                  f"would take {expected:,}.", file=sys.stderr)
            log_run(job, "attention", 0, {"file": entry["file"], "held": held, "prune_rows": expected})
            return 1

    cutoff = entry["cutoff"]
    prune_args = {"p_keep_days": entry["keep_days"], "p_before": cutoff,
                  "p_expected_rows": got}
    if "prune_rows" in entry:
        prune_args["p_expected_rows"] = expected
    prune = _rpc(spec["prune_rpc"], {**prune_args, "p_dry_run": False})
    print(f"prune: {prune}")
    if not (prune or {}).get("ok") or prune.get("deleted") != expected:
        print(f"PRUNE REFUSED OR COUNT CHANGED: {prune}", file=sys.stderr)
        log_run(job, "attention", expected,
                {"file": entry["file"], "rows": got, "prune": prune})
        return 1

    reclaim = request_reclaim(spec["table"]) if spec.get("reclaim", True) else {"skipped": spec.get("reclaim_note", "nothing deleted")}
    log_run(job, "ok", expected, {
        "file": entry["file"], "asset": entry["asset"], "rows": got,
        "also": entry.get("also"), "pruned": expected,
        "keep_days": entry["keep_days"], "archived_through": cutoff, "prune": prune,
        "reclaim": reclaim, "resumed": bool(entry.get("resumed")),
    })
    pending = load_pending()
    pending.pop(name, None)
    save_pending(pending)
    return 0


def request_reclaim(table):
    """Record routine maintenance after the committed archive retirement.

    The database returns an autovacuum acknowledgement, not a completed
    compaction. Reusable pages do not prove allocated files have shrunk.
    storage_acceptance measures headroom separately. Never schedule a full
    rewrite from this path: collection and readers must remain available.
    Maintenance failure is recorded without invalidating the durable archive.
    """
    try:
        result = _rpc("request_reclaim", {"p_table": table})
        if isinstance(result, list):
            result = result[0] if result else {}
        print(f"reclaim requested for {table}: {result}")
        return result
    except Exception as e:
        print(f"  ! maintenance receipt unavailable for {table} ({e}); "
              "physical headroom remains unverified", file=sys.stderr)
        return {"ok": False, "error": str(e)[:300]}


def private_git_env():
    """Git credentials for the private archive, or None for the source checkout.

    A private root's origin needs the archive token to fetch. Without it the
    fetch fails and is_committed refuses, which is the safe answer, but it
    would refuse every private prune. The token goes in a header through the
    same environment the private exporters use, never into the remote URL.
    """
    if not os.environ.get("AD4_PRIVATE_ARCHIVE_ROOT"):
        return None
    from private_archive_bootstrap import DESTINATION
    from private_archive_snapshot import git_environment
    return git_environment(DESTINATION, os.environ.get("AD4_PRIVATE_ARCHIVE_TOKEN", ""))


def is_committed(rel_path, branch=None, root=None):
    """Is this exact file on the REMOTE branch, as of a fresh fetch?

    The prune asks git rather than trusting the phase order, because a commit
    step that silently did nothing - a push that failed, a path that was not
    added - looks exactly like a successful one from here.

    LOCAL HEAD IS NOT THE ARCHIVE (plan v2 P1.5). This used to check HEAD, and
    the workflow's push loop could run out after four failures and still exit
    0 (its last command was a `git pull --rebase` that succeeded). The file
    was then "in HEAD" - on a runner about to be thrown away - and the rows
    would have been deleted with no copy anywhere. Now the blob on
    origin/<branch>, fetched here, must be byte-identical to the file read
    back from disk. FETCH_HEAD rather than origin/<branch>, because a shallow
    CI checkout need not have a remote-tracking ref for the branch.
    """
    import subprocess
    root = root or _root()
    env = private_git_env()
    if env is not None:
        branch = branch or os.environ.get("AD4_PRIVATE_ARCHIVE_BRANCH") or "main"
    branch = branch or os.environ.get("GITHUB_REF_NAME") or "main"
    try:
        f = subprocess.run(["git", "fetch", "--quiet", "origin", branch],
                           cwd=root, capture_output=True, text=True, env=env)
        if f.returncode != 0:
            return False, f"git fetch origin {branch} failed: {f.stderr.strip()[:200]}"
        remote = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"FETCH_HEAD:{rel_path}"],
                                cwd=root, capture_output=True, text=True)
        if remote.returncode != 0:
            return False, f"not on origin/{branch}"
        local = subprocess.run(["git", "hash-object", "--", rel_path],
                               cwd=root, capture_output=True, text=True)
        if local.returncode != 0:
            return False, "cannot hash the local file"
        if local.stdout.strip() != remote.stdout.strip():
            return False, f"differs from origin/{branch}"
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"git unavailable: {e}"
    return True, f"on origin/{branch}"


def run_one(spec, name, args):
    """Export and prune in one call - the local and manual path.

    The workflow does NOT use this: it runs --export-only, commits and pushes
    the files, then runs --prune-only, so a failure between the two leaves the
    rows in the database rather than in neither place.
    """
    rc = export_one(spec, name, args)
    if rc or not args.commit:
        if not args.commit:
            print("\n--dry-run: exported to the repository, nothing deleted.")
        return rc
    return prune_one(spec, name, args)


MANIFEST = os.path.join("web", "public", "archive", "index.json")


def record_manifest(name, spec, asset_name, rows, gzip_bytes, lo, hi, cutoff):
    """Append this archive to the repo's public index, newest range last.

    NO TOKEN TO READ IT. The index carries what a page needs to decide
    whether to offer the archive at all - dataset, range, row count, size -
    and the asset NAME rather than a signed URL, because a URL would expire
    and a private repo's asset needs the server to fetch it anyway. The rows
    come from /api/archive, which holds the token.

    Re-archiving the same range replaces its entry rather than adding a
    second: the asset is overwritten in the Release too, so two entries would
    describe one file.
    """
    path = os.path.join(_root(), MANIFEST)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, encoding="utf-8") as fh:
            index = json.load(fh)
    except (OSError, ValueError):
        index = {"datasets": {}}
    index.setdefault("datasets", {})

    entry = {
        "asset": asset_name,
        "rows": rows,
        "gzip_bytes": gzip_bytes,
        "from": str(lo)[:10],
        "to": str(hi)[:10],
        "archived_through": cutoff.isoformat(),
        "archived_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    ds = index["datasets"].setdefault(name, {"table": spec["table"],
                                             "release_tag": spec["tag"],
                                             "assets": []})
    ds["table"] = spec["table"]
    ds["release_tag"] = spec["tag"]
    ds["assets"] = [a for a in ds.get("assets", []) if a.get("asset") != asset_name]
    ds["assets"].append(entry)
    ds["assets"].sort(key=lambda a: a.get("from", ""))
    ds["rows_archived"] = sum(a.get("rows", 0) for a in ds["assets"])

    index["updated_at"] = entry["archived_at"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(index, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(f"manifest: {MANIFEST} now lists {len(ds['assets'])} "
          f"{name} asset(s), {ds['rows_archived']:,} rows archived")


if __name__ == "__main__":
    sys.exit(main())
