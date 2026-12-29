-- THE JOB LOG KEEPS 9 DAYS, AND THREE INDEXES TAKE LESS ROOM (29 Dec; Hassan,
-- 25 Dec: "get it under 500 by 31 Dec"; 17 Dec: "clear and archive 10 day old
-- or 14 data back to archive repose").
--
-- 1. ingest_log (11.5 MiB on 29 Dec) kept 16 days because v_outcome_pipeline
--    reads 15 days of one job, refresh_page_cache. That job's rows keep their
--    16 days (the view adds 7 to when they may leave); every other row leaves
--    after 9, through the archive as before. What no age removes is unchanged:
--    the newest row of a job and status, the archive's receipts, the trade mark.
--    The detail view's own horizon moves from 15 to 8 days, so the two datasets
--    still never offer the same row on one night.
-- 2. uq_bands_condition is 6.15 MiB: a b-tree holds each 66-character condition
--    id in full. A hash exclusion constraint holds a 4-byte hash, refuses a
--    second band with the same condition id exactly as the unique index did
--    (error 23P01, not 23505), allows nulls as it did, and serves the same
--    equality lookups. No writer names condition_id in an ON CONFLICT on bands
--    (n8n discovery conflicts on band_id), nothing sorts by it, and no foreign
--    key points at it.
-- 3. phase1d_forecast_city_date (city_key, for_date, run_at desc), 1.0 MiB:
--    ad4_ix_fc_city_date_lead_run starts with the same city and date.
--    private_original_side_retired_calls_part, 0.9 MiB: no scan since the
--    server started on 30 Nov (pg_stat_user_indexes, 29 Dec).
--
-- No row leaves here. Same text as
-- supabase/migrations/20270106090000_shorter_log_smaller_indexes.sql.
-- Idempotent; a database without a table named here skips that part.
create or replace view public.v_prunable_ingest_log
with (security_invoker=true) as
with ranked as (
  select l.*,
    min(l.logged_at) over w1 s1, min(l.logged_at) over w2 s2,
    min(l.logged_at) over w3 s3, min(l.logged_at) over w4 s4,
    min(l.logged_at) over w5 s5, min(l.logged_at) over w6 s6,
    min(l.logged_at) over w7 s7, min(l.logged_at) over w8 s8
  from public.ingest_log l
  window
    w1 as (partition by l.job,l.status order by l.logged_at desc nulls last,l.log_id desc
           rows between unbounded preceding and 1 preceding),
    w2 as (partition by l.job,l.status order by l.logged_at desc nulls first,l.log_id desc
           rows between unbounded preceding and 1 preceding),
    w3 as (partition by l.job,l.status order by l.finished_at desc nulls last,l.log_id desc
           rows between unbounded preceding and 1 preceding),
    w4 as (partition by l.job,l.status order by l.finished_at desc nulls first,l.log_id desc
           rows between unbounded preceding and 1 preceding),
    w5 as (partition by l.job,l.status order by l.started_at desc nulls last,l.log_id desc
           rows between unbounded preceding and 1 preceding),
    w6 as (partition by l.job,l.status order by l.started_at desc nulls first,l.log_id desc
           rows between unbounded preceding and 1 preceding),
    w7 as (partition by l.job,l.status order by l.log_id desc
           rows between unbounded preceding and 1 preceding),
    w8 as (partition by l.job,(l.detail->>'since') is not null
           order by l.logged_at desc nulls last,l.log_id desc
           rows between unbounded preceding and 1 preceding)
), marked as (
  select r.*,
    (r.job='P0.4_trade_history' and r.detail->>'since' is not null) as is_trade_mark
  from ranked r
)
select m.log_id,m.job,m.started_at,m.finished_at,m.status,m.rows_written,m.detail,m.rows,m.logged_at,
       greatest(m.logged_at,m.s1,m.s2,m.s3,m.s4,m.s5,m.s6,m.s7,
                case when m.is_trade_mark then m.s8 end,
                -- v_outcome_pipeline reads the page refreshes of 15 days
                case when m.job='refresh_page_cache' then m.logged_at+interval '7 days' end) as prunable_after
from marked m
where m.logged_at is not null
  and m.s1 is not null and m.s2 is not null and m.s3 is not null and m.s4 is not null
  and m.s5 is not null and m.s6 is not null and m.s7 is not null
  and not (m.is_trade_mark and m.s8 is null)
  and not (m.job like 'archive\_%' and m.status='ok'
           and (m.detail ? 'archived_through' or m.detail ? 'asset'));
comment on view public.v_prunable_ingest_log is
  'Job log rows no reader needs past the window, with prunable_after: the cutoff must pass it. Never the newest per job and status, an archive receipt, or the trade ingest mark; a refresh_page_cache row waits 7 days more (v_outcome_pipeline reads 15). Service role only.';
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
  if p_keep_days is null or p_keep_days<9 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 9: v_run_arrivals reads 7 days of the clock, and the view adds 7 for the page refreshes v_outcome_pipeline reads');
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
    into v_doomed,v_young from public.v_prunable_ingest_log where prunable_after<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- Every old row the view keeps at this cutoff must still be here afterwards.
  select coalesce(array_agg(l.log_id),'{}') into v_kept
    from public.ingest_log l
   where l.logged_at<v_before
     and not exists(select 1 from public.v_prunable_ingest_log p
                     where p.log_id=l.log_id and p.prunable_after<v_before);
  delete from public.ingest_log l
   where l.log_id in (select p.log_id from public.v_prunable_ingest_log p where p.prunable_after<v_before);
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

do $migration$
begin
  if to_regclass('public.v_prunable_job_log_details') is null then return; end if;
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
     and w.logged_at >= b.midnight - interval '8 days' and w.logged_at < b.midnight
)
select p.log_id,p.job,p.status,p.logged_at,p.prunable_after,
       encode(sha256(convert_to(p.detail::text,'UTF8')),'hex') as detail_sha256,
       p.detail::text as detail_moved,
       encode(sha256(convert_to(p.detail::text,'UTF8')),'hex') as detail_moved_sha256
  from public.v_prunable_ingest_log p cross join b
 where p.prunable_after < b.midnight
   and p.prunable_after >= b.midnight - interval '8 days'
   and jsonb_typeof(p.detail) = 'object' and p.detail <> '{}'::jsonb
   -- v_run_arrivals reads the clock's last 7 days
   and not (p.job = 'P6.1_clock' and p.logged_at >= b.midnight - interval '8 days')
   and not (p.detail ? 'since' or p.detail ? 'archived_through' or p.detail ? 'asset')
   and (p.job <> all(array['P0.2_market_discovery','P0.3_book_volume_snapshot','book_recovery','tick',
                           'ingest_observations','P1.6_iem_observations','P1.2_nws_monitor','live_weather',
                           'P1.5_open_meteo','P1.3_nws_forecast','ingest_forecasts','probability_engine',
                           'edge_engine','P0.4_trade_history'])
        or coalesce((select w.newer from watched w where w.log_id = p.log_id),
                    case when p.logged_at < b.midnight - interval '8 days'
                         then (select count(*) from watched) end, 0) >= 400)$view$;
  revoke all on public.v_prunable_job_log_details from public, anon, authenticated;
  grant select on public.v_prunable_job_log_details to service_role;
end $migration$;

do $migration$
begin
  perform set_config('lock_timeout','5s',true);
  if to_regclass('public.uq_bands_condition') is not null then
    if not exists (select 1 from pg_constraint where conname='bands_condition_id_once' and conrelid='public.bands'::regclass) then
      alter table public.bands add constraint bands_condition_id_once exclude using hash (condition_id with =);
      comment on constraint bands_condition_id_once on public.bands is
        'One band per condition id, as uq_bands_condition kept it, in a third of the room (sql/ad4_shorter_log_smaller_indexes.sql).';
    end if;
    drop index public.uq_bands_condition;
  end if;
  if to_regclass('public.ad4_ix_fc_city_date_lead_run') is not null then
    drop index if exists public.phase1d_forecast_city_date;
  end if;
  drop index if exists arbdesk_private.private_original_side_retired_calls_part;
end $migration$;
