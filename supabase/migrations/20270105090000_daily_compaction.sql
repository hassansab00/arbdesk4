-- FREED SPACE GOES BACK EVERY DAY, AND THREE MORE THINGS LEAVE
-- (29 Dec; Hassan, 25 Dec: "get it under 500 by 31 Dec").
--
-- 1. The dated rewrite rounds end on 31 Dec. A row the archive removes leaves a
--    hole that only a rewrite gives back, so without them the database would
--    grow again. plan_daily_compaction() measures the empty space of every
--    table (pgstattuple_approx) and schedules one VACUUM FULL for each that
--    holds 1 MiB or more of it and a tenth of its size, most empty first, three
--    minutes apart and never in minutes 30-49, when the hourly run starts. It
--    runs at 05:20 UTC, after the archive (02) and the daily job (04), removes
--    the jobs it made the day before, and writes a receipt that names every
--    rewrite that failed since the last one (ingest_log, job rewrite_rounds).
--    derived_city_prediction_validation stayed 24 MiB with 11 MiB of rows
--    through the round of 29 Dec; the first receipt says why.
-- 2. archived_more_payload_parts: a receipt per payload the archive took (4.1
--    MiB, 29 Dec). scripts/checkpoint_history.py reads the ones that name a
--    call prediction_checkpoints still holds, so those stay; an
--    evidence_raw_payloads receipt, which nothing reads, leaves once it is a
--    whole UTC day old, and a checkpoint receipt once its call has left and its
--    date is 10 days past: calls leave at 8, so the calls one night removes
--    never change what the same night exported here.
-- 3. The Predictive page's forecast-against-actual history keeps 30 days, not
--    45 (Hassan, 24 Dec: "Yes, keep 30 days"), and derived_forecast_latest,
--    which feeds it, 31. Older days leave through the archive like the rest.
--
-- Same text as supabase/migrations/20270105090000_daily_compaction.sql.
-- Idempotent. A database without pg_cron or a table named here skips that part.

create or replace function arbdesk_private.plan_daily_compaction(p_start timestamptz default null)
returns jsonb language plpgsql set search_path=pg_catalog,pg_temp as $fn$
declare
  v_at timestamptz := coalesce(p_start,now()+interval '4 minutes');
  v_end timestamptz := coalesce(p_start,now()+interval '4 minutes')+interval '6 hours';
  v_n int := 0; r record; f record; v_free bigint; v_toast oid;
  v_plan jsonb := '[]'::jsonb; v_failed jsonb := '[]'::jsonb; v_found jsonb := '[]'::jsonb;
begin
  if to_regclass('cron.job') is null or to_regclass('cron.job_run_details') is null
     or to_regprocedure('extensions.pgstattuple_approx(regclass)') is null then
    return jsonb_build_object('skipped','no pg_cron or no pgstattuple here');
  end if;
  -- Every rewrite of the last 26 hours that did not succeed, before its job goes.
  execute $q$select coalesce(jsonb_agg(x),'[]'::jsonb) from (
      select left(d.command,120) as command,d.status,left(d.return_message,200) as message,d.start_time
        from cron.job_run_details d
       where d.command like 'VACUUM (FULL%' and d.start_time > now()-interval '26 hours' and d.status<>'succeeded'
       order by d.start_time desc limit 40) x$q$ into v_failed;
  for f in execute $q$select j.jobid from cron.job j where j.jobname ~ '^ad4_compact_[0-9]+$'
      or (j.jobname='ad4_compaction_plan_first' and now()>timestamptz '2026-12-30 00:00:00+00')$q$ loop
    perform cron.unschedule(f.jobid);
  end loop;
  for r in select c.oid,n.nspname,c.relname,c.reltoastrelid,pg_total_relation_size(c.oid) as total
             from pg_class c join pg_namespace n on n.oid=c.relnamespace
            where c.relkind in ('r','m') and n.nspname in ('public','arbdesk_private')
              and pg_has_role(current_user,c.relowner,'USAGE')
              and pg_total_relation_size(c.oid) >= 1048576 loop
    execute 'select (approx_free_space+dead_tuple_len)::bigint from extensions.pgstattuple_approx($1)' into v_free using r.oid::regclass;
    v_toast := r.reltoastrelid;
    if v_toast<>0 and pg_relation_size(v_toast)>0 then
      execute 'select $2+(approx_free_space+dead_tuple_len)::bigint from extensions.pgstattuple_approx($1)'
        into v_free using v_toast::regclass,v_free;
    end if;
    if v_free>=1048576 and v_free*10>=r.total then
      v_found := v_found||jsonb_build_object('t',format('%I.%I',r.nspname,r.relname),'free',v_free,'total',r.total);
    end if;
  end loop;
  for r in select x->>'t' as t,(x->>'free')::bigint as free,(x->>'total')::bigint as total
             from jsonb_array_elements(v_found) x order by (x->>'free')::bigint desc,x->>'t' loop
    while extract(minute from v_at at time zone 'UTC')::int between 30 and 49 loop v_at := v_at+interval '1 minute'; end loop;
    exit when v_at>=v_end;
    v_n := v_n+1;
    perform cron.schedule(format('ad4_compact_%s',v_n),
      to_char(v_at at time zone 'UTC','FMMI FMHH24 FMDD FMMM')||' *',format('VACUUM (FULL, ANALYZE) %s',r.t));
    v_plan := v_plan||jsonb_build_object('table',r.t,'free_mib',round(r.free/1048576.0,1),'total_mib',round(r.total/1048576.0,1));
    v_at := v_at+interval '3 minutes';
  end loop;
  return jsonb_build_object('round','daily','planned',v_n,'tables',v_plan,'failed_since',v_failed);
