-- THE CALL RECORD'S LADDERS AND BOOKS LEAVE THROUGH THE VERIFIED ARCHIVE;
-- EVERY CALL'S SCOREBOARD COLUMNS STAY (23 Dec; Hassan, 15 Dec: "Supabase
-- keeps recent data only, full history in the private archive, the platform
-- reads history from the archive"; 18 Dec: all history out of Supabase before
-- 28 Dec, no shorter keep that loses history).
--
-- checkpoint_call_record (20261213160000) keeps every call's keys, clocks,
-- scores inputs, ladder (probs) and book (market) for good: 37.1 MiB on
-- 18 Dec (the table with its indexes). The ladder and the book are jsonb
-- objects keyed by band; the rest of a row is a few short columns. Its
-- readers, read one by one (docs/PLAN_PROGRESS.md, 23 Dec):
--
--   v_checkpoint_calls (the scoreboard, the     every call: its keys, clocks and
--   hit record and each city's daily status     scores, and of the book only the
--   read it)                                    quote of the market's favourite
--                                               (market -> market_top_band_id),
--                                               for banked calls only (it joins
--                                               v_checkpoint_outcome)
--   v_city_calibration_forward                  every call's keys, inputs_ok and
--                                               priced_from; no ladder or book
--   bank_checkpoint_outcomes()                  ladder and book of calls not yet
--                                               banked
--   prune_prediction_checkpoints (3 bodies)     ladder and book of calls still in
--                                               prediction_checkpoints, compared
--                                               exactly before those rows leave
--   fact_checkpoint_outcome                     a foreign key on checkpoint_id
--   scripts/strategy_learn.py                   ladder and book of every call,
--                                               nightly: now through
--                                               scripts/call_record_history.py,
--                                               the database's rows plus the
--                                               archive's call_record files
--   tools/belief_report.py (was belief.py's     ladder of every call, by hand:
--   __main__ report)                            the same reader
--
-- So the record splits in two:
--
--   checkpoint_call_summary   every call without its ladder and book, filled
--                             here from the record and then by the same copy
--                             trigger, in the call's own transaction. Never
--                             pruned. fact_checkpoint_outcome's key moves here.
--   checkpoint_call_market_top  for each call the archive removed, the quote of
--                             the market's favourite that v_checkpoint_calls
--                             reads, written by the prune in the same
--                             transaction as the delete.
--
-- and both views read the summary (and, for the quote, the record while it
-- holds the call, else the saved quote). They return exactly what they
-- returned before, row for row (the install refuses otherwise).
--
-- prune_call_record removes a record row only when nothing in the database
-- still needs its ladder or book: the call is banked (before today's UTC
-- midnight, so the export and the prune see the same set) and its full row
-- has left prediction_checkpoints. It has what the other archive prunes have:
-- the floor, an explicit dry run, the archive's exact count for a commit, no
-- signed manifest, no row the mirror may not have yet, a two-second lock
-- limit and a lock, the append-only guard's DELETE-only archive exemption
-- around the delete alone, and a count check that rolls back. It also
-- refuses a doomed call whose summary row is missing or differs.
--
-- Idempotent and re-runnable. A database without prediction_checkpoints or
-- fact_checkpoint_outcome (a fresh install from sql/ alone) leaves out what
-- needs them, and the prune refuses. Nothing is dropped.

-- ---------------------------------------------------------------------------
-- 1. Every call, without its ladder and book
-- ---------------------------------------------------------------------------
create table if not exists public.checkpoint_call_summary (
  checkpoint_id        uuid        primary key,
  city_key             text        not null,
  target_date          date        not null,
  checkpoint           text        not null,
  decided_at           timestamptz not null,
  local_decision_time  timestamp   not null,
  engine_version       text        not null,
  top_band_id          text        not null,
  top_prob             numeric     not null,
  centre_c             numeric,
  sigma_c              numeric,
  running_max_c        numeric,
  inputs_ok            boolean     not null,
  priced_from          text
);
create index if not exists checkpoint_call_summary_day
  on public.checkpoint_call_summary (city_key, target_date, checkpoint);
comment on table public.checkpoint_call_summary is
  'Every prediction_checkpoints call without its ladder (probs) and book (market): what the scoreboard, hit record, city status and calibration views read, and fact_checkpoint_outcome''s key. Append-only; written only by the copy trigger on prediction_checkpoints, beside checkpoint_call_record. Never pruned. Service role reads only (sql/ad4_call_record_history.sql).';

