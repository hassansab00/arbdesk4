-- Snapshot v2 binds SQL bodies, defaults, null handling and execution settings.
-- Read dependencies are frozen with the original private membership in one
-- STABLE service statement. These projections are not whole-table backups.
-- No source function, grant, financial rule or retained record is replaced.
create or replace function public.begin_original_side_history_archive() returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare original jsonb; snapshots jsonb; hashes jsonb; owners jsonb; body text; item jsonb;
begin
 original:=public.begin_original_side_archive();
 with calls as materialized(select * from arbdesk_private.original_side_calls),
 entries as materialized(
  select e.checkpoint_id,e.account_id,e.decision_id,e.plan_id,e.stake_ceiling
  from public.day_max_prediction_entries e where exists(select 1 from calls c where c.call_id=e.checkpoint_id)
  order by e.checkpoint_id,e.account_id limit 50001
 ), orders as materialized(
  select o.order_id,o.plan_id,o.account_id,o.status,o.reason,o.requested_at,o.side,o.action,o.band_id,
   jsonb_build_object('shares',o.result->'shares','notional',o.result->'notional','fee',o.result->'fee',
    'simulated_at',o.result->'simulated_at','snapshot_id',o.result->'snapshot_id') result
  from public.paper_orders o where exists(select 1 from entries e where e.plan_id=o.plan_id and e.account_id=o.account_id)
  order by o.order_id limit 50001
 ), accounts as materialized(
  select a.account_id,a.access_mode,a.owner_id from public.paper_accounts a
  where exists(select 1 from orders o where o.account_id=a.account_id) order by a.account_id limit 50001
 ), positions as materialized(
  select p.account_id,p.band_id,p.side,p.proof_id,p.payout,p.shares from public.paper_position_settlements p
  where exists(select 1 from orders o where o.account_id=p.account_id and o.band_id=p.band_id and o.side=p.side)
  order by p.account_id,p.band_id,p.side limit 50001
 ), trades as materialized(
  select t.trade_id,t.order_id,t.closed_at,t.net_pnl from public.paper_trades t
  where t.closed_at is not null and exists(select 1 from orders o where o.order_id=t.order_id)
  order by t.trade_id limit 50001
 ), venue as materialized(
  select v.market_id,v.winning_band_id,v.resolution_state from public.v_venue_market_resolution v
  where exists(select 1 from calls c where (c.identity->>'market_id')::uuid=v.market_id)
  order by v.market_id limit 50001
 ), labels as materialized(
  select b.band_id,b.band_label from public.bands b where exists(select 1 from venue v where v.winning_band_id=b.band_id)
  order by b.band_id limit 50001
 ) select jsonb_build_object(
  'day_max_prediction_entries',(select jsonb_build_object('rows',coalesce(jsonb_agg(to_jsonb(t)::text),'[]'),'count',count(*)) from entries t),
  'paper_orders',(select jsonb_build_object('rows',coalesce(jsonb_agg(to_jsonb(t)::text),'[]'),'count',count(*)) from orders t),
  'paper_accounts',(select jsonb_build_object('rows',coalesce(jsonb_agg(to_jsonb(t)::text),'[]'),'count',count(*)) from accounts t),
  'paper_position_settlements',(select jsonb_build_object('rows',coalesce(jsonb_agg(to_jsonb(t)::text),'[]'),'count',count(*)) from positions t),
  'paper_trades',(select jsonb_build_object('rows',coalesce(jsonb_agg(to_jsonb(t)::text),'[]'),'count',count(*)) from trades t),
  'v_venue_market_resolution',(select jsonb_build_object('rows',coalesce(jsonb_agg(to_jsonb(t)::text),'[]'),'count',count(*)) from venue t),
  'bands',(select jsonb_build_object('rows',coalesce(jsonb_agg(to_jsonb(t)::text),'[]'),'count',count(*)) from labels t)
 ) into snapshots;
 for item in select value from jsonb_each(snapshots) loop
  if (item->>'count')::integer>50000 then raise exception 'private_history_dependency_bound_exceeded';end if;
 end loop;
 select jsonb_object_agg(n.nspname||'.'||p.proname,encode(sha256(convert_to(jsonb_build_object('body',p.prosrc,'arguments',pg_get_function_arguments(p.oid),'result',pg_get_function_result(p.oid),'volatility',p.provolatile,'strict',p.proisstrict,'definer',p.prosecdef,'config',p.proconfig)::text,'UTF8')),'hex')) into hashes
 from pg_proc p join pg_namespace n on n.oid=p.pronamespace
 where p.oid in (
  'arbdesk_private.original_side_calculate(jsonb,numeric,numeric,numeric)'::regprocedure,
  'arbdesk_private.original_side_quote_usable(jsonb,numeric)'::regprocedure,
  'arbdesk_private.original_side_owner_valid(uuid)'::regprocedure,
  'arbdesk_private.original_side_projection(uuid,uuid,uuid,numeric)'::regprocedure,
  'public.read_original_side_call(uuid,uuid,uuid,numeric)'::regprocedure,
  'public.read_original_side_history(uuid,date,date,text[],text[],uuid,numeric,integer,integer)'::regprocedure);
 select coalesce(jsonb_agg(owner_id::text order by owner_id),'[]') into owners from(
  select owner_id from arbdesk_private.original_side_owners union select owner_id from arbdesk_private.original_side_accounts
 ) o;
 if jsonb_array_length(owners)>2000 then raise exception 'private_history_owner_bound_exceeded';end if;
 body:=jsonb_build_object('schema',2,'snapshot_at',(original->>'payload')::jsonb->>'snapshot_at',
  'source_functions',hashes,'dependencies',snapshots,'owners',owners,
  'capacity',arbdesk_private.original_side_capacity(),'live_retirement_allowed',false,
  'coverage','exact projected read dependencies; not whole-table archival coverage')::text;
 if octet_length(body)>8388608 then raise exception 'private_history_snapshot_byte_bound_exceeded';end if;
 return jsonb_build_object('original',original,'history',jsonb_build_object('payload',body,'sha256',encode(sha256(convert_to(body,'UTF8')),'hex')));
end $$;
revoke all on function public.begin_original_side_history_archive() from public,anon,authenticated;
grant execute on function public.begin_original_side_history_archive() to service_role;
