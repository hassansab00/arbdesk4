-- FIVE TABLES' BULKY COLUMNS OF OLD ROWS LEAVE THROUGH THE VERIFIED ARCHIVE;
-- EVERY ROW STAYS (26 Dec; Hassan, 15 Dec: "Supabase keeps recent data only,
-- full history in the private archive, the platform reads history from the
-- archive"; 18 Dec: all history out of Supabase before 28 Dec, no shorter keep
-- that loses history).
--
-- On the 21 Dec storage receipt (whole tables with their indexes):
-- ingest_log 16.7 MiB, signals 7.4, model_versions 13.0, derived_mos_forecast
-- 6.5, derived_day_review 5.4. What the stripped columns take is not
-- measured here; payload_strips_receipt() reads it and this file logs it once
-- (ingest_log, job payload_strips_receipt).
--
-- WHAT MOVES, per dataset. Each moved part goes to the archive as Postgres's
-- own text of the jsonb moved, with its sha256 and the sha256 of the whole
-- column as it was. archived_payload_parts keeps, per row and column, the
-- keys moved (null when the whole column was replaced), both sha256s and the
-- part's length, written in the same statement as the update. A stripped
-- column is left as the empty value of its own JSON type ('{}' or '[]'), so
-- every column comes back exactly as
--     column || part::jsonb
-- (a key strip moves only top-level keys, which are gone from the column; an
-- empty object or array concatenated with the part is the part), and every
-- prune checks that, by sha256, for every row it changed before it commits.
--
--   job_log_details      ingest_log.detail, whole, to '{}'
--   signal_payloads      signals.payload, every key but band_ids,
--                        basket_group and decision_inputs_in_repo
--   model_configs        model_versions.config, whole, to '{}'
--   mos_payloads         derived_mos_forecast.calibration and inputs, whole,
--                        to '{}'
--   day_review_payloads  derived_day_review.calls ('[]'), afternoon ('{}'),
--                        models ('{}') and surprises ('[]'), together, after 31
--
-- ---------------------------------------------------------------------------
-- 1. job_log_details: ingest_log.detail. ingest_log has no trigger and no
-- guard. detail is nullable with no default (sql/ad4_00_preflight.sql:415);
-- it is set to '{}', not null, because v_prunable_ingest_log keeps a row out
-- with not (... and (detail ? 'archived_through' or detail ? 'asset')), which
-- is null, so false, on a null detail and true on '{}' - an empty object
-- leaves that view's set and every row's prunable_after exactly as they were.
-- A row is offered only when all of these hold:
--   * v_prunable_ingest_log offers it, with prunable_after before today's
--     UTC midnight (20261212180000:20-60): it is never the newest row of its
--     job and status under any of the seven orders a reader reads by
--     (logged_at, finished_at, started_at, log_id), never an archive receipt
--     and never the trade ingest mark, and a row superseding it under every
--     order was logged before tonight - so the set does not move during a
--     night (rows logged today rank above it and only raise those minima);
--   * prunable_after at or after today's UTC midnight - 15 days: the job_log
--     dataset (floor 16, cutoff at most now - 16 days) deletes whole every row
--     with prunable_after before its cutoff, which is earlier, so the two
--     datasets never touch the same row, and job_log's deletes only lower the
--     minima of the rows they leave (20261212180000's own argument), so
--     neither prune moves the other's set;
--   * its detail is a non-empty object and holds none of 'since',
--     'archived_through', 'asset';
--   * for the jobs web/components/PipelineStatus.tsx:57-71 (CHAIN) lists, 400
--     or more of those jobs' rows were logged after it (rank, so ties do not
--     count) between today's UTC midnight - 15 days and today's midnight: the
--     panel reads the newest 400 rows of those jobs (PipelineStatus.tsx:78)
--     and for tick takes the newest that carries detail->observations
--     (web/lib/pipelineHealth.ts:8-20). Rows in that window are never deleted
--     by job_log tonight, so the count does not move either.
-- Who reads detail, one by one (and why each answer is unchanged):
--   20261212180000:20-60 v_prunable_ingest_log   detail->>'since', ? archived_through,
--                                                 ? asset: such rows never offered;
--                                                 '{}' keeps every other row's verdict
--   20260929000000:107-111 prune_trades           newest P0.4_trade_history with
--                                                 since: never offered (since)
--   scripts/weather_history.py:96-112,           newest archive_* ok row with
--     scripts/city_correlation.py:54-63,         archived_through: never offered
--     scripts/private_raw_books.py:103-108
--   scripts/archive_observations.py:2089-2101    an archive_* ok row with this asset:
--     prune_was_recorded                         never offered (asset)
--   scripts/ingest_trades.py:150-154, 483-493    the newest non-skipped row of a job:
--                                                 the newest of its own status
--   20260912234500:264-299 v_workflow_runs        newest per job (logged_at, log_id)
--   20261005190000:80-86 v_calibration_status     newest calibration row
--   20261019083757:6-15 page_cache_refresh_status newest by log_id per request job
--   web/app/api/paper-desk/route.ts:128          newest P7.11_day_max_prediction
--   web/components/PaperPipelineStatus.tsx:86-99  started in the last 3 days; the
--                                                 newest tick by started_at
--   web/components/PipelineStatus.tsx:78         the newest 400 rows of its jobs
--                                                 (above)
--   20260926130000:152-156 clock_check            the last 30 minutes
--   20261112205301:180-186 clock startup checks   the last 15 minutes
--   20260930001000:100-108 v_run_arrivals         the last 7 days (floor 7)
--   scripts/engine_replay_live.py:168-180        one UTC day, yesterday by default
--   scripts/mirror_to_repo.py:232                 append by logged_at, the night
--                                                 after: the mirror has every row
--                                                 whole before it is offered
--   The job_log dataset's later file of a stripped row carries detail '{}';
--   this dataset's file holds the detail.
--
-- 2. signal_payloads: signals.payload. Kept: band_ids and basket_group, which
-- v_signal_mark reads for every settled signal (20260930010000:33-42, its
-- one dependent v_strategy_board), and decision_inputs_in_repo, the marker
-- signal_inputs leaves (sql/ad4_94_prune_signal_inputs.sql:136). Every other
-- key moves, for a signal fired 7 or more days ago (floor 7) that
--   * no longer holds decision_inputs: the signal_inputs dataset takes that
--     key first (ad4_94; its prune must run before this one, which
--     scripts/private_retirement.py PRUNE_BEFORE says), so this never touches
--     a row that dataset counts;
--   * is banked in fact_signal_outcome (captured before today's UTC midnight,
--     so the set does not move during a night) or names no band: databank
--     banks a signal's decision_snapshot versions once, only signals not yet
--     banked (scripts/databank.py:524-533, 574; ignore-duplicates,
--     scripts/common.py:416-435), only those with a band (554-558), from the
--     last 7 days by default (databank.py:611; pipeline_daily.yml:193).
-- Other readers: paper_plans reads signals of the last 15 minutes
-- (scripts/paper_plans.py:565-567); arbdesk_private.decision_snapshot reads
-- decision_snapshot on a paper fill (20260920220000:55-70, called by
-- 20260927220000:161), minutes after the signal - the same reader ad4_94
-- already relies on for decision_inputs. The trigger preserve_research_output
-- copies every updated row into research_captures (20260912083705:61-67)
-- unless arbdesk.skip_capture is on (20260923110000:30-32): the prune sets it
-- for its own transaction, as ad4_94 does. signals is fingerprinted by
-- scripts/data_integrity.py:24, so a signed signals dataset refuses the prune.
-- The mirror copies signals by fired_at the night after
-- (scripts/mirror_to_repo.py:116).
--
-- 3. model_configs: model_versions.config (jsonb not null default '{}',
-- written once at registration, scripts/common.py:1033-1041). No reader reads
-- config: the lookup reads version_id by kind and label (common.py:1025-1029)
-- and the views read label (20260927170000:106, 20260929234500:239,
-- 20261004210000:211-213, 20261030170828:77); kind and label stay. Offered
-- 2 days after created_at (floor 2). Same trigger and skip as signals
-- (20260912083705:61-67). The mirror copies it by created_at the night after
-- (mirror_to_repo.py:117).
--
-- 4. mos_payloads: derived_mos_forecast.calibration (nullable, no default;
-- 20261016154021:10-11) and inputs (not null; 20260926150000:48). The one
-- reader is the engine, for rows computed in the last
-- settings.station_mos_pricing.max_age_hours (scripts/probability_engine.py:
-- 964-998; seeded 36, 20260926150000:66-70; 36 when absent,
-- probability_engine.py:861), and it reads calibration as
-- `m.get("calibration") or {}` (:990), so '{}' and null read alike. Offered 2
-- days after computed_at (floor 2), for a for_date before yesterday (UTC)
-- that no writer revisits (station_mos writes the open days,
-- scripts/station_mos.py:505); the prune refuses while that setting exceeds
-- 48 hours. record_model_versions reads version, blend_c and computed_at
-- (20261004210000:161-167), which stay. The mirror snapshots the table whole
-- every night (mirror_to_repo.py:149), so as with the paper ledger the prune
-- refuses a row computed since yesterday's UTC midnight instead of
-- mirror_first.
--
-- 5. day_review_payloads: derived_day_review (all jsonb not null:
-- models '{}', afternoon '{}', surprises '[]', calls '[]';
-- 20261013020000:32-36). All four move together, 31 days after target_date
-- (floor 31), because scripts/predictive_validation.py:666-675 reads
-- target_date >= today - 30
-- and its diagnostic reads surprises (:503-511) - the other fields it reads
-- (peak_local_hour, usual_peak_hour, forecast_error_c, winner_band_id,
-- computed_at; :246-270, :503-516) are not jsonb and stay. The city popup
-- reads each city's newest 7 rows (web/components/CityPopup.tsx:139-143,
-- web/lib/dayReview.ts:17-18: calls among them): a row is offered only when 7
-- or more rows of its city with a later target_date were computed before
-- today's UTC midnight (computed_at is set on insert only; the writer's
-- upsert_replace sends no computed_at, tools/wxpredict/day_review.py:235-250),
-- so no row in a city's newest 7 is ever offered. calls, afternoon and models
-- have no reader after 10 days, but they move with surprises at 31 so that a
-- row's moved parts never change once it is offered: a retried prune of an
-- export written the night before strips exactly what that file holds
-- (Codex on #618: with two thresholds a row could gain its surprises part
-- between the export and a retried prune). day_review.py rewrites the
-- last 3 settled dates (:45) and reads no stored review. The mirror copies
-- each target_date once it is 9 days old (mirror_to_repo.py:147, closed), so
-- the dataset is mirror_first by date.
--
-- Every other mention of these columns in sql/, supabase/, scripts/, web/,
-- tools/ and n8n/ writes them or reads another table's column of that name.
-- Idempotent and re-runnable. Deletes no row.