drop trigger if exists checkpoint_call_summary_immutable on public.checkpoint_call_summary;
create trigger checkpoint_call_summary_immutable before update or delete on public.checkpoint_call_summary
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists checkpoint_call_summary_no_truncate on public.checkpoint_call_summary;
create trigger checkpoint_call_summary_no_truncate before truncate on public.checkpoint_call_summary
  for each statement execute function arbdesk_private.immutable_record();
alter table public.checkpoint_call_summary enable row level security;
revoke all on public.checkpoint_call_summary from public, anon, authenticated, service_role;
grant select on public.checkpoint_call_summary to service_role;

create table if not exists public.checkpoint_call_market_top (
  checkpoint_id        uuid        primary key references public.checkpoint_call_summary (checkpoint_id),
  market_top_band_id   text,
  quote                jsonb,
  saved_at             timestamptz not null default clock_timestamp()
);
comment on table public.checkpoint_call_market_top is
  'For each checkpoint_call_record row the archive removed: the market''s favourite as v_checkpoint_outcome gives it and that band''s quote from the call''s book (market -> market_top_band_id), which v_checkpoint_calls prices. Written only by prune_call_record, in the same transaction as the delete; append-only. The whole rows are in the archive''s call_record files (sql/ad4_call_record_history.sql).';

drop trigger if exists checkpoint_call_market_top_immutable on public.checkpoint_call_market_top;
create trigger checkpoint_call_market_top_immutable before update or delete on public.checkpoint_call_market_top
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists checkpoint_call_market_top_no_truncate on public.checkpoint_call_market_top;
create trigger checkpoint_call_market_top_no_truncate before truncate on public.checkpoint_call_market_top
  for each statement execute function arbdesk_private.immutable_record();
alter table public.checkpoint_call_market_top enable row level security;
revoke all on public.checkpoint_call_market_top from public, anon, authenticated, service_role;
grant select on public.checkpoint_call_market_top to service_role;

-- The copy trigger writes both, in the call's own transaction.
create or replace function arbdesk_private.copy_checkpoint_call()
returns trigger language plpgsql security definer
set search_path = '' as $fn$
begin
  insert into public.checkpoint_call_summary
    (checkpoint_id,city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
     top_band_id,top_prob,centre_c,sigma_c,running_max_c,inputs_ok,priced_from)
  values
    (new.checkpoint_id,new.city_key,new.target_date,new.checkpoint,new.decided_at,new.local_decision_time,
     new.engine_version,new.top_band_id,new.top_prob,new.centre_c,new.sigma_c,new.running_max_c,
     new.inputs_ok,new.priced_from);
  insert into public.checkpoint_call_record
    (checkpoint_id,city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
     top_band_id,top_prob,centre_c,sigma_c,running_max_c,probs,market,inputs_ok,priced_from)
  values
    (new.checkpoint_id,new.city_key,new.target_date,new.checkpoint,new.decided_at,new.local_decision_time,
     new.engine_version,new.top_band_id,new.top_prob,new.centre_c,new.sigma_c,new.running_max_c,
     new.probs,new.market,new.inputs_ok,new.priced_from);
  return null;
end $fn$;
revoke all on function arbdesk_private.copy_checkpoint_call() from public, anon, authenticated;

-- Every call already recorded, once, under a lock that holds new calls back
-- until this commits; then every record row must have its summary exactly.
do $migration$
declare missing bigint;
begin
  if to_regclass('public.checkpoint_call_record') is null then return; end if;
  if to_regclass('public.prediction_checkpoints') is not null then
    lock table public.prediction_checkpoints in share row exclusive mode;
  end if;
  lock table public.checkpoint_call_record in share row exclusive mode;
  insert into public.checkpoint_call_summary
    (checkpoint_id,city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
     top_band_id,top_prob,centre_c,sigma_c,running_max_c,inputs_ok,priced_from)
  select checkpoint_id,city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
         top_band_id,top_prob,centre_c,sigma_c,running_max_c,inputs_ok,priced_from
    from public.checkpoint_call_record
  on conflict (checkpoint_id) do nothing;
  select count(*) into missing from public.checkpoint_call_record r
   where not exists(select 1 from public.checkpoint_call_summary s
                     where s.checkpoint_id=r.checkpoint_id
                       and (s.city_key,s.target_date,s.checkpoint,s.decided_at,s.local_decision_time,
                            s.engine_version,s.top_band_id,s.top_prob,s.centre_c,s.sigma_c,
                            s.running_max_c,s.inputs_ok,s.priced_from)
                       is not distinct from
                           (r.city_key,r.target_date,r.checkpoint,r.decided_at,r.local_decision_time,
                            r.engine_version,r.top_band_id,r.top_prob,r.centre_c,r.sigma_c,
                            r.running_max_c,r.inputs_ok,r.priced_from));
  if missing<>0 then raise exception 'checkpoint_call_summary: % calls not copied exactly',missing; end if;
