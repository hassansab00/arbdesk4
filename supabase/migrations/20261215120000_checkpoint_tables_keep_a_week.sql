-- THE CHECKPOINT TABLES KEEP A WEEK; THE OLDER DAYS ARE READ FROM THE PRIVATE
-- ARCHIVE (15 Dec; Hassan, 15 Dec: "Supabase keeps recent data only, full
-- history in the private archive hassansab00/arbdesk4-archive-001, the
-- platform reads history from the archive").
--
-- prune_prediction_checkpoints and prune_variant_shadow refused any keep under
-- 36 days because forward_audit read 35 days from the database (and
-- predictive_validation 30). Both now read through scripts/checkpoint_history.py:
-- the database's rows, plus the private mirror's copy (data/mirror/<table>,
-- verified against the snapshot receipt) of every day older than the oldest
-- target_date the database still holds. The widest database reader left is
-- v_prediction_lineup (the /predictive page), which reads v_prediction_contract
-- from current_date-7; a keep of 7 prunes only target_date < current_date-7, so
-- the page loses no row. Every other reader of either table reads 4 days or
-- less (docs/PLAN_PROGRESS.md, 15 Dec).
--
-- The function bodies and the views are those of 20261213130000 and
-- 20261213200000 with only the refusal floor (36 -> 7), its message and the
-- views' comments changed: every other guard is unchanged (the mirror guard,
-- the exact row count, the decision, call-record, foreign-key and
-- original-side guards). Rows still leave only through the archive pipeline:
-- exported, verified, committed, then pruned with the exact count.
-- Idempotent; a fresh install from sql/ alone has no prediction_checkpoints,
-- and its view waits for it as before.

create or replace view public.v_prunable_variant_shadow
with (security_invoker=true) as
select v.shadow_id,v.city_key,v.target_date,v.checkpoint,v.variant,v.variant_version,
       v.decided_at,v.engine_version,v.day_ahead_centre_c,v.day_ahead_sigma_c,
       v.day_ahead_priced_at,v.day_ahead_lead_days,v.floor_c,v.q_down,v.q_up,
       v.served_centre_c,v.served_sigma_c,v.served_calibrated,v.unit,v.probs,
       v.top_band_id,v.top_prob,v.station,v.corrected_centre_c,v.corrected_width_c,
       v.corrected_version,v.corrected_width_version,v.corrected_computed_at,
       v.corrected_lead_days,v.corrected_n_sources
from public.variant_shadow_checkpoints v;
comment on view public.v_prunable_variant_shadow is
  'Engine-variant shadow calls; the caller cuts on target_date (7 days at least: v_prediction_lineup reads 7; forward_audit and predictive_validation read older days from the private mirror). What the archive exports and prune_variant_shadow deletes; the prune refuses while a live decision names a doomed call. Service role only.';
revoke all on public.v_prunable_variant_shadow from public,anon,authenticated;
grant select on public.v_prunable_variant_shadow to service_role;

create or replace function public.prune_variant_shadow(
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
            where dataset in ('variant_shadow','variant_shadow_checkpoints')) then
    return jsonb_build_object('ok',false,'error','a signed variant shadow dataset requires archive-aware verification');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.variant_shadow_checkpoints in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where decided_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_variant_shadow where target_date<v_before;
  select count(*) into v_named from public.v_prunable_variant_shadow p
   where p.target_date<v_before
     and exists(select 1 from public.decisions d
                 where d.prediction_source='variant_shadow_checkpoints'
                   and d.prediction_id=p.shadow_id);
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
  perform set_config('arbdesk.archiving','variant_shadow_checkpoints',true);
  delete from public.variant_shadow_checkpoints v
   where v.target_date<v_before
     and v.shadow_id in (select p.shadow_id from public.v_prunable_variant_shadow p
                          where p.target_date<v_before);
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed then
    raise exception 'prune_variant_shadow: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed call');
end $fn$;
revoke all on function public.prune_variant_shadow(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_variant_shadow(integer,boolean,date,bigint) to service_role;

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
  'Full prediction checkpoint rows; the caller cuts on target_date (7 days at least: v_prediction_lineup reads 7; forward_audit and predictive_validation read older days from the private mirror). What the archive exports and prune_prediction_checkpoints deletes. Service role only.'$c$;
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