-- ---------------------------------------------------------------------------
-- 1. What left: per row and column, the keys, both sha256s and the length
-- ---------------------------------------------------------------------------
-- archived_at is part of the key: a writer may rewrite a row that was
-- stripped (a manual day_review --days run, station_mos returning to a stale
-- city-day), and the rewritten column leaves again on a later night.
create table if not exists public.archived_payload_parts (
  dataset        text        not null check (dataset in ('job_log_details','signal_payloads','model_configs',
                                                         'mos_payloads','day_review_payloads')),
  row_key        text        not null check (row_key <> ''),
  column_name    text        not null check (column_name in ('detail','payload','config','calibration','inputs',
                                                             'calls','afternoon','models','surprises')),
  moved_keys     text[]      check (moved_keys is null or cardinality(moved_keys) > 0),
  full_sha256    text        not null check (full_sha256 ~ '^[0-9a-f]{64}$'),
  moved_sha256   text        not null check (moved_sha256 ~ '^[0-9a-f]{64}$'),
  moved_bytes    integer     not null check (moved_bytes > 0),
  archived_at    timestamptz not null default clock_timestamp(),
  primary key (dataset, row_key, column_name, archived_at)
);
comment on table public.archived_payload_parts is
  'For every ingest_log.detail, signals.payload, model_versions.config, derived_mos_forecast.calibration or inputs, or derived_day_review.calls, afternoon, models or surprises whose bulky part left through the verified archive (datasets job_log_details, signal_payloads, model_configs, mos_payloads, day_review_payloads): the keys moved (null when the whole column was replaced), the sha256 (UTF-8 text) of the whole column as it was and of the moved part, and the part''s length. The column is restored exactly as column || part::jsonb. Written only by the five prunes, in the same statement as the update. Append-only; never pruned. Service role reads only (sql/ad4_payload_strips.sql).';

