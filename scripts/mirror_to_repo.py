"""
Mirror the proprietary record into the repository, every night (plan v2.1 P1.7).

THE ARCHIVE EXPORTS ONLY WHAT IT IS ABOUT TO PRUNE. Everything the platform
produces and never prunes lived in Postgres alone - measured 23 Sep, 7-day
averages:

    band_probabilities      +6,766 rows a day   every price the engine made
    fact_forecast_outcome     +955              every forecast, scored
    fact_band_outcome         +831              every bucket, settled
    fact_signal_outcome       +517              every signal, settled
    derived_*, model_versions, signals, markets, bands, cities, ...

research_captures held JSON copies of six of those, and only since 12 Sep.
That is the proprietary record, and it had no second copy.

THIS DELETES NOTHING. It writes gzipped CSVs into data/mirror/<table>/ and a
manifest, data/mirror/manifest.json, which the workflow commits. Three kinds
of table, one rule each:

  append    rows are inserted, not rewritten, and carry an insert time
            (a `now()` / `clock_timestamp()` default). Each run exports the
            rows whose insert time falls in [previous cutoff, this cutoff),
            the cutoff being this UTC midnight, so a day is exported once it
            has ended and never twice.

  closed    rows are rewritten for a trailing window (databank.py rebuilds
            the last 7 days of fact_*), so a row is exported only once its
            date is CLOSED_AFTER_DAYS old - after the last rewrite it can get.

  snapshot  small tables whose rows change in place (cities, settings,
            the derived_* tables a refit replaces, the paper desk). The whole
            table, sorted by its key; a new file only when the content hash
            differs from the last one.

What this cannot see, stated rather than hidden: an UPDATE to an append row
after its day was mirrored, or to a closed row after its window closed. For
the six research tables those updates are in research_captures, which the
archive exports; for the rest, the mirror holds the row as it was.

KEYSET PAGING ON THE PRIMARY KEY, never OFFSET - the reason is in
archive_observations.export_cold: OFFSET over a non-unique order skips rows
silently. Composite keys page with a PostgREST tuple comparison.

VERIFIED BEFORE IT IS RECORDED: each file is read back off disk and must
parse to the rows exported, and PostgREST's exact count over the same filter
must agree - which is what proves the paging skipped nothing.

  python scripts/mirror_to_repo.py              # every table
  python scripts/mirror_to_repo.py --table cities --dry-run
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
import tempfile

import requests

from archive_files import publish_immutable

from common import rest, log_run, _cfg, _headers
from archive_observations import _cell, count_rows

PAGE = 5000
CLOSED_AFTER_DAYS = 9          # databank.py rewrites --days 7; two days' margin
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIRROR = os.path.join(ROOT, "data", "mirror")
MANIFEST = os.path.join(MIRROR, "manifest.json")

# Keys of `settings` that never leave the database: webhook URLs carry
# secrets, operators are identities. Everything else in settings is a tuning
# value the platform's history needs.
SETTINGS_WITHHELD = ("n8n_webhooks", "operators")


def append(time, *pk):
    return {"kind": "append", "time": time, "pk": list(pk)}


def closed(date, *pk, via=None, source=None, after_days=None):
    """`source`: a view to read instead of the table. `after_days`: how old the
    date must be before the rows are final (default CLOSED_AFTER_DAYS)."""
    return {"kind": "closed", "date": date, "pk": list(pk), "via": via,
            "source": source, "after_days": after_days}


def snapshot(*pk, where=None):
    return {"kind": "snapshot", "pk": list(pk), "where": where}


TABLES = {
    "market_rule_receipts": append("received_at", "receipt_id"),
    # --- what the engine decided --------------------------------------------
    "band_probabilities":            append("computed_at", "prob_id"),
    "prediction_checkpoints":        append("decided_at", "checkpoint_id"),
    # every call with its ladder and book (13 Dec); banked calls leave it
    # through the archive from 23 Dec (sql/ad4_call_record_history.sql), and
    # prune_call_record refuses a call decided since yesterday's UTC midnight
    "checkpoint_call_record":        append("decided_at", "checkpoint_id"),
    # the newest ladder the tick priced per city-day (plan v2.3 P4.9); a row
    # is rewritten while its day is open, so it is copied once the day closes
    "current_ladders":               closed("target_date", "city_key", "target_date"),
    # S10 in shadow (plan v2 P7.4): the model's calls beside the engine's, and
    # the day-before inputs they were made from
    "s10_shadow_checkpoints":        append("decided_at", "checkpoint_id"),
    "variant_shadow_checkpoints":    append("decided_at", "shadow_id"),
    # P2.2: every move of a predictor version, with its evidence (append-only)
    "model_registry":                append("decided_at", "event_id"),
    "s10_day1_inputs":               append("fetched_at", "city_key", "local_date"),
    "signals":                       append("fired_at", "signal_id"),
    "model_versions":                append("created_at", "version_id"),
    "strategy_config_history":       append("changed_at", "history_id"),
    "strategy_state_history":        append("changed_at", "history_id"),   # plan v2 P5.2
    "strategy_conflicts":            append("detected_at", "conflict_id"),
    "anomalies":                     append("detected_at", "anomaly_id"),
    # --- what it learned ----------------------------------------------------
    "derived_forecast_skill":        append("computed_at", "city_key", "computed_at", "lead_days"),
    "derived_forecast_skill_model":  append("computed_at", "city_key", "model", "computed_at", "lead_days"),
    "derived_capacity":              append("computed_at", "city_key", "computed_at", "hour_utc"),
    "derived_city_correlation":      append("computed_at", "city_a", "city_b", "computed_at"),
    "derived_market_peak":           append("computed_at", "city_key", "computed_at"),
    "derived_weather_peak":          append("computed_at", "city_key", "month", "computed_at"),
    "derived_model_forecast":        append("predicted_at", "city_key", "for_date", "run_at"),
    "derived_forecast_postprocess":  snapshot("city_key", "lead_days"),
    "derived_trajectory":            snapshot("city_key", "local_hour"),
    "derived_climb_profile":         snapshot("city_key", "local_hour"),
    "derived_calibration_adjustment": snapshot("city_key"),
    "derived_model_promotion":       snapshot("city_key", "lead_days", "target"),
    "derived_weather_model":         snapshot("city_key", "target"),
    "derived_city_climate":          snapshot("city_key"),
    "derived_hit_recipe":            snapshot("city_key", "checkpoint", "lane"),
    "derived_hit_tournament":        snapshot("city_key", "checkpoint", "lane", "recipe"),
    "derived_hit_summary":           snapshot("unit", "checkpoint", "lane"),
    # plan v2.2 P3.9: each model's station bias and the corrected combination
    "derived_station_correction":    snapshot("city_key", "source", "lead_days"),
    "derived_corrected_forecast":    snapshot("city_key", "for_date"),
    "derived_station_width":         snapshot("city_key", "lead_days"),
    # 13 Oct: why each settled city-day hit or missed; day_review.py rewrites
    # the last three settled dates each night, so a date is final well inside
    # the mirror's closed rule
    "derived_day_review":            closed("target_date", "city_key", "target_date"),
    "derived_mos_coefficients":      snapshot("city_key", "lead_days"),
    "derived_mos_forecast":          snapshot("city_key", "for_date"),
    # --- what happened: inputs and settled outcomes -------------------------
    "weather_observations":          append("observed_at", "obs_id"),
    # WP4 (11 Oct): the focus stations' reports with our first receipt, and
    # every poll asked (a poll is final minutes after it is asked)
    "focus_obs_reports":             append("first_seen_at", "report_id"),
    "focus_obs_polls":               append("asked_at", "request_id"),
    "focus_obs_stations":            snapshot("icao"),
    # WP3 (11 Oct): every live input the tick had, as it arrived; kept two
    # days in Postgres, the older rows in data/archive/live_capture
    "live_capture":                  append("captured_at", "capture_id"),
    "shared_weather_calls":          append("frozen_at", "call_id"),
    "shared_weather_scores":         append("scored_at", "call_id"),
    "weather_forecasts":             append("observed_at", "forecast_id"),
    "weather_forecast_models":       append("observed_at", "city_key", "model", "run_at", "for_date"),
    "weather_forecast_features":     append("captured_at", "city_key", "for_date", "run_at"),
    "weather_resolution_evidence":   append("captured_at", "evidence_id"),
    "weather_resolution_attempts":   append("captured_at", "attempt_id"),
    "weather_events":                append("detected_at", "event_id"),
    "trades_observed":               append("ingested_at", "trade_id"),
    "fact_band_outcome":             closed("for_date", "band_id"),
    # plan v2 P4.4: which early outcomes the learners read, and which bands are out
    "fact_band_outcome_venue_rebuilt": append("rebuilt_at", "band_id"),
    "fact_band_outcome_exclusions":  append("recorded_at", "band_id"),
    "fact_checkpoint_outcome":       append("banked_at", "checkpoint_id"),
    "fact_checkpoint_outcome_market_fix": append("corrected_at", "checkpoint_id"),
    "fact_station_width_score":      append("scored_at", "market_id"),
    # plan v2 P5.8: what the nightly loop learned, one immutable row per version
    "strategy_params":               append("fitted_at", "param_id"),
    "resolution_verdicts":           append("recorded_at", "condition_id", "token_yes", "token_no", "captured_at"),
    "fact_forecast_outcome":         closed("for_date", "city_key", "for_date", "model", "lead_days"),
    "fact_signal_outcome":           closed("for_date", "signal_id"),
    "derived_city_day_features":     closed("obs_date", "city_key", "obs_date"),
    # plan v2 P1.6 phase 2, step 6: what the trajectory evidence and the hit
    # tournament read once the weather tables no longer hold the day. Both are
    # rewritten while the day is held whole, so they are copied once it is
    # past the weather tables' keep (60 days today; step 5 lowers it to about
    # 30), and rows that change after that are re-copied by no one - noted.
    "derived_city_day_hours":        closed("obs_date", "city_key", "obs_date", after_days=40),
    # Fresh Supabase (8 Oct): when each whole day peaked, what the peak hour
    # reads once the readings no longer hold the day. Written like the hours.
    "derived_city_day_peak":         closed("obs_date", "city_key", "obs_date", after_days=40),
    # 9 days, the default, from 29 Dec: the weather tables keep 3 days, and
    # nothing rewrites a day they no longer hold.
    "derived_hit_forecasts":         closed("for_date", "city_key", "for_date", "lane", "model",
                                            "known_at"),
    # step 5, the same way: each station's day per source (v_station_day_max)
    # and the forecast standing at each lead (both convergence views).
    "derived_station_day_sources":   closed("obs_date", "city_key", "obs_date", "source", after_days=40),
    "derived_forecast_latest":       closed("for_date", "city_key", "for_date", "model", "lead_days"),
    # phase 3, step 3.1: each band's YES edge at its eve and pre-day cutoffs,
    # which v_hit_ladders and v_city_hit_history read once edges keeps two
    # days. A mark is written once and never rewritten, so it is copied the
    # night after it is frozen.
    "derived_edge_marks":            append("frozen_at", "band_id", "mark"),
    # 26 Dec: each banked band's pre-day, eve and priced prices, and each
    # city-day's published centre and width, which the whole-history readers
    # take once band_probabilities' rows of the band have gone to the archive
    # (sql/ad4_band_price_marks.sql). Written once, never rewritten, so copied
    # the night after they are frozen.
    "derived_band_price_marks":      append("frozen_at", "band_id"),
    "derived_city_day_price":        append("frozen_at", "city_key", "for_date"),
    "derived_band_day_volume":       closed("trade_date", "band_id", "trade_date"),
    "derived_city_day_volume":       closed("trade_date", "city_key", "trade_date"),
    "markets":                       closed("resolution_date", "market_id"),
    "bands":                         closed("resolution_date", "band_id", via="markets"),
    # ONLY WHAT THE ARCHIVE NEVER TAKES. The archive commits every book
    # snapshot and edge it prunes; these views are the exact complement, the
    # rows Postgres keeps (23 Sep: 83,334 + 131,160 = 214,494 books,
    # 17,730 + 134,570 = 152,300 edges, no overlap). Together the repo holds
    # every row of both tables. Books wait 16 days - past the edges'
    # prune, which un-cites a snapshot and hands it to the archive.
    # Since 21 Dec (sql/ad4_books_prices_edges_history.sql) the complement is
    # of v_prunable_books / v_prunable_edges, which also take a band-day's
    # closing book and a banked band's last pricing. A row the mirror copied
    # while it was still kept (an edge cites the book, the databank has not
    # banked the band) can later reach the archive too, so a reader that
    # joins both dedupes (books on snapshot_id, edges on band, side and
    # computed_at: the edges archive carries no edge_id). No window here needs to
    # shrink: the archive export, in the same private repository, holds every
    # row before the prune deletes it, and the raw-book mirror
    # (book_snapshots_full) holds every book from the night after it is taken.
    "book_snapshots":                closed("mirror_resolution_date", "snapshot_id",
                                            source="v_mirror_book_kept", after_days=16),
    "edges":                         closed("mirror_resolution_date", "edge_id",
                                            source="v_mirror_edge_latest"),
    # --- the integrity trail ------------------------------------------------
    "proprietary_data_corrections":  append("recorded_at", "correction_id"),
    "proprietary_data_quality_flags": append("detected_at", "flag_id"),
    "proprietary_data_manifests":    append("captured_at", "manifest_id"),
    "city_metadata_evidence":        append("recorded_at", "evidence_id"),
    "ingest_log":                    append("logged_at", "log_id"),
    # --- reference and configuration ----------------------------------------
    "cities":                        snapshot("city_key"),
    "settings":                      snapshot("key", where=("key", "not.in.(%s)" % ",".join(SETTINGS_WITHHELD))),
    "strategies":                    snapshot("strategy_id"),
    "cost_params":                   snapshot("version_id"),
    "synthesis_thresholds":          snapshot("kind"),
    "anomaly_rules":                 snapshot("rule_id"),
    "data_freshness_spec":           snapshot("table_name"),
    "deployments":                   snapshot("deployment_id"),
    # --- the paper desk and the backtests -----------------------------------
    "paper_accounts":                snapshot("account_id"),
    "day_max_day_ahead_calls":        append("frozen_at", "call_id"),
    "day_max_prediction_entries":    append("created_at", "city_key", "target_date"),
    "strategy_state":                snapshot("strategy_id"),              # plan v2 P5.2
    "paper_trade_plans":             snapshot("plan_id"),
    "paper_orders":                  snapshot("order_id"),
    "paper_positions":               snapshot("account_id", "band_id", "side"),
    "paper_position_settlements":    snapshot("account_id", "band_id", "side"),
    "paper_activity":                snapshot("event_id"),
    "paper_trades":                  snapshot("trade_id"),
    "paper_book_evidence":           append("captured_at", "snapshot_id"),
    "decisions":                     append("decided_at", "decision_id"),  # plan v2 P5.11
    "ledger":                        append("recorded_at", "entry_id"),
    "backtest_runs":                 snapshot("run_id"),
    "backtest_results":              snapshot("result_id"),
    "backtest_trades":               snapshot("bt_trade_id"),
    # --- FreezeLedger and PolyTherm fitted weather (19 Dec) ------------------
    # Append-only, service-only, never pruned. Mirrored from the PR that wired
    # their runners into the tick, after the migrations were applied.
    "freeze_ledger_decisions":       append("decided_at", "decision_id"),
    "freeze_ledger_entries":         append("entered_at", "entry_id"),
    "freeze_ledger_settlements":     append("settled_at", "entry_id"),
    "freeze_ledger_reports":         append("built_at", "report_id"),
    "freeze_ledger_night_picks":     append("picked_at", "pick_id"),
    "freeze_ledger_night_settlements": append("settled_at", "pick_id"),
    "pick_replacements":             append("picked_at", "pick_id"),
    "pick_replacement_settlements":  append("settled_at", "pick_id"),
    "one_method_fits":               append("fitted_at", "fit_id"),
    "one_method_picks":              append("picked_at", "pick_id"),
    "one_method_settlements":        append("settled_at", "pick_id"),
    "ptw_inputs":                    append("recorded_at", "input_id"),
    "ptw_fits":                      append("recorded_at", "fit_id"),
    "ptw_forecasts":                 append("frozen_at", "forecast_id"),
    "ptw_scores":                    append("scored_at", "forecast_id"),
    # --- All-City NO price filter (20 Dec) ----------------------------------
    # Append-only, service-only, never pruned; mirrored like FreezeLedger's.
    "all_city_no_decisions":         append("decided_at", "decision_id"),
    "all_city_no_settlements":       append("recorded_at", "settlement_id"),
    "all_city_no_cards":             append("written_at", "card_id"),
    "all_city_no_picks":             append("recorded_at", "pick_id"),
    "all_city_no_pick_settlements":  append("recorded_at", "settlement_id"),
}

# Every public table the mirror does NOT copy, and why. A table in neither
# TABLES nor here fails tests/test_every_table_has_a_home.py.
NOT_MIRRORED = {
    "fact_forecast_outcome_compact": "The table fact_forecast_outcome_packs replaced on 1 Jan: now a view over it, with the same rows.",
    "fact_forecast_outcome_packs": "The columns the whole-history readers read (city, date, model, lead, forecast, observed, captured_at) of each fact_forecast_outcome row the archive removed (26 Dec; packed one row per date on 1 Jan), written by prune_forecast_outcomes in the same transaction; rebuildable from the archive's forecast_outcomes files, which carry every column, and the mirror's copy of fact_forecast_outcome, which holds every row 9 days after its date. Append-only, never pruned.",
    "derived_forecast_latest_days": "Every (city, day) derived_forecast_latest has held, for backtest_readiness once the archive moves the frozen forecasts out; rebuildable from the mirror's copy of derived_forecast_latest and the archive's forecast_latest files. Never pruned.",
    "checkpoint_call_summary": "Every prediction_checkpoints call without its ladder and book (23 Dec), written only by the copy trigger beside checkpoint_call_record; rebuildable from the mirror's copies of prediction_checkpoints and checkpoint_call_record, which carry every column it holds. Append-only, never pruned.",
    "archived_payload_parts": "The sha256s and length (and the keys, for a signals payload) of each ingest_log.detail, signals.payload, model_versions.config, derived_mos_forecast calibration or inputs, or derived_day_review calls, afternoon, models or surprises the archive stripped (26 Dec), written by the five payload prunes in the same transaction; rebuildable from the archive's job_log_details, signal_payloads, model_configs, mos_payloads and day_review_payloads files, which carry each part's text and both sha256s, and the mirror's copies of those tables, which hold every row as it was before. Append-only; leaves only through the archive (dataset payload_receipts).",
    "archived_guarded_payload_parts": "The keys (or none, for a whole column), sha256s and length of each paper_activity, paper_resolution_evidence or s10_day1_inputs jsonb part the archive stripped (26 Dec), written by prune_paper_activity_payloads, prune_resolution_payloads and prune_s10_inputs_payloads in the same transaction; rebuildable from the archive's paper_activity_payloads, resolution_payloads and s10_inputs_payloads files, which carry each part's text and both sha256s. Append-only; leaves only through the archive (dataset guarded_payload_receipts).",
    "archived_more_payload_parts": "The keys (or none, for a whole column), date, sha256s and length of each weather_resolution_evidence.raw_payload or prediction_checkpoints.predictive_context part the archive stripped (27 Dec), written by prune_evidence_raw_payloads and prune_checkpoint_context_payloads in the same transaction; rebuildable from the archive's evidence_raw_payloads and checkpoint_context_payloads files, which carry each part's text and both sha256s, and the mirror's copies of both tables, which hold every row as it was before. Append-only; leaves only through the archive (dataset more_payload_receipts).",
    "paper_ledger_payloads_archived": "The keys, sha256s and length of each paper_orders or paper_trade_plans payload part the archive stripped (26 Dec), written by prune_paper_order_payloads and prune_paper_plan_payloads in the same transaction; rebuildable from the archive's paper_order_payloads and paper_plan_payloads files, which carry each part's text and both sha256s, and the mirror's snapshots of paper_orders and paper_trade_plans, which hold every row as it was before. Append-only; leaves only through the archive (dataset more_payload_receipts).",
    "market_rules_archived": "The sha256 and length of each markets.rules_text the archive cleared (25 Dec), written by prune_market_rules in the same transaction; rebuildable from the archive's market_rules files, which carry the text and its sha256, and the mirror's copy of markets, which holds every market's text as it was 9 days after its date. Append-only, never pruned.",
    "checkpoint_call_market_top":"The favourite's quote of each checkpoint_call_record row the archive removed (23 Dec), written by its prune for v_checkpoint_calls; rebuildable from the archive's call_record files and v_checkpoint_outcome. Append-only, never pruned.",
    "checkpoint_call_market_top_packs":"The same quotes as equal arrays, one row a date and prune (2 Jan, sql/ad4_market_top_packed.sql); rebuildable from the archive's call_record files and v_checkpoint_outcome. Append-only, never pruned.",
    "arbdesk_private.private_evaluation_preservation": "Private control receipts derived from verified committed evaluation snapshots; retained without pruning and never in public mirrors. Rebuild by registering a fully restored private bundle; not a retirement authorization.",
    "arbdesk_private.private_original_side_sealed_parts": "Private registry of sealed original-side archive parts (hash, week, per-table row counts and digests), verified against live rows at registration. Append-only, service-only, no pruning; never in public mirrors and not a retirement authorization.",
    "arbdesk_private.private_original_side_sealed_calls": "Private membership of each original-side call in exactly one sealed part. Append-only, service-only, no pruning; never in public mirrors and not a retirement authorization.",
    "arbdesk_private.private_original_side_source_parts": "Private registry of original-side source parts (hash, week, call count, digest): first calls never registered, frozen to the private archive before the checkpoint prune, verified against a live recompute at registration. Append-only, service-only, no pruning; never in public mirrors.",
    "arbdesk_private.private_original_side_source_calls": "Private membership of each never-registered first call in exactly one source part, readable or with the projection's error. Append-only, service-only, no pruning; never in public mirrors.",
    "arbdesk_private.private_original_side_retired_parts": "Private record of each sealed part whose observation-only calls left the live original-side tables (hash, commit, counts deleted, kept calls' digests, retired evaluation ids). Append-only, service-only, no pruning; never in public mirrors.",
    "arbdesk_private.private_original_side_archived_texts": "Key and hash of each private rule text or ladder the private archive alone holds. Append-only, service-only, no pruning; never in the public mirror.",
    "arbdesk_private.private_original_side_retired_calls": "Private list of each call removed from the live original-side tables with its sealed part and market. Append-only, service-only, no pruning; never in public mirrors.",
    "arbdesk_private.private_original_side_late_events": "Private: each settlement attempt recorded about a call after its part was sealed, whole, moved here when the part retired. Append-only, service-only, no pruning; never in public mirrors.",
    "arbdesk_private.page_cache_refresh_state": "Rebuildable cache invalidation state; no original research or financial facts.",
    "arbdesk_private.clock_startup_checks": "Bounded private operational receipts; no credentials or API bodies; retained without pruning.",
    "arbdesk_private.original_side_resolution_receipts": "Private authoritative side payout packets, shared by exact call links. Included in the service-only private archive; never public mirrors or assets; no pruning.",
    "arbdesk_private.original_side_rule_receipts": "Private normalized rule receipts. Service-only private archive; no public mirror or pruning.",
    "arbdesk_private.original_side_ladder_receipts": "Private normalized original ladders. Service-only private archive; no public mirror or pruning.",
    "arbdesk_private.original_side_owners": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_sessions": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_calls": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_books": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_quotes": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_evaluations": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_policies": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_policy_events": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_accounts": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_allocation_plans": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_allocations": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_decisions": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_orders": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_execution_events": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_settlements": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_ledger": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.original_side_stage_events": "Private original-bucket paper evidence or owner access record. Never mirrored to public source/assets; retained without pruning and included in the service-only private archive (sessions are reissued).",
    "arbdesk_private.current_forecast_artifacts": "Private immutable fitted current-weather weights and original model history, retained without pruning and never exported to public GitHub assets or mirror.",
    "arbdesk_private.predictive_product_releases": "Private append-only release proofs and fitted payloads; retained without pruning and never copied to the public source mirror.",
    "arbdesk_private.predictive_product_trials": "Private immutable original trial registrations and verdict snapshots, retained without pruning; never exported into the public source mirror.",
    "temperature_calls": "Private temperature research packets and freezes. Leave only through the private archive (temperature_calls dataset), never the public source mirror.",
    "temperature_scores": "Private matched experiment outcomes; archived inside their call's row by the temperature_calls dataset.",
    "arbdesk_private.temperature_models": "Private fixed artifacts, registration and protocol; retained without pruning and backed up in private research bundles.",
    "arbdesk_private.temperature_fits": "Private unregistered candidate coefficients; retained without pruning and never exported to the public repository.",
    "arbdesk_private.temperature_status": "Rebuildable latest research capture heartbeat, distinct from immutable original calls.",
    "arbdesk_private.temperature_learning_status": "Rebuildable eligibility and fitting receipt; no original weather or fitted coefficients in this projection.",
    "arbdesk_private.shared_weather_models": "Private fitted artifact and fixed registration; backed up with private research evidence, never exported to the public repository.",
    "arbdesk_private.shared_weather_status": "Rebuildable latest-run health receipt; original candidate calls and settled scores are mirrored independently.",
    "derived_wx_city_calibration": "Current city/phase and early-correction working state; nightly versions and input digests are committed under data/eval/wxpredict/city_calibration; used parameters are frozen on each checkpoint.",
    "derived_city_prediction_validation": "Rebuildable summary of mirrored immutable calls, outcomes and day reviews; no unique research content.",
    "research_captures": "JSON copies of six mirrored tables; the archive exports it at 2 days",
    "paper_resolution_evidence": "archived at 1 day once its verdict is in resolution_verdicts and no settlement cites it; a proof a settlement cites keeps its row, and from 26 Dec its gamma and clob leave through the archive's resolution_payloads files (with their sha256) once nothing on its band is open",
    "resolution_verdict_tallies": "The capture times of the venue verdicts that left resolution_verdicts through the archive (20 Dec), counted per verdict triple and winner; rebuildable from the mirror's copy of resolution_verdicts and the archive's verdicts files, which hold every row it counts. Never pruned.",
    "live_weather": "one row per city, overwritten every run; its readings are weather_observations",
    "book_ladder_cache": "a cache of book_snapshots, rebuilt by trigger",
    "archive_daily_city_presence": "rebuildable from data/archive; the prune's own coverage proof. From 24 Dec rows older than 91 days leave through the archive's city_presence files, which are its copy (sql/ad4_forecast_history_3.sql)",
    "archive_city_presence_pruned": "per dataset and city, every day whose archive_daily_city_presence row the archive removed and their number, written by its prune for v_archive_by_city (24 Dec); rebuildable from the archive's city_presence files, which hold every row it counts. Never pruned",
    "archive_daily_rollup": "rebuildable from data/archive",
    "derived_model_forecast_scored": "five columns of each derived_model_forecast row the archive removed, written by its prune for the forward-skill view; the whole rows are in data/archive/model_predictions and the mirror's derived_model_forecast. Days 14 old with an outcome are folded into derived_model_skill_totals",
    "derived_model_skill_totals":    "count and error sums per city and lead of the folded scored rows; rebuilt from the archive's model_predictions rows",
    "focus_sets": "seeded from the repository by its migration (data/eval/focus/, docs/FOCUS_PREREG.md); the repo is the source",
    "city_status_rules": "seeded from the repository by its migration (data/eval/focus/status_conditions_*.json); the repo is the source",
    "focus_set_universes": "seeded from the repository by its migration (the focus study JSON's universe); the repo is the source",
    "archive_city_rollup": "rebuildable from data/archive",
    "desk_members": "auth user ids; no research content",
    "ad4_view_restore": "copies of view DDL whose source is sql/",
    "clock_schedule": "configuration seeded from its migration (20260926130000), which is its source",
    "market_confirmation_attempts": "the confirmation queue's working state, rewritten in place at "
                                    "each attempt (plan v2.2 P4.7); the proofs it produces are "
                                    "mirrored as resolution_verdicts and fact_band_outcome",
    "clock_expected_jobs": "configuration seeded from its migration (20260930001000), which is its source",
    "job_sla": "configuration seeded from its migration (20261009200000), which is its source",
    "regimes": "empty (0 rows, 23 Sep); P1.6 may drop it",
    "ensemble_forecasts": "empty (0 rows, 23 Sep); P1.6 may drop it",
    "book_capture_attempts": "empty (0 rows, 23 Sep); P1.6 may drop it",
}


# --- reading ---------------------------------------------------------------

def _quote(v):
    s = str(v)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def after_filter(pk, last):
    """PostgREST filter for (pk...) > (last...), as an `or` tree."""
    if len(pk) == 1:
        return (pk[0], f"gt.{last[0]}")
    terms = []
    for i, col in enumerate(pk):
        eqs = [f"{c}.eq.{_quote(last[j])}" for j, c in enumerate(pk[:i])]
        gt = f"{col}.gt.{_quote(last[i])}"
        terms.append(f"and({','.join(eqs + [gt])})" if eqs else gt)
    return ("or", f"({','.join(terms)})")


def exact_count(table, filters):
    r = requests.head(f"{_cfg()['url']}/rest/v1/{table}",
                      headers={**_headers(), "Prefer": "count=exact"},
                      params=filters + [("limit", "1")], timeout=120)
    r.raise_for_status()
    return int(r.headers["Content-Range"].split("/")[-1])


def pk_list(spec):
    # a composite key may name the time column too; keep the order, drop repeats
    seen, out = set(), []
    for c in spec["pk"]:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def read_rows(table, spec, filters):
    """Every row matching `filters`, in primary-key order, keyset-paged."""
    pk = pk_list(spec)
    table = spec.get("source") or table
    select = spec.get("select") or "*"
    if spec.get("via"):
        select += f",{spec['via']}!inner({spec['date']})"
    rows, last = [], None
    while True:
        params = [("select", select)] + list(filters)
        if last is not None:
            params.append(after_filter(pk, last))
        params += [("order", ",".join(f"{c}.asc" for c in pk)), ("limit", str(PAGE))]
        page = rest(table, params)
        if not page:
            return rows
        nxt = [page[-1][c] for c in pk]
        if nxt == last:
            raise RuntimeError(f"{table}: paging made no progress at {last}")
        last = nxt
        if spec.get("via"):
            for r in page:
                r.pop(spec["via"], None)
        rows.extend(page)


# --- writing ---------------------------------------------------------------

def to_csv(rows):
    cols = list(dict.fromkeys(k for row in rows for k in row))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: _cell(v) for k, v in r.items()})
    return buf.getvalue()


def write_file(table, name, text):
    path = os.path.join(MIRROR, table, name)
    blob = gzip.compress(text.encode(), 9, mtime=0)   # same rows, same bytes
    publish_immutable(path, blob)
    return path, blob


def read_back(path, expect):
    with open(path, "rb") as fh:
        got = count_rows(fh.read())
    if got != expect:
        raise RuntimeError(f"{path}: wrote {expect} rows, read back {got}")


def load_manifest():
    if os.path.exists(MANIFEST):
        with open(MANIFEST) as fh:
            return json.load(fh)
    return {"schema": 1, "tables": {}}


def save_manifest(m):
    m["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    os.makedirs(MIRROR, exist_ok=True)
    fd, staged = tempfile.mkstemp(prefix=".mirror-", dir=MIRROR)
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(m, fh, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(staged, MANIFEST)
    finally:
        if os.path.exists(staged):
            os.unlink(staged)


# --- one table ---------------------------------------------------------------

def window(spec, state, today):
    """(filters, lower, upper, label) for this run, or None if nothing is due."""
    if spec["kind"] == "append":
        col = spec["time"]
        upper = dt.datetime.combine(today, dt.time(), dt.timezone.utc).isoformat()
        lower = state.get("through")
        if lower is not None and lower >= upper:
            return None
        f = [(col, f"lt.{upper}")]
        if lower is not None:
            f.append((col, f"gte.{lower}"))
        return f, lower, upper
    col = spec["date"]
    if spec.get("via"):
        col = f"{spec['via']}.{col}"
    upper = (today - dt.timedelta(days=spec.get("after_days") or CLOSED_AFTER_DAYS)).isoformat()
    lower = state.get("through")
    if lower is not None and lower >= upper:
        return None
    f = [(col, f"lte.{upper}")]
    if lower is not None:
        f.append((col, f"gt.{lower}"))
    return f, lower, upper


def mirror_one(table, spec, manifest, today, dry_run):
    state = manifest["tables"].setdefault(table, {"kind": spec["kind"], "files": []})
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")

    if spec["kind"] == "snapshot":
        filters = [spec["where"]] if spec.get("where") else []
        rows = read_rows(table, spec, filters)
        if not rows:
            return 0, "empty"
        text = to_csv(rows)
        digest = hashlib.sha256(text.encode()).hexdigest()
        if digest == state.get("content_sha256"):
            return 0, "unchanged"
        n = exact_count(table, filters)
        if n != len(rows):
            raise RuntimeError(f"{table}: read {len(rows)} rows, the table has {n}")
        if dry_run:
            return len(rows), "would snapshot"
        name = f"{table}-{today.isoformat()}.csv.gz"
        if os.path.exists(os.path.join(MIRROR, table, name)):
            # Keep the first daily filename for existing readers. Every later
            # changed snapshot gets a sortable time and its own content hash.
            stamp = dt.datetime.fromisoformat(now).strftime("%H%M%S%f")
            name = f"{table}-{today.isoformat()}T{stamp}Z-{digest}.csv.gz"
        path, blob = write_file(table, name, text)
        read_back(path, len(rows))
        state["files"].append({"file": name, "rows": len(rows), "exported_at": now,
                               "sha256": hashlib.sha256(blob).hexdigest()})
        state["content_sha256"] = digest
        return len(rows), "snapshot"

    w = window(spec, state, today)
    if w is None:
        return 0, "up to date"
    filters, lower, upper = w
    rows = read_rows(table, spec, filters)
    count_filters = filters
    if spec.get("via"):
        # the count needs the same inner join the read used
        count_filters = [("select", f"{pk_list(spec)[0]},{spec['via']}!inner({spec['date']})")] + filters
    n = exact_count(spec.get("source") or table, count_filters)
    if n != len(rows):
        raise RuntimeError(f"{table}: read {len(rows)} rows in the window, the table has {n} - "
                           "paging skipped or repeated rows")
    if dry_run:
        return len(rows), f"would export ({lower} .. {upper})"
    return publish_window(table, state, rows, lower, upper, now)


def publish_window(table, state, rows, lower, upper, now):
    if rows:
        start = (lower or "start")[:10]
        name = f"{table}-{start}-to-{upper[:10]}.csv.gz"
        path, blob = write_file(table, name, to_csv(rows))
        read_back(path, len(rows))
        state["files"].append({"file": name, "rows": len(rows), "from": lower, "to": upper,
                               "exported_at": now, "sha256": hashlib.sha256(blob).hexdigest()})
    state["through"] = upper
    return len(rows), "exported"


# --- the definitions of markets the mirror does not hold yet -------------------

DEFINITIONS = os.path.join(ROOT, "data", "training", "market_definitions")
MARKET_DEFINITION = ["market_id", "city_key", "resolution_date", "unit", "band_count", "condition_id",
                     "min_order_size", "min_tick_size", "first_seen_at"]
BAND_DEFINITION = ["band_id", "market_id", "band_index", "band_label", "band_lo", "band_hi",
                   "open_low", "open_high", "condition_id", "token_yes", "token_no"]


def recent_definitions(manifest, today, dry_run, *, recovery_rows=None):
    """A market and its bands reach the mirror CLOSED_AFTER_DAYS after the
    market's date, because a market row changes until it settles. Research
    on recent dates still needs which band is which bucket: on 11 Oct the
    mirror held markets through 2 Oct, so no book after it could be matched
    to its ladder (tools/wxpredict/coverage.py). This writes the columns
    that are fixed when a market is listed, for every market dated after
    the mirror's newest, to data/training/market_definitions/ - one file per
    table, rewritten each night. The mirror's own row stays the record; the
    research tools read these only for markets the mirror does not hold."""
    out = {}
    for table, cols, spec, col in (
            ("markets", MARKET_DEFINITION, {"pk": ["market_id"]}, "resolution_date"),
            ("bands", BAND_DEFINITION, {"pk": ["band_id"], "via": "markets", "date": "resolution_date"},
             "markets.resolution_date")):
        through = manifest["tables"].get(table, {}).get("through") or \
            (today - dt.timedelta(days=CLOSED_AFTER_DAYS)).isoformat()
        if recovery_rows is None:
            filters = [(col, f"gt.{through}")]
            rows = read_rows(table, dict(spec, select=",".join(cols)), filters)
            count_filters = filters if table == "markets" else \
                [("select", "band_id,markets!inner(resolution_date)")] + filters
            n = exact_count(table, count_filters)
            if n != len(rows):
                raise RuntimeError(f"{table} definitions: read {len(rows)} rows after {through}, the table has {n}")
        else:
            rows = recovery_rows(table, lower=through, upper=None, columns=cols)
        out[table] = len(rows)
        if dry_run or not rows:
            continue
        rows = sorted(({c: r.get(c) for c in cols} for r in rows), key=lambda r: str(r[spec["pk"][0]]))
        path = os.path.join(DEFINITIONS, f"{table}-recent.csv.gz")
        os.makedirs(DEFINITIONS, exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(gzip.compress(to_csv(rows).encode(), 9, mtime=0))
        read_back(path, len(rows))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--table", default="all")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    names = sorted(TABLES) if a.table == "all" else [a.table]
    today = dt.datetime.now(dt.timezone.utc).date()
    manifest = load_manifest()
    failed, total = [], 0
    for name in names:
        try:
            n, what = mirror_one(name, TABLES[name], manifest, today, a.dry_run)
            total += n
            print(f"{name:34s} {n:>9,}  {what}")
        except Exception as e:                      # one table must not stop the rest
            failed.append(name)
            print(f"{name:34s} FAILED  {e}", file=sys.stderr)
        if not a.dry_run:
            save_manifest(manifest)                 # a later failure keeps what succeeded
    if a.table == "all":
        try:
            got = recent_definitions(manifest, today, a.dry_run)
            print(f"{'market_definitions':34s} {sum(got.values()):>9,}  recent ({got})")
        except Exception as e:                      # research input: never stops the mirror
            failed.append("market_definitions")
            print(f"{'market_definitions':34s} FAILED  {e}", file=sys.stderr)
    if not a.dry_run:
        log_run("mirror_to_repo", "error" if failed else "ok", total,
                {"tables": len(names), "failed": failed})
    if failed:
        print(f"::error::mirror failed for {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
