-- SETTLED PAIRED YES/NO RECORDS MAY BE SEALED FROM FOUR DAYS OLD, NOT EIGHT
-- (Hassan, 25 Dec: the migration "needs to be done before dec 28 so keep
-- moving"). Nothing is collected less: the same rows go to the same verified
-- private parts, sooner.
--
-- The eight days came from original_side_settlement_candidates, which asks the
-- venue again about a settled call for 7 days. A call was never sealed on its
-- date alone: its newest settlement must be verified (Gamma closed and
-- resolved, CLOB closed, not accepting orders and naming the same winner, or
-- a verified split or void) and more than a day old, its orders terminal and
-- paid, and nothing written for it in the last day. All of that is unchanged.
-- What stops is asking again on days 5 to 7 about an observation-only call
-- both venues had finally resolved; a disputed or pending one is not verified
-- and stays, and so does every call the paper desk traded.
--
-- Changed: the date bound in original_side_sealable,
-- plan_original_side_seal_v1 and register_original_side_sealed_v1. The
-- digests, every refusal, and the retirement (at least 12 hours after
-- registration, in a later run) are the text of 20261213230000 and
-- 20261231050000. scripts/private_original_sides.py SEAL_WAIT_DAYS asks for the
-- same four days. Idempotent.

create or replace function arbdesk_private.original_side_sealable(p_before date)
returns table(call_id uuid,target_date date)
language sql stable set search_path='' as $$
 select c.call_id,c.target_date
 from arbdesk_private.original_side_calls c
 cross join lateral(
  select s.settlement_id,s.state,s.received_at from arbdesk_private.original_side_settlements s
  where s.call_id=c.call_id order by s.received_at desc,s.settlement_id desc limit 1) latest
 where p_before is not null and p_before<=current_date-4 and c.target_date<p_before
  and latest.state like 'verified_%'
  and latest.received_at<clock_timestamp()-interval '1 day'
  and not exists(select 1 from arbdesk_private.original_side_stage_events e
   where e.call_id=c.call_id and e.recorded_at>=clock_timestamp()-interval '1 day')
  and not exists(select 1 from arbdesk_private.original_side_orders o
   where o.call_id=c.call_id and o.status not in ('filled','partial','rejected','expired'))
  and not exists(select 1 from arbdesk_private.original_side_orders o
   where o.call_id=c.call_id and o.status in ('filled','partial')
    and not exists(select 1 from arbdesk_private.original_side_ledger l
     where l.order_id=o.order_id and l.settlement_id=latest.settlement_id and l.event_type='settlement_payout'))
  and not exists(select 1 from arbdesk_private.original_side_allocations al
   join arbdesk_private.original_side_allocation_plans ap on ap.plan_id=al.plan_id
   where ap.target_date=c.target_date and al.city_key=c.city_key
    and not exists(select 1 from arbdesk_private.original_side_orders o
     where o.allocation_id=al.allocation_id and o.status in ('filled','partial','rejected','expired'))
    and not exists(select 1 from arbdesk_private.original_side_ledger l where l.event_key='release:'||al.allocation_id))
$$;

create or replace function public.plan_original_side_seal_v1(p_before date,p_limit integer) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare wk date; calls uuid[]; part integer; label text;
begin
 if p_before is null or p_limit is null or p_limit<1 or p_limit>500 then raise exception 'bounded_seal_plan_required';end if;
 if p_before>current_date-4 then raise exception 'seal_window_too_recent';end if;
 select min(date_trunc('week',s.target_date)::date) into wk
  from arbdesk_private.original_side_sealable(p_before) s
  where not exists(select 1 from arbdesk_private.private_original_side_sealed_calls x where x.call_id=s.call_id);
 if wk is null then
  return jsonb_build_object('before',p_before,'period',null,'calls','[]'::jsonb,'tables','{}'::jsonb,'live_retirement_allowed',false);
 end if;
 label:=to_char(wk,'IYYY-"W"IW');
 select array_agg(z.call_id order by z.target_date,z.call_id) into calls from(
  select s.call_id,s.target_date from arbdesk_private.original_side_sealable(least(wk+7,p_before)) s
  where s.target_date>=wk
   and not exists(select 1 from arbdesk_private.private_original_side_sealed_calls x where x.call_id=s.call_id)
  order by s.target_date,s.call_id limit p_limit) z;
 select coalesce(max(p.part_number),0)+1 into part from arbdesk_private.private_original_side_sealed_parts p where p.period=label;
 return jsonb_build_object('before',least(wk+7,p_before),'period',label,'part_number',part,'calls',to_jsonb(calls),
  'tables',arbdesk_private.original_side_seal_members(calls),'live_retirement_allowed',false);
end $$;

create or replace function public.register_original_side_sealed_v1(p_part jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare calls uuid[]; n integer; wk date; prior arbdesk_private.private_original_side_sealed_parts;
 claimed jsonb; actual jsonb; stamp timestamptz;
begin
 if jsonb_typeof(p_part) is distinct from 'object'
  or coalesce(p_part->>'part_sha256','') !~ '^[a-f0-9]{64}$'
  or coalesce(p_part->>'period','') !~ '^[0-9]{4}-W[0-9]{2}$'
  or jsonb_typeof(p_part->'part_number') is distinct from 'number' or p_part->>'part_number' !~ '^[1-9][0-9]{0,5}$'
  or p_part->>'file' is distinct from 'data/original_sides/sealed/'||(p_part->>'part_sha256')||'.json.gz'
  or jsonb_typeof(p_part->'bytes') is distinct from 'number' or p_part->>'bytes' !~ '^[1-9][0-9]{0,11}$'
  or jsonb_typeof(p_part->'calls') is distinct from 'array'
  or jsonb_typeof(p_part->'tables') is distinct from 'object' then raise exception 'sealed_part_identity_required';end if;
 n:=jsonb_array_length(p_part->'calls');
 if n<1 or n>500 or exists(select 1 from jsonb_array_elements(p_part->'calls') v
   where jsonb_typeof(v) is distinct from 'string' or v#>>'{}' !~ '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$')
  then raise exception 'bounded_sealed_calls_required';end if;
 select array_agg(distinct (v#>>'{}')::uuid) into calls from jsonb_array_elements(p_part->'calls') v;
 if cardinality(calls)<>n then raise exception 'bounded_sealed_calls_required';end if;
 select coalesce(jsonb_object_agg(key,jsonb_build_object('rows',value->'rows','digest',value->'digest')),'{}') into claimed
  from jsonb_each(p_part->'tables');

 perform pg_advisory_xact_lock(hashtextextended('original-side-sealed-registry',0));
 select * into prior from arbdesk_private.private_original_side_sealed_parts where part_sha256=p_part->>'part_sha256';
 if found then
  if prior.period=p_part->>'period' and prior.part_number=(p_part->>'part_number')::integer
   and prior.file=p_part->>'file' and prior.bytes=(p_part->>'bytes')::bigint and prior.tables=claimed
   and (select array_agg(x.call_id order by x.call_id) from arbdesk_private.private_original_side_sealed_calls x
        where x.part_sha256=prior.part_sha256)=(select array_agg(c order by c) from unnest(calls) c) then
   return jsonb_build_object('part_sha256',prior.part_sha256,'period',prior.period,'part_number',prior.part_number,
    'calls',prior.call_count,'registered_at',prior.registered_at,'duplicate',true,'live_retirement_allowed',false);
  end if;
  raise exception 'sealed_part_identity_differs';
 end if;
 if exists(select 1 from arbdesk_private.private_original_side_sealed_calls x where x.call_id=any(calls)) then
  raise exception 'call_already_sealed';end if;
 if exists(select 1 from arbdesk_private.private_original_side_sealed_parts p
   where p.period=p_part->>'period' and p.part_number=(p_part->>'part_number')::integer) then
  raise exception 'sealed_part_number_taken';end if;

 -- Every call exists, all fall in the part's ISO week, and each is sealable.
 select min(date_trunc('week',c.target_date)::date) into wk from arbdesk_private.original_side_calls c where c.call_id=any(calls);
 if wk is null or to_char(wk,'IYYY-"W"IW')<>p_part->>'period'
  or (select count(*) from arbdesk_private.original_side_calls c where c.call_id=any(calls) and c.target_date>=wk and c.target_date<wk+7)<>n
  then raise exception 'sealed_calls_outside_period';end if;
 if (select count(*) from arbdesk_private.original_side_sealable(least(wk+7,current_date-4)) s where s.call_id=any(calls))<>n then
  raise exception 'call_not_sealable';end if;

 select coalesce(jsonb_object_agg(key,jsonb_build_object('rows',value->'rows','digest',value->'digest')),'{}') into actual
  from jsonb_each(arbdesk_private.original_side_seal_members(calls));
 if actual<>claimed then raise exception 'sealed_part_digest_differs';end if;

 insert into arbdesk_private.private_original_side_sealed_parts(part_sha256,period,part_number,sealed_before,file,bytes,call_count,tables)
  values(p_part->>'part_sha256',p_part->>'period',(p_part->>'part_number')::integer,least(wk+7,current_date-4),p_part->>'file',(p_part->>'bytes')::bigint,n,actual)
  returning registered_at into stamp;
 insert into arbdesk_private.private_original_side_sealed_calls(call_id,part_sha256)
  select c,p_part->>'part_sha256' from unnest(calls) c;
 return jsonb_build_object('part_sha256',p_part->>'part_sha256','period',p_part->>'period','part_number',(p_part->>'part_number')::integer,
  'calls',n,'registered_at',stamp,'duplicate',false,'live_retirement_allowed',false);
end $$;

revoke all on function public.plan_original_side_seal_v1(date,integer),public.register_original_side_sealed_v1(jsonb) from public,anon,authenticated;
grant execute on function public.plan_original_side_seal_v1(date,integer),public.register_original_side_sealed_v1(jsonb) to service_role;
