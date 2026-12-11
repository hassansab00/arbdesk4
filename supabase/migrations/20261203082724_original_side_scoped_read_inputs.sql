-- Service-only bounded inputs for the existing canonical paper readers.
-- No original SQL, financial rule, source row or retirement gate is changed.
create or replace function public.authorize_original_side_read(p_owner uuid,p_account uuid default null)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
 if not arbdesk_private.original_side_owner_valid(p_owner) then raise exception 'owner_required';end if;
 if p_account is not null and not exists(select 1 from arbdesk_private.original_side_accounts where account_id=p_account and owner_id=p_owner) then raise exception 'account_owner_required';end if;
 return jsonb_build_object('owner_id',p_owner,'account_id',p_account);
end $$;
revoke all on function public.authorize_original_side_read(uuid,uuid) from public,anon,authenticated;
grant execute on function public.authorize_original_side_read(uuid,uuid) to service_role;

create or replace function public.read_original_side_inputs(p_owner uuid,p_scope jsonb,p_cold_calls jsonb,p_known_books jsonb,p_known_rows jsonb default '{}')
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare account uuid:=(p_scope->>'account')::uuid; mode text:=p_scope->>'op';
 from_date date:=(p_scope->>'from')::date;to_date date:=(p_scope->>'to')::date;
 off integer:=coalesce((p_scope->>'offset')::integer,0);cities text[];checkpoints text[];
 candidates jsonb;chosen jsonb;mapping jsonb:='[]';selected uuid[];markets uuid[];total integer;page jsonb;
 rows jsonb:=p_scope->'rows';r jsonb;idx integer:=0;id uuid;packets jsonb;book_refs jsonb;
 snapshots jsonb;hashes jsonb;item jsonb;out_value jsonb;info record;pk text;refs jsonb;fresh jsonb;row_refs jsonb:='{}';
