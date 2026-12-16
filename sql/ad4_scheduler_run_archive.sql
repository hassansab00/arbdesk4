-- THE SCHEDULER'S RUN HISTORY GOES THROUGH THE VERIFIED ARCHIVE (16 Dec;
-- Hassan chose the Supabase free plan on 11 Dec, and on 16 Dec said "fix and
-- proceed" to the next saving after #584). pg_cron writes one row into
-- cron.job_run_details for every run of every job and never removes one:
-- 22.6 MiB on 16 Dec (the 02:36 UTC storage receipt, largest_outside_public).
--
-- No view, function, script or page reads that table (searched 16 Dec: only
-- docs/PLAN_PROGRESS.md, where past sessions read it by hand a few hours after
-- a night's run, and the storage test's fixture). So a run leaves once it
-- started more than 7 days ago, and only through the archive: exported into
-- the private archive, read back, committed, then deleted here with the exact
-- count. Seven days keeps a week of runs for anyone checking a job by hand.
--
-- runid pages the export and is not exported: it is pg_cron's own counter.
-- The job's name is joined in from cron.job (left join, so a run of a job
-- since unscheduled is still offered, with no name), which is what makes an
-- archived run readable after its jobid is gone.
--
-- On a database without pg_cron (the migration test harness, a fresh install
-- from sql/ alone) the view is not created and the prune refuses.
-- Re-runnable. Service role only.

do $migration$
begin
  if to_regclass('cron.job_run_details') is null or to_regclass('cron.job') is null then return; end if;
  -- Owner's rights, not the caller's: service_role has no grant on the cron
  -- schema, and none is given. It reads this view and nothing else of cron.
  execute $view$create or replace view public.v_prunable_scheduler_runs as
select d.runid,d.jobid,j.jobname,d.status,d.start_time,d.end_time,d.return_message,d.command
from cron.job_run_details d
left join cron.job j on j.jobid=d.jobid$view$;
  execute $c$comment on view public.v_prunable_scheduler_runs is
  'pg_cron run history; the caller cuts on start_time (7 days at least). What the archive exports and prune_scheduler_runs deletes. Service role only.'$c$;
  revoke all on public.v_prunable_scheduler_runs from public,anon,authenticated;
  grant select on public.v_prunable_scheduler_runs to service_role;
end $migration$;

create or replace function public.prune_scheduler_runs(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_doomed bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if to_regclass('public.v_prunable_scheduler_runs') is null then
    return jsonb_build_object('ok',false,'error','pg_cron is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),
                    now()-make_interval(days=>p_keep_days));
  select count(*) into v_doomed from public.v_prunable_scheduler_runs where start_time<v_before;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- start_time never changes once a run is written, and every new run starts
  -- now, so the rows before the cutoff are the rows the export counted.
  delete from cron.job_run_details d
   where d.start_time<v_before
     and d.runid in (select p.runid from public.v_prunable_scheduler_runs p where p.start_time<v_before);
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_scheduler_runs: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed run');
end $fn$;
revoke all on function public.prune_scheduler_runs(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_scheduler_runs(integer,boolean,timestamptz,bigint) to service_role;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_scheduler_runs', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