end $migration$;

comment on table public.checkpoint_call_record is
  'Every prediction_checkpoints call with its ladder (probs) and book (market). Append-only; written only by the copy trigger on prediction_checkpoints. A banked call whose full row has left prediction_checkpoints leaves here only through the verified archive (prune_call_record; its columns but the ladder and book stay in checkpoint_call_summary). Service role reads only.';

-- ---------------------------------------------------------------------------
-- 2. fact_checkpoint_outcome's key moves to the summary, which keeps every call
-- ---------------------------------------------------------------------------
do $migration$
declare k text;
begin
  if to_regclass('public.fact_checkpoint_outcome') is null then return; end if;
  for k in select conname from pg_constraint
            where conrelid='public.fact_checkpoint_outcome'::regclass and contype='f'
              and confrelid=to_regclass('public.checkpoint_call_record') loop
    execute format('alter table public.fact_checkpoint_outcome drop constraint %I', k);
  end loop;
  if not exists (select 1 from pg_constraint
                  where conrelid='public.fact_checkpoint_outcome'::regclass and contype='f'
                    and confrelid='public.checkpoint_call_summary'::regclass) then
    alter table public.fact_checkpoint_outcome
      add constraint fact_checkpoint_outcome_call_summary_fkey
      foreign key (checkpoint_id) references public.checkpoint_call_summary (checkpoint_id);
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 3. The two views on the summary. Same text as 20261213160000 with the source
--    changed and, in v_checkpoint_calls, the favourite's quote read from the
--    record while it holds the call and from the saved quote after.
-- ---------------------------------------------------------------------------
do $migration$
declare old_def text; previous_options text[]; differences bigint;
begin
  if to_regclass('public.v_checkpoint_calls') is null
     or to_regclass('public.v_checkpoint_outcome') is null
     or to_regclass('public.checkpoint_call_record') is null then return; end if;
  old_def := regexp_replace(pg_get_viewdef('public.v_checkpoint_calls'::regclass,true),';\s*$','');
  select reloptions into previous_options from pg_class where oid='public.v_checkpoint_calls'::regclass;
  execute $view$create or replace view public.v_checkpoint_calls as
with cp as (
  select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.local_decision_time,p.decided_at,
         p.engine_version,p.top_band_id,p.top_prob,p.centre_c,p.sigma_c,p.running_max_c,
         case when r.checkpoint_id is not null then r.market->f.market_top_band_id else mt.quote end as market_quote,
         f.winner_band_id,f.hit,f.n_bands,f.ladder_has_winner,f.model_prob_on_winner,
         f.brier_model,f.log_loss_model,f.brier_uniform,f.log_loss_uniform,f.settled_at,
         f.market_top_band_id,f.market_hit,f.market_complete,f.market_prob_on_winner,f.brier_market,f.log_loss_market,
         p.first_call,p.calls_at_checkpoint
    from (select q.checkpoint_id,q.city_key,q.target_date,q.checkpoint,q.local_decision_time,q.decided_at,
                 q.engine_version,q.top_band_id,q.top_prob,q.centre_c,q.sigma_c,q.running_max_c,
                 row_number() over(partition by q.city_key,q.target_date,q.checkpoint order by q.decided_at,q.checkpoint_id)=1 as first_call,
                 count(*) over(partition by q.city_key,q.target_date,q.checkpoint) as calls_at_checkpoint
            from public.checkpoint_call_summary q) p
    join public.v_checkpoint_outcome f on f.checkpoint_id=p.checkpoint_id
    left join public.checkpoint_call_record r on r.checkpoint_id=p.checkpoint_id
    left join public.checkpoint_call_market_top mt on mt.checkpoint_id=p.checkpoint_id
)
select cp.city_key,cp.target_date as for_date,cp.checkpoint,
       case cp.checkpoint when 'd1_eve' then 1 when 'morning' then 2 when 'noon' then 3
         when 'prepeak_2h' then 4 when 'prepeak_1h' then 5 when 'postpeak_1h' then 6 end as checkpoint_order,
       cp.checkpoint='postpeak_1h' as after_peak,cp.local_decision_time,cp.decided_at,cp.engine_version,
       tb.band_label as called_band,round(cp.top_prob,4) as called_prob,wb.band_label as winner_band,cp.hit,
       round(cp.centre_c,2) as centre_c,round(cp.sigma_c,2) as sigma_c,cp.running_max_c,
       mb.band_label as market_band,
       round(public.book_mark((cp.market_quote->>'bid')::numeric,
                              (cp.market_quote->>'ask')::numeric,
                              (cp.market_quote->>'last')::numeric),4) as market_price,
       cp.market_hit,cp.market_complete,cp.n_bands,cp.ladder_has_winner,
       round(cp.model_prob_on_winner,6) as model_prob_on_winner,cp.brier_model,cp.log_loss_model,
       cp.market_prob_on_winner,cp.brier_market,cp.log_loss_market,cp.brier_uniform,cp.log_loss_uniform,
       cp.settled_at,cp.first_call,cp.calls_at_checkpoint::integer as calls_at_checkpoint
  from cp
  left join public.bands tb on tb.band_id=cp.top_band_id::uuid
  left join public.bands wb on wb.band_id=cp.winner_band_id::uuid
  left join public.bands mb on mb.band_id=cp.market_top_band_id::uuid;$view$;
  execute 'with previous as materialized ('||old_def||'), current as materialized
    (select * from public.v_checkpoint_calls)
    select count(*) from ((select * from previous except all select * from current)
      union all (select * from current except all select * from previous)) differences'
    into differences;
  if differences<>0 then raise exception 'v_checkpoint_calls on the call summary differs: %',differences; end if;
  if (select reloptions from pg_class where oid='public.v_checkpoint_calls'::regclass) is distinct from previous_options then
    raise exception 'Checkpoint view options changed'; end if;
