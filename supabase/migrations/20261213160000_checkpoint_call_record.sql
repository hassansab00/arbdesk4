-- THE SCOREBOARD'S OWN RECORD OF EACH CALL, SO THE FULL LADDERS CAN LEAVE
-- THROUGH THE ARCHIVE LATER (13 Dec; Hassan chose the Supabase free plan on
-- 11 Dec). prediction_checkpoints is 105.5 MiB over about 19,800 rows
-- (storage_acceptance, 13 Dec 02:36 UTC) and only grows. Four readers want
-- every day of it: the checkpoint scoreboard and the hit record (through
-- v_checkpoint_calls), each city's daily status (also through it) and the
-- calibration page (v_city_calibration_forward). None of them reads the
-- ladders, the inputs or predictive_context, which is most of a row.
--
-- checkpoint_call_record keeps, for every call, only the columns those two
-- views read, plus the published ladder (probs), which the outcome banking and
-- the nightly learner also need: in the private mirror's copy of 18-19 Nov
-- those are about 1,680 of a row's 12,030 bytes of text. It is append-only like the table it copies,
-- filled once here from every existing call and then by a trigger on every new
-- one, inside the same transaction as the call itself. Nothing is pruned here:
-- removing old ladders needs its own change, its own guards and Hassan's yes.
--
-- Both views are rebuilt on the record and must return exactly what they
-- returned before, row for row (the install refuses otherwise).
create table if not exists public.checkpoint_call_record (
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
  probs                jsonb       not null,
  market               jsonb,
  inputs_ok            boolean     not null,
  priced_from          text
);
create index if not exists checkpoint_call_record_day
  on public.checkpoint_call_record (city_key, target_date, checkpoint);
comment on table public.checkpoint_call_record is
  'Every prediction_checkpoints call, narrowed to what the scoreboard, hit record, city status and calibration views read. Append-only; written only by the copy trigger on prediction_checkpoints. Service role reads only.';

drop trigger if exists checkpoint_call_record_immutable on public.checkpoint_call_record;
create trigger checkpoint_call_record_immutable before update or delete on public.checkpoint_call_record
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists checkpoint_call_record_no_truncate on public.checkpoint_call_record;
create trigger checkpoint_call_record_no_truncate before truncate on public.checkpoint_call_record
  for each statement execute function arbdesk_private.immutable_record();
alter table public.checkpoint_call_record enable row level security;
revoke all on public.checkpoint_call_record from public, anon, authenticated, service_role;
grant select on public.checkpoint_call_record to service_role;

