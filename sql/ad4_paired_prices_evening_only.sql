-- PAIRED YES/NO PRICES ARE RECORDED AT THE EVENING CALL ONLY (Hassan, 29 Dec: "Yes evening only").
--
-- Every hour's first calls were registered as private original-side calls and
-- their direct YES and NO books captured. Hassan trades the evening before, and
-- All-City NO reads only d1_eve (store.py). FreezeLedger captures its own books.
-- From here a call is registered at its freeze, and quoted by the tick, only when it is
-- d1_eve, or a running original-side desk has a slot on that city and checkpoint.
--
-- Nothing recorded is touched. A call that is not registered stays in
-- prediction_checkpoints with its prediction, the private readers build it from
-- there as they do for the calls before 11 Nov, and the nightly private archive
-- freezes that row in a source part before the checkpoint prune
-- (ad4_original_side_source_parts.sql). What is given up: a direct YES/NO quote
-- pair for the other calls of the day, from now on.
--
-- original_side_runtime is 20261218120000's with that one condition;
-- original_side_freeze_receipt is 20261111214539's with it. Idempotent.

create or replace function arbdesk_private.original_side_recorded_call(p_city text,p_checkpoint text)
returns boolean language sql stable set search_path='' as $$
 select p_checkpoint='d1_eve' or exists(
  select 1 from arbdesk_private.original_side_accounts a join arbdesk_private.original_side_policies policy using(policy_id)
  where (select e.action from arbdesk_private.original_side_policy_events e where e.policy_id=a.policy_id order by event_id desc limit 1) in ('activate','resume')
   and exists(select 1 from jsonb_array_elements(policy.config->'slots') choice
    where choice->>'city_key'=p_city and choice->>'checkpoint'=p_checkpoint))
$$;
revoke all on function arbdesk_private.original_side_recorded_call(text,text) from public,anon,authenticated;
grant execute on function arbdesk_private.original_side_recorded_call(text,text) to service_role;
comment on function arbdesk_private.original_side_recorded_call(text,text) is
 'Whether a call gets a private paired YES/NO record: the evening call (d1_eve), or a slot of a running original-side desk (Hassan, 29 Dec).';

create or replace function arbdesk_private.original_side_freeze_receipt() returns trigger language plpgsql set search_path='' as $$
declare v_row jsonb:=to_jsonb(new);
begin
 if not arbdesk_private.original_side_recorded_call(v_row->>'city_key',
   case when tg_table_name='prediction_checkpoints' then v_row->>'checkpoint' else v_row#>>'{record,checkpoint}' end) then return new; end if;
 perform public.register_original_side_call((v_row->>case when tg_table_name='prediction_checkpoints' then 'checkpoint_id' else 'call_id' end)::uuid);
 return new;
exception when others then
 begin insert into arbdesk_private.original_side_stage_events(call_id,stage,reason)
 values((to_jsonb(new)->>case when tg_table_name='prediction_checkpoints' then 'checkpoint_id' else 'call_id' end)::uuid,'freeze_registration',left(sqlerrm,300));
 exception when others then null;end;
 return new;
end $$;

create or replace function public.original_side_runtime(p_limit integer default 100) returns jsonb
language sql security definer set search_path='' as $$
 select jsonb_build_object('capacity',arbdesk_private.original_side_capacity(),'calls',coalesce((select jsonb_agg(to_jsonb(t)) from(
  select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.decided_at,p.frozen_at,
   coalesce((select jsonb_object_agg(s.side,s.n) from(select q.side,count(*) n,bool_or(q.status='captured') captured from arbdesk_private.original_side_quotes q where q.call_id=p.checkpoint_id group by q.side) s),'{}') attempts,
   coalesce((select jsonb_agg(side) from (values ('YES'),('NO')) sides(side)
    where arbdesk_private.original_side_observation_complete(p.checkpoint_id,side)),'[]') captured_sides
  from public.v_day_max_original_calls p where (arbdesk_private.original_side_capacity()->>'capture_allowed')::boolean and p.target_date between current_date-1 and current_date+2 and p.frozen_at>=clock_timestamp()-interval '90 minutes'
   and arbdesk_private.original_side_recorded_call(p.city_key,p.checkpoint)
   and (p.predictive_context->>'source_kind'='day_max_day_ahead_calls' or not exists(select 1 from public.prediction_checkpoints x where x.city_key=p.city_key and x.target_date=p.target_date and x.checkpoint=p.checkpoint and (x.decided_at,x.checkpoint_id)<(p.decided_at,p.checkpoint_id)))
   and ((select count(*) from (values ('YES'),('NO')) sides(side)
     where arbdesk_private.original_side_observation_complete(p.checkpoint_id,side))<2
     or exists(select 1 from arbdesk_private.original_side_accounts a join arbdesk_private.original_side_policies policy using(policy_id)
      where (select e.action from arbdesk_private.original_side_policy_events e where e.policy_id=a.policy_id order by event_id desc limit 1) in ('activate','resume')
       and p.frozen_at>=a.activated_at and exists(select 1 from jsonb_array_elements(policy.config->'slots') choice where choice->>'city_key'=p.city_key and choice->>'checkpoint'=p.checkpoint)
       and not exists(select 1 from arbdesk_private.original_side_orders o where o.account_id=a.account_id and o.call_id=p.checkpoint_id)))
  order by p.frozen_at,p.checkpoint_id limit least(greatest(p_limit,1),200)
 ) t),'[]'),
 'historical_calls',coalesce((select jsonb_agg(to_jsonb(t)) from (
  select distinct e.checkpoint_id from public.day_max_prediction_entries e
  where e.target_date>=current_date-90 and (arbdesk_private.original_side_capacity()->>'capture_allowed')::boolean
   and not exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=e.checkpoint_id)
   and not exists(select 1 from arbdesk_private.private_original_side_sealed_calls s where s.call_id=e.checkpoint_id)
  order by e.checkpoint_id limit 30) t),'[]'),
 'accounts',coalesce((select jsonb_agg(jsonb_build_object('account_id',a.account_id,'policy_id',a.policy_id,'config',p.config))
  from arbdesk_private.original_side_accounts a join arbdesk_private.original_side_policies p using(policy_id)
  where (select e.action from arbdesk_private.original_side_policy_events e where e.policy_id=p.policy_id order by event_id desc limit 1) in ('activate','resume')),'[]'))
$$;
