-- THE OTHER CALLS' BULKY CONTEXT STILL LEAVES AFTER A DAY (Hassan, 29 Dec: "keep cutting until its under 477").
--
-- checkpoint_context_payloads strips three bulky predictive_context keys
-- (8.3 KB of JSON a call in the mirror's 28 Dec file, 316 calls) once a call
-- is a day old, but only for a call the private record holds. Since 29 Dec only
-- the evening call is registered there (ad4_paired_prices_evening_only.sql), so
-- every other first call would have kept its context for the full 7 days.
--
-- An unregistered first call is frozen whole in a private source part before
-- the checkpoint prune takes it. That now happens two days after its date
-- instead of eight: plan_original_side_source_v1 and
-- register_original_side_source_v1 are ad4_original_side_source_parts.sql's
-- with only that bound changed. The part is computed from the row before
-- anything is stripped, pushed, read back at the pushed commit and recomputed
-- here before it counts. v_prunable_checkpoint_contexts then also offers a call
-- in a registered source part; the strip keeps every guard it has (the mirror
-- first, the exact count, the sha256 restore check). The row itself stays its 7
-- days. Deletes nothing. Idempotent.

create or replace function public.plan_original_side_source_v1(p_before date,p_limit integer) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare wk date; calls uuid[]; part integer; label text; frozen jsonb;
begin
 if p_before is null or p_limit is null or p_limit<1 or p_limit>500 then raise exception 'bounded_source_plan_required';end if;
 if p_before>current_date-1 then raise exception 'source_window_too_recent';end if;
 select min(date_trunc('week',u.target_date)::date) into wk from arbdesk_private.original_side_unregistered_first_calls(p_before) u;
 if wk is null then
  return jsonb_build_object('before',p_before,'period',null,'calls','[]'::jsonb,'rows','[]'::jsonb,'unreadable','[]'::jsonb,'tables','{}'::jsonb);
 end if;
 label:=to_char(wk,'IYYY-"W"IW');
 select array_agg(z.call_id order by z.target_date,z.call_id) into calls from(
  select u.call_id,u.target_date from arbdesk_private.original_side_unregistered_first_calls(least(p_before,wk+7)) u
  where u.target_date>=wk order by u.target_date,u.call_id limit p_limit) z;
 frozen:=arbdesk_private.original_side_source_rows(calls);
 select coalesce(max(p.part_number),0)+1 into part from arbdesk_private.private_original_side_source_parts p where p.period=label;
 return jsonb_build_object('before',least(p_before,wk+7),'period',label,'part_number',part,'calls',to_jsonb(calls),
  'rows',frozen->'rows','unreadable',frozen->'unreadable',
  'tables',jsonb_build_object('original_side_calls',arbdesk_private.original_side_source_digest(frozen->'rows')));
end $$;

create or replace function public.register_original_side_source_v1(p_part jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare calls uuid[]; n integer; wk date; prior arbdesk_private.private_original_side_source_parts;
 claimed jsonb; claimed_bad jsonb; actual jsonb; frozen jsonb; stamp timestamptz; unreadable integer;
begin
 if jsonb_typeof(p_part) is distinct from 'object'
  or coalesce(p_part->>'part_sha256','') !~ '^[a-f0-9]{64}$'
  or coalesce(p_part->>'period','') !~ '^[0-9]{4}-W[0-9]{2}$'
  or jsonb_typeof(p_part->'part_number') is distinct from 'number' or p_part->>'part_number' !~ '^[1-9][0-9]{0,5}$'
  or p_part->>'file' is distinct from 'data/original_sides/sources/'||(p_part->>'part_sha256')||'.json.gz'
  or jsonb_typeof(p_part->'bytes') is distinct from 'number' or p_part->>'bytes' !~ '^[1-9][0-9]{0,11}$'
  or jsonb_typeof(p_part->'calls') is distinct from 'array'
  or jsonb_typeof(p_part->'unreadable') is distinct from 'array'
  or jsonb_typeof(p_part->'tables') is distinct from 'object'
  or (select array_agg(k order by k) from jsonb_object_keys(p_part->'tables') k) is distinct from array['original_side_calls']
  or jsonb_typeof(p_part#>'{tables,original_side_calls,rows}') is distinct from 'number'
  or coalesce(p_part#>>'{tables,original_side_calls,digest}','') !~ '^[a-f0-9]{64}$'
  or exists(select 1 from jsonb_array_elements(p_part->'unreadable') v
   where jsonb_typeof(v) is distinct from 'object' or jsonb_typeof(v->'error') is distinct from 'string'
    or coalesce(v->>'call_id','') !~ '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$')
  then raise exception 'source_part_identity_required';end if;
 n:=jsonb_array_length(p_part->'calls');
 if n<1 or n>500 or exists(select 1 from jsonb_array_elements(p_part->'calls') v
   where jsonb_typeof(v) is distinct from 'string' or v#>>'{}' !~ '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$')
  then raise exception 'bounded_source_calls_required';end if;
 select array_agg(distinct (v#>>'{}')::uuid) into calls from jsonb_array_elements(p_part->'calls') v;
 if cardinality(calls)<>n then raise exception 'bounded_source_calls_required';end if;
 claimed:=jsonb_build_object('original_side_calls',jsonb_build_object('rows',p_part#>'{tables,original_side_calls,rows}',
  'digest',p_part#>'{tables,original_side_calls,digest}'));
 select coalesce(jsonb_agg(jsonb_build_object('call_id',v->>'call_id','error',v->>'error') order by v->>'call_id'),'[]')
  into claimed_bad from jsonb_array_elements(p_part->'unreadable') v;
 if (select count(distinct v->>'call_id') from jsonb_array_elements(p_part->'unreadable') v)<>jsonb_array_length(claimed_bad)
  or exists(select 1 from jsonb_array_elements(claimed_bad) v where (v->>'call_id')::uuid<>all(calls)) then
  raise exception 'source_part_identity_required';end if;

 perform pg_advisory_xact_lock(hashtextextended('original-side-source-registry',0));
 select * into prior from arbdesk_private.private_original_side_source_parts where part_sha256=p_part->>'part_sha256';
 if found then
  if prior.period=p_part->>'period' and prior.part_number=(p_part->>'part_number')::integer
   and prior.file=p_part->>'file' and prior.bytes=(p_part->>'bytes')::bigint and prior.tables=claimed
   and (select array_agg(x.call_id order by x.call_id) from arbdesk_private.private_original_side_source_calls x
        where x.part_sha256=prior.part_sha256)=(select array_agg(c order by c) from unnest(calls) c)
   and (select coalesce(jsonb_agg(jsonb_build_object('call_id',x.call_id::text,'error',x.error) order by x.call_id::text),'[]')
        from arbdesk_private.private_original_side_source_calls x
        where x.part_sha256=prior.part_sha256 and not x.readable)=claimed_bad then
   return jsonb_build_object('part_sha256',prior.part_sha256,'period',prior.period,'part_number',prior.part_number,
    'calls',prior.call_count,'unreadable',jsonb_array_length(claimed_bad),'registered_at',prior.registered_at,'duplicate',true);
  end if;
  raise exception 'source_part_identity_differs';
 end if;
 if exists(select 1 from arbdesk_private.private_original_side_source_calls x where x.call_id=any(calls)) then
  raise exception 'call_already_in_source_part';end if;
 if exists(select 1 from arbdesk_private.private_original_side_source_parts p
   where p.period=p_part->>'period' and p.part_number=(p_part->>'part_number')::integer) then
  raise exception 'source_part_number_taken';end if;
 if exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=any(calls)) then
  raise exception 'call_already_registered';end if;

 -- Every call is a live checkpoint row, the first of its slot, in the part's
 -- ISO week, and old enough that the prune may take it.
 if (select count(*) from public.prediction_checkpoints p where p.checkpoint_id=any(calls))<>n
  or exists(select 1 from public.prediction_checkpoints p where p.checkpoint_id=any(calls)
   and exists(select 1 from public.prediction_checkpoints e
    where e.city_key=p.city_key and e.target_date=p.target_date and e.checkpoint=p.checkpoint
     and (e.decided_at,e.checkpoint_id)<(p.decided_at,p.checkpoint_id))) then
  raise exception 'call_not_first_unregistered';end if;
 select min(date_trunc('week',p.target_date)::date) into wk from public.prediction_checkpoints p where p.checkpoint_id=any(calls);
 if to_char(wk,'IYYY-"W"IW')<>p_part->>'period'
  or (select count(*) from public.prediction_checkpoints p where p.checkpoint_id=any(calls) and p.target_date>=wk and p.target_date<wk+7)<>n
  then raise exception 'source_calls_outside_period';end if;
 if exists(select 1 from public.prediction_checkpoints p where p.checkpoint_id=any(calls) and p.target_date>current_date-2) then
  raise exception 'source_call_too_recent';end if;

 frozen:=arbdesk_private.original_side_source_rows(calls);
 actual:=arbdesk_private.original_side_source_digest(frozen->'rows');
 if jsonb_build_object('original_side_calls',jsonb_build_object('rows',actual->'rows','digest',actual->'digest'))<>claimed
  or (select coalesce(jsonb_agg(v order by v->>'call_id'),'[]') from jsonb_array_elements(frozen->'unreadable') v)<>claimed_bad
  then raise exception 'source_part_digest_differs';end if;
 unreadable:=jsonb_array_length(claimed_bad);

 insert into arbdesk_private.private_original_side_source_parts(part_sha256,period,part_number,file,bytes,call_count,tables)
  values(p_part->>'part_sha256',p_part->>'period',(p_part->>'part_number')::integer,p_part->>'file',(p_part->>'bytes')::bigint,n,claimed)
  returning registered_at into stamp;
 insert into arbdesk_private.private_original_side_source_calls(call_id,part_sha256,readable,error)
  select c,p_part->>'part_sha256',b.error is null,b.error from unnest(calls) c
  left join(select (v->>'call_id')::uuid call_id,v->>'error' error from jsonb_array_elements(claimed_bad) v) b on b.call_id=c;
 return jsonb_build_object('part_sha256',p_part->>'part_sha256','period',p_part->>'period','part_number',(p_part->>'part_number')::integer,
  'calls',n,'unreadable',unreadable,'registered_at',stamp,'duplicate',false);
end $$;

do $migration$
declare v text;
begin
  if to_regclass('public.prediction_checkpoints') is null
     or not exists(select 1 from pg_attribute where attrelid=to_regclass('public.prediction_checkpoints')
                    and attname='predictive_context' and not attisdropped) then return; end if;
  v := $view$create or replace view public.v_prunable_checkpoint_contexts
with (security_invoker=true) as
select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.decided_at,
       encode(sha256(convert_to(p.predictive_context::text,'UTF8')),'hex') as context_sha256,
       m.part::text as context_moved,
       encode(sha256(convert_to(m.part::text,'UTF8')),'hex') as context_moved_sha256
  from public.prediction_checkpoints p
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(p.predictive_context)='object' then p.predictive_context end) e
                       where e.key in ('early_forecast_audit','ensemble_early','forecast_input')) m
 where m.part is not null$view$;
  -- A first call with no stored original-side row is rebuilt from this live
  -- row (original_side_source); it keeps its context. With no original-side
  -- record installed nothing rebuilds it.
  if to_regclass('arbdesk_private.original_side_calls') is not null
     and to_regclass('arbdesk_private.private_original_side_source_calls') is not null then
    v := v || $view$
   and (exists(select 1 from public.prediction_checkpoints e
                where e.city_key=p.city_key and e.target_date=p.target_date and e.checkpoint=p.checkpoint
                  and (e.decided_at,e.checkpoint_id)<(p.decided_at,p.checkpoint_id))
        or exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=p.checkpoint_id)
        -- frozen whole in a private source part, read back at its pushed commit
        or exists(select 1 from arbdesk_private.private_original_side_source_calls s where s.call_id=p.checkpoint_id))$view$;
  end if;
  if to_regclass('arbdesk_private.original_side_calls') is not null
     and to_regclass('arbdesk_private.private_original_side_source_calls') is null then
    return;  -- the view already installed keeps its rule
  end if;
  execute v;
  execute $c$comment on view public.v_prunable_checkpoint_contexts is
  'Prediction checkpoint calls whose predictive_context holds early_forecast_audit, ensemble_early or forecast_input, except the first call of a slot that has neither an original_side_calls row nor a registered private source part (original_side_source rebuilds it from the live row): those keys as text with their sha256 and the sha256 of the whole context. The caller cuts on decided_at (before yesterday''s UTC midnight). What the archive exports (dataset checkpoint_context_payloads) and prune_checkpoint_context_payloads strips. Service role only (sql/ad4_call_contexts_leave_in_two_days.sql).'$c$;
  revoke all on public.v_prunable_checkpoint_contexts from public,anon,authenticated;
  grant select on public.v_prunable_checkpoint_contexts to service_role;
end $migration$;