end $migration$;

do $migration$
declare old_def text; previous_options text[]; differences bigint;
begin
  if to_regclass('public.v_city_calibration_forward') is null
     or to_regclass('public.fact_checkpoint_outcome') is null
     or to_regclass('public.cities') is null then return; end if;
  old_def := regexp_replace(pg_get_viewdef('public.v_city_calibration_forward'::regclass,true),';\s*$','');
  select reloptions into previous_options from pg_class where oid='public.v_city_calibration_forward'::regclass;
  execute $v$create or replace view public.v_city_calibration_forward as
  with calls as (
    select p.*, substring(p.priced_from from '(city-blend-width:[0-9-]{10}:[a-z0-9]+)') as width_version,
      substring(p.priced_from from 'city-blend-width:([0-9-]{10}):')::date as fitted_through
    from public.checkpoint_call_summary p
    where p.priced_from like '%city-blend-width:%'
      and p.inputs_ok
      and not exists (
        select 1 from public.checkpoint_call_summary earlier
        where earlier.city_key=p.city_key and earlier.target_date=p.target_date
          and earlier.checkpoint=p.checkpoint
          and (earlier.decided_at,earlier.checkpoint_id)<(p.decided_at,p.checkpoint_id)
      )
  ), scored as (
    select p.city_key,p.checkpoint,p.width_version,p.target_date,p.decided_at,
      f.checkpoint_id is not null
        and p.target_date < (now() at time zone coalesce(c.timezone,'UTC'))::date
        and f.settled_at is not null as completed,
      f.hit,f.brier_model,f.log_loss_model
    from calls p join public.cities c using(city_key)
    left join public.fact_checkpoint_outcome f using(checkpoint_id)
    where p.width_version is not null and p.target_date>p.fitted_through
  )
  select city_key,checkpoint,width_version,count(*)::integer as calls,
    count(*) filter(where completed)::integer as settled_calls,
    count(distinct target_date) filter(where completed)::integer as settled_dates,
    count(*) filter(where not completed)::integer as pending_calls,
    avg(hit::integer) filter(where completed) as hit_rate,
    avg(brier_model) filter(where completed) as brier,
    avg(log_loss_model) filter(where completed) as log_loss,
    max(decided_at) as last_called_at
  from scored group by city_key,checkpoint,width_version$v$;
  execute 'with previous as materialized ('||old_def||'), current as materialized
    (select * from public.v_city_calibration_forward)
    select count(*) from ((select * from previous except all select * from current)
      union all (select * from current except all select * from previous)) differences'
    into differences;
  if differences<>0 then raise exception 'v_city_calibration_forward on the call summary differs: %',differences; end if;
  if (select reloptions from pg_class where oid='public.v_city_calibration_forward'::regclass) is distinct from previous_options then
    raise exception 'Calibration view options changed'; end if;
  revoke all on public.v_city_calibration_forward from public;
  grant select on public.v_city_calibration_forward to anon,authenticated,service_role;
