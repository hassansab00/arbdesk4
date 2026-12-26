-- ===========================================================================
-- OLD PAPER PLANS' QUOTES AND OLD JOB-LOG DETAILS LEAVE SOONER (Hassan, 25 Dec:
-- the migration "needs to be done before dec 28 so keep moving"; 23 Dec:
-- "pause te rest, keep it on demand").
-- Live on 26 Dec 08:05 UTC: paper_trade_plans 6.6 MiB (4.1 of it jsonb kept
-- out of line), ingest_log 13.0 MiB (5.7 of it). The prune of 26 Dec offered 0
-- plans, because every one was among its desk's newest 100.
--
-- 1. A finished plan's evidence->quotes,signal leaves 7 days after it was made
--    whatever its rank in the desk. One reader showed it: the raw "Legs and
--    evidence" text of the paper desk page (PaperAutomation.tsx), which now
--    says where older quotes are. The paper orders lost the same rank rule on
--    25 Dec. The plan row, its legs, reason and other evidence stay; a waiting
--    plan and one with an open order are never offered.
-- 2. ingest_log.detail leaves after 3 days instead of 7. Every reader past 3
--    days takes the newest row of a job, an archive receipt or the trade mark,
--    none of which is offered; v_run_arrivals reads 7 days of the clock's own
--    rows, which the view now keeps for 8.
--
-- Every other condition, the archive, the exact counts, the sha256 proof and
-- the rollback are those of ad4_paper_ledger_history.sql and
-- ad4_payload_strips.sql. No row is deleted.
-- Same text as supabase/migrations/20261231120000_old_details_leave_sooner.sql.
-- Re-runnable.
-- ===========================================================================
do $migration$
begin
  if to_regclass('public.v_prunable_paper_plan_payloads') is not null then
  execute $view$create or replace view public.v_prunable_paper_plan_payloads
with (security_invoker=true) as
select p.plan_id,p.account_id,p.strategy_id,p.status,p.created_at,p.expires_at,
       encode(sha256(convert_to(p.evidence::text,'UTF8')),'hex') as evidence_sha256,
       e.part::text as evidence_moved,
       encode(sha256(convert_to(e.part::text,'UTF8')),'hex') as evidence_moved_sha256
  from (select x.*
          from public.paper_trade_plans x
         where x.created_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')) p
  cross join lateral (select jsonb_object_agg(j.key,j.value) as part
                        from jsonb_each(case when jsonb_typeof(p.evidence)='object' then p.evidence end) j
                       where j.key in ('quotes','signal')) e
 where p.status in ('blocked','rejected','expired','filled','partial','canceled')
   and p.expires_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')
   and not exists(select 1 from public.paper_orders o
                   where o.plan_id=p.plan_id and o.status in ('queued','working'))
   and e.part is not null$view$;
    revoke all on public.v_prunable_paper_plan_payloads from public, anon, authenticated;
    grant select on public.v_prunable_paper_plan_payloads to service_role;
  end if;
  if to_regclass('public.v_prunable_job_log_details') is not null then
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
   -- v_run_arrivals reads the clock's last 7 days
   and not (p.job = 'P6.1_clock' and p.logged_at >= b.midnight - interval '8 days')
   and not (p.detail ? 'since' or p.detail ? 'archived_through' or p.detail ? 'asset')
   and (p.job <> all(array['P0.2_market_discovery','P0.3_book_volume_snapshot','book_recovery','tick',
                           'ingest_observations','P1.6_iem_observations','P1.2_nws_monitor','live_weather',
                           'P1.5_open_meteo','P1.3_nws_forecast','ingest_forecasts','probability_engine',
                           'edge_engine','P0.4_trade_history'])
        or coalesce((select w.newer from watched w where w.log_id = p.log_id),
                    case when p.logged_at < b.midnight - interval '15 days'
                         then (select count(*) from watched) end, 0) >= 400)$view$;
    revoke all on public.v_prunable_job_log_details from public, anon, authenticated;
    grant select on public.v_prunable_job_log_details to service_role;
  end if;
end $migration$;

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
  if p_keep_days is null or p_keep_days<3 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 3; the view keeps the clock''s own rows 8 days, for v_run_arrivals');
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
revoke all on function public.prune_job_log_details(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_job_log_details(integer,boolean,timestamptz,bigint) to service_role;
