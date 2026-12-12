-- THE JOB LOG'S PRUNABLE SET NO LONGER MOVES BETWEEN THE EXPORT AND THE PRUNE
-- (12 Dec, Codex review of #569). sql/ad4_ingest_log_archive.sql let an old
-- row go as soon as ANY newer row of its job and status existed. A row older
-- than an exported cutoff could therefore become prunable after the export:
-- a sporadic status (error) recurring, a dormant job running again. The
-- prune's exact count then exceeded the file, the prune refused, and
-- finish_stranded_export refused the same mismatch on every later night.
-- Nothing was lost, but job-log pruning would have stopped for good.
--
-- Now each row carries prunable_after: the latest of its own logged_at and,
-- for every order that protects it, the earliest logged_at of a row ranking
-- above it under that order. A row goes at cutoff C only when prunable_after
-- < C, which is to say a row superseding it under every order is itself
-- older than C. So for a fixed cutoff the set depends only on rows older
-- than C, which nothing but this prune removes: the export, the same-night
-- prune and any later recovery of a stranded export count the same rows.
-- Readers lose nothing: the newest row of each job and status, overall or
-- before C, always stays, as do archive receipts and the trade ingest mark.
-- A row whose superseding rows have no logged_at is kept.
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
                case when m.is_trade_mark then m.s8 end) as prunable_after
from marked m
where m.logged_at is not null
  and m.s1 is not null and m.s2 is not null and m.s3 is not null and m.s4 is not null
  and m.s5 is not null and m.s6 is not null and m.s7 is not null
  and not (m.is_trade_mark and m.s8 is null)
  and not (m.job like 'archive\_%' and m.status='ok'
           and (m.detail ? 'archived_through' or m.detail ? 'asset'));
comment on view public.v_prunable_ingest_log is
  'Job log rows no reader needs past the window, with prunable_after: the cutoff must pass it. Never the newest per job and status, an archive receipt, or the trade ingest mark. Service role only.';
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
