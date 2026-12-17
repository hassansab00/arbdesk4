-- S10'S SHADOW CALLS LEAVE THROUGH THE VERIFIED ARCHIVE AFTER A WEEK; THE
-- OLDER DAYS ARE READ FROM THE PRIVATE MIRROR (17 Dec; Hassan, 15 Dec:
-- "Supabase keeps recent data only, full history in the private archive, the
-- platform reads history from the archive"; 17 Dec: "Move all five", the
-- whole-history tables, s10_shadow_checkpoints among them).
--
-- s10_shadow_checkpoints is append-only and was never pruned: 45.6 MiB in the
-- 17 Dec 02:36 UTC storage receipt. Its readers, read one by one
-- (docs/PLAN_PROGRESS.md, 17 Dec):
--   * scripts/strategy_learn.py        every rd1 row before today. It now reads
--                                      through scripts/checkpoint_history.py:
--                                      the database's rows plus the private
--                                      mirror's copy of every older day.
--   * scripts/s10_shadow.py            the tick's own rows, read back
--   * scripts/engine_replay_live.py    yesterday's decisions' city-days
--   * v_prediction_contract -> v_prediction_lineup, from current_date-7
--   * v_decision_prediction            a live decision's call; decisions
--                                      retire after 3 days
--   * record_model_versions()          decided in the last 2 days
-- The research tools read the mirror's copy, which keeps every row. So a row
-- may leave once its target_date is before current_date-7, the same floor as
-- prediction_checkpoints and variant_shadow_checkpoints
-- (ad4_checkpoint_tables_keep_a_week.sql). target_date never changes, so the
-- rows one cutoff offers are the same at the export and at the prune.
--
-- The guards are prune_variant_shadow's: the floor, an explicit dry run, the
-- archive's exact count, no signed manifest, no row the mirror may not have
-- yet (decided since the start of yesterday, UTC), and a committed prune held
-- while a live decision still names a doomed call (decisions.prediction_id
-- with prediction_source 's10_shadow_checkpoints'; that does not change which
-- rows are offered). The append-only guard lets the DELETE through only while
-- arbdesk.archiving names this table, transaction-local
-- (sql/ad4_70_archive_exemption.sql).
-- Idempotent; a fresh install from sql/ alone has no s10_shadow_checkpoints
-- (a migration creates it), and the view waits for it.

do $migration$
begin
  if to_regclass('public.s10_shadow_checkpoints') is null then return; end if;
  execute $view$create or replace view public.v_prunable_s10_shadow
with (security_invoker=true) as
select s.checkpoint_id,s.city_key,s.target_date,s.checkpoint,s.decided_at,s.local_decision_time,
       s.model_hour,s.model_version,s.contract,s.probs,s.top_band_id,s.top_prob,s.median_c,
       s.q10_c,s.q90_c,s.running_max_c,s.inputs,s.frozen_at
from public.s10_shadow_checkpoints s$view$;
  execute $c$comment on view public.v_prunable_s10_shadow is
  'S10 shadow calls; the caller cuts on target_date (7 days at least: v_prediction_lineup reads 7; strategy_learn reads older days from the private mirror). What the archive exports and prune_s10_shadow deletes; the prune refuses while a live decision names a doomed call. Service role only.'$c$;
  revoke all on public.v_prunable_s10_shadow from public,anon,authenticated;
  grant select on public.v_prunable_s10_shadow to service_role;
end $migration$;

create or replace function public.prune_s10_shadow(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_named bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: v_prediction_lineup reads 7 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('s10_shadow','s10_shadow_checkpoints')) then
    return jsonb_build_object('ok',false,'error','a signed s10 shadow dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_s10_shadow') is null then
    return jsonb_build_object('ok',false,'error','s10_shadow_checkpoints is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.s10_shadow_checkpoints in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where decided_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_s10_shadow where target_date<v_before;
  select count(*) into v_named from public.v_prunable_s10_shadow p
   where p.target_date<v_before
     and exists(select 1 from public.decisions d
                 where d.prediction_source='s10_shadow_checkpoints'
                   and d.prediction_id=p.checkpoint_id);
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before,
                              'named_by_decision',v_named);
  end if;
  if v_named>0 then
    return jsonb_build_object('ok',false,'error','a live decision still names calls in this range; the decisions archive retires it first',
                              'would_delete',v_doomed,'named_by_decision',v_named);
  end if;
  perform set_config('arbdesk.archiving','s10_shadow_checkpoints',true);
  delete from public.s10_shadow_checkpoints s
   where s.target_date<v_before
     and s.checkpoint_id in (select p.checkpoint_id from public.v_prunable_s10_shadow p
                              where p.target_date<v_before);
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed then
    raise exception 'prune_s10_shadow: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed call');
end $fn$;
revoke all on function public.prune_s10_shadow(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_s10_shadow(integer,boolean,date,bigint) to service_role;

-- S10's calls join the tables the archive prunes: routine autovacuum and a
-- reclaim receipt (sql/ad4_66_reclaim_archived_tables.sql), no rewrite.
do $$
declare t text;
begin
  foreach t in array array['s10_shadow_checkpoints'] loop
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
    's10_shadow_checkpoints'];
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
  ('archive_s10_shadow', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
