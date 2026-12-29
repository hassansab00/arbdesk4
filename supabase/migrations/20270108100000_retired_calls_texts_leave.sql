-- THE RULE TEXTS AND PRICE LADDERS OF RETIRED CALLS LEAVE (Hassan, 29 Dec: "keep going until its under 477").
--
-- original_side_rule_receipts and original_side_ladder_receipts hold the venue
-- rule text and the band ladder each private call was made under: 1,855 and
-- 1,873 rows, 9.9 MiB, 29 Dec. When a sealed call leaves the live tables
-- (20261218120000) its two texts stayed. No live function reads them back; the
-- private archive's readers take them from the archive.
--
-- A text leaves only when
--   * no live call names it (identity.rules_sha256 / ladder_sha256),
--   * the nightly archive read it back at the pushed commit and hands over its
--     hash, which must be the hash of the live row, recomputed here.
-- private_original_side_archived_texts keeps its key and hash, so the rolling
-- archive still lists every text and refuses if one byte changes: the export
-- takes an archived text from its own verified files, as it already does for
-- every row it has. A text that left is not written again.
--
-- Re-stated, with that one addition: begin_original_side_continuity_archive_v1
-- (20261203133852). Idempotent.

create table if not exists arbdesk_private.private_original_side_archived_texts(
 entity text not null check(entity in ('original_side_rule_receipts','original_side_ladder_receipts')),
 record_id text not null check(record_id ~ '^[a-f0-9]{64}$'),
 source_sha256 bytea not null check(octet_length(source_sha256)=32),
 private_commit text not null check(private_commit ~ '^[a-f0-9]{40}$'),
 archived_at timestamptz not null default clock_timestamp(),
 primary key(entity,record_id)
);
alter table arbdesk_private.private_original_side_archived_texts enable row level security;
revoke all on arbdesk_private.private_original_side_archived_texts from public,anon,authenticated,service_role;
grant select on arbdesk_private.private_original_side_archived_texts to service_role;
create or replace trigger private_original_side_archived_texts_immutable before update or delete
 on arbdesk_private.private_original_side_archived_texts for each row execute function arbdesk_private.immutable_record();
create or replace trigger private_original_side_archived_texts_no_truncate before truncate
 on arbdesk_private.private_original_side_archived_texts for each statement execute function arbdesk_private.immutable_record();

create or replace function arbdesk_private.original_side_text_is_archived() returns trigger
language plpgsql set search_path='' as $$
begin
 if exists(select 1 from arbdesk_private.private_original_side_archived_texts a where a.entity=tg_table_name
   and a.record_id=to_jsonb(new)->>case when tg_table_name='original_side_rule_receipts' then 'rules_sha256' else 'ladder_sha256' end)
  then return null; end if;
 return new;
end $$;
revoke all on function arbdesk_private.original_side_text_is_archived() from public,anon,authenticated;
create or replace trigger original_side_text_is_archived before insert on arbdesk_private.original_side_rule_receipts
 for each row execute function arbdesk_private.original_side_text_is_archived();
create or replace trigger original_side_text_is_archived before insert on arbdesk_private.original_side_ladder_receipts
 for each row execute function arbdesk_private.original_side_text_is_archived();

-- The texts no live call names, with the hash the archive must hold.
create or replace function public.plan_original_side_texts_v1(p_limit integer default 100) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare rows jsonb;
begin
 if p_limit is null or p_limit not between 1 and 100 then raise exception 'bounded_text_plan_required';end if;
 select coalesce(jsonb_agg(to_jsonb(d)),'[]') into rows from(
  (select 'original_side_rule_receipts' entity,r.rules_sha256 record_id,encode(sha256(convert_to(to_jsonb(r)::text,'UTF8')),'hex') source_sha256
   from arbdesk_private.original_side_rule_receipts r
   where r.rules_sha256 ~ '^[a-f0-9]{64}$' and not exists(select 1 from arbdesk_private.original_side_calls c where c.identity->>'rules_sha256'=r.rules_sha256)
   order by r.rules_sha256 limit p_limit)
  union all
  (select 'original_side_ladder_receipts',l.ladder_sha256,encode(sha256(convert_to(to_jsonb(l)::text,'UTF8')),'hex')
   from arbdesk_private.original_side_ladder_receipts l
   where l.ladder_sha256 ~ '^[a-f0-9]{64}$' and not exists(select 1 from arbdesk_private.original_side_calls c where c.identity->>'ladder_sha256'=l.ladder_sha256)
   order by l.ladder_sha256 limit p_limit)) d;
 return jsonb_build_object('schema',1,'texts',rows);
