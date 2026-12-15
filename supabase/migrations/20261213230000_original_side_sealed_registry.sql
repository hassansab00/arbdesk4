-- ORIGINAL-SIDE SEALED REGISTRY, STAGE A: ADDITIVE ONLY.
--
-- The private original_side_* tables grow without bound and capture stops at
-- the ceiling arbdesk_private.original_side_capacity() measures. The lasting
-- fix seals old, fully settled calls into immutable weekly archive files and
-- registers each file here. This migration adds only the registry and its
-- read/verify functions:
--
--   arbdesk_private.original_side_sealable(p_before)  which calls are safe to seal
--   public.plan_original_side_seal_v1(p_before,p_limit)  one week's next part
--   public.register_original_side_sealed_v1(p_part)  verify a part against live rows
--
-- Nothing calls them yet. No row is removed from any table, no existing
-- function, view or trigger is replaced, and the capacity formula is untouched:
-- both new tables are named private_original_side_sealed_*, which
-- `relname like 'original_side_%'` does not match. Registration never
-- authorizes retirement (live_retirement_allowed is always false); retiring
-- live rows is a separate change that needs Hassan's yes.
--
-- A table digest is sha256 over the lines `<id>:<sha256(to_jsonb(row)::text)>`
-- for every member row, sorted in C collation and joined with a single "\n"
-- (no trailing newline). The row hash is the one the private preservation
-- registry already uses (20261203133852).

create table if not exists arbdesk_private.private_original_side_sealed_parts(
 part_sha256 text primary key check(part_sha256 ~ '^[a-f0-9]{64}$'),
 period text not null check(period ~ '^[0-9]{4}-W[0-9]{2}$'),
 part_number integer not null check(part_number>=1),
 sealed_before date not null,
 file text not null check(file='data/original_sides/sealed/'||part_sha256||'.json.gz'),
 bytes bigint not null check(bytes>0),
 call_count integer not null check(call_count>=1),
 tables jsonb not null check(jsonb_typeof(tables)='object'),
 registered_at timestamptz not null default clock_timestamp(),
 unique(period,part_number)
);
create table if not exists arbdesk_private.private_original_side_sealed_calls(
 call_id uuid primary key references arbdesk_private.original_side_calls(call_id),
 part_sha256 text not null references arbdesk_private.private_original_side_sealed_parts(part_sha256)
);
create index if not exists private_original_side_sealed_calls_part
 on arbdesk_private.private_original_side_sealed_calls(part_sha256,call_id);

do $$ declare t text; begin
 foreach t in array array['private_original_side_sealed_parts','private_original_side_sealed_calls'] loop
  execute format('alter table arbdesk_private.%I enable row level security',t);
  execute format('revoke all on arbdesk_private.%I from public,anon,authenticated,service_role',t);
  execute format('grant select on arbdesk_private.%I to service_role',t);
  execute format('create or replace trigger private_original_side_sealed_immutable before update or delete on arbdesk_private.%I for each row execute function arbdesk_private.immutable_record()',t);
  execute format('create or replace trigger private_original_side_sealed_no_truncate before truncate on arbdesk_private.%I for each statement execute function arbdesk_private.immutable_record()',t);
 end loop;
end $$;

-- A call is sealable only when nothing can still write a row tied to it:
-- its ISO week is behind p_before, p_before is at least 8 days old (the
-- settlement candidates re-check verified calls for 7 days), every order of
-- the call is terminal, every allocation for its city and date has a terminal
-- order or a release ledger entry, the latest settlement is verified_*, and
-- every filled or partial order has its payout entry for that settlement,
-- and no settlement or stage event for the call was written in the last day.
-- The settlement worker records a settlement and then, in a separate call,
-- its settlement_attempt stage event; the quiet day keeps a part from being
-- registered between those two writes.
create or replace function arbdesk_private.original_side_sealable(p_before date)
returns table(call_id uuid,target_date date)
language sql stable set search_path='' as $$
 select c.call_id,c.target_date
 from arbdesk_private.original_side_calls c
 cross join lateral(
  select s.settlement_id,s.state,s.received_at from arbdesk_private.original_side_settlements s
  where s.call_id=c.call_id order by s.received_at desc,s.settlement_id desc limit 1) latest
 where p_before is not null and p_before<=current_date-8 and c.target_date<p_before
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

