-- ORIGINAL-SIDE SEALING, STAGE C: ROLLING MEMBERSHIP WITHOUT SEALED ROWS.
--
-- Stage A (20261213230000) registers weekly parts that the nightly private
-- archive has committed and verified. This adds one read-only function:
--
--   public.begin_original_side_continuity_archive_v2()
--
-- It is begin_original_side_continuity_archive_v1() with the rows of
-- registered sealed calls taken out of the rolling membership, so the rolling
-- private history bundle stops carrying rows that live in sealed parts. A row
-- leaves the rolling membership only when
--   * it is a member (original_side_seal_members) of a registered part,
--   * that part's live rows still have exactly the registered counts and
--     digests (otherwise the whole part stays rolling and is listed as
--     changed), and
--   * no row that stays rolling references it through a foreign key (a book
--     or resolution receipt shared with a call that is not sealed stays).
-- Nothing is removed from any table, v1 is unchanged, and while nothing is
-- registered v2 returns v1's membership byte for byte. The exporter calls v2
-- only when AD4_ORIGINAL_SIDE_SEALING is on.
create or replace function public.begin_original_side_continuity_archive_v2() returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare result jsonb; original jsonb; part record; members jsonb; actual jsonb;
 drops jsonb:='{}'; applied jsonb:='[]'; changed jsonb:='[]'; tables text[]; pks jsonb:='{}';
 fk record; referenced text[]; moved boolean; entity jsonb; entities jsonb:='[]'; gone text[];
 t text; pk text; body text; n integer;
begin
 result:=public.begin_original_side_continuity_archive_v1();
 original:=(result->'original'->>'payload')::jsonb;
 select array_agg(e->>'table'),jsonb_object_agg(e->>'table',e->>'pk') into tables,pks
  from jsonb_array_elements(original->'entities') e;

 for part in select p.part_sha256,p.period,p.part_number,p.tables,
   (select array_agg(c.call_id order by c.call_id) from arbdesk_private.private_original_side_sealed_calls c
    where c.part_sha256=p.part_sha256) calls
   from arbdesk_private.private_original_side_sealed_parts p order by p.period,p.part_number,p.part_sha256 loop
  members:=arbdesk_private.original_side_seal_members(part.calls);
  select coalesce(jsonb_object_agg(key,jsonb_build_object('rows',value->'rows','digest',value->'digest')),'{}') into actual
   from jsonb_each(members);
  if actual is distinct from part.tables then changed:=changed||to_jsonb(part.part_sha256);continue;end if;
  applied:=applied||jsonb_build_array(jsonb_build_object('part_sha256',part.part_sha256,'period',part.period,
   'part_number',part.part_number,'tables',part.tables));
  for t in select key from jsonb_each(members) loop
   drops:=jsonb_set(drops,array[t],coalesce((select jsonb_agg(distinct x) from(
    select jsonb_array_elements_text(coalesce(drops->t,'[]')) x union select jsonb_array_elements_text(members->t->'ids')) d),'[]'));
  end loop;
 end loop;
 if drops='{}' then
  return result||jsonb_build_object('sealed',jsonb_build_object('applied',applied,'changed',changed));
 end if;

 -- Rows archived only (retained after a live removal) have no live references
 -- to follow here; no live row has been removed yet, so refuse rather than guess.
 if exists(select 1 from jsonb_array_elements(original->'entities') e
   where e->>'table'='original_side_evaluations' and exists(select 1 from jsonb_array_elements_text(coalesce(e->'preserved_ids','[]')) r
    where not exists(select 1 from arbdesk_private.original_side_evaluations v where v.evaluation_id::text=r)))
  then raise exception 'sealed_membership_with_archived_only_rows_unsupported';end if;

 -- A sealed row stays rolling while a rolling row references it.
 loop
  moved:=false;
  for fk in select cl.relname child,a.attname col,pl.relname parent
   from pg_constraint k join pg_class cl on cl.oid=k.conrelid join pg_class pl on pl.oid=k.confrelid
   join pg_namespace ns on ns.oid=cl.relnamespace
   join pg_attribute a on a.attrelid=k.conrelid and a.attnum=k.conkey[1]
   where k.contype='f' and ns.nspname='arbdesk_private' and cardinality(k.conkey)=1
    and cl.relname=any(tables) and pl.relname=any(tables)
   order by cl.relname,a.attname,pl.relname loop
   if coalesce(jsonb_array_length(drops->fk.parent),0)=0 then continue;end if;
   execute format('select array_agg(distinct x.%I::text) from arbdesk_private.%I x '
    ||'where x.%I::text=any($1) and not (x.%I::text=any($2))',fk.col,fk.child,fk.col,pks->>fk.child)
    using array(select jsonb_array_elements_text(drops->fk.parent)),
          array(select jsonb_array_elements_text(coalesce(drops->fk.child,'[]')))
    into referenced;
   if referenced is not null then
    drops:=jsonb_set(drops,array[fk.parent::text],coalesce((select jsonb_agg(x) from jsonb_array_elements_text(drops->fk.parent) x
     where x<>all(referenced)),'[]'));
    moved:=true;
   end if;
  end loop;
  exit when not moved;
 end loop;

 for entity in select value from jsonb_array_elements(original->'entities') loop
  t:=entity->>'table';pk:=entity->>'pk';
  gone:=array(select jsonb_array_elements_text(coalesce(drops->t,'[]')));
  if cardinality(gone)>0 then
   if entity ? 'mutable_snapshot' then
    select coalesce(jsonb_agg(v order by o),'[]'),count(*) into members,n
     from jsonb_array_elements(entity->'mutable_snapshot') with ordinality s(v,o)
     where ((v#>>'{}')::jsonb->>pk)<>all(gone);
    entity:=entity||jsonb_build_object('mutable_snapshot',members,'rows',n);
   else
    select coalesce(jsonb_agg(v order by o),'[]'),count(*) into members,n
     from jsonb_array_elements(entity->'immutable_ids') with ordinality s(v,o) where (v#>>'{}')<>all(gone);
    entity:=entity||jsonb_build_object('immutable_ids',members,'immutable_sha256',(entity->'immutable_sha256')-gone,'rows',n);
    if entity ? 'preserved_ids' then
     entity:=entity||jsonb_build_object('preserved_ids',coalesce((select jsonb_agg(v order by o)
      from jsonb_array_elements(entity->'preserved_ids') with ordinality s(v,o) where (v#>>'{}')<>all(gone)),'[]'));
    end if;
   end if;
  end if;
  entities:=entities||jsonb_build_array(entity);
 end loop;
 body:=(original||jsonb_build_object('entities',entities))::text;
 if octet_length(body)>16777216 then raise exception 'private_continuity_membership_byte_bound_exceeded';end if;
 return result||jsonb_build_object('original',jsonb_build_object('payload',body,'sha256',encode(sha256(convert_to(body,'UTF8')),'hex')),
  'sealed',jsonb_build_object('applied',applied,'changed',changed));
end $$;
revoke all on function public.begin_original_side_continuity_archive_v2() from public,anon,authenticated;
grant execute on function public.begin_original_side_continuity_archive_v2() to service_role;
