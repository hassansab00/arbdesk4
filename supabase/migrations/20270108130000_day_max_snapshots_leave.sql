-- THE DAY MAX ORDERS' BULKY SNAPSHOTS LEAVE THROUGH THE VERIFIED ARCHIVE TOO
-- (30 Dec; Hassan: "keep cutting until its under 477").
--
-- paper_order_payloads moves result->venue_metadata and context->quotes,signal
-- off old paper orders, but left Day Max orders out because their guard refuses
-- any change to an order's context. In the 29 Dec private mirror file, 192 Day
-- Max orders (30 Oct to 10 Nov) held 6.0 MB of the table's JSON text in those
-- three keys. What that takes in Postgres, which compresses it, is not measured.
--
-- No reader of paper_orders reads the three keys, for Day Max or any other
-- strategy (the list is in ad4_paper_ledger_history.sql; the Day Max card reads
-- result notional and fee, and the guard reads context checkpoint_id and
-- decision_id: all kept).
--
-- The guard gets one exemption: while the transaction-local setting
-- arbdesk.stripping names paper_orders (only the prune below sets it, and only
-- around its own update), a finished Day Max order may lose exactly those keys
-- and nothing else may differ. Every other change is refused as before. The
-- prune is ad4_paper_ledger_history.sql's with those two set_config lines; the
-- view is ad4_archive_receipts_leave.sql's without the strategy exclusion.
-- Every order row stays. Deletes nothing. Idempotent.

do $migration$
begin
  if to_regprocedure('arbdesk_private.day_max_order_guard()') is null then return; end if;
  execute $f$create or replace function arbdesk_private.day_max_order_guard()
returns trigger language plpgsql security definer set search_path='' as $guard$
declare a public.paper_accounts; e public.day_max_prediction_entries;
begin
  if tg_op='UPDATE' and current_setting('arbdesk.stripping',true)='paper_orders'
     and old.strategy_id='s14_day_max_prediction'
     and old.status in ('filled','partial','rejected','expired','canceled')
     and (to_jsonb(old)-array['context','result'])::text=(to_jsonb(new)-array['context','result'])::text
     and new.context::text is not distinct from
         (case when jsonb_typeof(old.context)='object' then old.context-array['quotes','signal'] else old.context end)::text
     and new.result::text is not distinct from
         (case when jsonb_typeof(old.result)='object' then old.result-'venue_metadata' else old.result end)::text then
    return new;
  end if;
  if tg_op='UPDATE' and (old.strategy_id='s14_day_max_prediction' or new.strategy_id='s14_day_max_prediction')
     and (to_jsonb(old)-array['status','reason','lease_token','lease_until','result'])
       is distinct from (to_jsonb(new)-array['status','reason','lease_token','lease_until','result']) then
    raise exception 'Day Max order identity and size are fixed';
  end if;
  if new.strategy_id is distinct from 's14_day_max_prediction' or new.action='SELL' then return new; end if;
  select * into a from public.paper_accounts where account_id=new.account_id for update;
  if a.kind is distinct from 'shadow' or a.strategy_id is distinct from new.strategy_id then
    raise exception 'Day Max uses its own shadow ledger only'; end if;
  select * into e from public.day_max_prediction_entries
   where checkpoint_id=(new.context->>'checkpoint_id')::uuid and account_id=new.account_id
     and decision_id=(new.context->>'decision_id')::bigint;
  if not found or new.side is distinct from 'YES' or new.band_id::text is distinct from e.snapshot->>'top_band_id'
     or new.cash_ceiling is null or new.cash_ceiling<=0 or new.cash_ceiling>e.stake_ceiling then
    raise exception 'Day Max source bucket or ten-dollar ceiling invalid'; end if;
  if exists(select 1 from public.paper_orders o where o.strategy_id=new.strategy_id and o.action='BUY'
      and o.context->>'checkpoint_id'=e.checkpoint_id::text and o.order_id<>new.order_id) then
    raise exception 'Day Max already ordered this city date'; end if;
  return new;
end $guard$;$f$;
  revoke all on function arbdesk_private.day_max_order_guard() from public,anon,authenticated;
end $migration$;

