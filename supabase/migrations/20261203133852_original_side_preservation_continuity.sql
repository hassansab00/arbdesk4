-- Receipt registration preserves identity across a future, separately gated
-- retirement. It never removes rows or enables a retirement/capacity flag.
-- The live ledger and every operational dependency remain mandatory.
create table if not exists arbdesk_private.private_evaluation_preservation(
 entity text not null check(entity='original_side_evaluations'),
 record_id text not null, source_sha256 text not null check(source_sha256 ~ '^[a-f0-9]{64}$'),
 private_commit text not null check(private_commit ~ '^[a-f0-9]{40}$'),
 snapshot_sha256 text not null check(snapshot_sha256 ~ '^[a-f0-9]{64}$'),
 registered_at timestamptz not null default clock_timestamp(), primary key(entity,record_id)
);
alter table arbdesk_private.private_evaluation_preservation enable row level security;
revoke all on arbdesk_private.private_evaluation_preservation from public,anon,authenticated,service_role;
grant select on arbdesk_private.private_evaluation_preservation to service_role;
create or replace trigger original_side_receipt_immutable before update or delete
 on arbdesk_private.private_evaluation_preservation for each row execute function arbdesk_private.immutable_record();
create or replace trigger original_side_receipt_no_truncate before truncate
 on arbdesk_private.private_evaluation_preservation for each statement execute function arbdesk_private.immutable_record();

create or replace function public.register_original_side_preservation_v1(p_proof jsonb,p_rows jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare item jsonb; actual text; prior text; n integer:=0;
begin
 if p_proof->>'repo' is distinct from 'hassansab00/Arbdesk4-archive-001'
  or coalesce(p_proof->>'private_commit','') !~ '^[a-f0-9]{40}$'
  or coalesce(p_proof->>'snapshot_sha256','') !~ '^[a-f0-9]{64}$'
  or p_proof->>'entity' is distinct from 'original_side_evaluations'
  or jsonb_typeof(p_rows) is distinct from 'array' then raise exception 'bounded_private_preservation_proof_required';end if;
 if jsonb_array_length(p_rows)<1 or jsonb_array_length(p_rows)>100
  or (select count(distinct value->>'record_id') from jsonb_array_elements(p_rows))<>jsonb_array_length(p_rows)
  then raise exception 'distinct_bounded_preservation_rows_required';end if;
 for item in select value from jsonb_array_elements(p_rows) loop
  if jsonb_typeof(item->'record_id') is distinct from 'string'
   or coalesce(item->>'record_id','') !~ '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$'
   or coalesce(item->>'source_sha256','') !~ '^[a-f0-9]{64}$' then raise exception 'preservation_row_identity_required';end if;
  select encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex') into actual
   from arbdesk_private.original_side_evaluations t where evaluation_id=(item->>'record_id')::uuid for share;
  select source_sha256 into prior from arbdesk_private.private_evaluation_preservation
   where entity='original_side_evaluations' and record_id=item->>'record_id';
  if actual is null and prior is null then raise exception 'preservation_source_member_missing';end if;
  if (actual is not null and actual<>item->>'source_sha256')
   or (prior is not null and prior<>item->>'source_sha256') then raise exception 'preservation_source_hash_differs';end if;
  insert into arbdesk_private.private_evaluation_preservation(entity,record_id,source_sha256,private_commit,snapshot_sha256)
   values('original_side_evaluations',item->>'record_id',item->>'source_sha256',p_proof->>'private_commit',p_proof->>'snapshot_sha256')
   on conflict(entity,record_id) do nothing;
  -- A concurrent registration must agree, even when both saw no prior row.
  if (select source_sha256 from arbdesk_private.private_evaluation_preservation
   where entity='original_side_evaluations' and record_id=item->>'record_id')<>item->>'source_sha256'
   then raise exception 'preservation_source_hash_differs';end if;
  n:=n+1;
 end loop;
 return jsonb_build_object('verified_rows',n,'live_retirement_allowed',false);
end $$;

-- Reuse the unchanged single-snapshot history contract. The only archived-only
-- membership permitted here is leaf evaluation evidence. Ledger, orders, calls,
-- stage summaries and all other operational source rows must remain live.
create or replace function public.begin_original_side_continuity_archive_v1() returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare result jsonb; original jsonb; entity jsonb; entities jsonb:='[]'; hashes jsonb; ids jsonb;
 body text; t text; pk text; missing integer;
begin
 result:=public.begin_original_side_history_archive();original:=(result->'original'->>'payload')::jsonb;
 for entity in select value from jsonb_array_elements(original->'entities') loop
  t:=entity->>'table';pk:=entity->>'pk';
  if entity ? 'immutable_ids' then
   execute format('select coalesce(jsonb_object_agg(r.id,r.hash),''{}'') from(select %I::text id,encode(sha256(convert_to(to_jsonb(s)::text,''UTF8'')),''hex'') hash from arbdesk_private.%I s) r',pk,t) into hashes;
   if t='original_side_evaluations' then
    if exists(select 1 from arbdesk_private.private_evaluation_preservation r
      where r.entity=t and hashes ? r.record_id and hashes->>r.record_id<>r.source_sha256)
      then raise exception 'preserved_live_source_hash_differs';end if;
    select hashes||coalesce(jsonb_object_agg(r.record_id,r.source_sha256),'{}') into hashes
     from arbdesk_private.private_evaluation_preservation r where r.entity=t;
    entity:=entity||jsonb_build_object('preserved_ids',(select coalesce(jsonb_agg(r.record_id order by r.record_id),'[]')
     from arbdesk_private.private_evaluation_preservation r where r.entity=t));
   end if;
   select coalesce(jsonb_agg(key order by key),'[]'),count(*) into ids,missing from jsonb_object_keys(hashes) key;
   if missing>50000 then raise exception 'private_archive_membership_bound_exceeded';end if;
   entity:=entity||jsonb_build_object('immutable_ids',ids,'immutable_sha256',hashes,'rows',missing);
  end if;
  entities:=entities||jsonb_build_array(entity);
 end loop;
 body:=(original||jsonb_build_object('entities',entities))::text;
 if octet_length(body)>16777216 then raise exception 'private_continuity_membership_byte_bound_exceeded';end if;
 return result||jsonb_build_object('original',jsonb_build_object('payload',body,'sha256',encode(sha256(convert_to(body,'UTF8')),'hex')));
end $$;
revoke all on function public.register_original_side_preservation_v1(jsonb,jsonb),public.begin_original_side_continuity_archive_v1() from public,anon,authenticated;
grant execute on function public.register_original_side_preservation_v1(jsonb,jsonb),public.begin_original_side_continuity_archive_v1() to service_role;
