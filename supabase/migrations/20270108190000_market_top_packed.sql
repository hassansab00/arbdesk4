-- THE FAVOURITE'S QUOTE OF EACH ARCHIVED CALL IS PACKED, ONE ROW A DATE (2 Jan;
-- toward the Supabase free plan; Hassan: "keep going until its under 477").
--
-- checkpoint_call_market_top held 23,366 rows in 4.2 MiB (sizes notebook, 2 Jan
-- ~11:10Z). Its one reader is v_checkpoint_calls, which joins every row. The same
-- rows are now equal arrays in checkpoint_call_market_top_packs, one row per
-- date and prune. Nothing leaves: the packs are compared with the table both
-- ways before the table is emptied, and v_checkpoint_calls with its own old
-- answer both ways.
--
-- The table stays, empty, and v_checkpoint_call_market_top reads both, so a
-- re-install of the earlier file (sql/ad4_call_record_history.sql) loses nothing.
-- Idempotent: a re-run moves only rows the table holds.

create table if not exists public.checkpoint_call_market_top_packs (
  target_date          date          not null,
  pack                 int           not null,
  checkpoint_ids       uuid[]        not null,
  market_top_band_ids  uuid[]        not null,
  quotes               jsonb[]       not null,
  saved_ats            timestamptz[] not null,
  primary key (target_date, pack),
  check (cardinality(checkpoint_ids) > 0
         and cardinality(market_top_band_ids) = cardinality(checkpoint_ids)
         and cardinality(quotes) = cardinality(checkpoint_ids)
         and cardinality(saved_ats) = cardinality(checkpoint_ids)
         and array_position(checkpoint_ids, null) is null and array_position(saved_ats, null) is null)
);
comment on table public.checkpoint_call_market_top_packs is
  'For each checkpoint_call_record row the archive removed: the market''s favourite as v_checkpoint_outcome gives it and that band''s quote, as equal arrays in one row per date and prune. Read it through v_checkpoint_call_market_top, one row per call. Written only by prune_call_record, in the same transaction as the delete; append-only. The whole rows are in the archive''s call_record files (sql/ad4_market_top_packed.sql).';
drop trigger if exists checkpoint_call_market_top_packs_immutable on public.checkpoint_call_market_top_packs;
create trigger checkpoint_call_market_top_packs_immutable before update or delete on public.checkpoint_call_market_top_packs
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists checkpoint_call_market_top_packs_no_truncate on public.checkpoint_call_market_top_packs;
create trigger checkpoint_call_market_top_packs_no_truncate before truncate on public.checkpoint_call_market_top_packs
  for each statement execute function arbdesk_private.immutable_record();
alter table public.checkpoint_call_market_top_packs enable row level security;
revoke all on public.checkpoint_call_market_top_packs from public, anon, authenticated, service_role;
grant select on public.checkpoint_call_market_top_packs to service_role;

create or replace view public.v_checkpoint_call_market_top as
select t.checkpoint_id, t.market_top_band_id, t.quote, t.saved_at
  from public.checkpoint_call_market_top t
union all
select u.checkpoint_id, u.market_top_band_id::text, u.quote, u.saved_at
  from public.checkpoint_call_market_top_packs p
 cross join lateral unnest(p.checkpoint_ids, p.market_top_band_ids, p.quotes, p.saved_ats)
    as u(checkpoint_id, market_top_band_id, quote, saved_at);
comment on view public.v_checkpoint_call_market_top is
  'The market''s favourite and its quote for every checkpoint_call_record row the archive removed, one row per call: checkpoint_call_market_top_packs unpacked, and any row still in checkpoint_call_market_top (sql/ad4_market_top_packed.sql). Service role only.';
revoke all on public.v_checkpoint_call_market_top from public, anon, authenticated, service_role;
grant select on public.v_checkpoint_call_market_top to service_role;

-- v_checkpoint_calls reads the quotes through the view: its own live text with
-- that one source changed, and the same answer before and after.
do $migration$
declare v_old text; v_new text; v_options text[]; v_differences bigint;
begin
  if to_regclass('public.v_checkpoint_calls') is null then return; end if;
  v_old := regexp_replace(pg_get_viewdef('public.v_checkpoint_calls'::regclass,true),';\s*$','');
  v_new := regexp_replace(v_old,'\m(public\.)?checkpoint_call_market_top\M','public.v_checkpoint_call_market_top','g');
  if v_new=v_old then return; end if;   -- it reads the view already
  select reloptions into v_options from pg_class where oid='public.v_checkpoint_calls'::regclass;
  execute 'create or replace view public.v_checkpoint_calls as '||v_new;
  execute 'with previous as materialized ('||v_old||'), current as materialized
    (select * from public.v_checkpoint_calls)
    select count(*) from ((select * from previous except all select * from current)
      union all (select * from current except all select * from previous)) differences'
    into v_differences;
  if v_differences<>0 then raise exception 'v_checkpoint_calls over the packed quotes differs: %',v_differences; end if;
  if (select reloptions from pg_class where oid='public.v_checkpoint_calls'::regclass) is distinct from v_options then
    raise exception 'Checkpoint view options changed'; end if;
end $migration$;

