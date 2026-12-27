-- A SEALED CALL IS NOT ASKED ABOUT AGAIN, AND WHAT WAS ASKED STAYS (27 Dec).
--
-- The 27 Dec 02:36 UTC archive run retired two sealed parts of settled paired
-- YES/NO records and stopped at the third (2026-W51 part 3). Calls are sealed
-- from four days old since 20261231110000, but
-- original_side_settlement_candidates still asked the venue again about every
-- settled call for seven days, and each attempt writes one stage event. The
-- sealed part then no longer equals its live rows, so the retirement refused
-- it, correctly. Compared row for row at private commit 3ec69965: parts W51/3,
-- W51/4 and W52/1 hold every live event, settlement and quote; the live rows
-- have 196, 58 and 47 more, all 'settlement_attempt' events.
--
--   original_side_settlement_candidates   leaves sealed calls out. A call is
--       sealed only with a verified venue settlement more than a day old.
--   retire_original_side_sealed_v1   moves the attempts recorded after the
--       registration, whole, to private_original_side_late_events, then does
--       what it did: the rows must equal the registered digests, or nothing
--       changes. An event of another stage, or tied to an account or an
--       allocation, still refuses.
--
-- It also plans one more file rewrite, on 28 Dec from 05:50 UTC, after the
-- archive run and the 05:0x scoring run: the removed rows' space counts until
-- the files are rewritten, and the next planned round is 29 Dec. No row is
-- removed by it. A database without pg_cron plans nothing.
-- Idempotent.

create table if not exists arbdesk_private.private_original_side_late_events(
 event_id text primary key,
 call_id uuid not null,
 part_sha256 text not null references arbdesk_private.private_original_side_sealed_parts(part_sha256),
 event jsonb not null check(jsonb_typeof(event)='object'),
 moved_at timestamptz not null default clock_timestamp()
);
alter table arbdesk_private.private_original_side_late_events enable row level security;
revoke all on arbdesk_private.private_original_side_late_events from public,anon,authenticated,service_role;
grant select on arbdesk_private.private_original_side_late_events to service_role;
create or replace trigger private_original_side_retired_immutable before update or delete
 on arbdesk_private.private_original_side_late_events for each row execute function arbdesk_private.immutable_record();
create or replace trigger private_original_side_retired_no_truncate before truncate
 on arbdesk_private.private_original_side_late_events for each statement execute function arbdesk_private.immutable_record();
comment on table arbdesk_private.private_original_side_late_events is
 'Settlement attempts recorded about a call after its sealed part was registered, whole, moved here when the part retired. Append-only.';

create or replace function public.original_side_settlement_candidates(p_limit integer default 12) returns jsonb
language sql security definer set search_path='' as $$
 select coalesce(jsonb_agg(to_jsonb(t)),'[]') from(
  select c.call_id,c.city_key,c.target_date,c.identity,
   (select max(e.recorded_at) from arbdesk_private.original_side_stage_events e where e.call_id=c.call_id and e.stage='settlement_attempt') last_attempt
  from arbdesk_private.original_side_calls c
  where clock_timestamp()>=((c.target_date+1)::timestamp at time zone (c.identity->>'timezone'))
   and (coalesce((select s.state from arbdesk_private.original_side_settlements s where s.call_id=c.call_id
     order by s.received_at desc,s.settlement_id desc limit 1),'pending') not like 'verified_%'
    or c.target_date>=current_date-7)
   and not exists(select 1 from arbdesk_private.private_original_side_sealed_calls x where x.call_id=c.call_id)
  order by last_attempt nulls first,c.target_date,c.call_id limit least(greatest(p_limit,1),50)
 ) t
$$;