end $$;

create or replace function public.retire_original_side_texts_v1(p_commit text,p_rows jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare item jsonb; t text; pk text; k text; actual text; kept integer:=0; removed integer:=0; n integer;
begin
 if coalesce(p_commit,'') !~ '^[a-f0-9]{40}$' or jsonb_typeof(p_rows) is distinct from 'array' then raise exception 'text_archive_proof_required';end if;
 if jsonb_array_length(p_rows) not between 1 and 200
  or (select count(distinct (value->>'entity',value->>'record_id')) from jsonb_array_elements(p_rows))<>jsonb_array_length(p_rows)
  then raise exception 'text_distinct_bounded_rows_required';end if;
 perform pg_advisory_xact_lock(hashtextextended('original-side-sealed-registry',0));
 perform set_config('lock_timeout','5s',true);
 -- A call registered meanwhile must see its text, or wait for this to end.
 lock table arbdesk_private.original_side_calls in share row exclusive mode;
 for item in select value from jsonb_array_elements(p_rows) loop
  t:=item->>'entity';k:=item->>'record_id';
  if t is null or t not in ('original_side_rule_receipts','original_side_ladder_receipts') or coalesce(k,'') !~ '^[a-f0-9]{64}$'
   or coalesce(item->>'source_sha256','') !~ '^[a-f0-9]{64}$' then raise exception 'text_row_identity_required';end if;
  pk:=case when t='original_side_rule_receipts' then 'rules_sha256' else 'ladder_sha256' end;
  if exists(select 1 from arbdesk_private.original_side_calls c where c.identity->>pk=k) then kept:=kept+1;continue;end if;
  actual:=null;
  execute format('select encode(sha256(convert_to(to_jsonb(r)::text,''UTF8'')),''hex'') from arbdesk_private.%I r where r.%I=$1 for update',t,pk) into actual using k;
  if actual is null then
   select encode(a.source_sha256,'hex') into actual from arbdesk_private.private_original_side_archived_texts a where a.entity=t and a.record_id=k;
   if actual is distinct from item->>'source_sha256' then raise exception 'text_archive_hash_differs';end if;
   continue;
  end if;
  if actual<>item->>'source_sha256' then raise exception 'text_archive_hash_differs';end if;
  insert into arbdesk_private.private_original_side_archived_texts(entity,record_id,source_sha256,private_commit)
   values(t,k,decode(actual,'hex'),p_commit);
  perform set_config('arbdesk.archiving',t,true);
  execute format('delete from arbdesk_private.%I r where r.%I=$1',t,pk) using k;
  get diagnostics n=row_count;
  perform set_config('arbdesk.archiving','',true);
  if n<>1 then raise exception 'text_delete_did_not_take_one_row';end if;
  removed:=removed+1;
 end loop;
 return jsonb_build_object('removed',removed,'kept',kept,'rows',jsonb_array_length(p_rows));
end $$;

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
   if t in ('original_side_rule_receipts','original_side_ladder_receipts') then
    -- A text the archive alone holds stays a member, by the hash it had live.
    select hashes||coalesce(jsonb_object_agg(r.record_id,encode(r.source_sha256,'hex')),'{}') into hashes
     from arbdesk_private.private_original_side_archived_texts r where r.entity=t and not hashes ? r.record_id;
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
revoke all on function public.plan_original_side_texts_v1(integer),public.retire_original_side_texts_v1(text,jsonb),
 public.begin_original_side_continuity_archive_v1() from public,anon,authenticated;
grant execute on function public.plan_original_side_texts_v1(integer),public.retire_original_side_texts_v1(text,jsonb),
 public.begin_original_side_continuity_archive_v1() to service_role;

do $$ declare t text; begin
 foreach t in array array['original_side_rule_receipts','original_side_ladder_receipts'] loop
  execute format('alter table arbdesk_private.%I set (autovacuum_vacuum_scale_factor=0.02,autovacuum_vacuum_threshold=50,'
   ||'toast.autovacuum_vacuum_scale_factor=0.02,toast.autovacuum_vacuum_threshold=50)',t);
 end loop;
end $$;

notify pgrst, 'reload schema';