-- Every row moved, compared both ways, and only then the table emptied.
do $migration$
declare v_rows bigint; v_differences bigint;
begin
  lock table public.checkpoint_call_market_top in access exclusive mode;
  select count(*) into v_rows from public.checkpoint_call_market_top;
  if v_rows=0 then return; end if;
  create temporary table ad4_market_top_before on commit drop as
    select * from public.v_checkpoint_call_market_top;
  insert into public.checkpoint_call_market_top_packs
    (target_date,pack,checkpoint_ids,market_top_band_ids,quotes,saved_ats)
  select s.target_date,
         1+coalesce((select max(p.pack) from public.checkpoint_call_market_top_packs p where p.target_date=s.target_date),0),
         array_agg(t.checkpoint_id order by t.checkpoint_id),
         array_agg(t.market_top_band_id::uuid order by t.checkpoint_id),
         array_agg(t.quote order by t.checkpoint_id),
         array_agg(t.saved_at order by t.checkpoint_id)
    from public.checkpoint_call_market_top t
    join public.checkpoint_call_summary s using (checkpoint_id)
   group by s.target_date;
  alter table public.checkpoint_call_market_top disable trigger checkpoint_call_market_top_no_truncate;
  truncate public.checkpoint_call_market_top;
  alter table public.checkpoint_call_market_top enable trigger checkpoint_call_market_top_no_truncate;
  select count(*) into v_differences from (
    (select * from pg_temp.ad4_market_top_before except all select * from public.v_checkpoint_call_market_top)
    union all
    (select * from public.v_checkpoint_call_market_top except all select * from pg_temp.ad4_market_top_before)) d;
  if v_differences<>0 then
    raise exception 'checkpoint_call_market_top_packs differs from the table: % rows; rollback',v_differences;
  end if;
  drop table pg_temp.ad4_market_top_before;
  analyze public.checkpoint_call_market_top_packs;
end $migration$;

-- The prune as in sql/ad4_call_record_history.sql, with the quotes saved as packs.
create or replace function public.prune_call_record(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_unsummarised bigint; v_kept bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: the same window as prediction_checkpoints, whose calls keep their record row');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('call_record','checkpoint_call_record')) then
    return jsonb_build_object('ok',false,'error','a signed call record dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_call_record') is null
     or to_regclass('public.v_checkpoint_outcome') is null then
    return jsonb_build_object('ok',false,'error','checkpoint_call_record or v_checkpoint_outcome is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.checkpoint_call_record in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where decided_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_call_record where target_date<v_before;
  -- What the views read of a removed call must already be in the summary, exactly.
  select count(*) into v_unsummarised from public.v_prunable_call_record r
   where r.target_date<v_before
     and not exists(select 1 from public.checkpoint_call_summary s
                     where s.checkpoint_id=r.checkpoint_id
                       and (s.city_key,s.target_date,s.checkpoint,s.decided_at,s.local_decision_time,
                            s.engine_version,s.top_band_id,s.top_prob,s.centre_c,s.sigma_c,
                            s.running_max_c,s.inputs_ok,s.priced_from)
                       is not distinct from
                           (r.city_key,r.target_date,r.checkpoint,r.decided_at,r.local_decision_time,
                            r.engine_version,r.top_band_id,r.top_prob,r.centre_c,r.sigma_c,
                            r.running_max_c,r.inputs_ok,r.priced_from));
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if v_unsummarised>0 then
    return jsonb_build_object('ok',false,'error','calls in this range are not in checkpoint_call_summary exactly',
                              'would_delete',v_doomed,'not_in_summary',v_unsummarised);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- The favourite's quote first, from the same rows the delete takes.
  with saved as (
    insert into public.checkpoint_call_market_top_packs as k
      (target_date,pack,checkpoint_ids,market_top_band_ids,quotes,saved_ats)
    select r.target_date,
           1+coalesce((select max(p.pack) from public.checkpoint_call_market_top_packs p where p.target_date=r.target_date),0),
           array_agg(r.checkpoint_id order by r.checkpoint_id),
           array_agg(o.market_top_band_id::uuid order by r.checkpoint_id),
           array_agg(r.market->o.market_top_band_id order by r.checkpoint_id),
           array_agg(clock_timestamp() order by r.checkpoint_id)
      from public.v_prunable_call_record r
      join public.v_checkpoint_outcome o on o.checkpoint_id=r.checkpoint_id
     where r.target_date<v_before
     group by r.target_date
    returning cardinality(k.checkpoint_ids) as n)
  select coalesce(sum(n),0) into v_kept from saved;
  perform set_config('arbdesk.archiving','checkpoint_call_record',true);
  delete from public.checkpoint_call_record c
   where c.target_date<v_before
     and c.checkpoint_id in (select v.checkpoint_id from public.v_prunable_call_record v
                              where v.target_date<v_before);
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed or v_kept<>v_doomed then
    raise exception 'prune_call_record: counted %, quotes saved %, deleted %; rollback',v_doomed,v_kept,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed call; checkpoint_call_summary keeps its scoreboard columns and checkpoint_call_market_top_packs the favourite''s quote');
end $fn$;
revoke all on function public.prune_call_record(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_call_record(integer,boolean,date,bigint) to service_role;

notify pgrst,'reload schema';