create or replace function public.prune_paper_order_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror snapshots the ledger every night; a row that became final
  -- since the start of yesterday (UTC) may not be in a snapshot yet.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint; v_parts bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: a desk''s orders are settled and its pages read the newest 100');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('paper_order_payloads','paper_orders')) then
    return jsonb_build_object('ok',false,'error','a signed paper_orders dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_paper_order_payloads') is null then
    return jsonb_build_object('ok',false,'error','paper_orders is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.paper_orders in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where expires_at >= v_unmirrored),
         count(result_moved)+count(context_moved)
    into v_doomed,v_young,v_parts
    from public.v_prunable_paper_order_payloads where requested_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- Claimed after every refusal, given straight back: the Day Max guard lets
  -- exactly these keys go while it is set.
  perform set_config('arbdesk.stripping','paper_orders',true);
  -- One statement: record each part, strip the same keys from the same rows,
  -- and check from the updated rows that column || part is the column as it
  -- was, by sha256.
  with v as materialized (
    select * from public.v_prunable_paper_order_payloads where requested_at<v_before
  ), parts as materialized (
    select v.order_id,x.col,x.full_sha256,x.moved,x.moved_sha256,
           (select array_agg(k order by k) from jsonb_object_keys(x.moved::jsonb) k) as keys
      from v cross join lateral (values
        ('result',v.result_sha256,v.result_moved,v.result_moved_sha256),
        ('context',v.context_sha256,v.context_moved,v.context_moved_sha256)) x(col,full_sha256,moved,moved_sha256)
     where x.moved is not null
  ), ins as (
    insert into public.paper_ledger_payloads_archived
      (source_table,row_id,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'paper_orders',order_id,col,keys,full_sha256,moved_sha256,octet_length(convert_to(moved,'UTF8'))
      from parts
    returning row_id
  ), upd as (
    update public.paper_orders o
       set result = case when r.keys is null then o.result else o.result - r.keys end,
           context = case when c.keys is null then o.context else o.context - c.keys end
      from v
      left join parts r on r.order_id=v.order_id and r.col='result'
      left join parts c on c.order_id=v.order_id and c.col='context'
     where o.order_id=v.order_id
    returning o.order_id,o.result,o.context
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from parts p join upd u on u.order_id=p.order_id
           where encode(sha256(convert_to(((case p.col when 'result' then u.result else u.context end)
                         || p.moved::jsonb)::text,'UTF8')),'hex') is distinct from p.full_sha256
              or encode(sha256(convert_to(p.moved,'UTF8')),'hex') is distinct from p.moved_sha256)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.stripping','',true);
  if v_stripped<>v_doomed or v_recorded<>v_parts or v_bad<>0 then
    raise exception 'prune_paper_order_payloads: counted % rows and % parts, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_parts,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped key; every order row stays and paper_ledger_payloads_archived keeps each part''s keys, sha256 and length');
end $fn$;
revoke all on function public.prune_paper_order_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_paper_order_payloads(integer,boolean,timestamptz,bigint) to service_role;

do $migration$
begin
  if to_regclass('public.v_prunable_paper_order_payloads') is null then return; end if;
  execute $view$create or replace view public.v_prunable_paper_order_payloads
with (security_invoker=true) as
select o.order_id,o.account_id,o.strategy_id,o.status,o.requested_at,o.expires_at,
       encode(sha256(convert_to(o.result::text,'UTF8')),'hex') as result_sha256,
       r.part::text as result_moved,
       encode(sha256(convert_to(r.part::text,'UTF8')),'hex') as result_moved_sha256,
       encode(sha256(convert_to(o.context::text,'UTF8')),'hex') as context_sha256,
       c.part::text as context_moved,
       encode(sha256(convert_to(c.part::text,'UTF8')),'hex') as context_moved_sha256
  from (select x.*
          from public.paper_orders x
         where x.requested_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')) o
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(o.result)='object' then o.result end) e
                       where e.key in ('venue_metadata')) r
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(o.context)='object' then o.context end) e
                       where e.key in ('quotes','signal')) c
 where o.status in ('filled','partial','rejected','expired','canceled')
   and o.expires_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')
   and (r.part is not null or c.part is not null)$view$;
  comment on view public.v_prunable_paper_order_payloads is
    'Final paper orders made and expired before today''s UTC midnight whose result holds venue_metadata or whose context holds quotes or signal: the moved parts as text with their sha256 and the sha256 of each whole column. The caller cuts on requested_at (7 days at least). Service role only (sql/ad4_day_max_snapshots_leave.sql).';
end $migration$;
