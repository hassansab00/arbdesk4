-- THE FULL CHECKPOINT ROWS LEAVE THROUGH THE VERIFIED ARCHIVE ONCE THEIR LAST
-- DATABASE READER IS DONE WITH THEM (13 Dec; Hassan chose the Supabase free
-- plan on 11 Dec). prediction_checkpoints is 105.5 MiB over about 19,802 rows
-- (storage_acceptance, 13 Dec 02:36 UTC), append-only and never pruned; about
-- 9.3 KB of a row's 12 KB of text is predictive_context (mirror, 18-19 Nov).
--
-- Its whole-history readers now read checkpoint_call_record, which keeps every
-- call's keys, ladder and market and is never pruned: the scoreboard, hit
-- record, city status and calibration views (20261213160000), the outcome
-- banking and fact_checkpoint_outcome's key (20261213190000), and
-- strategy_learn. The rest read a window (census of the code, 13 Dec):
--   * tools/wxpredict/forward_audit.py      target_date from today-35
--   * scripts/predictive_validation.py      target_date from today-30
--   * v_prediction_lineup (over the contract view) 7 days; day_review 4;
--     everything on the tick's path the current day or hours
-- So a row may leave once its target_date is 36 days back; the archive keeps
-- 40. target_date never changes, so the rows offered at one cutoff are the
-- same at the export and at the prune, and a later night finishes a stranded
-- export. Two views with no window and no reader in the code,
-- v_wx_frozen_learning and v_city_predictor_pairs, keep only what is left;
-- the mirror and the archive keep every row.
--
-- GUARDS on a committed prune, none of which changes which rows are offered:
--   * every doomed call is in checkpoint_call_record, copied exactly;
--   * fact_checkpoint_outcome no longer has a key to this table
--     (20261213190000 applied);
--   * no doomed call is the first call of its slot without its original-side
--     record (arbdesk_private.original_side_calls): the original-side history
--     builds an unregistered first call from this row on every read, so it
--     waits until register_original_side_call() has kept it;
--   * the rows have reached the mirror (decided before yesterday, UTC).
-- A dry run reports each count and never refuses for them.
-- The append-only guard lets a DELETE through only while arbdesk.archiving
-- names this table, transaction-local (sql/ad4_70_archive_exemption.sql).
-- A fresh install from sql/ alone has no prediction_checkpoints (it is a
-- migration's table): the view waits for it, and the prune says so.
do $migration$
begin
  if to_regclass('public.prediction_checkpoints') is null then return; end if;
  execute $view$create or replace view public.v_prunable_prediction_checkpoints
with (security_invoker=true) as
select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.decided_at,p.local_decision_time,
       p.engine_version,p.model_path,p.probs,p.top_band_id,p.top_prob,p.second_prob,p.centre_c,
       p.sigma_c,p.running_max_c,p.reading_at,p.reading_source,p.forecast_issued_at,p.forecast_model,
       p.market,p.market_top_band_id,p.inputs_ok,p.block_reason,p.priced_from,p.raw_forecast_c,
       p.station,p.frozen_at,p.input_as_of,p.input_key,p.input_sha256,p.raw_probs,p.baseline_probs,
       p.baseline_model,p.calibration,p.predictive_context
from public.prediction_checkpoints p$view$;
  execute $c$comment on view public.v_prunable_prediction_checkpoints is
  'Full prediction checkpoint rows; the caller cuts on target_date (36 days at least: forward_audit reads 35). What the archive exports and prune_prediction_checkpoints deletes. Service role only.'$c$;
  revoke all on public.v_prunable_prediction_checkpoints from public,anon,authenticated;
  grant select on public.v_prunable_prediction_checkpoints to service_role;
end $migration$;

create or replace function public.prune_prediction_checkpoints(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_unrecorded bigint; v_unregistered bigint := 0; v_keyed boolean; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<36 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 36: forward_audit reads 35 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('checkpoint_rows','prediction_checkpoints')) then
    return jsonb_build_object('ok',false,'error','a signed checkpoint dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_prediction_checkpoints') is null then
    return jsonb_build_object('ok',false,'error','prediction_checkpoints is not installed here');
  end if;
  if to_regclass('public.checkpoint_call_record') is null then
    return jsonb_build_object('ok',false,'error','checkpoint_call_record is missing: apply 20261213160000 first');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.prediction_checkpoints in share row exclusive mode;
  end if;
  select exists(select 1 from pg_constraint where contype='f'
                 and confrelid='public.prediction_checkpoints'::regclass) into v_keyed;
  select count(*),count(*) filter(where decided_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_prediction_checkpoints where target_date<v_before;
  select count(*) into v_unrecorded from public.v_prunable_prediction_checkpoints p
   where p.target_date<v_before
     and not exists(select 1 from public.checkpoint_call_record r
                     where r.checkpoint_id=p.checkpoint_id
                       and (r.city_key,r.target_date,r.checkpoint,r.decided_at,r.local_decision_time,
                            r.engine_version,r.top_band_id,r.top_prob,r.centre_c,r.sigma_c,
                            r.running_max_c,r.probs,r.market,r.inputs_ok,r.priced_from)
                       is not distinct from
                           (p.city_key,p.target_date,p.checkpoint,p.decided_at,p.local_decision_time,
                            p.engine_version,p.top_band_id,p.top_prob,p.centre_c,p.sigma_c,
                            p.running_max_c,p.probs,p.market,p.inputs_ok,p.priced_from));
  if to_regclass('arbdesk_private.original_side_calls') is not null then
    execute $q$select count(*) from public.prediction_checkpoints p
      where p.target_date<$1
        and not exists(select 1 from public.prediction_checkpoints e
                        where e.city_key=p.city_key and e.target_date=p.target_date and e.checkpoint=p.checkpoint
                          and (e.decided_at,e.checkpoint_id)<(p.decided_at,p.checkpoint_id))
        and not exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=p.checkpoint_id)$q$
      into v_unregistered using v_before;
  end if;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before,
                              'not_in_call_record',v_unrecorded,'unregistered_first_calls',v_unregistered,
                              'still_keyed',v_keyed);
  end if;
  if v_keyed then
    return jsonb_build_object('ok',false,'error','a foreign key still references prediction_checkpoints: apply 20261213190000 first',
                              'would_delete',v_doomed);
  end if;
  if v_unrecorded>0 then
    return jsonb_build_object('ok',false,'error','calls in this range are not in checkpoint_call_record exactly',
                              'would_delete',v_doomed,'not_in_call_record',v_unrecorded);
  end if;
  if v_unregistered>0 then
    return jsonb_build_object('ok',false,'error','first calls in this range have no original-side record yet; register_original_side_call keeps them first',
                              'would_delete',v_doomed,'unregistered_first_calls',v_unregistered);
  end if;
  perform set_config('arbdesk.archiving','prediction_checkpoints',true);
  delete from public.prediction_checkpoints p
   where p.target_date<v_before
     and p.checkpoint_id in (select v.checkpoint_id from public.v_prunable_prediction_checkpoints v
                              where v.target_date<v_before);
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed then
    raise exception 'prune_prediction_checkpoints: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed call; checkpoint_call_record keeps its scoreboard columns');
end $fn$;
revoke all on function public.prune_prediction_checkpoints(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_prediction_checkpoints(integer,boolean,date,bigint) to service_role;

-- The full checkpoint rows join the tables the archive prunes: routine autovacuum
-- and a reclaim receipt (sql/ad4_66_reclaim_archived_tables.sql), no rewrite.
do $$
declare t text;
begin
  foreach t in array array['prediction_checkpoints'] loop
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
    'ingest_log','variant_shadow_checkpoints','prediction_checkpoints'];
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
  ('archive_checkpoint_rows', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
