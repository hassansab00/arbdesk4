-- THE OLD FIRST CALLS GO TO THE ARCHIVE BEFORE THE CHECKPOINT PRUNE (17 Dec).
--
-- On 17 Dec prune_prediction_checkpoints refused the nightly checkpoint_rows
-- prune: "first calls in this range have no original-side record yet". The
-- guard exists because the private original-side readers build an
-- unregistered first call from its live prediction_checkpoints row
-- (original_side_projection and resolve_original_side_history_rows, through
-- arbdesk_private.original_side_source). Nothing will ever register those old
-- calls: only the insert trigger, the 90-minute runtime calls and the 90-day
-- day_max_prediction_entries replay call register_original_side_call.
--
-- This migration lets them leave the same way every other row leaves: into the
-- private archive first. The nightly private preservation job freezes each
-- unregistered first call as the exact row the projection would build from it
-- (to_jsonb(jsonb_populate_record(null::arbdesk_private.original_side_calls,
-- arbdesk_private.original_side_source(id))), registered_at null because it
-- was never registered), writes one ISO week's part to
-- data/original_sides/sources/<sha256>.json.gz in the private archive, pushes
-- it, reads it back at the pushed commit, and only then registers it here.
-- A call whose source raises is kept in the part as unreadable with its error:
-- the live projection returns nothing for it today either.
--
--   arbdesk_private.original_side_unregistered_first_calls(p_before)
--       the prune guard's predicate, less the calls already in a source part
--   public.plan_original_side_source_v1(p_before,p_limit)   one week's next part
--   public.register_original_side_source_v1(p_part)    verify a part against
--       live rows, recomputed, and register it
--
-- prune_prediction_checkpoints is re-stated with one change: a first call in a
-- registered source part no longer counts as unregistered. Every other guard
-- and the refusal text are those of 20261215120000 unchanged; with no source
-- registry (to_regclass) the guard is exactly the old one.
--
-- Additive otherwise: no existing table, view, trigger or reader function is
-- changed (the six reader functions fingerprinted in
-- web/lib/server/originalSideSql.json are untouched), no row is removed, and
-- the capacity formula does not count the registry: both tables are named
-- private_original_side_source_*, which `relname like 'original_side_%'`
-- (original_side_capacity) does not match. No foreign key points at
-- original_side_calls: a source call is by definition not registered there.
-- Idempotent.

create table if not exists arbdesk_private.private_original_side_source_parts(
 part_sha256 text primary key check(part_sha256 ~ '^[a-f0-9]{64}$'),
 period text not null check(period ~ '^[0-9]{4}-W[0-9]{2}$'),
 part_number integer not null check(part_number>=1),
 file text not null check(file='data/original_sides/sources/'||part_sha256||'.json.gz'),
 bytes bigint not null check(bytes>0),
 call_count integer not null check(call_count>=1),
 tables jsonb not null check(jsonb_typeof(tables)='object'),
 registered_at timestamptz not null default clock_timestamp(),
 unique(period,part_number)
);
create table if not exists arbdesk_private.private_original_side_source_calls(
 call_id uuid primary key,
 part_sha256 text not null references arbdesk_private.private_original_side_source_parts(part_sha256),
 readable boolean not null,
 error text,
 check((readable and error is null) or (not readable and error is not null))
);
create index if not exists private_original_side_source_calls_part
 on arbdesk_private.private_original_side_source_calls(part_sha256,call_id);

do $$ declare t text; begin
 foreach t in array array['private_original_side_source_parts','private_original_side_source_calls'] loop
  execute format('alter table arbdesk_private.%I enable row level security',t);
  execute format('revoke all on arbdesk_private.%I from public,anon,authenticated,service_role',t);
  execute format('grant select on arbdesk_private.%I to service_role',t);
  execute format('create or replace trigger private_original_side_source_immutable before update or delete on arbdesk_private.%I for each row execute function arbdesk_private.immutable_record()',t);
  execute format('create or replace trigger private_original_side_source_no_truncate before truncate on arbdesk_private.%I for each statement execute function arbdesk_private.immutable_record()',t);
 end loop;
end $$;

