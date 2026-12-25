-- SETTLED PAIRED YES/NO RECORDS ARE SEALED BY DAY, NOT BY WHOLE WEEK
-- (Hassan, 25 Dec: "Yes move them, get it under 500 by 31 Dec").
--
-- A part waited until its whole ISO week was 8 days old, so a Monday's calls
-- stayed live for 15 days. No check needs the whole week: a call is sealable
-- when its own date is before p_before (at least 8 days old: settlements are
-- re-checked for 7 days), its settlement is verified, its orders are terminal
-- and paid, and nothing was written for it in the last day. A part still holds
-- one ISO week's calls, now of the days that are old enough; the rest of the
-- week follows in later part numbers, as late-settled calls already do.
--
-- Changed: plan_original_side_seal_v1 drops the whole-week condition and
-- bounds the week by p_before; register_original_side_sealed_v1 bounds it by
-- current_date-8. original_side_sealable, the digests, every refusal and the
-- retirement (12 hours after registration, traded calls stay) are unchanged.
-- Otherwise the text of 20261213230000. Idempotent.

create or replace function public.plan_original_side_seal_v1(p_before date,p_limit integer) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare wk date; calls uuid[]; part integer; label text;
begin
 if p_before is null or p_limit is null or p_limit<1 or p_limit>500 then raise exception 'bounded_seal_plan_required';end if;
 if p_before>current_date-8 then raise exception 'seal_window_too_recent';end if;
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
 if (select count(*) from arbdesk_private.original_side_sealable(least(wk+7,current_date-8)) s where s.call_id=any(calls))<>n then
  raise exception 'call_not_sealable';end if;

 select coalesce(jsonb_object_agg(key,jsonb_build_object('rows',value->'rows','digest',value->'digest')),'{}') into actual
  from jsonb_each(arbdesk_private.original_side_seal_members(calls));
 if actual<>claimed then raise exception 'sealed_part_digest_differs';end if;

 insert into arbdesk_private.private_original_side_sealed_parts(part_sha256,period,part_number,sealed_before,file,bytes,call_count,tables)
  values(p_part->>'part_sha256',p_part->>'period',(p_part->>'part_number')::integer,least(wk+7,current_date-8),p_part->>'file',(p_part->>'bytes')::bigint,n,actual)
  returning registered_at into stamp;
 insert into arbdesk_private.private_original_side_sealed_calls(call_id,part_sha256)
  select c,p_part->>'part_sha256' from unnest(calls) c;
 return jsonb_build_object('part_sha256',p_part->>'part_sha256','period',p_part->>'period','part_number',(p_part->>'part_number')::integer,
  'calls',n,'registered_at',stamp,'duplicate',false,'live_retirement_allowed',false);
end $$;

revoke all on function public.plan_original_side_seal_v1(date,integer),public.register_original_side_sealed_v1(jsonb) from public,anon,authenticated;
grant execute on function public.plan_original_side_seal_v1(date,integer),public.register_original_side_sealed_v1(jsonb) to service_role;
