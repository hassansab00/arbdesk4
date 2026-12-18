-- ORIGINAL-SIDE SEALING, STAGE D: THE LIVE ROWS OF SEALED CALLS LEAVE.
-- Hassan, 17 Dec 07:46Z, to the five whole-history tables: "Move all five".
--
-- Stages A-C (20261213230000, 20261215100000) seal old, fully settled calls
-- into immutable weekly parts in the private archive and register each part
-- here; the rolling private bundle already leaves their rows out. Every row
-- still stayed in the live tables, which grow about 3 MiB a day toward the
-- 96 MiB capture ceiling (arbdesk_private.original_side_capacity).
--
-- This adds
--
--   public.retire_original_side_sealed_v1(p_part)   remove one registered
--       part's observation-only calls from the live tables
--   public.original_side_live_reads_complete()       false once any part is
--       retired: the live readers alone no longer see every call
--
-- and two append-only registries, private_original_side_retired_parts and
-- private_original_side_retired_calls (outside the capacity formula, which
-- counts relname like 'original_side_%').
--
-- A part retires only when
--   * the nightly archive committed it, read it back at the pushed commit and
--     registered it at least 12 hours earlier (an earlier run),
--   * its live rows still have exactly the registered counts and digests,
--     recomputed here in the same transaction.
-- Only observation-only calls leave: no decision, no order, no ledger entry
-- (by call or by settlement) and no stage event tied to an account or an
-- allocation. A call the paper desk traded stays live, with every row its
-- account, ledger, P&L and guards read; the kept calls' rows are digested at
-- retirement and must stay identical. A book or resolution receipt another
-- live row still references stays. Each table's removed count must equal the
-- members counted before the delete, or nothing is removed.
--
-- Re-stated, each with one change:
--   begin_original_side_continuity_archive_v2   a retired part stays applied:
--       its kept calls are checked against their digest at retirement, and its
--       removed evaluations (which v1 still lists from the preservation
--       registry) leave the rolling membership; any other preserved evaluation
--       that is not live still refuses. Membership is the same as before the
--       removal.
--   begin_original_side_history_archive   the history dependencies of a
--       retired call (its public entries and its market's resolution) stay in
--       the bundle the reader uses.
--   register_original_side_call   a retired call is not registered again; it
--       returns {call_id, retired:true, eligibility:'retired'}.
--   original_side_runtime   historical_calls leaves sealed calls out.
--   original_side_unregistered_first_calls, prune_prediction_checkpoints   a
--       sealed call is not an unregistered first call.
-- The six reader functions fingerprinted in web/lib/server/originalSideSql.json
-- are untouched. The foreign key from private_original_side_sealed_calls to
-- original_side_calls is dropped: a sealed call may now be in the archive only.
-- Idempotent.

do $$
declare k text;
begin
 for k in select conname from pg_constraint
  where conrelid='arbdesk_private.private_original_side_sealed_calls'::regclass and contype='f'
   and confrelid='arbdesk_private.original_side_calls'::regclass loop
  execute format('alter table arbdesk_private.private_original_side_sealed_calls drop constraint %I',k);
 end loop;
end $$;

create table if not exists arbdesk_private.private_original_side_retired_parts(
 part_sha256 text primary key references arbdesk_private.private_original_side_sealed_parts(part_sha256),
 private_commit text not null check(private_commit ~ '^[a-f0-9]{40}$'),
 retired_calls integer not null check(retired_calls>=1),
 kept_calls integer not null check(kept_calls>=0),
 kept jsonb not null check(jsonb_typeof(kept)='object'),
 deleted jsonb not null check(jsonb_typeof(deleted)='object'),
 evaluations jsonb not null check(jsonb_typeof(evaluations)='array'),
 retired_at timestamptz not null default clock_timestamp()
);
create table if not exists arbdesk_private.private_original_side_retired_calls(
 call_id uuid primary key references arbdesk_private.private_original_side_sealed_calls(call_id),
 part_sha256 text not null references arbdesk_private.private_original_side_retired_parts(part_sha256),
 market_id text
);
create index if not exists private_original_side_retired_calls_part
 on arbdesk_private.private_original_side_retired_calls(part_sha256,call_id);

do $$ declare t text; begin
 foreach t in array array['private_original_side_retired_parts','private_original_side_retired_calls'] loop
  execute format('alter table arbdesk_private.%I enable row level security',t);
  execute format('revoke all on arbdesk_private.%I from public,anon,authenticated,service_role',t);
  execute format('grant select on arbdesk_private.%I to service_role',t);
  execute format('create or replace trigger private_original_side_retired_immutable before update or delete on arbdesk_private.%I for each row execute function arbdesk_private.immutable_record()',t);
  execute format('create or replace trigger private_original_side_retired_no_truncate before truncate on arbdesk_private.%I for each statement execute function arbdesk_private.immutable_record()',t);
 end loop;
end $$;

-- The calls of a set that the paper desk never touched: no decision, order or
-- ledger entry, and no stage event tied to an account or allocation.
create or replace function arbdesk_private.original_side_observation_only(p_calls uuid[])
returns uuid[] language sql stable set search_path='' as $$
 select coalesce(array_agg(c order by c),'{}') from unnest(coalesce(p_calls,'{}')) c
 where not exists(select 1 from arbdesk_private.original_side_decisions d where d.call_id=c)
  and not exists(select 1 from arbdesk_private.original_side_orders o where o.call_id=c)
  and not exists(select 1 from arbdesk_private.original_side_ledger l where l.call_id=c
   or l.settlement_id in(select s.settlement_id from arbdesk_private.original_side_settlements s where s.call_id=c))
  and not exists(select 1 from arbdesk_private.original_side_stage_events e where e.call_id=c
   and (e.account_id is not null or e.allocation_id is not null))
$$;

-- A table's rows and digest, without its ids.
create or replace function arbdesk_private.original_side_seal_digests(p_members jsonb)
returns jsonb language sql immutable set search_path='' as $$
 select coalesce(jsonb_object_agg(key,jsonb_build_object('rows',value->'rows','digest',value->'digest')),'{}')
 from jsonb_each(p_members)
$$;

create or replace function public.retire_original_side_sealed_v1(p_part jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare part arbdesk_private.private_original_side_sealed_parts; prior arbdesk_private.private_original_side_retired_parts;
 calls uuid[]; doomed uuid[]; kept_calls uuid[]; members jsonb; kept jsonb; markets jsonb; deleted jsonb:='{}'; n bigint;
begin
 if jsonb_typeof(p_part) is distinct from 'object'
  or coalesce(p_part->>'part_sha256','') !~ '^[a-f0-9]{64}$'
  or coalesce(p_part->>'private_commit','') !~ '^[a-f0-9]{40}$'
  or p_part->>'file' is distinct from 'data/original_sides/sealed/'||(p_part->>'part_sha256')||'.json.gz'
  or jsonb_typeof(p_part->'bytes') is distinct from 'number' or p_part->>'bytes' !~ '^[1-9][0-9]{0,11}$'
  then raise exception 'retire_part_identity_required';end if;
 perform pg_advisory_xact_lock(hashtextextended('original-side-sealed-registry',0));
 select * into part from arbdesk_private.private_original_side_sealed_parts where part_sha256=p_part->>'part_sha256';
 if not found then raise exception 'sealed_part_not_registered';end if;
 if part.file<>p_part->>'file' or part.bytes<>(p_part->>'bytes')::bigint then raise exception 'sealed_part_identity_differs';end if;
 select * into prior from arbdesk_private.private_original_side_retired_parts where part_sha256=part.part_sha256;
 if found then
  return jsonb_build_object('part_sha256',part.part_sha256,'state','already_retired','retired_calls',prior.retired_calls,
   'kept_calls',prior.kept_calls,'deleted',prior.deleted,'retired_at',prior.retired_at);
 end if;
 if part.registered_at>clock_timestamp()-interval '12 hours' then
  return jsonb_build_object('part_sha256',part.part_sha256,'state','registered_too_recently','registered_at',part.registered_at);
 end if;

 select array_agg(c.call_id order by c.call_id) into calls from arbdesk_private.private_original_side_sealed_calls c
  where c.part_sha256=part.part_sha256;
 if arbdesk_private.original_side_seal_digests(arbdesk_private.original_side_seal_members(calls)) is distinct from part.tables then
  raise exception 'sealed_part_changed_since_registration';end if;
 doomed:=arbdesk_private.original_side_observation_only(calls);
 kept_calls:=array(select c from unnest(calls) c where c<>all(doomed) order by c);
 if cardinality(doomed)=0 then
  return jsonb_build_object('part_sha256',part.part_sha256,'state','nothing_retirable','retired_calls',0,'kept_calls',cardinality(kept_calls));
 end if;
 members:=arbdesk_private.original_side_seal_members(doomed);
 if (members#>>'{original_side_decisions,rows}')::int+(members#>>'{original_side_orders,rows}')::int
  +(members#>>'{original_side_execution_events,rows}')::int+(members#>>'{original_side_ledger,rows}')::int<>0 then
  raise exception 'retired_call_has_paper_desk_rows';end if;
 kept:=arbdesk_private.original_side_seal_digests(arbdesk_private.original_side_seal_members(kept_calls));
 select jsonb_object_agg(c.call_id::text,c.identity->>'market_id') into markets
  from arbdesk_private.original_side_calls c where c.call_id=any(doomed);

 -- Children first. Each delete passes the append-only trigger only for its own table.
 perform set_config('arbdesk.archiving','original_side_evaluations',true);
 delete from arbdesk_private.original_side_evaluations v
  where v.evaluation_id::text in(select jsonb_array_elements_text(members#>'{original_side_evaluations,ids}'));
 get diagnostics n=row_count;deleted:=deleted||jsonb_build_object('original_side_evaluations',n);
 perform set_config('arbdesk.archiving','original_side_stage_events',true);
 delete from arbdesk_private.original_side_stage_events e where e.call_id=any(doomed);
 get diagnostics n=row_count;deleted:=deleted||jsonb_build_object('original_side_stage_events',n);
 perform set_config('arbdesk.archiving','original_side_settlements',true);
 delete from arbdesk_private.original_side_settlements s where s.call_id=any(doomed);
 get diagnostics n=row_count;deleted:=deleted||jsonb_build_object('original_side_settlements',n);
 perform set_config('arbdesk.archiving','original_side_resolution_receipts',true);
 delete from arbdesk_private.original_side_resolution_receipts r
  where r.proof_hash in(select jsonb_array_elements_text(members#>'{original_side_resolution_receipts,ids}'))
   and not exists(select 1 from arbdesk_private.original_side_settlements s where s.proof_hash=r.proof_hash);
 get diagnostics n=row_count;deleted:=deleted||jsonb_build_object('original_side_resolution_receipts',n);
 perform set_config('arbdesk.archiving','original_side_quotes',true);
 delete from arbdesk_private.original_side_quotes q where q.call_id=any(doomed);
 get diagnostics n=row_count;deleted:=deleted||jsonb_build_object('original_side_quotes',n);
 perform set_config('arbdesk.archiving','original_side_books',true);
 delete from arbdesk_private.original_side_books b
  where b.snapshot_id in(select jsonb_array_elements_text(members#>'{original_side_books,ids}'))
   and not exists(select 1 from arbdesk_private.original_side_quotes q where q.snapshot_id=b.snapshot_id);
 get diagnostics n=row_count;deleted:=deleted||jsonb_build_object('original_side_books',n);
 perform set_config('arbdesk.archiving','original_side_calls',true);
 delete from arbdesk_private.original_side_calls c where c.call_id=any(doomed);
 get diagnostics n=row_count;deleted:=deleted||jsonb_build_object('original_side_calls',n);
 perform set_config('arbdesk.archiving','',true);

 if exists(select 1 from jsonb_each_text(deleted) d where d.key in('original_side_calls','original_side_quotes',
   'original_side_evaluations','original_side_settlements','original_side_stage_events')
   and d.value::bigint<>(members->d.key->>'rows')::bigint)
  or exists(select 1 from jsonb_each_text(deleted) d where d.value::bigint>(members->d.key->>'rows')::bigint)
  then raise exception 'retired_row_count_differs: %',deleted;end if;
 if arbdesk_private.original_side_seal_digests(arbdesk_private.original_side_seal_members(kept_calls)) is distinct from kept then
  raise exception 'kept_call_rows_changed_by_retirement';end if;

 insert into arbdesk_private.private_original_side_retired_parts(part_sha256,private_commit,retired_calls,kept_calls,kept,deleted,evaluations)
  values(part.part_sha256,p_part->>'private_commit',cardinality(doomed),cardinality(kept_calls),kept,deleted,
   members#>'{original_side_evaluations,ids}');
 insert into arbdesk_private.private_original_side_retired_calls(call_id,part_sha256,market_id)
  select c,part.part_sha256,markets->>c::text from unnest(doomed) c;
 return jsonb_build_object('part_sha256',part.part_sha256,'state','retired','retired_calls',cardinality(doomed),
  'kept_calls',cardinality(kept_calls),'deleted',deleted);
end $$;

-- False once any part is retired: read_original_side_call, _history and
-- resolve_original_side_history_rows then no longer see every call, and only
-- the private archive reader does.
create or replace function public.original_side_live_reads_complete() returns boolean
language sql stable security definer set search_path='' as $$
 select not exists(select 1 from arbdesk_private.private_original_side_retired_parts)
$$;

revoke all on function arbdesk_private.original_side_observation_only(uuid[]),arbdesk_private.original_side_seal_digests(jsonb),
 public.retire_original_side_sealed_v1(jsonb),public.original_side_live_reads_complete() from public,anon,authenticated;
grant execute on function arbdesk_private.original_side_observation_only(uuid[]),arbdesk_private.original_side_seal_digests(jsonb),
 public.retire_original_side_sealed_v1(jsonb),public.original_side_live_reads_complete() to service_role;

-- begin_original_side_continuity_archive_v2 as 20261215100000 installed it,
-- with one change: a retired part stays applied (see the header).
create or replace function public.begin_original_side_continuity_archive_v2() returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare result jsonb; original jsonb; part record; members jsonb; actual jsonb; retired record; kept_calls uuid[]; spent text[]:='{}';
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
  select * into retired from arbdesk_private.private_original_side_retired_parts r where r.part_sha256=part.part_sha256;
  if found then
   -- Retired: the kept calls must match their digest at retirement, and the
   -- removed evaluations leave the preserved membership too.
   kept_calls:=array(select c from unnest(part.calls) c where not exists(
    select 1 from arbdesk_private.private_original_side_retired_calls x where x.call_id=c) order by c);
   members:=arbdesk_private.original_side_seal_members(kept_calls);
   if arbdesk_private.original_side_seal_digests(members) is distinct from retired.kept then
    changed:=changed||to_jsonb(part.part_sha256);continue;end if;
   members:=jsonb_set(members,'{original_side_evaluations,ids}',(select coalesce(jsonb_agg(distinct x),'[]') from(
    select jsonb_array_elements_text(members#>'{original_side_evaluations,ids}') x
    union select jsonb_array_elements_text(retired.evaluations)) d));
   spent:=spent||array(select jsonb_array_elements_text(retired.evaluations));
  else
   members:=arbdesk_private.original_side_seal_members(part.calls);
   if arbdesk_private.original_side_seal_digests(members) is distinct from part.tables then
    changed:=changed||to_jsonb(part.part_sha256);continue;end if;
  end if;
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
 -- to follow here; only the evaluations a retired part removed are known, so
 -- any other refuses rather than guesses.
 if exists(select 1 from jsonb_array_elements(original->'entities') e
   where e->>'table'='original_side_evaluations' and exists(select 1 from jsonb_array_elements_text(coalesce(e->'preserved_ids','[]')) r
    where not exists(select 1 from arbdesk_private.original_side_evaluations v where v.evaluation_id::text=r) and r<>all(spent)))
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

-- begin_original_side_history_archive as 20261202180948 installed it, with one
-- change: a retired call's entries and market resolution stay in the bundle.
create or replace function public.begin_original_side_history_archive() returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare original jsonb; snapshots jsonb; hashes jsonb; owners jsonb; body text; item jsonb;
begin
 original:=public.begin_original_side_archive();
 with calls as materialized(
  select c.call_id,c.identity->>'market_id' market_id from arbdesk_private.original_side_calls c
  union all select r.call_id,r.market_id from arbdesk_private.private_original_side_retired_calls r),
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
  where exists(select 1 from calls c where c.market_id::uuid=v.market_id)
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
 select coalesce(jsonb_agg(owner_id::text order by owner_id),'[]') into owners from(
  select owner_id from arbdesk_private.original_side_owners union select owner_id from arbdesk_private.original_side_accounts
 ) o;
 if jsonb_array_length(owners)>2000 then raise exception 'private_history_owner_bound_exceeded';end if;
 body:=jsonb_build_object('schema',2,'snapshot_at',(original->>'payload')::jsonb->>'snapshot_at',
  'source_functions',hashes,'dependencies',snapshots,'owners',owners,
  'capacity',arbdesk_private.original_side_capacity(),'live_retirement_allowed',false,
  'coverage','exact projected read dependencies; not whole-table archival coverage')::text;
 if octet_length(body)>8388608 then raise exception 'private_history_snapshot_byte_bound_exceeded';end if;
 return jsonb_build_object('original',original,'history',jsonb_build_object('payload',body,'sha256',encode(sha256(convert_to(body,'UTF8')),'hex')));
end $$;

-- register_original_side_call as 20261111214539 installed it, with one change:
-- a retired call is not registered again.
create or replace function public.register_original_side_call(p_call uuid) returns jsonb
language plpgsql security definer set search_path='' as $$
declare packet jsonb; existing arbdesk_private.original_side_calls;
begin
 select * into existing from arbdesk_private.original_side_calls where call_id=p_call;
 if found then return to_jsonb(existing); end if;
 if exists(select 1 from arbdesk_private.private_original_side_retired_calls r where r.call_id=p_call) then
  return jsonb_build_object('call_id',p_call,'retired',true,'eligibility','retired');
 end if;
 if not (arbdesk_private.original_side_capacity()->>'capture_allowed')::boolean then raise exception 'private_evidence_capacity_hold';end if;
 packet:=arbdesk_private.original_side_source(p_call);
 insert into arbdesk_private.original_side_rule_receipts(rules_sha256,rules_text,received_at,source_url)
  select packet#>>'{identity,rules_sha256}',r.rules_text,r.received_at,
   'https://gamma-api.polymarket.com/events/slug/'||(packet#>>'{identity,event_slug}')
  from (select rules_text,received_at from public.market_rule_receipts where receipt_id=(packet#>>'{identity,rule_receipt_id}')::bigint
   union all select rules_text,rules_fetched_at from public.markets where market_id=(packet#>>'{identity,market_id}')::uuid
    and packet#>>'{identity,rule_receipt_id}' is null) r
  where packet#>>'{identity,rules_sha256}' is not null and r.rules_text is not null and r.received_at is not null on conflict do nothing;
 insert into arbdesk_private.original_side_ladder_receipts(ladder_sha256,ladder)
  select packet#>>'{identity,ladder_sha256}',jsonb_agg(jsonb_build_object('band_id',bb.band_id,'band_label',bb.band_label,'condition_id',bb.condition_id,
   'token_yes',bb.token_yes,'token_no',bb.token_no,'band_lo',bb.band_lo,'band_hi',bb.band_hi,'open_low',bb.open_low,'open_high',bb.open_high) order by bb.band_id)
  from public.v_canonical_bands bb where bb.market_id=(packet#>>'{identity,market_id}')::uuid on conflict do nothing;
 insert into arbdesk_private.original_side_calls(call_id,city_key,target_date,checkpoint,source_kind,frozen_at,source,identity,eligibility,cutoff_at)
 values(p_call,packet->>'city_key',(packet->>'target_date')::date,packet->>'checkpoint',packet->>'source_kind',
  (packet->>'frozen_at')::timestamptz,packet->'source',packet->'identity',packet->>'eligibility',(packet->>'cutoff_at')::timestamptz)
 on conflict do nothing;
 select * into existing from arbdesk_private.original_side_calls where call_id=p_call;
 return to_jsonb(existing);
end $$;

-- original_side_runtime as 20261111214539 installed it, with one change:
-- historical_calls leaves sealed calls out.
create or replace function public.original_side_runtime(p_limit integer default 100) returns jsonb
language sql security definer set search_path='' as $$
 select jsonb_build_object('capacity',arbdesk_private.original_side_capacity(),'calls',coalesce((select jsonb_agg(to_jsonb(t)) from(
  select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.decided_at,p.frozen_at,
   coalesce((select jsonb_object_agg(s.side,s.n) from(select q.side,count(*) n,bool_or(q.status='captured') captured from arbdesk_private.original_side_quotes q where q.call_id=p.checkpoint_id group by q.side) s),'{}') attempts,
   coalesce((select jsonb_agg(side) from (values ('YES'),('NO')) sides(side)
    where arbdesk_private.original_side_observation_complete(p.checkpoint_id,side)),'[]') captured_sides
  from public.v_day_max_original_calls p where (arbdesk_private.original_side_capacity()->>'capture_allowed')::boolean and p.target_date between current_date-1 and current_date+2 and p.frozen_at>=clock_timestamp()-interval '90 minutes'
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

-- original_side_unregistered_first_calls as 20261217100000 installed it, with
-- one change: a sealed call is not unregistered.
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
  and not exists(select 1 from arbdesk_private.private_original_side_source_calls s where s.call_id=p.checkpoint_id)
  and not exists(select 1 from arbdesk_private.private_original_side_sealed_calls s where s.call_id=p.checkpoint_id);
end $$;

-- prune_prediction_checkpoints as 20261217100000 installed it, with one
-- change: a first call in a sealed part is not unregistered.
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
      || case when to_regclass('arbdesk_private.private_original_side_sealed_calls') is null then ''
         else $q$
        and not exists(select 1 from arbdesk_private.private_original_side_sealed_calls s where s.call_id=p.checkpoint_id)$q$ end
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

notify pgrst, 'reload schema';