-- Every live row tied to a set of calls, per table: ids, count and digest.
-- Allocations, plans, accounts, policies and release entries belong to an
-- account and a date rather than a call, so they are not members.
create or replace function arbdesk_private.original_side_seal_members(p_calls uuid[])
returns jsonb language plpgsql stable set search_path='' as $$
declare m record; ids jsonb; n bigint; digest text; result jsonb:='{}';
begin
 for m in select * from (values
  ('original_side_calls','call_id','call_id=any($1)'),
  ('original_side_quotes','attempt_id','call_id=any($1)'),
  ('original_side_evaluations','evaluation_id','quote_id in(select q.attempt_id from arbdesk_private.original_side_quotes q where q.call_id=any($1))'),
  ('original_side_books','snapshot_id','snapshot_id in(select q.snapshot_id from arbdesk_private.original_side_quotes q where q.call_id=any($1))'),
  ('original_side_decisions','decision_id','call_id=any($1)'),
  ('original_side_orders','order_id','call_id=any($1)'),
  ('original_side_execution_events','order_id','order_id in(select o.order_id from arbdesk_private.original_side_orders o where o.call_id=any($1))'),
  ('original_side_settlements','settlement_id','call_id=any($1)'),
  ('original_side_resolution_receipts','proof_hash','proof_hash in(select t.proof_hash from arbdesk_private.original_side_settlements t where t.call_id=any($1))'),
  ('original_side_ledger','entry_id','call_id=any($1) or order_id in(select o.order_id from arbdesk_private.original_side_orders o where o.call_id=any($1))'),
  ('original_side_stage_events','event_id','call_id=any($1)')
 ) v(tbl,pk,cond) loop
  execute format('select count(*),coalesce(jsonb_agg(x.id order by x.id collate "C"),''[]''),'
   ||'encode(sha256(convert_to(coalesce(string_agg(x.id||'':''||x.h,E''\n'' order by (x.id||'':''||x.h) collate "C"),''''),''UTF8'')),''hex'') '
   ||'from(select s.%I::text id,encode(sha256(convert_to(to_jsonb(s)::text,''UTF8'')),''hex'') h from arbdesk_private.%I s where %s) x',
   m.pk,m.tbl,m.cond) using p_calls into n,ids,digest;
  if n>50000 then raise exception 'sealed_part_membership_bound_exceeded';end if;
  result:=result||jsonb_build_object(m.tbl,jsonb_build_object('pk',m.pk,'ids',ids,'rows',n,'digest',digest));
 end loop;
 return result;
end $$;

-- The next part to seal: the earliest whole ISO week before p_before that
-- still has unsealed sealable calls, at most p_limit of them.
create or replace function public.plan_original_side_seal_v1(p_before date,p_limit integer) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare wk date; calls uuid[]; part integer; label text;
begin
 if p_before is null or p_limit is null or p_limit<1 or p_limit>500 then raise exception 'bounded_seal_plan_required';end if;
 if p_before>current_date-8 then raise exception 'seal_window_too_recent';end if;
 select min(date_trunc('week',s.target_date)::date) into wk
  from arbdesk_private.original_side_sealable(p_before) s
  where date_trunc('week',s.target_date)::date+7<=p_before
   and not exists(select 1 from arbdesk_private.private_original_side_sealed_calls x where x.call_id=s.call_id);
 if wk is null then
  return jsonb_build_object('before',p_before,'period',null,'calls','[]'::jsonb,'tables','{}'::jsonb,'live_retirement_allowed',false);
 end if;
 label:=to_char(wk,'IYYY-"W"IW');
 select array_agg(z.call_id order by z.target_date,z.call_id) into calls from(
  select s.call_id,s.target_date from arbdesk_private.original_side_sealable(wk+7) s
  where s.target_date>=wk
   and not exists(select 1 from arbdesk_private.private_original_side_sealed_calls x where x.call_id=s.call_id)
  order by s.target_date,s.call_id limit p_limit) z;
 select coalesce(max(p.part_number),0)+1 into part from arbdesk_private.private_original_side_sealed_parts p where p.period=label;
 return jsonb_build_object('before',wk+7,'period',label,'part_number',part,'calls',to_jsonb(calls),
  'tables',arbdesk_private.original_side_seal_members(calls),'live_retirement_allowed',false);
end $$;

-- Verify a sealed part against the live rows and register it. Refuses a call
-- that is not sealable or is already in another part, and any table whose
-- count or digest differs. An identical retry returns the existing
-- registration and writes nothing.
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

 -- Every call exists, all fall in the part's ISO week, and that week is sealable.
 select min(date_trunc('week',c.target_date)::date) into wk from arbdesk_private.original_side_calls c where c.call_id=any(calls);
 if wk is null or to_char(wk,'IYYY-"W"IW')<>p_part->>'period'
  or (select count(*) from arbdesk_private.original_side_calls c where c.call_id=any(calls) and c.target_date>=wk and c.target_date<wk+7)<>n
  then raise exception 'sealed_calls_outside_period';end if;
 if (select count(*) from arbdesk_private.original_side_sealable(wk+7) s where s.call_id=any(calls))<>n then
  raise exception 'call_not_sealable';end if;

 select coalesce(jsonb_object_agg(key,jsonb_build_object('rows',value->'rows','digest',value->'digest')),'{}') into actual
  from jsonb_each(arbdesk_private.original_side_seal_members(calls));
 if actual<>claimed then raise exception 'sealed_part_digest_differs';end if;

 insert into arbdesk_private.private_original_side_sealed_parts(part_sha256,period,part_number,sealed_before,file,bytes,call_count,tables)
  values(p_part->>'part_sha256',p_part->>'period',(p_part->>'part_number')::integer,wk+7,p_part->>'file',(p_part->>'bytes')::bigint,n,actual)
  returning registered_at into stamp;
 insert into arbdesk_private.private_original_side_sealed_calls(call_id,part_sha256)
  select c,p_part->>'part_sha256' from unnest(calls) c;
 return jsonb_build_object('part_sha256',p_part->>'part_sha256','period',p_part->>'period','part_number',(p_part->>'part_number')::integer,
  'calls',n,'registered_at',stamp,'duplicate',false,'live_retirement_allowed',false);
end $$;

revoke all on function arbdesk_private.original_side_sealable(date),arbdesk_private.original_side_seal_members(uuid[]),
 public.plan_original_side_seal_v1(date,integer),public.register_original_side_sealed_v1(jsonb) from public,anon,authenticated;
grant execute on function arbdesk_private.original_side_sealable(date),arbdesk_private.original_side_seal_members(uuid[]),
 public.plan_original_side_seal_v1(date,integer),public.register_original_side_sealed_v1(jsonb) to service_role;