create or replace function public.retire_original_side_sealed_v1(p_part jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare part arbdesk_private.private_original_side_sealed_parts; prior arbdesk_private.private_original_side_retired_parts;
 calls uuid[]; doomed uuid[]; kept_calls uuid[]; members jsonb; kept jsonb; markets jsonb; deleted jsonb:='{}'; n bigint; late_events bigint;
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
 -- The settlement worker asked the venue again about a call after it was
 -- registered: each such attempt is one stage event the part does not hold. It
 -- moves, whole, to a table that keeps it; anything else that changed refuses.
 perform set_config('arbdesk.archiving','original_side_stage_events',true);
 with late as(
  delete from arbdesk_private.original_side_stage_events e
   where e.call_id=any(calls) and e.stage='settlement_attempt' and e.recorded_at>=part.registered_at
    and e.account_id is null and e.allocation_id is null
   returning e.event_id,e.call_id,to_jsonb(e) as event)
 insert into arbdesk_private.private_original_side_late_events(event_id,call_id,part_sha256,event)
  select l.event_id::text,l.call_id,part.part_sha256,l.event from late l;
 get diagnostics late_events=row_count;
 perform set_config('arbdesk.archiving','',true);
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
  'kept_calls',cardinality(kept_calls),'deleted',deleted,'late_events',late_events);
end $$;

revoke all on function public.original_side_settlement_candidates(integer),public.retire_original_side_sealed_v1(jsonb) from public,anon,authenticated;
grant execute on function public.original_side_settlement_candidates(integer),public.retire_original_side_sealed_v1(jsonb) to service_role;

-- schedule_rewrite_round (20261227115000) names its jobs ad4_rewrite_dec_,
-- which tonight's 23:50 UTC cleanup unschedules. This names them
-- ad4_rewrite_fin_, which the 31 Dec cleanup unschedules, takes tables of
-- 256 KiB or more, and reads their sizes when the round starts.
create or replace function arbdesk_private.schedule_final_rewrite_round(p_round text,p_start timestamptz)
returns integer language plpgsql set search_path=pg_catalog,pg_temp as $fn$
declare v_tables text[]; v_at timestamptz:=p_start; v_n int:=0; t text;
begin
 if p_round !~ '^[a-z0-9]+$' then raise exception 'schedule_final_rewrite_round: bad round name %',p_round;end if;
 if to_regclass('cron.job') is null then return 0;end if;
 if exists(select 1 from cron.job where jobname ~ ('^ad4_rewrite_fin_'||p_round||'_([0-9]+|size)$')) then return 0;end if;
 select array_agg(format('%I.%I',n.nspname,c.relname) order by pg_total_relation_size(c.oid) desc,n.nspname,c.relname) into v_tables
  from pg_class c join pg_namespace n on n.oid=c.relnamespace
  where c.relkind='r' and n.nspname in('public','arbdesk_private') and pg_has_role(current_user,c.relowner,'USAGE')
   and pg_total_relation_size(c.oid)>=256*1024;
 foreach t in array coalesce(v_tables,'{}') loop
  while extract(minute from v_at at time zone 'UTC')::int between 30 and 49 loop v_at:=v_at+interval '1 minute';end loop;
  v_n:=v_n+1;
  perform cron.schedule(format('ad4_rewrite_fin_%s_%s',p_round,v_n),to_char(v_at at time zone 'UTC','FMMI FMHH24 FMDD FMMM')||' *',
   format('VACUUM (FULL, ANALYZE) %s',t));
  v_at:=v_at+interval '3 minutes';
 end loop;
 v_at:=v_at+interval '7 minutes';
 while extract(minute from v_at at time zone 'UTC')::int between 30 and 49 loop v_at:=v_at+interval '1 minute';end loop;
 if v_at-p_start>interval '14 hours' then raise exception 'schedule_final_rewrite_round: round % would end at %',p_round,v_at;end if;
 perform cron.schedule(format('ad4_rewrite_fin_%s_size',p_round),to_char(v_at at time zone 'UTC','FMMI FMHH24 FMDD FMMM')||' *',
  format($q$select public.log_ingest('rewrite_rounds','ok',%s,jsonb_build_object('round',%L)||public.storage_pressure())$q$,v_n,p_round));
 return v_n;
end $fn$;
revoke all on function arbdesk_private.schedule_final_rewrite_round(text,timestamptz) from public;

do $ad4$ begin
 if to_regclass('cron.job') is null or now()>timestamptz '2026-12-28 05:00:00+00' then return;end if;
 if exists(select 1 from cron.job where jobname='ad4_rewrite_fin_r28_plan') then return;end if;
 perform cron.schedule('ad4_rewrite_fin_r28_plan','28 5 28 12 *',
  $q$select arbdesk_private.schedule_final_rewrite_round('r28','2026-12-28 05:50:00+00'::timestamptz)$q$);
end $ad4$;
