-- TWO MORE APPEND-ONLY TABLES' BULKY JSON OF OLD ROWS LEAVES THROUGH THE
-- VERIFIED ARCHIVE; EVERY ROW STAYS. MARKET RULES' FLOOR 30 -> 16 (27 Dec;
-- Hassan, 15 Dec: "Supabase keeps recent data only, full history in the
-- private archive, the platform reads history from the archive"; 18 Dec: all
-- history out of Supabase before 28 Dec).
--
-- What this frees is NOT MEASURED (no live database was read for this
-- change); more_payload_receipt() below reads what the two tables hold and
-- what the archive may take, and the migration logs it once (ingest_log, job
-- more_payload_receipt).
--
-- THE GUARD. Both tables carry arbdesk_private.immutable_record()
-- (weather_resolution_evidence: 20260913100000:53-60; prediction_checkpoints:
-- 20260924000000:66-71). Its strip exemption (sql/ad4_guarded_payload_strips.sql
-- and sql/ad4_70_archive_exemption.sql, 26 Dec) lets an UPDATE through only
-- while the transaction-local arbdesk.stripping names that exact table, and
-- only when it removes jsonb content: every non-jsonb column exactly as it
-- was, every jsonb column of the same type, contained in the old value and,
-- as an object, only top-level keys gone. It is used here unchanged: the two
-- prunes below set the setting around their own update, after every refusal,
-- and give it back. Neither table has another BEFORE or AFTER UPDATE trigger
-- (grep of sql/ and supabase/migrations: their other triggers are AFTER
-- INSERT, 20261111214539:653, 20261213160000:78, and BEFORE INSERT,
-- 20261017170738:104).
--
-- THE RECORD. archived_more_payload_parts keeps, per row and column, what
-- moved: the keys (null when the whole column was replaced by '{}'), the
-- row's date (for_date or target_date, so a reader can ask for one date
-- range), the sha256 (UTF-8 text) of the whole column as it was and of the
-- moved part, and the part's length, written in the same statement as the
-- update. The column is restored exactly by column || part::jsonb, and each
-- prune checks that, by sha256, for every row it changed before it commits.
--
-- ---------------------------------------------------------------------------
-- 1. evidence_raw_payloads: weather_resolution_evidence.raw_payload -> '{}'
-- ---------------------------------------------------------------------------
-- The station authority's saved reply (jsonb NOT NULL, no check:
-- 20260913100000:11-27). Offered: a row whose for_date is before the UTC date
-- 15 days ago, whose city-day's newest evidence (captured_at, evidence_id,
-- the order v_verified_weather_outcomes ranks by) is verified and was
-- captured before today's UTC midnight, on a city-day with no temperature
-- call, and whose raw_payload is a non-empty object. The caller cuts on
-- for_date (15 days at least). The mirror appends the table by captured_at
-- (scripts/mirror_to_repo.py:165); the prune refuses a row captured since
-- yesterday's UTC midnight. Every other column stays: the verdict, the
-- station, the source url and payload_sha256 (the sha256 of the reply itself,
-- not of the jsonb).
--
-- WHO READS raw_payload (grep of sql/, supabase/, scripts/, web/, tools/,
-- n8n/ and .github/ for raw_payload and weather_resolution_evidence):
--   scripts/weather_evidence_review.py:25-41    _retained_payload, under
--     (review :43, review_malformed_clocks       review, review_malformed_
--     :103, dispute :134)                         clocks and dispute: called
--                                                 by no script, workflow or
--                                                 tool (only its tests); a
--                                                 manual review of a city-day
--                                                 still being collected.
--   scripts/weather_evidence_recovery.py:33-103 recover(prior, ...): called
--                                                 by no script, workflow or
--                                                 tool (only its tests).
--   scripts/weather_outcomes.py:1194-1205       _existing_evidence selects no
--                                                 raw_payload; 14 days daily
--                                                 (pipeline_daily.yml:123), 3
--                                                 intraday (pipeline_intraday
--                                                 .yml:270), and a city-day
--                                                 whose newest evidence is
--                                                 verified is skipped (:1235-
--                                                 1238); its only other use of
--                                                 the review module is
--                                                 clock_defects on a fresh
--                                                 reply (:546).
--   sql/ad4_temperature_forward.sql:388-405     temperature_export returns
--                                                 to_jsonb(e), raw_payload
--                                                 included, of the verified
--                                                 evidence of every city-day a
--                                                 registered model has a
--                                                 temperature call on, at any
--                                                 age; scripts/temperature_
--                                                 evaluate.py and tools/
--                                                 wxpredict/temperature_points
--                                                 .py:16-30 read raw_payload of
--                                                 those points. No script or
--                                                 workflow calls it (only
--                                                 tests/database/temperature-
--                                                 forward.cjs). The view never
--                                                 offers a city-day with a
--                                                 temperature call, so those
--                                                 rows keep raw_payload.
--   v_verified_weather_outcomes                 reads e.* but returns twelve
--     (20260913100000:70-85)                      columns, not raw_payload.
--   sql/ad4_bands_markets_history.sql:171,      record_status, captured_at,
--     ad4_outcome_health_shared_resolution.sql:   count(*): kept.
--     27, the freshness index (20261009210000:
--     112)
--   web/lib/proprietaryExport.ts:53             the operator's export of the
--                                                 table as it stands.
--   scripts/mirror_to_repo.py:165               the mirror's copy, taken
--                                                 before the strip, holds every
--                                                 raw_payload as it was.
--
-- ---------------------------------------------------------------------------
-- 2. checkpoint_context_payloads: prediction_checkpoints.predictive_context
--    minus early_forecast_audit, ensemble_early and forecast_input
-- ---------------------------------------------------------------------------
-- Offered: a row whose predictive_context is an object holding any of the
-- three keys, except the first call of its slot (city, date, checkpoint;
-- earliest decided_at, then checkpoint_id) when it has no
-- arbdesk_private.original_side_calls row. The caller cuts on decided_at:
-- before yesterday's UTC midnight (the dataset's whole_utc_days, keep 1).
-- Every other key and column stays. The mirror appends the table by decided_at
-- (scripts/mirror_to_repo.py:101); the dataset is mirror_first and the prune
-- refuses a row decided since yesterday's UTC midnight. The checkpoint_rows
-- dataset (prune_prediction_checkpoints) is unchanged: it still exports the
-- whole row at 7 days, and for a row this strips, its file holds the row
-- without the three keys; the keys are in this dataset's file and in the
-- mirror.
--
-- WHO READS THE THREE KEYS (grep of sql/, supabase/, scripts/, web/, tools/,
-- n8n/ and .github/ for each key's name):
--   scripts/tick.py:296-336                     writes them on the row it is
--                                                 about to insert.
--   scripts/ensemble_early.py:90 (capture)      the row the tick is freezing
--     and scripts/predictive_product.py:157-172   or a row it builds itself.
--   scripts/day_max_prediction.py:92-93         forecast_input.run_at of calls
--     (signal_for), and publish_day_max_          frozen within MAX_AGE_MIN
--     prediction (20261112071521:91-93)           (90) minutes (:23, :55).
--   tools/wxpredict/shared_weather_live.py:20   calls decided in the last 5
--     (shared_weather_inputs, sql/ad4_shared_     minutes; temperature_
--     weather_forward.sql:88), temperature_        references reads the same 5
--     references (sql/ad4_temperature_forward      minutes (:139-141).
--     .sql:139-170)
--   arbdesk_private.original_side_source        forecast_input's run_at and
--     (20261112133331:41-120; :86-88), reached    inputs_newest_run_at decide a
--     from a live row by original_side_           first call's eligibility, and
--     projection (20261111214539:917-926),        full_source_sha256 hashes the
--     register_original_side_call (sql/ad4_       whole row. A registered call
--     original_side_retire_sealed.sql:392-        reads its stored row
--     409) and the source parts (sql/ad4_         (original_side_calls); a call
--     original_side_source_parts.sql:93-104)      that is not first raises
--                                                 before it reads the context
--                                                 (:54-55). So the view never
--                                                 offers a first call without
--                                                 an original_side_calls row.
--   scripts/predictive_validation.py:385-397,   30 days, through scripts/
--     309, and the fits it feeds (early_city_     checkpoint_history.py: the
--     adaptation, ensemble_early.fit, wx_city_    database's rows and the
--     calibration, city_model_selection)          mirror's older ones. read()
--                                                 now puts the three keys back
--                                                 on every database row this
--                                                 dataset stripped, from the
--                                                 mirror's copy of the same
--                                                 call (the record names each
--                                                 row and its keys), so the
--                                                 rows are those it read
--                                                 before (tests/
--                                                 test_more_payload_strips.py).
--   tools/wxpredict/pre_day_*.py, current_      the mirror's files, not the
--     calls.py, early_city_adaptation.py:33-58    database.
--     (older_mirrored_calls)
--   web/components/CityPredictionValidation     predictive_validation's
--     .tsx:167, web/lib/cityValidation.ts:25      published report.
--
-- ---------------------------------------------------------------------------
-- 3. market_rules: prune_market_rules' floor 30 -> 16
-- ---------------------------------------------------------------------------
-- Restated from sql/ad4_bands_markets_history.sql with only the floor, its
-- message and the comment changed. Every reader of markets.rules_text is
-- listed there; the one with a window is weather_outcomes (14 days daily,
-- skipping a city-day whose newest evidence is verified before it reads the
-- rules, and the view offers only such city-days); the mirror copies a market
-- 9 days after its date (the prune still refuses a younger one). 16 keeps 15
-- whole days, a day over the 14.
--
-- Left out: nothing of these tables is deleted, so request_reclaim is not
-- asked (the archive's TABLES entries say reclaim False); the space comes back
-- when the tables are rewritten.
--
-- Idempotent and re-runnable. Deletes no row.

-- ---------------------------------------------------------------------------
-- 1. What left: per row and column, the keys, the date, both sha256s, length
-- ---------------------------------------------------------------------------
create table if not exists public.archived_more_payload_parts (
  dataset        text        not null check (dataset in ('evidence_raw_payloads','checkpoint_context_payloads')),
  row_key        text        not null check (row_key <> ''),
  column_name    text        not null check (column_name in ('raw_payload','predictive_context')),
  row_date       date        not null,
  moved_keys     text[]               check (moved_keys is null or cardinality(moved_keys) > 0),
  full_sha256    text        not null check (full_sha256 ~ '^[0-9a-f]{64}$'),
  moved_sha256   text        not null check (moved_sha256 ~ '^[0-9a-f]{64}$'),
  moved_bytes    integer     not null check (moved_bytes > 0),
  archived_at    timestamptz not null default clock_timestamp(),
  primary key (dataset, row_key, column_name),
  -- a whole column moved: the part is the column's own text
  constraint archived_more_payload_parts_whole check (moved_keys is not null or moved_sha256 = full_sha256)
);
create index if not exists archived_more_payload_parts_date
  on public.archived_more_payload_parts (dataset, row_date);
comment on table public.archived_more_payload_parts is
  'For every weather_resolution_evidence.raw_payload or prediction_checkpoints.predictive_context whose bulky content left through the verified archive (datasets evidence_raw_payloads, checkpoint_context_payloads): the row (evidence_id or checkpoint_id), its for_date or target_date, the keys moved (null when the whole column was replaced by ''{}''), the sha256 (UTF-8 text) of the whole column as it was and of the moved part, and the part''s length. The column is restored exactly as column || part::jsonb. Written only by the two prunes, in the same statement as the update; scripts/checkpoint_history.py reads it to put the keys back from the mirror. Append-only; never pruned. Service role reads only (sql/ad4_more_payload_strips.sql).';

drop trigger if exists archived_more_payload_parts_immutable on public.archived_more_payload_parts;
create trigger archived_more_payload_parts_immutable before update or delete on public.archived_more_payload_parts
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists archived_more_payload_parts_no_truncate on public.archived_more_payload_parts;
create trigger archived_more_payload_parts_no_truncate before truncate on public.archived_more_payload_parts
  for each statement execute function arbdesk_private.immutable_record();
alter table public.archived_more_payload_parts enable row level security;
revoke all on public.archived_more_payload_parts from public, anon, authenticated, service_role;
grant select on public.archived_more_payload_parts to service_role;

-- ---------------------------------------------------------------------------
-- 2. What the two tables hold, read when called (logged once below)
-- ---------------------------------------------------------------------------
create or replace function public.more_payload_receipt()
returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  out jsonb := jsonb_build_object('read_at',clock_timestamp());
  t text; rel regclass;
begin
  foreach t in array array['weather_resolution_evidence','prediction_checkpoints'] loop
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
  if to_regclass('public.v_prunable_evidence_raw_payloads') is not null then
    out := out || jsonb_build_object('archivable_evidence_15_days',(select jsonb_build_object(
      'rows',count(*),'text_bytes',coalesce(sum(octet_length(raw_moved)),0))
      from public.v_prunable_evidence_raw_payloads));
  end if;
  if to_regclass('public.v_prunable_checkpoint_contexts') is not null then
    out := out || jsonb_build_object('archivable_contexts_before_yesterday',(select jsonb_build_object(
      'rows',count(*),'text_bytes',coalesce(sum(octet_length(context_moved)),0))
      from public.v_prunable_checkpoint_contexts
     where decided_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day'));
  end if;
  out := out || jsonb_build_object('parts_archived',(select coalesce(jsonb_object_agg(dataset,n),'{}'::jsonb)
    from (select dataset,count(*) n from public.archived_more_payload_parts group by dataset) x));
  return out;
end $fn$;
comment on function public.more_payload_receipt() is
  'Read-only: what weather_resolution_evidence and prediction_checkpoints hold (heap, toast, indexes, live and dead rows), what the archive may take from each at its floor (rows and the moved parts'' text bytes) and how many parts it has taken per dataset. Changes nothing (sql/ad4_more_payload_strips.sql).';
revoke all on function public.more_payload_receipt() from public,anon,authenticated;
grant execute on function public.more_payload_receipt() to service_role;

-- ---------------------------------------------------------------------------
-- 3. The prunes: strip only what the archive holds, and prove it comes back
-- ---------------------------------------------------------------------------
-- They read the views of section 4 when called; each refuses while its view
-- is not installed.
create or replace function public.prune_evidence_raw_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_today date := (now() at time zone 'UTC')::date;
  v_before date;
  -- The mirror appends the table by captured_at up to the last UTC midnight;
  -- a row captured since the start of yesterday (UTC) may not be in it yet.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<15 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 15: weather_outcomes revisits 14 days of evidence');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('evidence_raw_payloads','weather_resolution_evidence')) then
    return jsonb_build_object('ok',false,'error','a signed weather_resolution_evidence dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_evidence_raw_payloads') is null then
    return jsonb_build_object('ok',false,'error','weather_resolution_evidence or temperature_calls is not installed here');
  end if;
  v_before := least(coalesce(p_before,v_today-p_keep_days),v_today-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.weather_resolution_evidence in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where captured_at >= v_unmirrored)
    into v_doomed,v_young
    from public.v_prunable_evidence_raw_payloads where for_date<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- Claimed here, after every refusal, and given straight back. One
  -- statement: record each part, empty the same column of the same rows, and
  -- check from the updated rows that '{}' || part is the column as it was, by
  -- sha256.
  perform set_config('arbdesk.stripping','weather_resolution_evidence',true);
  with v as materialized (
    select * from public.v_prunable_evidence_raw_payloads where for_date<v_before
  ), ins as (
    insert into public.archived_more_payload_parts
      (dataset,row_key,column_name,row_date,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'evidence_raw_payloads',evidence_id,'raw_payload',for_date,null,raw_sha256,
           encode(sha256(convert_to(raw_moved,'UTF8')),'hex'),octet_length(convert_to(raw_moved,'UTF8'))
      from v
    returning row_key
  ), upd as (
    update public.weather_resolution_evidence e
       set raw_payload = '{}'::jsonb
      from v
     where e.evidence_id=v.evidence_id
    returning e.evidence_id,e.raw_payload
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from v join upd u on u.evidence_id=v.evidence_id
           where u.raw_payload <> '{}'::jsonb
              or encode(sha256(convert_to((u.raw_payload || v.raw_moved::jsonb)::text,'UTF8')),'hex')
                   is distinct from v.raw_sha256
              or encode(sha256(convert_to(v.raw_moved,'UTF8')),'hex') is distinct from v.raw_sha256)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.stripping','',true);
  if v_stripped<>v_doomed or v_recorded<>v_doomed or v_bad<>0 then
    raise exception 'prune_evidence_raw_payloads: counted %, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every emptied raw_payload; every evidence row stays with its verdict, station, source and payload_sha256, and archived_more_payload_parts keeps each column''s sha256 and length');
end $fn$;
comment on function public.prune_evidence_raw_payloads(integer,boolean,date,bigint) is
  'Replaces raw_payload with ''{}'' on the weather evidence rows v_prunable_evidence_raw_payloads offers dated before the cutoff, once the archive (dataset evidence_raw_payloads) holds their text: 15-day floor, explicit dry run, the archive''s exact count for a commit, no signed weather_resolution_evidence dataset, no row captured since yesterday''s UTC midnight, a two-second lock limit and a lock, the transaction-local arbdesk.stripping exemption claimed only around its own update, each column''s sha256 and length recorded in the same statement, and a rollback unless every moved part hashes to the column as it was. Deletes no row (sql/ad4_more_payload_strips.sql).';
revoke all on function public.prune_evidence_raw_payloads(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_evidence_raw_payloads(integer,boolean,date,bigint) to service_role;

create or replace function public.prune_checkpoint_context_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror appends the table by decided_at up to the last UTC midnight; a
  -- row decided since the start of yesterday (UTC) may not be in it yet. The
  -- archive passes that midnight as p_before (whole UTC days, keep 1).
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<1 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 1: the tick and the original-side readers read calls of the last 90 minutes');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('checkpoint_context_payloads','checkpoint_rows','prediction_checkpoints')) then
    return jsonb_build_object('ok',false,'error','a signed checkpoint dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_checkpoint_contexts') is null then
    return jsonb_build_object('ok',false,'error','prediction_checkpoints is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.prediction_checkpoints in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where decided_at >= v_unmirrored)
    into v_doomed,v_young
    from public.v_prunable_checkpoint_contexts where decided_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- Claimed here, after every refusal, and given straight back. One
  -- statement: record each part, strip the same keys from the same rows, and
  -- check from the updated rows that predictive_context || part is the context
  -- as it was, by sha256.
  perform set_config('arbdesk.stripping','prediction_checkpoints',true);
  with v as materialized (
    select v.*,(select array_agg(k order by k) from jsonb_object_keys(v.context_moved::jsonb) k) as keys
      from public.v_prunable_checkpoint_contexts v where decided_at<v_before
  ), ins as (
    insert into public.archived_more_payload_parts
      (dataset,row_key,column_name,row_date,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'checkpoint_context_payloads',checkpoint_id::text,'predictive_context',target_date,keys,
           context_sha256,context_moved_sha256,octet_length(convert_to(context_moved,'UTF8'))
      from v
    returning row_key
  ), upd as (
    update public.prediction_checkpoints p
       set predictive_context = p.predictive_context - v.keys
      from v
     where p.checkpoint_id=v.checkpoint_id
    returning p.checkpoint_id,p.predictive_context
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from v join upd u on u.checkpoint_id=v.checkpoint_id
           where encode(sha256(convert_to((u.predictive_context || v.context_moved::jsonb)::text,'UTF8')),'hex')
                   is distinct from v.context_sha256
              or encode(sha256(convert_to(v.context_moved,'UTF8')),'hex') is distinct from v.context_moved_sha256
              or u.predictive_context ?| v.keys)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.stripping','',true);
  if v_stripped<>v_doomed or v_recorded<>v_doomed or v_bad<>0 then
    raise exception 'prune_checkpoint_context_payloads: counted %, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped key; every call row stays with every other column and key, and archived_more_payload_parts keeps each part''s keys, date, sha256 and length');
end $fn$;
comment on function public.prune_checkpoint_context_payloads(integer,boolean,timestamptz,bigint) is
  'Strips early_forecast_audit, ensemble_early and forecast_input from predictive_context of the calls v_prunable_checkpoint_contexts offers decided before the cutoff, once the archive (dataset checkpoint_context_payloads) holds them: 1-day floor (the archive passes yesterday''s UTC midnight), explicit dry run, the archive''s exact count for a commit, no signed checkpoint dataset, no call decided since yesterday''s UTC midnight, a two-second lock limit and a lock, the transaction-local arbdesk.stripping exemption claimed only around its own update, each part''s keys, date, sha256 and length recorded in the same statement, and a rollback unless every changed context || its part hashes to the context as it was. Deletes no row (sql/ad4_more_payload_strips.sql).';
revoke all on function public.prune_checkpoint_context_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_checkpoint_context_payloads(integer,boolean,timestamptz,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 4. What the archive exports and the prunes strip
-- ---------------------------------------------------------------------------
-- A part is Postgres's own text of what moves, with its sha256, beside the
-- sha256 of the whole column. Each view is stable for a night: a row enters
-- only on what was there before today's UTC midnight (or, for a call, on the
-- original-side record), and a newer row that changes that makes the prune's
-- count differ and the prune refuse.
do $migration$
begin
  if to_regclass('public.weather_resolution_evidence') is null
     or to_regclass('public.temperature_calls') is null then return; end if;
  execute $view$create or replace view public.v_prunable_evidence_raw_payloads
with (security_invoker=true) as
select e.evidence_id,e.city_key,e.for_date,e.record_status,e.parser_version,e.captured_at,e.payload_sha256,
       encode(sha256(convert_to(e.raw_payload::text,'UTF8')),'hex') as raw_sha256,
       e.raw_payload::text as raw_moved
  from public.weather_resolution_evidence e
 where e.for_date < (now() at time zone 'UTC')::date - 15
   and jsonb_typeof(e.raw_payload)='object'
   and e.raw_payload <> '{}'::jsonb
   and exists(select 1 from (select x.record_status,x.captured_at from public.weather_resolution_evidence x
                              where x.city_key=e.city_key and x.for_date=e.for_date
                              order by x.captured_at desc,x.evidence_id desc limit 1) newest
               where newest.record_status='verified'
                 and newest.captured_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC'))
   and not exists(select 1 from public.temperature_calls t
                   where t.city_key=e.city_key and t.target_date=e.for_date)$view$;
  comment on view public.v_prunable_evidence_raw_payloads is
    'Weather evidence dated before the UTC date 15 days ago whose city-day''s newest evidence is verified and was captured before today''s UTC midnight, on a city-day with no temperature call (temperature_export returns those rows whole), with raw_payload a non-empty object: its whole text with its sha256. The caller cuts on for_date (15 days at least). What the archive exports (dataset evidence_raw_payloads) and prune_evidence_raw_payloads replaces with ''{}''. Service role only (sql/ad4_more_payload_strips.sql).';
  revoke all on public.v_prunable_evidence_raw_payloads from public,anon,authenticated;
  grant select on public.v_prunable_evidence_raw_payloads to service_role;
end $migration$;

do $migration$
declare v text;
begin
  if to_regclass('public.prediction_checkpoints') is null
     or not exists(select 1 from pg_attribute where attrelid=to_regclass('public.prediction_checkpoints')
                    and attname='predictive_context' and not attisdropped) then return; end if;
  v := $view$create or replace view public.v_prunable_checkpoint_contexts
with (security_invoker=true) as
select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.decided_at,
       encode(sha256(convert_to(p.predictive_context::text,'UTF8')),'hex') as context_sha256,
       m.part::text as context_moved,
       encode(sha256(convert_to(m.part::text,'UTF8')),'hex') as context_moved_sha256
  from public.prediction_checkpoints p
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(p.predictive_context)='object' then p.predictive_context end) e
                       where e.key in ('early_forecast_audit','ensemble_early','forecast_input')) m
 where m.part is not null$view$;
  -- A first call with no stored original-side row is rebuilt from this live
  -- row (original_side_source); it keeps its context. With no original-side
  -- record installed nothing rebuilds it.
  if to_regclass('arbdesk_private.original_side_calls') is not null then
    v := v || $view$
   and (exists(select 1 from public.prediction_checkpoints e
                where e.city_key=p.city_key and e.target_date=p.target_date and e.checkpoint=p.checkpoint
                  and (e.decided_at,e.checkpoint_id)<(p.decided_at,p.checkpoint_id))
        or exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=p.checkpoint_id))$view$;
  end if;
  execute v;
  execute $c$comment on view public.v_prunable_checkpoint_contexts is
  'Prediction checkpoint calls whose predictive_context holds early_forecast_audit, ensemble_early or forecast_input, except the first call of a slot with no original_side_calls row (original_side_source rebuilds it from the live row): those keys as text with their sha256 and the sha256 of the whole context. The caller cuts on decided_at (before yesterday''s UTC midnight). What the archive exports (dataset checkpoint_context_payloads) and prune_checkpoint_context_payloads strips. Service role only (sql/ad4_more_payload_strips.sql).'$c$;
  revoke all on public.v_prunable_checkpoint_contexts from public,anon,authenticated;
  grant select on public.v_prunable_checkpoint_contexts to service_role;
end $migration$;

-- The receipt, once, so the next step has numbers, not estimates.
do $migration$
begin
  if to_regprocedure('public.log_ingest(text,text,integer,jsonb)') is not null then
    perform public.log_ingest('more_payload_receipt','ok',0,public.more_payload_receipt());
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 5. prune_market_rules as sql/ad4_bands_markets_history.sql installed it,
--    with one change: the floor is 16, not 30
-- ---------------------------------------------------------------------------
create or replace function public.prune_market_rules(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  -- The mirror copies a market CLOSED_AFTER_DAYS (9) after its date.
  v_unmirrored date := current_date - 9;
  v_doomed bigint; v_young bigint; v_kept bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<16 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 16: weather_outcomes revisits 14 days and the mirror copies a market 9 days after its date');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('market_rules','markets')) then
    return jsonb_build_object('ok',false,'error','a signed markets dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_market_rules') is null then
    return jsonb_build_object('ok',false,'error','markets or weather_resolution_evidence is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.markets in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where resolution_date >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_market_rules where resolution_date<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- The hash and length first, from the same rows the update takes.
  insert into public.market_rules_archived (market_id,rules_sha256,rules_bytes,rules_fetched_at)
  select v.market_id,v.rules_sha256,octet_length(convert_to(v.rules_text,'UTF8')),v.rules_fetched_at
    from public.v_prunable_market_rules v
   where v.resolution_date<v_before;
  get diagnostics v_kept = row_count;
  update public.markets m set rules_text=null
    from public.market_rules_archived a
   where a.market_id=m.market_id
     and m.resolution_date<v_before
     and m.rules_text is not null
     and encode(sha256(convert_to(m.rules_text,'UTF8')),'hex')=a.rules_sha256;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed or v_kept<>v_doomed then
    raise exception 'prune_market_rules: counted %, recorded %, cleared %; rollback',v_doomed,v_kept,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every cleared rules text; the market row stays and market_rules_archived keeps its sha256 and length');
end $fn$;
comment on function public.prune_market_rules(integer,boolean,date,bigint) is
  'Clears markets.rules_text for the markets v_prunable_market_rules offers dated before the cutoff, once the archive (dataset market_rules) holds them: 16-day floor (27 Dec; 30 before), explicit dry run, the archive''s exact count for a commit, no signed markets dataset, no market the mirror may not have copied yet, a two-second lock limit and a lock, the sha256 and length recorded first, and a count check that rolls back. The market row stays (sql/ad4_bands_markets_history.sql, sql/ad4_more_payload_strips.sql).';
revoke all on function public.prune_market_rules(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_market_rules(integer,boolean,date,bigint) to service_role;

do $migration$
begin
  if to_regclass('public.v_prunable_market_rules') is null then return; end if;
  execute $c$comment on view public.v_prunable_market_rules is
  'Closed markets whose rules_text no database reader reads again: the city-day''s newest weather evidence is verified (weather_outcomes skips it), every temperature call on the market is scored (temperature_score), and every original-side call that reaches the market has a rule receipt by its freeze (original_side_source reads the text only without one); all as of today''s UTC midnight. The caller cuts on resolution_date (16 days at least; sql/ad4_more_payload_strips.sql). What the archive exports (dataset market_rules) and prune_market_rules clears. Service role only.'$c$;
end $migration$;

-- ---------------------------------------------------------------------------
-- 6. Routine autovacuum and an SLA; no reclaim request, no rewrite
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['weather_resolution_evidence','prediction_checkpoints'] loop
    if to_regclass('public.'||t) is not null then
      execute format('alter table public.%I set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)',t);
    end if;
  end loop;
end $$;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_evidence_raw_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_checkpoint_context_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