drop trigger if exists archived_payload_parts_immutable on public.archived_payload_parts;
create trigger archived_payload_parts_immutable before update or delete on public.archived_payload_parts
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists archived_payload_parts_no_truncate on public.archived_payload_parts;
create trigger archived_payload_parts_no_truncate before truncate on public.archived_payload_parts
  for each statement execute function arbdesk_private.immutable_record();
alter table public.archived_payload_parts enable row level security;
revoke all on public.archived_payload_parts from public, anon, authenticated, service_role;
grant select on public.archived_payload_parts to service_role;

-- ---------------------------------------------------------------------------
-- 2. What the five columns hold, read when called (logged once below)
-- ---------------------------------------------------------------------------
create or replace function public.payload_strips_receipt()
returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  out jsonb := jsonb_build_object('read_at',clock_timestamp());
  t text; rel regclass; v jsonb;
begin
  foreach t in array array['ingest_log','signals','model_versions','derived_mos_forecast','derived_day_review'] loop
    rel := to_regclass('public.'||t);
    if rel is null then continue; end if;
    out := out || jsonb_build_object(t,jsonb_build_object(
      'total_bytes',pg_total_relation_size(rel),
      'heap_bytes',pg_relation_size(rel),
      'toast_bytes',coalesce((select pg_total_relation_size(c.reltoastrelid) from pg_class c
                               where c.oid=rel and c.reltoastrelid<>0),0),
      'index_bytes',pg_indexes_size(rel),
      'live_rows',(select n_live_tup from pg_stat_user_tables where relid=rel),
      'dead_rows',(select n_dead_tup from pg_stat_user_tables where relid=rel)));
  end loop;
  if to_regclass('public.ingest_log') is not null then
    select jsonb_build_object('rows',count(*),'detail_stored_bytes',coalesce(sum(pg_column_size(detail)),0))
      into v from public.ingest_log;
    out := out || jsonb_build_object('ingest_log_detail',v);
  end if;
  if to_regclass('public.signals') is not null then
    select jsonb_build_object('rows',count(*),'payload_stored_bytes',coalesce(sum(pg_column_size(payload)),0))
      into v from public.signals;
    out := out || jsonb_build_object('signals_payload',v);
  end if;
  if to_regclass('public.v_prunable_model_configs') is not null then
    execute 'select jsonb_build_object(''rows'',count(*),''config_stored_bytes'',coalesce(sum(pg_column_size(config)),0))
               from public.model_versions' into v;
    out := out || jsonb_build_object('model_versions_config',v);
  end if;
  if to_regclass('public.v_prunable_mos_payloads') is not null then
    execute 'select jsonb_build_object(''rows'',count(*),
               ''calibration_stored_bytes'',coalesce(sum(pg_column_size(calibration)),0),
               ''inputs_stored_bytes'',coalesce(sum(pg_column_size(inputs)),0))
               from public.derived_mos_forecast' into v;
    out := out || jsonb_build_object('derived_mos_forecast_payload',v);
  end if;
  if to_regclass('public.derived_day_review') is not null then
    select jsonb_build_object('rows',count(*),
             'calls_stored_bytes',coalesce(sum(pg_column_size(calls)),0),
             'afternoon_stored_bytes',coalesce(sum(pg_column_size(afternoon)),0),
             'models_stored_bytes',coalesce(sum(pg_column_size(models)),0),
             'surprises_stored_bytes',coalesce(sum(pg_column_size(surprises)),0))
      into v from public.derived_day_review;
    out := out || jsonb_build_object('derived_day_review_payload',v);
  end if;
  -- What each dataset may take at its floor, as text bytes.
  if to_regclass('public.v_prunable_job_log_details') is not null then
    execute 'select jsonb_build_object(''rows'',count(*),''text_bytes'',coalesce(sum(octet_length(detail_moved)),0))
               from public.v_prunable_job_log_details where logged_at<now()-interval ''7 days''' into v;
    out := out || jsonb_build_object('archivable_job_log_details_7_days',v);
  end if;
  if to_regclass('public.v_prunable_signal_payloads') is not null then
    execute 'select jsonb_build_object(''rows'',count(*),''text_bytes'',coalesce(sum(octet_length(payload_moved)),0))
               from public.v_prunable_signal_payloads where fired_at<now()-interval ''7 days''' into v;
    out := out || jsonb_build_object('archivable_signal_payloads_7_days',v);
  end if;
  if to_regclass('public.v_prunable_model_configs') is not null then
    execute 'select jsonb_build_object(''rows'',count(*),''text_bytes'',coalesce(sum(octet_length(config_moved)),0))
               from public.v_prunable_model_configs where created_at<now()-interval ''2 days''' into v;
    out := out || jsonb_build_object('archivable_model_configs_2_days',v);
  end if;
  if to_regclass('public.v_prunable_mos_payloads') is not null then
    execute 'select jsonb_build_object(''rows'',count(*),''text_bytes'',
               coalesce(sum(coalesce(octet_length(calibration_moved),0)+coalesce(octet_length(inputs_moved),0)),0))
               from public.v_prunable_mos_payloads where computed_at<now()-interval ''2 days''' into v;
    out := out || jsonb_build_object('archivable_mos_payloads_2_days',v);
  end if;
  if to_regclass('public.v_prunable_day_review_payloads') is not null then
    execute 'select jsonb_build_object(''rows'',count(*),''text_bytes'',
               coalesce(sum(coalesce(octet_length(calls_moved),0)+coalesce(octet_length(afternoon_moved),0)
                            +coalesce(octet_length(models_moved),0)+coalesce(octet_length(surprises_moved),0)),0))
               from public.v_prunable_day_review_payloads
              where target_date<(now() at time zone ''UTC'')::date-31' into v;
    out := out || jsonb_build_object('archivable_day_review_payloads_31_days',v);
  end if;
  out := out || jsonb_build_object('parts_archived',(select count(*) from public.archived_payload_parts));
  return out;