-- The prune guard's predicate: the first call of its slot (earliest
-- decided_at, then checkpoint_id) dated before p_before with no
-- original_side_calls row, less the calls already in a source part.
create or replace function arbdesk_private.original_side_unregistered_first_calls(p_before date)
returns table(call_id uuid,target_date date)
language plpgsql stable set search_path='' as $$
begin
 return query
 select p.checkpoint_id,p.target_date from public.prediction_checkpoints p
 where p.target_date<p_before
  and not exists(select 1 from public.prediction_checkpoints e
                  where e.city_key=p.city_key and e.target_date=p.target_date and e.checkpoint=p.checkpoint
                    and (e.decided_at,e.checkpoint_id)<(p.decided_at,p.checkpoint_id))
  and not exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=p.checkpoint_id)
  and not exists(select 1 from arbdesk_private.private_original_side_source_calls s where s.call_id=p.checkpoint_id);
end $$;

-- Each call's frozen row, exactly the shape original_side_projection builds
-- from original_side_source, or the error its source raises now.
create or replace function arbdesk_private.original_side_source_rows(p_calls uuid[])
returns jsonb language plpgsql stable set search_path='' as $$
declare id uuid; rows jsonb:='[]'; bad jsonb:='[]';
begin
 foreach id in array coalesce(p_calls,'{}') loop
  begin
   rows:=rows||jsonb_build_array(to_jsonb(jsonb_populate_record(null::arbdesk_private.original_side_calls,
    arbdesk_private.original_side_source(id)))::text);
  exception when others then
   bad:=bad||jsonb_build_array(jsonb_build_object('call_id',id,'error',left(sqlerrm,300)));
  end;
 end loop;
 return jsonb_build_object('rows',rows,'unreadable',bad);
end $$;

-- ids, count and digest of row texts with the sealed registry's formula
-- (20261213230000): sha256 over the lines `<call_id>:<sha256(row text)>`,
-- sorted in C collation, joined with a single "\n".
create or replace function arbdesk_private.original_side_source_digest(p_rows jsonb)
returns jsonb language sql immutable set search_path='' as $$
 select jsonb_build_object('pk','call_id','ids',coalesce(jsonb_agg(x.id order by x.id collate "C"),'[]'),'rows',count(*),
  'digest',encode(sha256(convert_to(coalesce(string_agg(x.id||':'||x.h,E'\n' order by (x.id||':'||x.h) collate "C"),''),'UTF8')),'hex'))
 from(select (v#>>'{}')::jsonb->>'call_id' id,encode(sha256(convert_to(v#>>'{}','UTF8')),'hex') h
      from jsonb_array_elements(p_rows) v) x
$$;

-- The next part: the earliest ISO week with unregistered first calls dated
-- before p_before, at most p_limit of them, with each call's frozen row text
-- (or its error) and the digest of the readable rows.
create or replace function public.plan_original_side_source_v1(p_before date,p_limit integer) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare wk date; calls uuid[]; part integer; label text; frozen jsonb;
begin
 if p_before is null or p_limit is null or p_limit<1 or p_limit>500 then raise exception 'bounded_source_plan_required';end if;
 if p_before>current_date-7 then raise exception 'source_window_too_recent';end if;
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

-- Verify a source part against rows recomputed now and register it. Refuses
-- a call that is registered, already in a source part, not the first call of
-- its slot, outside the part's ISO week or dated after current_date-8 (the
-- prune keeps current_date-7 on), and any part whose readable rows, digest or
-- unreadable calls and errors differ. An identical retry returns the existing
-- registration and writes nothing.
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
 if exists(select 1 from public.prediction_checkpoints p where p.checkpoint_id=any(calls) and p.target_date>current_date-8) then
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

revoke all on function arbdesk_private.original_side_unregistered_first_calls(date),arbdesk_private.original_side_source_rows(uuid[]),
 arbdesk_private.original_side_source_digest(jsonb),public.plan_original_side_source_v1(date,integer),
 public.register_original_side_source_v1(jsonb) from public,anon,authenticated;
grant execute on function arbdesk_private.original_side_unregistered_first_calls(date),arbdesk_private.original_side_source_rows(uuid[]),
 arbdesk_private.original_side_source_digest(jsonb),public.plan_original_side_source_v1(date,integer),
 public.register_original_side_source_v1(jsonb) to service_role;