end $migration$;

-- ---------------------------------------------------------------------------
-- 4. What the archive exports and the prune removes
-- ---------------------------------------------------------------------------
-- A banked call (before today's UTC midnight: banking later today cannot
-- change what tonight's export and prune count) whose full row has left
-- prediction_checkpoints. Every column of the record.
do $migration$
begin
  if to_regclass('public.checkpoint_call_record') is null
     or to_regclass('public.fact_checkpoint_outcome') is null then return; end if;
  execute $view$create or replace view public.v_prunable_call_record
with (security_invoker=true) as
select r.checkpoint_id,r.city_key,r.target_date,r.checkpoint,r.decided_at,r.local_decision_time,
       r.engine_version,r.top_band_id,r.top_prob,r.centre_c,r.sigma_c,r.running_max_c,
       r.probs,r.market,r.inputs_ok,r.priced_from
  from public.checkpoint_call_record r
 where exists(select 1 from public.fact_checkpoint_outcome f
               where f.checkpoint_id=r.checkpoint_id
                 and f.banked_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC'))$view$
    || case when to_regclass('public.prediction_checkpoints') is null then '' else $view$
   and not exists(select 1 from public.prediction_checkpoints p where p.checkpoint_id=r.checkpoint_id)$view$ end;
  execute $c$comment on view public.v_prunable_call_record is
  'checkpoint_call_record rows nothing in the database needs whole any more: banked before today''s UTC midnight, and gone from prediction_checkpoints. The caller cuts on target_date (7 days at least). What the archive exports (dataset call_record) and prune_call_record deletes. Service role only.'$c$;
  revoke all on public.v_prunable_call_record from public,anon,authenticated;
  grant select on public.v_prunable_call_record to service_role;
end $migration$;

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
  insert into public.checkpoint_call_market_top (checkpoint_id,market_top_band_id,quote)
  select r.checkpoint_id,o.market_top_band_id,r.market->o.market_top_band_id
    from public.v_prunable_call_record r
    join public.v_checkpoint_outcome o on o.checkpoint_id=r.checkpoint_id
   where r.target_date<v_before;
  get diagnostics v_kept = row_count;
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
                           'note','verified archive retains every removed call; checkpoint_call_summary keeps its scoreboard columns and checkpoint_call_market_top the favourite''s quote');
end $fn$;
revoke all on function public.prune_call_record(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_call_record(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 5. Routine autovacuum, a reclaim receipt and an SLA, no rewrite
-- ---------------------------------------------------------------------------
do $$
begin
  if to_regclass('public.checkpoint_call_record') is not null then
    alter table public.checkpoint_call_record set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500);
  end if;
end $$;

create or replace function public.request_reclaim(p_table text)
returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $$
declare
  v_allowed constant text[] := array[
    'research_captures','paper_resolution_evidence','book_snapshots','edges',
    'weather_observations','weather_forecasts','trades_observed','decisions',
    'paper_book_evidence','weather_forecast_features','signals',
    'weather_forecast_models','band_probabilities','derived_city_correlation',
    'derived_model_forecast','live_capture','derived_forecast_skill_model',
    'ingest_log','variant_shadow_checkpoints','prediction_checkpoints',
    's10_shadow_checkpoints','derived_band_day_volume','weather_resolution_attempts',
    'derived_forecast_latest','derived_forecast_skill','resolution_verdicts',
    'derived_hit_forecasts','checkpoint_call_record'];
begin
  if p_table is null or not(p_table=any(v_allowed)) then
    raise exception 'request_reclaim: % is not a table the archive prunes',p_table using errcode='22023';
  end if;
  perform public.log_ingest('request_reclaim','ok',0,
    jsonb_build_object('table',p_table,'mode','autovacuum','completed',false));
  return jsonb_build_object('ok',true,'table',p_table,'mode','autovacuum','completed',false);
end $$;
comment on function public.request_reclaim(text) is
  'Acknowledges ordinary autovacuum maintenance after archive pruning. Does not schedule a full rewrite or claim completed space reclamation.';
revoke all on function public.request_reclaim(text) from public, anon, authenticated;
grant execute on function public.request_reclaim(text) to service_role;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_call_record', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