end $fn$;
comment on function arbdesk_private.plan_daily_compaction(timestamptz) is
  'Schedules one VACUUM FULL for every table holding 1 MiB or more of empty space and a tenth of its size, three minutes apart outside minutes 30-49 UTC, replacing the jobs of its last plan; returns the plan and every rewrite that failed in the last 26 hours. Changes no row (sql/ad4_daily_compaction.sql).';
revoke all on function arbdesk_private.plan_daily_compaction(timestamptz) from public;

do $ad4$ begin
  if to_regclass('cron.job') is null then return; end if;
  perform cron.schedule('ad4_compaction_plan','20 5 * * *',
    $q$with p as materialized (select arbdesk_private.plan_daily_compaction() as d)
       select public.log_ingest('rewrite_rounds','ok',coalesce((d->>'planned')::int,0),d||public.storage_pressure()) from p$q$);
end $ad4$;

-- ---------------------------------------------------------------------------
-- 2. the receipts of the two later payload datasets
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.archived_more_payload_parts') is null
     or to_regclass('public.prediction_checkpoints') is null then
    raise notice 'more payload receipts: nothing to do here';
    return;
  end if;
  execute $v$
create or replace view public.v_prunable_more_payload_receipts with (security_invoker=true) as
select encode(sha256(convert_to(jsonb_build_array(f.dataset, f.row_key, f.column_name,
                                                  extract(epoch from f.archived_at))::text, 'UTF8')), 'hex') as receipt_id,
       f.dataset, f.row_key, f.column_name, f.row_date, to_json(f.moved_keys)::text as moved_keys,
       f.full_sha256, f.moved_sha256, f.moved_bytes, f.archived_at
  from public.archived_more_payload_parts f
 where f.archived_at < (date_trunc('day', now() at time zone 'UTC') at time zone 'UTC')
   and (f.dataset = 'evidence_raw_payloads'
        or (f.dataset = 'checkpoint_context_payloads' and f.row_date < current_date - 9
            and not exists (select 1 from public.prediction_checkpoints c where c.checkpoint_id::text = f.row_key)))
$v$;
  comment on view public.v_prunable_more_payload_receipts is
    'Receipts of archived_more_payload_parts written before today''s UTC midnight that no program reads: every evidence_raw_payloads one, and a checkpoint_context_payloads one whose call has left prediction_checkpoints. For the archive (cut on archived_at, 1 day at least). Service role only.';
  revoke all on public.v_prunable_more_payload_receipts from public, anon, authenticated;
  grant select on public.v_prunable_more_payload_receipts to service_role;

  execute $f$
create or replace function public.prune_more_payload_receipts(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before timestamptz;
  v_doomed bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days < 1 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 1');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok', false, 'error', 'p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok', false, 'error', 'p_expected_rows is required for a committed prune');
  end if;
  v_before := least(coalesce(p_before, now() - make_interval(days => p_keep_days)),
                    now() - make_interval(days => p_keep_days),
                    date_trunc('day', now() at time zone 'UTC') at time zone 'UTC');
  if not p_dry_run then
    perform set_config('lock_timeout', '2s', true);
    lock table public.archived_more_payload_parts in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.v_prunable_more_payload_receipts where archived_at < v_before;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  perform set_config('arbdesk.archiving', 'archived_more_payload_parts', true);
  delete from public.archived_more_payload_parts t
   using public.v_prunable_more_payload_receipts v
   where v.archived_at < v_before and t.dataset = v.dataset and t.row_key = v.row_key and t.column_name = v.column_name;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving', '', true);
  if v_gone <> v_doomed then
    raise exception 'prune_more_payload_receipts: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_more_payload_receipts(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_more_payload_receipts(integer, boolean, timestamptz, bigint) to service_role;
  alter table public.archived_more_payload_parts set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000);
  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_more_payload_receipts', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
      cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 3. forecast against actual: 30 days on the page, 31 in the table behind it
