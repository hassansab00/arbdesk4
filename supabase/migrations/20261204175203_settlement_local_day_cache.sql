-- Newly banked local city-days invalidate their result pages without
-- refreshing every research panel or changing the normal cache schedules.
begin;
create or replace function arbdesk_private.refresh_settlement_pages()
returns jsonb language plpgsql security definer set search_path=''
set work_mem='8MB' as $$
declare m text; t0 timestamptz; result jsonb:='{}'::jsonb;
begin
 if not pg_try_advisory_xact_lock(hashtextextended('arbdesk:heavy-page-cache',0)) then
  return jsonb_build_object('skipped','refresh already running');
 end if;
 foreach m in array array['mv_city_hit_history','mv_prediction_hindsight','mv_checkpoint_scoreboard'] loop
  continue when to_regclass('public.'||m) is null;
  t0:=clock_timestamp();
  execute format('refresh materialized view concurrently public.%I',m);
  result:=result||jsonb_build_object(m,round(extract(epoch from clock_timestamp()-t0)*1000));
 end loop;
 perform public.refresh_page_status();
 return result;
end $$;
revoke all on function arbdesk_private.refresh_settlement_pages() from public,anon,authenticated;

CREATE OR REPLACE FUNCTION arbdesk_private.run_page_cache_request(p_request_id uuid)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  v_job_name text := 'ad4_page_cache_'||p_request_id::text;
  v_receipt_job text := 'page_cache_request:'||p_request_id::text;
  receipt jsonb;
  result jsonb;
  attempts integer;
  requested timestamptz;
begin
  receipt := public.page_cache_refresh_status(p_request_id);
  if receipt->>'status' in ('ok','error','missing') then
    perform cron.unschedule(jobid) from cron.job where jobname=v_job_name;
    return;
  end if;
  select min(logged_at),count(*) filter(where status='running')
    into requested,attempts from public.ingest_log where ingest_log.job=v_receipt_job;
  if requested < clock_timestamp()-interval '10 minutes' or attempts>=3 then
    perform public.log_ingest(v_receipt_job,'error',0,jsonb_build_object('error','refresh request expired or contention limit reached'));
    perform cron.unschedule(jobid) from cron.job where jobname=v_job_name;
    return;
  end if;
  perform public.log_ingest(v_receipt_job,'running',0,jsonb_build_object('attempt',attempts+1));
  begin
    if exists(select 1 from public.ingest_log where job=v_receipt_job and status='queued'
      and detail->>'scope'='settlement') then
      result := arbdesk_private.refresh_settlement_pages();
    else
      result := public.refresh_page_cache();
    end if;
    if result is null or jsonb_typeof(result)<>'object' then
      raise exception 'Page cache refresh returned no result';
    end if;
    if result ? 'skipped' then
      perform public.log_ingest(v_receipt_job,'waiting',0,result);
      return; -- Retry this same request on the next minute, at most three times.
    end if;
    perform public.log_ingest(v_receipt_job,'ok',0,jsonb_build_object('ms',result,'completed_at',clock_timestamp()));
  exception when query_canceled then
    perform public.log_ingest(v_receipt_job,'error',0,jsonb_build_object('error',sqlerrm,'sqlstate',sqlstate));
  when others then
    perform public.log_ingest(v_receipt_job,'error',0,jsonb_build_object('error',sqlerrm,'sqlstate',sqlstate));
  end;
  perform cron.unschedule(jobid) from cron.job where jobname=v_job_name;
end $function$;

create or replace function public.request_settlement_cache_refresh(p_request_id uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare receipt jsonb;
begin
 if p_request_id is null then raise exception 'A refresh request ID is required';end if;
 perform pg_advisory_xact_lock(hashtextextended('page-cache-request:'||p_request_id::text,0));
 receipt:=public.page_cache_refresh_status(p_request_id);
 if receipt->>'status'<>'missing' then
  if not exists(select 1 from public.ingest_log
    where job='page_cache_request:'||p_request_id::text and status='queued'
      and detail->>'scope'='settlement') then raise exception 'Refresh request scope differs';end if;
  return receipt;
 end if;
 perform public.log_ingest('page_cache_request:'||p_request_id::text,'queued',0,'{"scope":"settlement"}'::jsonb);
 perform cron.schedule('ad4_page_cache_'||p_request_id::text,'* * * * *',
  format('set statement_timeout = ''180s''; select arbdesk_private.run_page_cache_request(%L::uuid);',p_request_id));
 return public.page_cache_refresh_status(p_request_id);
end $$;
revoke all on function public.request_settlement_cache_refresh(uuid) from public,anon,authenticated;
grant execute on function public.request_settlement_cache_refresh(uuid) to service_role;
notify pgrst,'reload schema';
commit;