create or replace function arbdesk_private.copy_checkpoint_call()
returns trigger language plpgsql security definer
set search_path = '' as $fn$
begin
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
-- Every call already made, once, then every new one by the trigger. Both are
-- set up in this one transaction, under a lock that holds new calls back
-- until it commits, so no call is copied twice or missed. A fresh install from
-- sql/ alone has no prediction_checkpoints (it is a migration's table) and
-- stops here, as ad4_city_calibration_forward.sql does.
do $migration$
declare missing bigint;
begin
  if to_regclass('public.prediction_checkpoints') is null then return; end if;
  lock table public.prediction_checkpoints in share row exclusive mode;
  drop trigger if exists prediction_checkpoints_copy_call on public.prediction_checkpoints;
  create trigger prediction_checkpoints_copy_call after insert on public.prediction_checkpoints
    for each row execute function arbdesk_private.copy_checkpoint_call();
  insert into public.checkpoint_call_record
    (checkpoint_id,city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
     top_band_id,top_prob,centre_c,sigma_c,running_max_c,probs,market,inputs_ok,priced_from)
  select checkpoint_id,city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
         top_band_id,top_prob,centre_c,sigma_c,running_max_c,probs,market,inputs_ok,priced_from
    from public.prediction_checkpoints
  on conflict (checkpoint_id) do nothing;
  select count(*) into missing from public.prediction_checkpoints p
   where not exists(select 1 from public.checkpoint_call_record r
                     where r.checkpoint_id=p.checkpoint_id
                       and (r.city_key,r.target_date,r.checkpoint,r.decided_at,r.local_decision_time,
                            r.engine_version,r.top_band_id,r.top_prob,r.centre_c,r.sigma_c,
                            r.running_max_c,r.probs,r.market,r.inputs_ok,r.priced_from)
                       is not distinct from
                           (p.city_key,p.target_date,p.checkpoint,p.decided_at,p.local_decision_time,
                            p.engine_version,p.top_band_id,p.top_prob,p.centre_c,p.sigma_c,
                            p.running_max_c,p.probs,p.market,p.inputs_ok,p.priced_from));
  if missing<>0 then raise exception 'checkpoint_call_record: % calls not copied exactly',missing; end if;
end $migration$;

-- v_checkpoint_calls on the record. Same text as 20261030094246 with only
-- the source table changed.
do $migration$
declare old_def text; previous_options text[]; differences bigint;
begin
  if to_regclass('public.v_checkpoint_calls') is null
     or to_regclass('public.v_checkpoint_outcome') is null then return; end if;
  old_def := regexp_replace(pg_get_viewdef('public.v_checkpoint_calls'::regclass,true),';\s*$','');
  select reloptions into previous_options from pg_class where oid='public.v_checkpoint_calls'::regclass;
  execute $view$create or replace view public.v_checkpoint_calls as
with cp as (
  select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.local_decision_time,p.decided_at,
         p.engine_version,p.top_band_id,p.top_prob,p.centre_c,p.sigma_c,p.running_max_c,p.market,
         f.winner_band_id,f.hit,f.n_bands,f.ladder_has_winner,f.model_prob_on_winner,
         f.brier_model,f.log_loss_model,f.brier_uniform,f.log_loss_uniform,f.settled_at,
         f.market_top_band_id,f.market_hit,f.market_complete,f.market_prob_on_winner,f.brier_market,f.log_loss_market,
         p.first_call,p.calls_at_checkpoint
    from (select q.checkpoint_id,q.city_key,q.target_date,q.checkpoint,q.local_decision_time,q.decided_at,
                 q.engine_version,q.top_band_id,q.top_prob,q.centre_c,q.sigma_c,q.running_max_c,q.market,
                 row_number() over(partition by q.city_key,q.target_date,q.checkpoint order by q.decided_at,q.checkpoint_id)=1 as first_call,
                 count(*) over(partition by q.city_key,q.target_date,q.checkpoint) as calls_at_checkpoint
            from public.checkpoint_call_record q) p
    join public.v_checkpoint_outcome f using(checkpoint_id)
)
select cp.city_key,cp.target_date as for_date,cp.checkpoint,
       case cp.checkpoint when 'd1_eve' then 1 when 'morning' then 2 when 'noon' then 3
         when 'prepeak_2h' then 4 when 'prepeak_1h' then 5 when 'postpeak_1h' then 6 end as checkpoint_order,
       cp.checkpoint='postpeak_1h' as after_peak,cp.local_decision_time,cp.decided_at,cp.engine_version,
       tb.band_label as called_band,round(cp.top_prob,4) as called_prob,wb.band_label as winner_band,cp.hit,
       round(cp.centre_c,2) as centre_c,round(cp.sigma_c,2) as sigma_c,cp.running_max_c,
       mb.band_label as market_band,
       round(public.book_mark((cp.market->cp.market_top_band_id->>'bid')::numeric,
                              (cp.market->cp.market_top_band_id->>'ask')::numeric,
                              (cp.market->cp.market_top_band_id->>'last')::numeric),4) as market_price,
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
  if differences<>0 then raise exception 'v_checkpoint_calls on the call record differs: %',differences; end if;
  if (select reloptions from pg_class where oid='public.v_checkpoint_calls'::regclass) is distinct from previous_options then
    raise exception 'Checkpoint view options changed'; end if;
end $migration$;

-- v_city_calibration_forward on the record. Same text as
-- sql/ad4_city_calibration_forward.sql with only the source table changed.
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
    from public.checkpoint_call_record p
    where p.priced_from like '%city-blend-width:%'
      and p.inputs_ok
      and not exists (
        select 1 from public.checkpoint_call_record earlier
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
  if differences<>0 then raise exception 'v_city_calibration_forward on the call record differs: %',differences; end if;
  if (select reloptions from pg_class where oid='public.v_city_calibration_forward'::regclass) is distinct from previous_options then
    raise exception 'Calibration view options changed'; end if;
  revoke all on public.v_city_calibration_forward from public;
  grant select on public.v_city_calibration_forward to anon,authenticated,service_role;
end $migration$;
notify pgrst,'reload schema';
