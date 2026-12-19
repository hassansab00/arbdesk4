-- FORECAST HISTORY PART 2: THE WEATHER MODEL'S FORWARD PREDICTIONS AND THE
-- HIT TOURNAMENT'S FROZEN FORECASTS KEEP A RECENT WINDOW; THE OLDER ROWS
-- LEAVE THROUGH THE VERIFIED ARCHIVE (22 Dec; Hassan, 15 Dec: "Supabase keeps
-- recent data only, full history in the private archive, the platform reads
-- history from the archive"; 18 Dec: all history out of Supabase before
-- 28 Dec, no shorter keep that loses history).
--
-- Each table gets what s10_shadow_checkpoints got (ad4_s10_shadow_archive.sql):
-- a service-role view carrying every column (what the archive exports and the
-- prune deletes) and a prune with the floor, an explicit dry run, the
-- archive's exact count for a commit, no signed manifest, no row the mirror
-- may not have yet, a lock, and a count check that rolls back. Neither table
-- carries the append-only guard, so neither prune claims its exemption.
--
-- * derived_model_forecast, 3 days by for_date. Its readers, read one by one
--   (docs/PLAN_PROGRESS.md, 22 Dec):
--     v_model_forecast_current, v_model_disagreement   for_date >= current_date-1
--     scripts/probability_engine.py                    for_date >= UTC yesterday
--     the model_payloads strip (rows stay)             for_date < current_date-2
--     v_data_freshness, v_learning_state               max(run_at) (count: below)
--     scripts/weather_model.py                         writes for_date >= today only
--     scripts/model_promotion.py                       every row: now through
--                                                      scripts/forecast_history.py,
--                                                      the database's rows plus the
--                                                      archive's model_predictions files
--     v_model_forecast_skill (_live under the page     every row, joined to
--     cache, ad4_89)                                   derived_city_day_features
--   The skill view keeps every row through derived_model_forecast_scored: the
--   five columns it reads of every row the prune removes, written by the
--   prune in the same transaction as the delete. The view reads the table and
--   this copy together and joins the outcome as it stands now, so a repaired
--   day's outcome reaches the archived rows too (a frozen sum would not).
--   v_learning_state's prediction count counts the rows the database still
--   holds; nothing but the synthesis capture reads it.
--
-- * derived_hit_forecasts, 41 days by for_date. v_hit_forecasts serves its
--   rows for the days the forecast tables no longer hold (3 days and 2);
--   freeze_hit_forecasts rewrites only the days they hold. The one reader of
--   older days, scripts/hit_tournament.py (120 days), now reads them through
--   scripts/forecast_history.py: the database's rows plus the archive's
--   hit_forecasts files. The mirror copies the table by for_date once a day
--   is 40 days old (mirror_to_repo, "closed"), so 41. The prune refuses
--   while either forecast table holds a day before the cutoff (the freeze
--   would write it back), and a row frozen since yesterday's UTC midnight
--   (the mirror's copy of its day would be older than the row).
--
-- Idempotent and re-runnable; a table that is not installed here leaves its
-- view out and its prune refuses. Nothing is dropped.

-- ---------------------------------------------------------------------------
-- 1. derived_model_forecast
-- ---------------------------------------------------------------------------
create table if not exists public.derived_model_forecast_scored (
  city_key        text        not null,
  for_date        date        not null,
  run_at          timestamptz not null,
  lead_days       int,
  predicted_max_c numeric,
  nws_max_c       numeric,
  prev_max_c      numeric
);
comment on table public.derived_model_forecast_scored is
  'What v_model_forecast_skill reads of every derived_model_forecast row the archive removed: written by prune_model_predictions in the same transaction as the delete, never updated. The whole rows are in the archive''s model_predictions files (sql/ad4_forecast_history_2.sql).';
alter table public.derived_model_forecast_scored enable row level security;
revoke all on public.derived_model_forecast_scored from public, anon, authenticated;
grant select on public.derived_model_forecast_scored to service_role;

do $migration$
begin
  if to_regclass('public.derived_model_forecast') is null then return; end if;
  execute $view$create or replace view public.v_prunable_model_predictions
with (security_invoker=true) as
select jsonb_build_array(f.city_key,f.for_date,f.run_at)::text as model_prediction_key,
       f.city_key,f.for_date,f.run_at,f.lead_days,f.predicted_max_c,f.nws_max_c,f.prev_max_c,
       f.prev_source,f.contributions,f.inputs,f.model_mae_c,f.persistence_mae_c,
       f.beats_persistence,f.predicted_at,f.model_version
from public.derived_model_forecast f$view$;
  execute $c$comment on view public.v_prunable_model_predictions is
  'The weather model''s forward predictions with the three-column key joined into one to page on; the caller cuts on for_date (3 days at least: v_model_forecast_current reads from yesterday). What the archive exports and prune_model_predictions deletes. Service role only.'$c$;
  revoke all on public.v_prunable_model_predictions from public,anon,authenticated;
  grant select on public.v_prunable_model_predictions to service_role;
end $migration$;

-- v_model_forecast_skill (ad4_25), every row: the table's and the archived
-- rows' copy, the same columns and the same outcome join, so it answers as
-- if nothing had been pruned. Under the page cache (ad4_89) the definition
-- is v_model_forecast_skill_live and the page reads the stored copy of it;
-- without the cache it is v_model_forecast_skill itself.
do $migration$
declare
  v_target text;
  v_opts   text;
begin
  if to_regclass('public.derived_model_forecast') is null
     or to_regclass('public.derived_city_day_features') is null then return; end if;
  if to_regclass('public.v_model_forecast_skill_live') is not null then
    v_target := 'v_model_forecast_skill_live';
  elsif to_regclass('public.v_model_forecast_skill') is not null
        and to_regclass('public.mv_model_forecast_skill') is null then
    v_target := 'v_model_forecast_skill';
  else
    return;
  end if;
  -- create or replace sets the view's options to those it names: keep the
  -- ones it has (security_invoker or not), as ad4_89 does when it copies.
  select coalesce(' with (' || array_to_string(c.reloptions, ', ') || ')', '') into v_opts
    from pg_class c where c.oid = to_regclass('public.' || v_target);
  execute format($v$create or replace view public.%I%s as
    select
      m.city_key,
      m.lead_days,
      count(*)::int                                        as n_days,
      round(avg(abs(m.predicted_max_c - o.max_c)), 2)      as model_mae_c,
      round(avg(m.predicted_max_c - o.max_c), 2)           as model_bias_c,
      round(avg(abs(m.nws_max_c - o.max_c)), 2)            as nws_mae_c,
      round(avg(abs(m.prev_max_c - o.max_c)), 2)           as persistence_mae_c,
      (avg(abs(m.predicted_max_c - o.max_c)) < avg(abs(m.nws_max_c - o.max_c)))  as beat_nws,
      (avg(abs(m.predicted_max_c - o.max_c)) < avg(abs(m.prev_max_c - o.max_c))) as beat_persistence
    from (select city_key, lead_days, for_date, predicted_max_c, nws_max_c, prev_max_c
            from public.derived_model_forecast
          union all
          select city_key, lead_days, for_date, predicted_max_c, nws_max_c, prev_max_c
            from public.derived_model_forecast_scored) m
    join public.derived_city_day_features o
      on o.city_key = m.city_key and o.obs_date = m.for_date and o.n_obs >= 12
    where m.predicted_max_c is not null
    group by m.city_key, m.lead_days$v$, v_target, v_opts);
end $migration$;

create or replace function public.prune_model_predictions(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_kept bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<3 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 3: v_model_forecast_current and the probability engine read from yesterday');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('model_predictions','derived_model_forecast')) then
    return jsonb_build_object('ok',false,'error','a signed model forecast dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_model_predictions') is null then
    return jsonb_build_object('ok',false,'error','derived_model_forecast is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_model_forecast in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where predicted_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_model_predictions where for_date<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- The skill view's copy first, from the same rows the delete takes.
  insert into public.derived_model_forecast_scored
    (city_key,for_date,run_at,lead_days,predicted_max_c,nws_max_c,prev_max_c)
  select f.city_key,f.for_date,f.run_at,f.lead_days,f.predicted_max_c,f.nws_max_c,f.prev_max_c
    from public.derived_model_forecast f where f.for_date<v_before;
  get diagnostics v_kept = row_count;
  delete from public.derived_model_forecast f where f.for_date<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed or v_kept<>v_doomed then
    raise exception 'prune_model_predictions: counted %, scored copy %, deleted %; rollback',v_doomed,v_kept,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed prediction; derived_model_forecast_scored keeps what the skill view reads of each');
end $fn$;
revoke all on function public.prune_model_predictions(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_model_predictions(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 2. derived_hit_forecasts
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.derived_hit_forecasts') is null then return; end if;
  execute $view$create or replace view public.v_prunable_hit_forecasts
with (security_invoker=true) as
select jsonb_build_array(f.city_key,f.for_date,f.lane,f.model,f.known_at)::text as hit_forecast_key,
       f.city_key,f.for_date,f.lane,f.model,f.forecast_max_c,f.known_at,f.frozen_at,f.source_table
from public.derived_hit_forecasts f$view$;
  execute $c$comment on view public.v_prunable_hit_forecasts is
  'The hit tournament''s frozen forecasts with the five-column key joined into one to page on; the caller cuts on for_date (41 days at least: the mirror copies a day once it is 40 days old; hit_tournament reads older days from the archive). What the archive exports and prune_hit_forecasts deletes. Service role only.'$c$;
  revoke all on public.v_prunable_hit_forecasts from public,anon,authenticated;
  grant select on public.v_prunable_hit_forecasts to service_role;
end $migration$;

create or replace function public.prune_hit_forecasts(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
  v_fc_from date; v_models_from date;
begin
  if p_keep_days is null or p_keep_days<41 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 41: the mirror copies a day once it is 40 days old');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('hit_forecasts','derived_hit_forecasts')) then
    return jsonb_build_object('ok',false,'error','a signed hit forecast dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_hit_forecasts') is null then
    return jsonb_build_object('ok',false,'error','derived_hit_forecasts is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_hit_forecasts in share row exclusive mode;
  end if;
  -- freeze_hit_forecasts rewrites every day its source table still holds:
  -- a pruned day either table holds would come back.
  if to_regclass('public.weather_forecasts') is not null then
    execute 'select min(for_date) from public.weather_forecasts' into v_fc_from;
  end if;
  if to_regclass('public.weather_forecast_models') is not null then
    execute 'select min(for_date) from public.weather_forecast_models' into v_models_from;
  end if;
  select count(*),count(*) filter(where frozen_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_hit_forecasts where for_date<v_before;
  if (v_fc_from is not null and v_fc_from<v_before) or (v_models_from is not null and v_models_from<v_before) then
    return jsonb_build_object('ok',false,'error','a forecast table still holds days before the cutoff; freeze_hit_forecasts would write them back',
                              'would_delete',v_doomed);
  end if;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  delete from public.derived_hit_forecasts f where f.for_date<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_hit_forecasts: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed frozen forecast');
end $fn$;
revoke all on function public.prune_hit_forecasts(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_hit_forecasts(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 3. Routine autovacuum, a reclaim receipt and an SLA for each, no rewrite
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['derived_model_forecast','derived_hit_forecasts'] loop
    if to_regclass('public.'||t) is not null then
      execute format('alter table public.%I set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)',t);
    end if;
  end loop;
end $$;

create or replace function public.request_reclaim(p_table text)
returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $$
declare
  v_allowed constant text[] := array[
    'research_captures','paper_resolution_evidence','book_snapshots','edges',
    'weather_observations','weather_forecasts','trades_observed','decisions',
    'paper_book_evidence','weather_forecast_features','signals',
    'weather_forecast_models','band_probabilities','derived_city_correlation',
    'derived_model_forecast','live_capture','derived_forecast_skill_model',
    'ingest_log','variant_shadow_checkpoints','prediction_checkpoints',
    's10_shadow_checkpoints','derived_band_day_volume','weather_resolution_attempts',
    'derived_forecast_latest','derived_forecast_skill','resolution_verdicts',
    'derived_hit_forecasts'];
begin
  if p_table is null or not(p_table=any(v_allowed)) then
    raise exception 'request_reclaim: % is not a table the archive prunes',p_table using errcode='22023';
  end if;
  perform public.log_ingest('request_reclaim','ok',0,
    jsonb_build_object('table',p_table,'mode','autovacuum','completed',false));
  return jsonb_build_object('ok',true,'table',p_table,'mode','autovacuum','completed',false);
end $$;
comment on function public.request_reclaim(text) is
  'Acknowledges ordinary autovacuum maintenance after archive pruning. Does not schedule a full rewrite or claim completed space reclamation.';
revoke all on function public.request_reclaim(text) from public, anon, authenticated;
grant execute on function public.request_reclaim(text) to service_role;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_model_predictions', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_hit_forecasts', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
