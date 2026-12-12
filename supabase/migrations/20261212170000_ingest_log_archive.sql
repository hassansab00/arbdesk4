-- THE JOB LOG GOES THROUGH THE VERIFIED ARCHIVE, KEEPING EVERY ROW A READER
-- STILL ASKS FOR (12 Dec; Hassan chose the Supabase free plan on 11 Dec).
-- ingest_log only grew: nothing pruned it. Its readers were read one by one
-- (docs/PLAN_PROGRESS.md, 12 Dec): none needs all history, but several need a
-- particular old row. So a row may leave only when it is older than the
-- window (16 days: v_outcome_pipeline reads refresh_page_cache from
-- current_date-15) AND it is none of these, which stay at any age:
--   * the newest row of its (job, status) under every order a reader uses
--     (logged_at, finished_at, started_at, each with nulls first and last,
--     and log_id): should_run, v_workflow_runs, v_job_last_ok,
--     v_calibration_status, the trade ingest and backfill cursors, the page
--     and workflow panels;
--   * every ok row of an archive_* job that names what it archived
--     (archived_through or asset): weather_history.prune_boundary,
--     city_correlation.observation_cut, archive_observations.prune_was_recorded;
--   * the newest P0.4_trade_history row that carries `since`: prune_trades'
--     ingest mark.
-- A newer row can only make an older one prunable, never the reverse, so the
-- set this view offers only grows; an equal count is the same rows.
create or replace view public.v_prunable_ingest_log
with (security_invoker=true) as
with ranked as (
  select l.*,
    row_number() over (partition by l.job,l.status order by l.logged_at desc nulls last,l.log_id desc) r1,
    row_number() over (partition by l.job,l.status order by l.logged_at desc nulls first,l.log_id desc) r2,
    row_number() over (partition by l.job,l.status order by l.finished_at desc nulls last,l.log_id desc) r3,
    row_number() over (partition by l.job,l.status order by l.finished_at desc nulls first,l.log_id desc) r4,
    row_number() over (partition by l.job,l.status order by l.started_at desc nulls last,l.log_id desc) r5,
    row_number() over (partition by l.job,l.status order by l.started_at desc nulls first,l.log_id desc) r6,
    row_number() over (partition by l.job,l.status order by l.log_id desc) r7,
    row_number() over (partition by l.job,(l.detail->>'since') is not null
                       order by l.logged_at desc nulls last,l.log_id desc) r8
  from public.ingest_log l
)
select r.log_id,r.job,r.started_at,r.finished_at,r.status,r.rows_written,r.detail,r.rows,r.logged_at
from ranked r
where r.r1>1 and r.r2>1 and r.r3>1 and r.r4>1 and r.r5>1 and r.r6>1 and r.r7>1
  and not (r.job like 'archive\_%' and r.status='ok'
           and (r.detail ? 'archived_through' or r.detail ? 'asset'))
  and not (r.job='P0.4_trade_history' and r.detail->>'since' is not null and r.r8=1);
comment on view public.v_prunable_ingest_log is
  'Job log rows no reader needs past the window: never the newest per job and status, an archive receipt, or the trade ingest mark. Service role only.';
revoke all on public.v_prunable_ingest_log from public,anon,authenticated;
grant select on public.v_prunable_ingest_log to service_role;

create or replace function public.prune_ingest_log(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
  v_kept bigint[]; v_still bigint;
begin
  if p_keep_days is null or p_keep_days<16 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 16');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),
                    now()-make_interval(days=>p_keep_days));
  select count(*),count(*) filter(where logged_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_ingest_log where logged_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- Every old row the view keeps must still be here afterwards.
  select coalesce(array_agg(l.log_id),'{}') into v_kept
    from public.ingest_log l
   where l.logged_at<v_before
     and not exists(select 1 from public.v_prunable_ingest_log p where p.log_id=l.log_id);
  delete from public.ingest_log l
   where l.log_id in (select p.log_id from public.v_prunable_ingest_log p where p.logged_at<v_before);
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_ingest_log: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  select count(*) into v_still from public.ingest_log where log_id = any(v_kept);
  if v_still<>coalesce(array_length(v_kept,1),0) then
    raise exception 'prune_ingest_log: a kept row went; rollback';
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,'kept_old',v_still,
                           'note','verified archive retains every removed row');
end $fn$;
revoke all on function public.prune_ingest_log(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_ingest_log(integer,boolean,timestamptz,bigint) to service_role;

-- The job log joins the tables the archive prunes: routine autovacuum and a
-- reclaim receipt (sql/ad4_66_reclaim_archived_tables.sql), no rewrite.
-- Routine autovacuum makes dead pages reusable without rewriting live rows.
-- It does not promise to shrink the allocated file on disk.
do $$
declare j record; t text;
begin
  if to_regclass('cron.job') is not null then
    for j in select jobid from cron.job where command ~* 'vacuum[[:space:](]+.*full' loop
      perform cron.unschedule(j.jobid);
    end loop;
  end if;
  foreach t in array array[
    'research_captures','paper_resolution_evidence','book_snapshots','edges',
    'weather_observations','weather_forecasts','trades_observed','decisions',
    'paper_book_evidence','weather_forecast_features','signals',
    'weather_forecast_models','band_probabilities','derived_city_correlation',
    'derived_model_forecast','live_capture','derived_forecast_skill_model',
    'ingest_log'] loop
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
    'ingest_log'];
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
  ('archive_job_log', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