-- ---------------------------------------------------------------------------
-- The stored copy (mv_forecast_convergence_all) reads the _live view, so its
-- next refresh follows. Only the two bounds change, from the view's own text.
do $migration$
declare v text; old_def text; new_def text; opts text[]; differences bigint;
begin
  foreach v in array array['v_forecast_convergence_all_live','v_forecast_convergence'] loop
    if to_regclass('public.'||v) is null then continue; end if;
    old_def := pg_get_viewdef(('public.'||v)::regclass,true);
    if position('CURRENT_DATE - 45' in old_def)=0 then continue; end if;
    new_def := regexp_replace(replace(old_def,'CURRENT_DATE - 45','CURRENT_DATE - 30'),';\s*$','');
    old_def := regexp_replace(old_def,';\s*$','');
    execute format('select count(*) from (((select * from (%s) o where for_date>=current_date-30) except all (%s)) union all ((%s) except all (select * from (%s) o where for_date>=current_date-30))) d',
                   old_def,new_def,new_def,old_def) into differences;
    if differences<>0 then raise exception '%: % of the last 30 days'' rows would change',v,differences; end if;
    select reloptions into opts from pg_class where oid=('public.'||v)::regclass;
    execute format('create or replace view public.%I%s as %s',v,
                   case when opts is null then '' else ' with ('||array_to_string(opts,',')||')' end,new_def);
  end loop;
end $migration$;

-- prune_forecast_latest as 20261219100000 left it, but for the floor.
create or replace function public.prune_forecast_latest(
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
  v_fc_from date;
begin
  if p_keep_days is null or p_keep_days<31 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 31: the convergence views read 30 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('forecast_latest','derived_forecast_latest')) then
    return jsonb_build_object('ok',false,'error','a signed frozen forecast dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_forecast_latest') is null then
    return jsonb_build_object('ok',false,'error','derived_forecast_latest is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_forecast_latest in share row exclusive mode;
  end if;
  -- freeze_forecast_latest rewrites every day from the forecast table's
  -- oldest: a pruned day it still holds would come back.
  if to_regclass('public.weather_forecasts') is not null then
    execute 'select min(for_date) from public.weather_forecasts' into v_fc_from;
  end if;
  select count(*),count(*) filter(where frozen_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_forecast_latest where for_date<v_before;
  if v_fc_from is not null and v_fc_from<v_before then
    return jsonb_build_object('ok',false,'error','weather_forecasts still holds days before the cutoff; freeze_forecast_latest would write them back',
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
  insert into public.derived_forecast_latest_days (city_key, for_date)
  select distinct l.city_key, l.for_date from public.derived_forecast_latest l where l.for_date<v_before
  on conflict (city_key, for_date) do nothing;
  delete from public.derived_forecast_latest f where f.for_date<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_forecast_latest: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed frozen forecast; derived_forecast_latest_days keeps its days');
end $fn$;
revoke all on function public.prune_forecast_latest(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_forecast_latest(integer,boolean,date,bigint) to service_role;
do $migration$
begin
  if to_regclass('public.v_prunable_forecast_latest') is null then return; end if;
  comment on view public.v_prunable_forecast_latest is
    'Frozen forecasts standing at each lead, with the four-column key joined into one to page on; the caller cuts on for_date (31 days at least: the convergence views read 30). What the archive exports and prune_forecast_latest deletes. Service role only.';
end $migration$;

-- The first plan runs tonight, clear of the hourly run.
do $ad4$ begin
  if to_regclass('cron.job') is null or now()>timestamptz '2026-12-29 23:00:00+00' then return; end if;
  perform cron.schedule('ad4_compaction_plan_first','52 20 29 12 *',
    $q$with p as materialized (select arbdesk_private.plan_daily_compaction() as d)
       select public.log_ingest('rewrite_rounds','ok',coalesce((d->>'planned')::int,0),d||public.storage_pressure()) from p$q$);
end $ad4$;