begin
 perform public.authorize_original_side_read(p_owner,account);
 if mode is null or mode not in ('call','history','resolve')
  or jsonb_typeof(p_cold_calls) is distinct from 'array' or jsonb_array_length(p_cold_calls)>50000
  or jsonb_typeof(p_known_books) is distinct from 'object' or octet_length(p_known_books::text)>8388608
  or jsonb_typeof(p_known_rows) is distinct from 'object' or octet_length(p_known_rows::text)>8388608
  or octet_length(p_cold_calls::text)>16777216 or octet_length(p_scope::text)>150000 then raise exception 'bounded_private_read_inputs_required';end if;
 if mode='history' and (from_date is null or to_date is null or to_date<from_date or to_date-from_date>31 or off<0 or off>10000) then raise exception 'bounded_history_scope_required';end if;
 if mode='resolve' and (jsonb_typeof(rows) is distinct from 'array' or jsonb_array_length(rows)>300) then raise exception 'bounded_row_scope_required';end if;
 if p_scope->'cities' is not null and p_scope->'cities'<>'null'::jsonb then
  cities:=array(select jsonb_array_elements_text(p_scope->'cities'));
  if cardinality(cities)>60 then raise exception 'bounded_history_scope_required';end if;
 end if;
 if p_scope->'checkpoints' is not null and p_scope->'checkpoints'<>'null'::jsonb then checkpoints:=array(select jsonb_array_elements_text(p_scope->'checkpoints'));end if;
 -- Cold metadata never supplies mutable authorization or computed results.
 with cold as(select jsonb_populate_record(null::arbdesk_private.original_side_calls,v) c from jsonb_array_elements(p_cold_calls) v),
 calls as(select c.* from arbdesk_private.original_side_calls c
  union all select (x.c).* from cold x where not exists(select 1 from arbdesk_private.original_side_calls h where h.call_id=(x.c).call_id))
 select coalesce(jsonb_agg(jsonb_build_object('call_id',c.call_id,'city_key',c.city_key,'target_date',c.target_date,'checkpoint',c.checkpoint,
  'frozen_at',c.frozen_at,'source_kind',c.source_kind,'identity',jsonb_build_object('predicted_band_label',c.identity->'predicted_band_label','market_id',c.identity->'market_id'),
  'source',jsonb_build_object('engine_version',c.source->'engine_version','decided_at',c.source->'decided_at',
   'predictive_context',jsonb_build_object('source_computed_at',c.source#>'{predictive_context,source_computed_at}')))),'[]') into candidates
 from(select * from calls c where mode='resolve' or (mode='call' and c.call_id=(p_scope->>'call')::uuid)
  or (mode='history' and c.target_date between from_date and to_date and (cities is null or c.city_key=any(cities)) and (checkpoints is null or c.checkpoint=any(checkpoints))) limit 50001) c;
 if jsonb_array_length(candidates)>50000 then raise exception 'private_call_index_bound_exceeded';end if;
 if mode='history' then
  total:=jsonb_array_length(candidates);
  select coalesce(jsonb_agg(v),'[]') into chosen from(select v from jsonb_array_elements(candidates) v
   order by (v->>'target_date')::date desc,(v->>'frozen_at')::timestamptz desc,(v->>'call_id')::uuid limit 100 offset off) t;
  page:=jsonb_build_object('total_calls',total,'offset',off,'limit',100,'truncated',off+100<total);
 elsif mode='call' then chosen:=candidates;
 else
  for r in select * from jsonb_array_elements(rows) loop
   id:=null;
   select (c->>'call_id')::uuid into id from jsonb_array_elements(candidates) c
    where c->>'city_key'=r->>'city_key' and (c->>'target_date')::date=(r->>'target_date')::date
     and c->>'checkpoint'=r->>'checkpoint' and c#>>'{identity,predicted_band_label}'=r->>'predicted_band_label'
     and (r->>'engine_version' is null or c#>>'{source,engine_version}'=r->>'engine_version')
     and case when r->>'checkpoint'='day_ahead' then c->>'source_kind'='day_max_day_ahead_calls'
      and (c#>>'{source,predictive_context,source_computed_at}')::timestamptz=(r->>'called_at')::timestamptz
      else c->>'source_kind'='prediction_checkpoints' and (c#>>'{source,decided_at}')::timestamptz=(r->>'called_at')::timestamptz end
    order by (c->>'frozen_at')::timestamptz,(c->>'call_id')::uuid limit 1;
   mapping:=mapping||jsonb_build_array(jsonb_build_object('index',idx,'row_key',r->>'row_key','call_id',id));idx:=idx+1;
  end loop;
  select coalesce(jsonb_agg(v),'[]') into chosen from jsonb_array_elements(candidates) v where v->>'call_id' in(select value->>'call_id' from jsonb_array_elements(mapping));
 end if;
 selected:=array(select (v->>'call_id')::uuid from jsonb_array_elements(chosen) v);
 markets:=array(select distinct (v#>>'{identity,market_id}')::uuid from jsonb_array_elements(chosen) v where v#>>'{identity,market_id}' is not null);
 if cardinality(selected)>300 then raise exception 'private_selected_call_bound_exceeded';end if;
 with orders as materialized(select o.* from arbdesk_private.original_side_orders o join arbdesk_private.original_side_accounts a using(account_id)
  where o.call_id=any(selected) and a.owner_id=p_owner and (account is null or a.account_id=account)),
 quotes as materialized(select q.* from arbdesk_private.original_side_quotes q where q.call_id=any(selected)),
 book_ids as(select snapshot_id from quotes where snapshot_id is not null union
  select k.key from jsonb_each(p_known_books) k where exists(select 1 from jsonb_array_elements_text(k.value->'calls') v where v::uuid=any(selected))),
 books as materialized(select b.*,to_jsonb(b)::text raw from arbdesk_private.original_side_books b join book_ids using(snapshot_id))
 select jsonb_build_object(
  'original_side_calls',(select coalesce(jsonb_agg(to_jsonb(c)::text),'[]') from arbdesk_private.original_side_calls c where c.call_id=any(selected)),
  'original_side_quotes',(select coalesce(jsonb_agg(to_jsonb(q)::text),'[]') from quotes q),
  'original_side_books',(select coalesce(jsonb_agg(raw),'[]') from books b where p_known_books#>>array[b.snapshot_id,'sha256'] is distinct from encode(sha256(convert_to(raw,'UTF8')),'hex')),
  'original_side_settlements',(select coalesce(jsonb_agg(to_jsonb(s)::text),'[]') from arbdesk_private.original_side_settlements s where s.call_id=any(selected)),
  'original_side_accounts',(select coalesce(jsonb_agg(to_jsonb(a)::text),'[]') from arbdesk_private.original_side_accounts a where a.owner_id=p_owner and (account is null or a.account_id=account)),
  'original_side_orders',(select coalesce(jsonb_agg(to_jsonb(o)::text),'[]') from orders o),
  'original_side_allocations',(select coalesce(jsonb_agg(to_jsonb(a)::text),'[]') from arbdesk_private.original_side_allocations a where exists(select 1 from orders o where o.allocation_id=a.allocation_id))
 ),(select coalesce(jsonb_agg(jsonb_build_object('snapshot_id',b.snapshot_id,'sha256',encode(sha256(convert_to(raw,'UTF8')),'hex'))),'[]') from books b)
 into packets,book_refs;
 -- Immutable payload reuse is bound to an actual current row hash. Current
 -- accounts/orders and legacy read projections are always refreshed in full.
 for info in select key,value from jsonb_each(packets) where key in('original_side_calls','original_side_quotes','original_side_settlements','original_side_allocations') loop
  pk:=case info.key when 'original_side_calls' then 'call_id' when 'original_side_quotes' then 'attempt_id' when 'original_side_settlements' then 'settlement_id' else 'allocation_id' end;
  select coalesce(jsonb_agg(jsonb_build_object('id',v::jsonb->>pk,'sha256',encode(sha256(convert_to(v,'UTF8')),'hex'))),'[]'),
   coalesce(jsonb_agg(v) filter(where p_known_rows#>>array[info.key,v::jsonb->>pk] is distinct from encode(sha256(convert_to(v,'UTF8')),'hex')),'[]')
   into refs,fresh from jsonb_array_elements_text(info.value) v;
  row_refs:=row_refs||jsonb_build_object(info.key,refs);packets:=jsonb_set(packets,array[info.key],fresh);
 end loop;
 with calls as materialized(select unnest(selected) call_id),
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
  where v.market_id=any(markets)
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

 for item in select value from jsonb_each(packets) loop
  if jsonb_typeof(item) is distinct from 'array' or jsonb_array_length(item)>50000 then raise exception 'private_read_packet_bound_exceeded';end if;
 end loop;
 out_value:=jsonb_build_object('schema',1,'owner_id',p_owner,'account_id',account,'observed_at',statement_timestamp(),
  'selected',chosen,'mapping',mapping,'page',page,'packets',packets,'book_refs',book_refs,'row_refs',row_refs,
  'dependencies',snapshots,'source_functions',hashes,'capacity',arbdesk_private.original_side_capacity(),'live_retirement_allowed',false);
 if octet_length(out_value::text)>33554432 then raise exception 'private_read_byte_bound_exceeded';end if;
 return out_value;
end $$;
revoke all on function public.read_original_side_inputs(uuid,jsonb,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.read_original_side_inputs(uuid,jsonb,jsonb,jsonb,jsonb) to service_role;
