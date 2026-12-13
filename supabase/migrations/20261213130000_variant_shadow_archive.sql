-- THE ENGINE VARIANTS' SHADOW CALLS LEAVE THROUGH THE VERIFIED ARCHIVE AFTER
-- THEIR LAST READER IS DONE WITH THEM (13 Dec; Hassan chose the Supabase free
-- plan on 11 Dec). variant_shadow_checkpoints only grew: 53.2 MiB over about
-- 51,856 rows on 12 Dec (storage_acceptance), append-only, never pruned.
-- Its readers, read one by one (docs/PLAN_PROGRESS.md, 13 Dec):
--   * tools/wxpredict/forward_audit.py      target_date from today-35 (HISTORY_DAYS)
--   * tools/wxpredict/day_review.py         the last 4 days
--   * tools/wxpredict/current_shadow.py     target_date from yesterday
--   * tools/wxpredict/wxrd_live.py          decided in the last 6 hours
--   * v_prediction_contract -> v_prediction_lineup, which keeps 7 days
--   * record_model_versions()               decided in the last 2 days
-- The research tools read the mirror's copy, which keeps every row. So a row
-- may leave once its target_date is 36 days back. target_date never changes,
-- so the rows offered at one cutoff are the same at the export and at the
-- prune, and on a later night that finishes a stranded export.
-- A decision can name a call (decisions.prediction_id, a soft reference with
-- no foreign key). That does NOT decide which rows are offered: the decisions
-- archive retires decisions after 3 days, often in the same run between this
-- export and this prune, and an offered set that shrank or grew with it would
-- break the archive's row count (Codex, PR #571). It is a guard instead: a
-- committed prune refuses while any doomed call is still named by a live
-- decision, and the next night's run finishes the same file once it is not.
-- The append-only guard lets a DELETE through only while arbdesk.archiving
-- names this table, transaction-local (sql/ad4_70_archive_exemption.sql).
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
  'Engine-variant shadow calls; the caller cuts on target_date (36 days at least: forward_audit reads 35). What the archive exports and prune_variant_shadow deletes; the prune refuses while a live decision names a doomed call. Service role only.';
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

-- The variant calls join the tables the archive prunes: routine autovacuum
-- and a reclaim receipt (sql/ad4_66_reclaim_archived_tables.sql), no rewrite.
do $$
declare t text;
begin
  foreach t in array array['variant_shadow_checkpoints'] loop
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
    'ingest_log','variant_shadow_checkpoints'];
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
  ('archive_variant_shadow', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