-- prune_prediction_checkpoints as 20261215120000 installed it, with one
-- change: a first call in a registered source part is not unregistered.
create or replace function public.prune_prediction_checkpoints(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_unrecorded bigint; v_unregistered bigint := 0; v_keyed boolean; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: v_prediction_lineup reads 7 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('checkpoint_rows','prediction_checkpoints')) then
    return jsonb_build_object('ok',false,'error','a signed checkpoint dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_prediction_checkpoints') is null then
    return jsonb_build_object('ok',false,'error','prediction_checkpoints is not installed here');
  end if;
  if to_regclass('public.checkpoint_call_record') is null then
    return jsonb_build_object('ok',false,'error','checkpoint_call_record is missing: apply 20261213160000 first');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.prediction_checkpoints in share row exclusive mode;
  end if;
  select exists(select 1 from pg_constraint where contype='f'
                 and confrelid='public.prediction_checkpoints'::regclass) into v_keyed;
  select count(*),count(*) filter(where decided_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_prediction_checkpoints where target_date<v_before;
  select count(*) into v_unrecorded from public.v_prunable_prediction_checkpoints p
   where p.target_date<v_before
     and not exists(select 1 from public.checkpoint_call_record r
                     where r.checkpoint_id=p.checkpoint_id
                       and (r.city_key,r.target_date,r.checkpoint,r.decided_at,r.local_decision_time,
                            r.engine_version,r.top_band_id,r.top_prob,r.centre_c,r.sigma_c,
                            r.running_max_c,r.probs,r.market,r.inputs_ok,r.priced_from)
                       is not distinct from
                           (p.city_key,p.target_date,p.checkpoint,p.decided_at,p.local_decision_time,
                            p.engine_version,p.top_band_id,p.top_prob,p.centre_c,p.sigma_c,
                            p.running_max_c,p.probs,p.market,p.inputs_ok,p.priced_from));
  if to_regclass('arbdesk_private.original_side_calls') is not null then
    execute $q$select count(*) from public.prediction_checkpoints p
      where p.target_date<$1
        and not exists(select 1 from public.prediction_checkpoints e
                        where e.city_key=p.city_key and e.target_date=p.target_date and e.checkpoint=p.checkpoint
                          and (e.decided_at,e.checkpoint_id)<(p.decided_at,p.checkpoint_id))
        and not exists(select 1 from arbdesk_private.original_side_calls c where c.call_id=p.checkpoint_id)$q$
      || case when to_regclass('arbdesk_private.private_original_side_source_calls') is null then ''
         else $q$
        and not exists(select 1 from arbdesk_private.private_original_side_source_calls s where s.call_id=p.checkpoint_id)$q$ end
      into v_unregistered using v_before;
  end if;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before,
                              'not_in_call_record',v_unrecorded,'unregistered_first_calls',v_unregistered,
                              'still_keyed',v_keyed);
  end if;
  if v_keyed then
    return jsonb_build_object('ok',false,'error','a foreign key still references prediction_checkpoints: apply 20261213190000 first',
                              'would_delete',v_doomed);
  end if;
  if v_unrecorded>0 then
    return jsonb_build_object('ok',false,'error','calls in this range are not in checkpoint_call_record exactly',
                              'would_delete',v_doomed,'not_in_call_record',v_unrecorded);
  end if;
  if v_unregistered>0 then
    return jsonb_build_object('ok',false,'error','first calls in this range have no original-side record yet; register_original_side_call keeps them first',
                              'would_delete',v_doomed,'unregistered_first_calls',v_unregistered);
  end if;
  perform set_config('arbdesk.archiving','prediction_checkpoints',true);
  delete from public.prediction_checkpoints p
   where p.target_date<v_before
     and p.checkpoint_id in (select v.checkpoint_id from public.v_prunable_prediction_checkpoints v
                              where v.target_date<v_before);
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed then
    raise exception 'prune_prediction_checkpoints: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed call; checkpoint_call_record keeps its scoreboard columns');
end $fn$;
revoke all on function public.prune_prediction_checkpoints(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_prediction_checkpoints(integer,boolean,date,bigint) to service_role;