end $fn$;
comment on function public.payload_strips_receipt() is
  'Read-only: what ingest_log, signals, model_versions, derived_mos_forecast and derived_day_review hold (heap, toast, indexes, live and dead rows), what the stripped columns take stored, what each payload dataset may take at its floor (rows and text bytes) and how many parts the archive has taken. Changes nothing (sql/ad4_payload_strips.sql).';
revoke all on function public.payload_strips_receipt() from public,anon,authenticated;
grant execute on function public.payload_strips_receipt() to service_role;

-- ---------------------------------------------------------------------------
-- 3. The prunes: strip only what the archive holds, and prove it comes back
-- ---------------------------------------------------------------------------
create or replace function public.prune_job_log_details(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror copies ingest_log by logged_at the night after.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: v_run_arrivals reads the clock''s last 7 days of job log detail');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('job_log_details','ingest_log')) then
    return jsonb_build_object('ok',false,'error','a signed ingest_log dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_job_log_details') is null then
    return jsonb_build_object('ok',false,'error','ingest_log is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    -- Not share row exclusive: every job writes its row here through
    -- log_ingest, and none of those rows can enter the set (they are logged
    -- after tonight's midnight). This keeps out a concurrent prune.
    lock table public.ingest_log in share update exclusive mode;
  end if;
  select count(*),count(*) filter(where logged_at >= v_unmirrored)
    into v_doomed,v_young
    from public.v_prunable_job_log_details where logged_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- One statement: record each detail, empty the same rows, and check from
  -- the updated rows that detail || part is the detail as it was, by sha256.
  with v as materialized (
    select * from public.v_prunable_job_log_details where logged_at<v_before
  ), ins as (
    insert into public.archived_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'job_log_details',log_id::text,'detail',null,detail_sha256,detail_moved_sha256,
           octet_length(convert_to(detail_moved,'UTF8'))
      from v
    returning row_key
  ), upd as (
    update public.ingest_log l
       set detail = '{}'::jsonb
      from v
     where l.log_id=v.log_id
    returning l.log_id,l.detail
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from v join upd u on u.log_id=v.log_id
           where encode(sha256(convert_to((u.detail || v.detail_moved::jsonb)::text,'UTF8')),'hex')
                   is distinct from v.detail_sha256
              or encode(sha256(convert_to(v.detail_moved,'UTF8')),'hex') is distinct from v.detail_moved_sha256
              or v.detail_moved_sha256 is distinct from v.detail_sha256)
    into v_recorded,v_stripped,v_bad;
  if v_stripped<>v_doomed or v_recorded<>v_doomed or v_bad<>0 then
    raise exception 'prune_job_log_details: counted %, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped detail; every job log row stays and archived_payload_parts keeps each detail''s sha256 and length');
end $fn$;
comment on function public.prune_job_log_details(integer,boolean,timestamptz,bigint) is
  'Empties ingest_log.detail (to ''{}'') of the job log rows v_prunable_job_log_details offers logged before the cutoff, once the archive (dataset job_log_details) holds them: 7-day floor, explicit dry run, the archive''s exact count for a commit, no signed ingest_log dataset, no row logged since yesterday''s UTC midnight, a two-second lock limit and a lock, each detail''s sha256 and length recorded in the same statement, and a rollback unless every changed detail || its part hashes to the detail as it was. Deletes no row (sql/ad4_payload_strips.sql).';
revoke all on function public.prune_job_log_details(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_job_log_details(integer,boolean,timestamptz,bigint) to service_role;

create or replace function public.prune_signal_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror copies signals by fired_at the night after.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: the databank banks the last 7 days of signals');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('signal_payloads','signals')) then
    return jsonb_build_object('ok',false,'error','a signed signals dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_signal_payloads') is null then
    return jsonb_build_object('ok',false,'error','signals is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.signals in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where fired_at >= v_unmirrored)
    into v_doomed,v_young
    from public.v_prunable_signal_payloads where fired_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- Not research: no capture of the stripped rows (20260923110000). Local, so
  -- it ends with the transaction whatever happens.
  perform set_config('arbdesk.skip_capture','on',true);
  with v as materialized (
    select v.*,(select array_agg(k order by k) from jsonb_object_keys(v.payload_moved::jsonb) k) as keys
      from public.v_prunable_signal_payloads v where fired_at<v_before
  ), ins as (
    insert into public.archived_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'signal_payloads',signal_id::text,'payload',keys,payload_sha256,payload_moved_sha256,
           octet_length(convert_to(payload_moved,'UTF8'))
      from v
    returning row_key
  ), upd as (
    update public.signals s
       set payload = s.payload - v.keys
      from v
     where s.signal_id=v.signal_id
    returning s.signal_id,s.payload
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from v join upd u on u.signal_id=v.signal_id
           where encode(sha256(convert_to((u.payload || v.payload_moved::jsonb)::text,'UTF8')),'hex')
                   is distinct from v.payload_sha256
              or encode(sha256(convert_to(v.payload_moved,'UTF8')),'hex') is distinct from v.payload_moved_sha256)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.skip_capture','',true);
  if v_stripped<>v_doomed or v_recorded<>v_doomed or v_bad<>0 then
    raise exception 'prune_signal_payloads: counted %, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped key; every signal row, band_ids and basket_group stay and archived_payload_parts keeps each part''s keys, sha256 and length');
end $fn$;
comment on function public.prune_signal_payloads(integer,boolean,timestamptz,bigint) is
  'Strips every payload key but band_ids, basket_group and decision_inputs_in_repo from the signals v_prunable_signal_payloads offers fired before the cutoff, once the archive (dataset signal_payloads) holds them: 7-day floor, explicit dry run, the archive''s exact count for a commit, no signed signals dataset, no signal fired since yesterday''s UTC midnight, a two-second lock limit and a lock, research capture off for the transaction, each part''s keys, sha256 and length recorded in the same statement, and a rollback unless every changed payload || its part hashes to the payload as it was. Deletes no row (sql/ad4_payload_strips.sql).';
revoke all on function public.prune_signal_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_signal_payloads(integer,boolean,timestamptz,bigint) to service_role;

create or replace function public.prune_model_configs(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror copies model_versions by created_at the night after.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<2 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 2: the mirror copies a version the night after it is made');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('model_configs','model_versions')) then
    return jsonb_build_object('ok',false,'error','a signed model_versions dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_model_configs') is null then
    return jsonb_build_object('ok',false,'error','model_versions.config is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.model_versions in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where created_at >= v_unmirrored)
    into v_doomed,v_young
    from public.v_prunable_model_configs where created_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  perform set_config('arbdesk.skip_capture','on',true);
  with v as materialized (
    select * from public.v_prunable_model_configs where created_at<v_before
  ), ins as (
    insert into public.archived_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'model_configs',version_id::text,'config',null,config_sha256,config_moved_sha256,
           octet_length(convert_to(config_moved,'UTF8'))
      from v
    returning row_key
  ), upd as (
    update public.model_versions m
       set config = '{}'::jsonb
      from v
     where m.version_id=v.version_id
    returning m.version_id,m.config
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from v join upd u on u.version_id=v.version_id
           where encode(sha256(convert_to((u.config || v.config_moved::jsonb)::text,'UTF8')),'hex')
                   is distinct from v.config_sha256
              or encode(sha256(convert_to(v.config_moved,'UTF8')),'hex') is distinct from v.config_moved_sha256
              or v.config_moved_sha256 is distinct from v.config_sha256)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.skip_capture','',true);
  if v_stripped<>v_doomed or v_recorded<>v_doomed or v_bad<>0 then
    raise exception 'prune_model_configs: counted %, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped config; every model version row, kind and label stay and archived_payload_parts keeps each config''s sha256 and length');
end $fn$;
comment on function public.prune_model_configs(integer,boolean,timestamptz,bigint) is
  'Empties model_versions.config (to ''{}'') of the versions v_prunable_model_configs offers made before the cutoff, once the archive (dataset model_configs) holds them: 2-day floor, explicit dry run, the archive''s exact count for a commit, no signed model_versions dataset, no version made since yesterday''s UTC midnight, a two-second lock limit and a lock, research capture off for the transaction, each config''s sha256 and length recorded in the same statement, and a rollback unless every changed config || its part hashes to the config as it was. Deletes no row (sql/ad4_payload_strips.sql).';
revoke all on function public.prune_model_configs(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_model_configs(integer,boolean,timestamptz,bigint) to service_role;

create or replace function public.prune_mos_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror snapshots derived_mos_forecast every night; a row computed
  -- since the start of yesterday (UTC) may not be in a snapshot yet.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_cfg jsonb; v_age text;
  v_doomed bigint; v_young bigint; v_parts bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<2 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 2: the engine reads station MOS rows up to max_age_hours old');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('mos_payloads','derived_mos_forecast')) then
    return jsonb_build_object('ok',false,'error','a signed derived_mos_forecast dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_mos_payloads') is null then
    return jsonb_build_object('ok',false,'error','derived_mos_forecast is not installed here');
  end if;
  -- The engine reads rows computed within settings.station_mos_pricing
  -- .max_age_hours, 36 when absent (scripts/probability_engine.py:861,969).
  if to_regclass('public.settings') is not null then
    select s.value into v_cfg from public.settings s where s.key='station_mos_pricing';
  end if;
  v_age := coalesce(v_cfg->>'max_age_hours','36');
  if v_age !~ '^\s*[0-9]+(\.[0-9]+)?\s*$' or v_age::numeric > 48 then
    return jsonb_build_object('ok',false,'error',
      format('settings.station_mos_pricing.max_age_hours is %s: the engine may read rows older than the 2-day floor',v_age));
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_mos_forecast in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where computed_at >= v_unmirrored),
         count(calibration_moved)+count(inputs_moved)
    into v_doomed,v_young,v_parts
    from public.v_prunable_mos_payloads where computed_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  with v as materialized (
    select * from public.v_prunable_mos_payloads where computed_at<v_before
  ), parts as materialized (
    select v.mos_key,v.city_key,v.for_date,x.col,x.full_sha256,x.moved,x.moved_sha256
      from v cross join lateral (values
        ('calibration',v.calibration_sha256,v.calibration_moved,v.calibration_moved_sha256),
        ('inputs',v.inputs_sha256,v.inputs_moved,v.inputs_moved_sha256)) x(col,full_sha256,moved,moved_sha256)
     where x.moved is not null
  ), ins as (
    insert into public.archived_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'mos_payloads',mos_key,col,null,full_sha256,moved_sha256,octet_length(convert_to(moved,'UTF8'))
      from parts
    returning row_key
  ), upd as (
    update public.derived_mos_forecast f
       set calibration = case when c.col is null then f.calibration else '{}'::jsonb end,
           inputs = case when i.col is null then f.inputs else '{}'::jsonb end
      from v
      left join parts c on c.mos_key=v.mos_key and c.col='calibration'
      left join parts i on i.mos_key=v.mos_key and i.col='inputs'
     where f.city_key=v.city_key and f.for_date=v.for_date
    returning f.city_key,f.for_date,f.calibration,f.inputs
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from parts p join upd u on u.city_key=p.city_key and u.for_date=p.for_date
           where encode(sha256(convert_to(((case p.col when 'calibration' then u.calibration else u.inputs end)
                         || p.moved::jsonb)::text,'UTF8')),'hex') is distinct from p.full_sha256
              or encode(sha256(convert_to(p.moved,'UTF8')),'hex') is distinct from p.moved_sha256
              or p.moved_sha256 is distinct from p.full_sha256)
    into v_recorded,v_stripped,v_bad;
  if v_stripped<>v_doomed or v_recorded<>v_parts or v_bad<>0 then
    raise exception 'prune_mos_payloads: counted % rows and % parts, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_parts,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped calibration and inputs; every station MOS row and number stays and archived_payload_parts keeps each part''s sha256 and length');
end $fn$;
comment on function public.prune_mos_payloads(integer,boolean,timestamptz,bigint) is
  'Empties derived_mos_forecast.calibration and inputs (to ''{}'') of the rows v_prunable_mos_payloads offers computed before the cutoff, once the archive (dataset mos_payloads) holds them: 2-day floor, a refusal while settings.station_mos_pricing.max_age_hours exceeds 48, explicit dry run, the archive''s exact count for a commit, no signed derived_mos_forecast dataset, no row computed since yesterday''s UTC midnight, a two-second lock limit and a lock, each part''s sha256 and length recorded in the same statement, and a rollback unless every changed column || its part hashes to the column as it was. Deletes no row (sql/ad4_payload_strips.sql).';
revoke all on function public.prune_mos_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_mos_payloads(integer,boolean,timestamptz,bigint) to service_role;

create or replace function public.prune_day_review_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_today date := (now() at time zone 'UTC')::date;
  v_before date;
  -- The mirror copies a target_date once it is 9 days old, the night after
  -- (mirror_to_repo "closed"): last night's run reached today - 10, well
  -- inside the 31-day floor.
  v_mirrored_through date := (now() at time zone 'UTC')::date - 10;
  v_doomed bigint; v_young bigint; v_parts bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<31 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 31: predictive validation reads 30 days of surprises, and all four parts move together');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('day_review_payloads','derived_day_review')) then
    return jsonb_build_object('ok',false,'error','a signed derived_day_review dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_day_review_payloads') is null then
    return jsonb_build_object('ok',false,'error','derived_day_review is not installed here');
  end if;
  v_before := least(coalesce(p_before,v_today-p_keep_days),v_today-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_day_review in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where target_date > v_mirrored_through),
         count(calls_moved)+count(afternoon_moved)+count(models_moved)+count(surprises_moved)
    into v_doomed,v_young,v_parts
    from public.v_prunable_day_review_payloads where target_date<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  with v as materialized (
    select * from public.v_prunable_day_review_payloads where target_date<v_before
  ), parts as materialized (
    select v.day_review_key,v.city_key,v.target_date,x.col,x.full_sha256,x.moved,x.moved_sha256
      from v cross join lateral (values
        ('calls',v.calls_sha256,v.calls_moved,v.calls_moved_sha256),
        ('afternoon',v.afternoon_sha256,v.afternoon_moved,v.afternoon_moved_sha256),
        ('models',v.models_sha256,v.models_moved,v.models_moved_sha256),
        ('surprises',v.surprises_sha256,v.surprises_moved,v.surprises_moved_sha256)) x(col,full_sha256,moved,moved_sha256)
     where x.moved is not null
  ), ins as (
    insert into public.archived_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'day_review_payloads',day_review_key,col,null,full_sha256,moved_sha256,octet_length(convert_to(moved,'UTF8'))
      from parts
    returning row_key
  ), upd as (
    update public.derived_day_review f
       set calls = case when c.col is null then f.calls else '[]'::jsonb end,
           afternoon = case when a.col is null then f.afternoon else '{}'::jsonb end,
           models = case when m.col is null then f.models else '{}'::jsonb end,
           surprises = case when s.col is null then f.surprises else '[]'::jsonb end
      from v
      left join parts c on c.day_review_key=v.day_review_key and c.col='calls'
      left join parts a on a.day_review_key=v.day_review_key and a.col='afternoon'
      left join parts m on m.day_review_key=v.day_review_key and m.col='models'
      left join parts s on s.day_review_key=v.day_review_key and s.col='surprises'
     where f.city_key=v.city_key and f.target_date=v.target_date
    returning f.city_key,f.target_date,f.calls,f.afternoon,f.models,f.surprises
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from parts p join upd u on u.city_key=p.city_key and u.target_date=p.target_date
           where encode(sha256(convert_to(((case p.col when 'calls' then u.calls when 'afternoon' then u.afternoon
                                                      when 'models' then u.models else u.surprises end)
                         || p.moved::jsonb)::text,'UTF8')),'hex') is distinct from p.full_sha256
              or encode(sha256(convert_to(p.moved,'UTF8')),'hex') is distinct from p.moved_sha256
              or p.moved_sha256 is distinct from p.full_sha256)
    into v_recorded,v_stripped,v_bad;
  if v_stripped<>v_doomed or v_recorded<>v_parts or v_bad<>0 then
    raise exception 'prune_day_review_payloads: counted % rows and % parts, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_parts,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped column; every day review row and its numbers and why stay and archived_payload_parts keeps each part''s sha256 and length');
end $fn$;
comment on function public.prune_day_review_payloads(integer,boolean,date,bigint) is
  'Empties derived_day_review.calls, afternoon, models and surprises (together, over 31 days old) to each column''s default for the rows v_prunable_day_review_payloads offers dated before the cutoff, once the archive (dataset day_review_payloads) holds them: 31-day floor, explicit dry run, the archive''s exact count for a commit, no signed derived_day_review dataset, no date the mirror has not copied, a two-second lock limit and a lock, each part''s sha256 and length recorded in the same statement, and a rollback unless every changed column || its part hashes to the column as it was. Deletes no row (sql/ad4_payload_strips.sql).';
revoke all on function public.prune_day_review_payloads(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_day_review_payloads(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 4. What the export reads and the prunes strip (after the functions,
-- which read these views when they run)
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.v_prunable_ingest_log') is null then return; end if;
  execute $view$create or replace view public.v_prunable_job_log_details
with (security_invoker=true) as
with b as (
  select (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') as midnight
), watched as (
  select w.log_id, rank() over (order by w.logged_at desc) - 1 as newer
    from public.ingest_log w cross join b
   where w.job = any(array['P0.2_market_discovery','P0.3_book_volume_snapshot','book_recovery','tick',
                           'ingest_observations','P1.6_iem_observations','P1.2_nws_monitor','live_weather',
                           'P1.5_open_meteo','P1.3_nws_forecast','ingest_forecasts','probability_engine',
                           'edge_engine','P0.4_trade_history'])
     and w.logged_at >= b.midnight - interval '15 days' and w.logged_at < b.midnight
)
select p.log_id,p.job,p.status,p.logged_at,p.prunable_after,
       encode(sha256(convert_to(p.detail::text,'UTF8')),'hex') as detail_sha256,
       p.detail::text as detail_moved,
       encode(sha256(convert_to(p.detail::text,'UTF8')),'hex') as detail_moved_sha256
  from public.v_prunable_ingest_log p cross join b
 where p.prunable_after < b.midnight
   and p.prunable_after >= b.midnight - interval '15 days'
   and jsonb_typeof(p.detail) = 'object' and p.detail <> '{}'::jsonb
   and not (p.detail ? 'since' or p.detail ? 'archived_through' or p.detail ? 'asset')
   and (p.job <> all(array['P0.2_market_discovery','P0.3_book_volume_snapshot','book_recovery','tick',
                           'ingest_observations','P1.6_iem_observations','P1.2_nws_monitor','live_weather',
                           'P1.5_open_meteo','P1.3_nws_forecast','ingest_forecasts','probability_engine',
                           'edge_engine','P0.4_trade_history'])
        or coalesce((select w.newer from watched w where w.log_id = p.log_id),
                    case when p.logged_at < b.midnight - interval '15 days'
                         then (select count(*) from watched) end, 0) >= 400)$view$;
  comment on view public.v_prunable_job_log_details is
    'Job log rows v_prunable_ingest_log offers with prunable_after in the 15 days before today''s UTC midnight (older ones the job_log dataset deletes whole), whose detail is a non-empty object with none of since, archived_through, asset, and, for the pipeline panel''s jobs, with 400 or more of those jobs'' rows logged after them: the detail as text with its sha256. The caller cuts on logged_at (7 days at least). What the archive exports (dataset job_log_details) and prune_job_log_details strips to ''{}''. Service role only (sql/ad4_payload_strips.sql).';
  revoke all on public.v_prunable_job_log_details from public,anon,authenticated;
  grant select on public.v_prunable_job_log_details to service_role;
end $migration$;

do $migration$
begin
  if to_regclass('public.signals') is null or to_regclass('public.fact_signal_outcome') is null then return; end if;
  execute $view$create or replace view public.v_prunable_signal_payloads
with (security_invoker=true) as
select s.signal_id,s.strategy_id,s.band_id,s.fired_at,
       encode(sha256(convert_to(s.payload::text,'UTF8')),'hex') as payload_sha256,
       x.part::text as payload_moved,
       encode(sha256(convert_to(x.part::text,'UTF8')),'hex') as payload_moved_sha256
  from public.signals s
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(s.payload)='object' then s.payload end) e
                       where e.key not in ('band_ids','basket_group','decision_inputs_in_repo')) x
 where x.part is not null
   and not (s.payload ? 'decision_inputs')
   and (s.band_id is null
        or exists (select 1 from public.fact_signal_outcome f
                    where f.signal_id = s.signal_id
                      and f.captured_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')))$view$;
  comment on view public.v_prunable_signal_payloads is
    'Signals without decision_inputs (the signal_inputs dataset takes it first), banked in fact_signal_outcome before today''s UTC midnight or naming no band, whose payload holds a key other than band_ids, basket_group and decision_inputs_in_repo: those keys as text with their sha256 and the sha256 of the whole payload. The caller cuts on fired_at (7 days at least). What the archive exports (dataset signal_payloads) and prune_signal_payloads strips. Service role only (sql/ad4_payload_strips.sql).';
  revoke all on public.v_prunable_signal_payloads from public,anon,authenticated;
  grant select on public.v_prunable_signal_payloads to service_role;
end $migration$;

do $migration$
begin
  if not exists (select 1 from information_schema.columns
                  where table_schema='public' and table_name='model_versions' and column_name='config') then
    return;
  end if;
  execute $view$create or replace view public.v_prunable_model_configs
with (security_invoker=true) as
select v.version_id,v.kind,v.label,v.created_at,
       encode(sha256(convert_to(v.config::text,'UTF8')),'hex') as config_sha256,
       v.config::text as config_moved,
       encode(sha256(convert_to(v.config::text,'UTF8')),'hex') as config_moved_sha256
  from public.model_versions v
 where jsonb_typeof(v.config) = 'object' and v.config <> '{}'::jsonb$view$;
  comment on view public.v_prunable_model_configs is
    'Model versions whose config is a non-empty object: the config as text with its sha256. kind and label stay. The caller cuts on created_at (2 days at least). What the archive exports (dataset model_configs) and prune_model_configs strips to ''{}''. Service role only (sql/ad4_payload_strips.sql).';
  revoke all on public.v_prunable_model_configs from public,anon,authenticated;
  grant select on public.v_prunable_model_configs to service_role;
end $migration$;

do $migration$
begin
  if (select count(*) from information_schema.columns
       where table_schema='public' and table_name='derived_mos_forecast'
         and column_name in ('calibration','inputs')) < 2 then
    return;
  end if;
  execute $view$create or replace view public.v_prunable_mos_payloads
with (security_invoker=true) as
select jsonb_build_array(f.city_key,f.for_date)::text as mos_key,
       f.city_key,f.for_date,f.lead_days,f.version,f.computed_at,
       encode(sha256(convert_to(f.calibration::text,'UTF8')),'hex') as calibration_sha256,
       x.calibration_moved,
       encode(sha256(convert_to(x.calibration_moved,'UTF8')),'hex') as calibration_moved_sha256,
       encode(sha256(convert_to(f.inputs::text,'UTF8')),'hex') as inputs_sha256,
       x.inputs_moved,
       encode(sha256(convert_to(x.inputs_moved,'UTF8')),'hex') as inputs_moved_sha256
  from public.derived_mos_forecast f
  cross join lateral (select
         case when jsonb_typeof(f.calibration)='object' and f.calibration<>'{}'::jsonb
              then f.calibration::text end as calibration_moved,
         case when jsonb_typeof(f.inputs)='object' and f.inputs<>'{}'::jsonb
              then f.inputs::text end as inputs_moved) x
 where f.for_date < (now() at time zone 'UTC')::date - 1
   and (x.calibration_moved is not null or x.inputs_moved is not null)$view$;
  comment on view public.v_prunable_mos_payloads is
    'Station MOS forecasts for a date before yesterday (UTC) whose calibration or inputs is a non-empty object: each as text with its sha256 and the sha256 of each whole column. The caller cuts on computed_at (2 days at least). What the archive exports (dataset mos_payloads) and prune_mos_payloads strips to ''{}''. Service role only (sql/ad4_payload_strips.sql).';
  revoke all on public.v_prunable_mos_payloads from public,anon,authenticated;
  grant select on public.v_prunable_mos_payloads to service_role;
end $migration$;

do $migration$
begin
  if to_regclass('public.derived_day_review') is null then return; end if;
  execute $view$create or replace view public.v_prunable_day_review_payloads
with (security_invoker=true) as
with b as (
  select (now() at time zone 'UTC')::date as today,
         (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') as midnight
), ranked as (
  select f.*,
         count(*) over (partition by f.city_key order by f.target_date desc
                        rows between unbounded preceding and 1 preceding) as newer
    from public.derived_day_review f cross join b
   where f.computed_at < b.midnight
)
select jsonb_build_array(f.city_key,f.target_date)::text as day_review_key,
       f.city_key,f.target_date,f.version,f.computed_at,
       encode(sha256(convert_to(f.calls::text,'UTF8')),'hex') as calls_sha256,
       x.calls_moved,
       encode(sha256(convert_to(x.calls_moved,'UTF8')),'hex') as calls_moved_sha256,
       encode(sha256(convert_to(f.afternoon::text,'UTF8')),'hex') as afternoon_sha256,
       x.afternoon_moved,
       encode(sha256(convert_to(x.afternoon_moved,'UTF8')),'hex') as afternoon_moved_sha256,
       encode(sha256(convert_to(f.models::text,'UTF8')),'hex') as models_sha256,
       x.models_moved,
       encode(sha256(convert_to(x.models_moved,'UTF8')),'hex') as models_moved_sha256,
       encode(sha256(convert_to(f.surprises::text,'UTF8')),'hex') as surprises_sha256,
       x.surprises_moved,
       encode(sha256(convert_to(x.surprises_moved,'UTF8')),'hex') as surprises_moved_sha256
  from ranked f cross join b
  cross join lateral (select
         case when f.target_date < b.today - 31 and jsonb_typeof(f.calls)='array' and f.calls<>'[]'::jsonb
              then f.calls::text end as calls_moved,
         case when f.target_date < b.today - 31 and jsonb_typeof(f.afternoon)='object' and f.afternoon<>'{}'::jsonb
              then f.afternoon::text end as afternoon_moved,
         case when f.target_date < b.today - 31 and jsonb_typeof(f.models)='object' and f.models<>'{}'::jsonb
              then f.models::text end as models_moved,
         case when f.target_date < b.today - 31 and jsonb_typeof(f.surprises)='array' and f.surprises<>'[]'::jsonb
              then f.surprises::text end as surprises_moved) x
 where f.newer >= 7
   and (x.calls_moved is not null or x.afternoon_moved is not null
        or x.models_moved is not null or x.surprises_moved is not null)$view$;
  comment on view public.v_prunable_day_review_payloads is
    'Day reviews with 7 or more later reviews of their city computed before today''s UTC midnight (the city popup reads the newest 7): calls, afternoon, models and surprises together once target_date is over 31 days old (predictive validation reads 30 days of surprises; one threshold keeps a row''s parts fixed once offered), each non-empty, as text with its sha256 and the sha256 of each whole column. The caller cuts on target_date (31 days at least). What the archive exports (dataset day_review_payloads) and prune_day_review_payloads strips to each column''s default. Service role only (sql/ad4_payload_strips.sql).';
  revoke all on public.v_prunable_day_review_payloads from public,anon,authenticated;
  grant select on public.v_prunable_day_review_payloads to service_role;
end $migration$;

-- The receipt, once, so the next step has numbers, not estimates.
do $migration$
begin
  if to_regprocedure('public.log_ingest(text,text,integer,jsonb)') is not null then
    perform public.log_ingest('payload_strips_receipt','ok',0,public.payload_strips_receipt());
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 5. Routine autovacuum and an SLA. No request_reclaim: every row stays, and
-- the space comes back at the table rewrites (20261219110000).
-- ingest_log and signals are tuned already (sql/ad4_66).
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['model_versions','derived_mos_forecast','derived_day_review'] loop
    if to_regclass('public.'||t) is not null then
      execute format('alter table public.%I set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)',t);
    end if;
  end loop;
end $$;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_job_log_details', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_signal_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_model_configs', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_mos_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_day_review_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
