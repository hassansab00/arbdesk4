-- FORECAST HISTORY PART 3: THE DATA BANK'S PER-DAY CITY PRESENCE KEEPS 91
-- DAYS; THE OLDER ROWS LEAVE THROUGH THE VERIFIED ARCHIVE (24 Dec; Hassan,
-- 15 Dec: "Supabase keeps recent data only, full history in the private
-- archive, the platform reads history from the archive"; 18 Dec: all history
-- out of Supabase before 28 Dec, no shorter keep that loses history).
--
-- archive_daily_city_presence (20260912213000) holds one row per dataset,
-- UTC day and city that any station observation, forecast, order book or
-- trade arrived for, written by the insert triggers on those four tables and
-- never pruned. Its readers, read one by one (docs/PLAN_PROGRESS.md, 24 Dec):
--
--   v_archive_daily (20260912213000;            the last 90 days: cities per
--   sql/ad4_35 has another body that does       dataset and day
--   not read this table)
--   v_archive_by_city (20260913091000;          every 'Station observations'
--   sql/ad4_35 has another body that does       row: obs_days, the days each
--   not read this table)                        city was observed, and from it
--                                               readings_per_day and the verdict
--   prune_trades (20260929000000)               the 'Trades seen' rows of the
--                                               city-days whose trades it
--                                               deletes (trades keep 1 day)
--   arbdesk_private.capture_archive_daily()     writes new rows only
--
-- Nothing else in the repository (scripts, tools, web, n8n, sql, migrations)
-- reads it. Which body of the two views is live cannot be read from here;
-- this file handles both.
--
-- So the table keeps 91 days, one more than v_archive_daily reads, and:
--
--   archive_city_presence_pruned   per dataset and city, every day whose
--                                  presence row the archive removed
--                                  (pruned_days, sorted and distinct) and
--                                  their number (days, always
--                                  cardinality(pruned_days)). Written only by
--                                  the prune, in the same transaction as the
--                                  delete.
--   v_archive_by_city              where its body reads the presence table:
--                                  obs_days counts the rows the table holds
--                                  for days not in pruned_days, plus the
--                                  removed days. The install refuses unless
--                                  it returns exactly what the old body
--                                  returned (EXCEPT ALL both ways) with the
--                                  same options.
--
-- The trigger writes a row for whatever day the inserted reading carries, so
-- a late or backfilled insert can add a row for a day older than the cutoff.
-- The removed days are kept one by one, not as a count and a boundary,
-- because only the day itself tells the two cases apart:
--   * a day already in pruned_days (written again): the view does not count
--     it twice, and the next prune removes it without adding a day;
--   * a day not in pruned_days (never seen before): the view counts it at
--     once, and the next prune adds it to pruned_days as it removes it.
--
-- prune_city_presence has the floor, an explicit dry run, the archive's exact
-- count for a commit, no signed manifest, a two-second lock limit and a lock,
-- and a count check that rolls back. The table is not mirrored (the archive's
-- file is its copy) and carries no append-only guard, so neither the mirror
-- refusal nor the archive exemption applies. It also refuses while
-- trades_observed holds a trade dated before the cutoff: prune_trades needs
-- that trade's presence row.
--
-- Idempotent and re-runnable. A database without archive_daily_city_presence
-- (a fresh install from sql/ alone) leaves the view and v_archive_by_city as
-- they are, and the prune refuses. Nothing is dropped.

-- ---------------------------------------------------------------------------
-- 1. What the archive removed, counted per dataset and city
-- ---------------------------------------------------------------------------
create table if not exists public.archive_city_presence_pruned (
  dataset      text        not null,
  city_key     text        not null,
  pruned_days  date[]      not null,
  days         integer     not null,
  updated_at   timestamptz not null default now(),
  primary key (dataset, city_key),
  constraint archive_city_presence_pruned_days_counted
    check (days = cardinality(pruned_days)),
  constraint archive_city_presence_pruned_no_null_day
    check (array_position(pruned_days, null) is null)
);
-- An earlier draft of this file kept a count and a boundary day (before_day)
-- instead of the days themselves; it was never installed live. A table of
-- that shape is refused rather than silently kept.
do $migration$
begin
  if not exists (select 1 from information_schema.columns
                  where table_schema='public' and table_name='archive_city_presence_pruned'
                    and column_name='pruned_days')
     or exists (select 1 from information_schema.columns
                 where table_schema='public' and table_name='archive_city_presence_pruned'
                   and column_name='before_day') then
    raise exception 'archive_city_presence_pruned has the earlier count-and-boundary shape; it must hold pruned_days';
  end if;
end $migration$;
comment on table public.archive_city_presence_pruned is
  'For each dataset and city: every day whose archive_daily_city_presence row the archive removed (pruned_days, sorted and distinct) and their number (days = cardinality(pruned_days)). Written only by prune_city_presence, in the same transaction as the delete; v_archive_by_city counts the rows the table still holds for days not in pruned_days, plus these days. The rows themselves are in the archive''s city_presence files (sql/ad4_forecast_history_3.sql).';
alter table public.archive_city_presence_pruned enable row level security;
revoke all on public.archive_city_presence_pruned from public, anon, authenticated, service_role;
-- The Data Bank page reads v_archive_by_city as anon, and that view checks
-- its tables as the reader (security_invoker), as archive_daily_city_presence
-- itself is read.
grant select on public.archive_city_presence_pruned to anon, authenticated, service_role;
drop policy if exists archive_city_presence_pruned_read on public.archive_city_presence_pruned;
create policy archive_city_presence_pruned_read on public.archive_city_presence_pruned
  for select to anon, authenticated using (true);

-- ---------------------------------------------------------------------------
-- 2. v_archive_by_city counts the removed days, where it reads the table
-- ---------------------------------------------------------------------------
do $migration$
declare old_def text; previous_options text[]; v_opts text; differences bigint;
begin
  if to_regclass('public.archive_daily_city_presence') is null
     or to_regclass('public.v_archive_by_city') is null
     or to_regclass('public.archive_city_rollup') is null
     or to_regclass('public.weather_forecasts') is null
     or to_regclass('public.cities') is null then return; end if;
  old_def := regexp_replace(pg_get_viewdef('public.v_archive_by_city'::regclass,true),';\s*$','');
  -- sql/ad4_35's body counts days from weather_observations itself: nothing to change.
  if position('archive_daily_city_presence' in old_def) = 0 then return; end if;
  select reloptions into previous_options from pg_class where oid='public.v_archive_by_city'::regclass;
  -- create or replace sets the options it names: keep the ones it has.
  v_opts := coalesce(' with (' || array_to_string(previous_options, ', ') || ')', '');
  execute 'create or replace view public.v_archive_by_city' || v_opts || $view$ as
with obs_days as (
  -- Every day the table holds that the archive has not removed, plus the
  -- days the archive removed (archive_city_presence_pruned).
  select x.city_key, sum(x.days)::integer as days
  from (
    select p.city_key, count(*) as days
    from public.archive_daily_city_presence p
    left join public.archive_city_presence_pruned z
      on z.dataset = p.dataset and z.city_key = p.city_key
    where p.dataset = 'Station observations'
      and (z.pruned_days is null or not (p.day = any(z.pruned_days)))
    group by p.city_key
    union all
    select z.city_key, cardinality(z.pruned_days)
    from public.archive_city_presence_pruned z
    where z.dataset = 'Station observations'
  ) x
  group by x.city_key
), forward_forecasts as (
  select city_key, count(*)::bigint as forward
  from public.weather_forecasts
  where for_date >= current_date
  group by city_key
), obs as (
  select city_key, rows as n, first_at, last_at
  from public.archive_city_rollup where dataset = 'Station observations'
), fc as (
  select city_key, rows as n, last_at
  from public.archive_city_rollup where dataset = 'Forecasts'
), bk as (
  select city_key, rows as n, last_at
  from public.archive_city_rollup where dataset = 'Order books'
)
select c.city_key, c.display_name, coalesce(c.status, 'active') as status,
       coalesce(o.n, 0) as observations, o.first_at as obs_first_at,
       o.last_at as obs_last_at, coalesce(d.days, 0) as obs_days,
       case when o.last_at is null then null
            else round(extract(epoch from (now() - o.last_at)) / 3600.0, 1) end as obs_age_h,
       case when coalesce(d.days, 0) = 0 then null
            else round(o.n::numeric / d.days, 1) end as readings_per_day,
       coalesce(f.n, 0) as forecasts, coalesce(ff.forward, 0) as forecasts_forward,
       f.last_at as forecast_last_at, coalesce(k.n, 0) as book_snapshots,
       k.last_at as book_last_at,
       case
         when coalesce(o.n, 0) = 0 then 'no observations at all'
         when o.last_at < now() - interval '24 hours' then 'observations have stopped'
         when coalesce(ff.forward, 0) = 0 then 'no forward forecast - nothing to price against'
         when coalesce(o.n, 0) / greatest(d.days, 1) < 12 then 'sparsely observed - the daily maximum is understated'
         when coalesce(k.n, 0) = 0 then 'no book has ever been snapshotted'
         else 'complete'
       end as verdict
from public.cities c
left join obs o using (city_key)
left join obs_days d using (city_key)
left join fc f using (city_key)
left join forward_forecasts ff using (city_key)
left join bk k using (city_key)
order by c.city_key$view$;
  execute 'with previous as materialized ('||old_def||'), current as materialized
    (select * from public.v_archive_by_city)
    select count(*) from ((select * from previous except all select * from current)
      union all (select * from current except all select * from previous)) differences'
    into differences;
  if differences<>0 then raise exception 'v_archive_by_city with the removed presence days differs: %',differences; end if;
  if (select reloptions from pg_class where oid='public.v_archive_by_city'::regclass) is distinct from previous_options then
    raise exception 'v_archive_by_city options changed'; end if;
  revoke all on public.v_archive_by_city from public;
  grant select on public.v_archive_by_city to anon, authenticated, service_role;
end $migration$;

-- ---------------------------------------------------------------------------
-- 3. What the archive exports and the prune removes
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.archive_daily_city_presence') is null then return; end if;
  execute $view$create or replace view public.v_prunable_city_presence
with (security_invoker=true) as
select jsonb_build_array(f.dataset,f.day,f.city_key)::text as presence_key,
       f.dataset,f.day,f.city_key
from public.archive_daily_city_presence f$view$;
  execute $c$comment on view public.v_prunable_city_presence is
  'The Data Bank''s per-day city presence with the three-column key joined into one to page on; the caller cuts on day (91 days at least: v_archive_daily reads the last 90). What the archive exports (dataset city_presence) and prune_city_presence deletes. Service role only.'$c$;
  revoke all on public.v_prunable_city_presence from public,anon,authenticated;
  grant select on public.v_prunable_city_presence to service_role;
end $migration$;

create or replace function public.prune_city_presence(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_doomed bigint; v_counted bigint; v_trades bigint := 0; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<91 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 91: v_archive_daily reads the last 90 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('city_presence','archive_daily_city_presence')) then
    return jsonb_build_object('ok',false,'error','a signed city presence dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_city_presence') is null then
    return jsonb_build_object('ok',false,'error','archive_daily_city_presence is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.archive_daily_city_presence in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.v_prunable_city_presence where day<v_before;
  -- prune_trades refuses to delete a trade whose city-day has no presence row.
  if to_regclass('public.trades_observed') is not null then
    execute 'select count(*) from public.trades_observed
              where city_key is not null and (traded_at at time zone ''UTC'')::date < $1'
      into v_trades using v_before;
  end if;
  if v_trades>0 then
    return jsonb_build_object('ok',false,'error','trades_observed still holds trades dated before the cutoff; prune_trades needs their presence rows',
                              'would_delete',v_doomed,'trades_before_cutoff',v_trades);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- The days first, from the same rows the delete takes. A day already in
  -- pruned_days was removed by an earlier prune (a row written again for it):
  -- it leaves without adding a day. Every other day joins pruned_days.
  insert into public.archive_city_presence_pruned as z (dataset,city_key,pruned_days,days,updated_at)
  select n.dataset,n.city_key,n.new_days,cardinality(n.new_days),now()
    from (select p.dataset,p.city_key,array_agg(distinct p.day order by p.day) as new_days
            from public.archive_daily_city_presence p
            left join public.archive_city_presence_pruned q
              on q.dataset=p.dataset and q.city_key=p.city_key
           where p.day<v_before
             and (q.pruned_days is null or not (p.day=any(q.pruned_days)))
           group by p.dataset,p.city_key) n
  on conflict (dataset,city_key) do update
     set pruned_days=(select array_agg(u.d order by u.d)
                        from (select unnest(z.pruned_days) union select unnest(excluded.pruned_days)) u(d)),
         -- The new days are not in pruned_days, so the sum is the union's
         -- size; the check constraint holds the two to each other.
         days=z.days+excluded.days,
         updated_at=excluded.updated_at;
  select count(*) into v_counted from public.archive_daily_city_presence p where p.day<v_before;
  delete from public.archive_daily_city_presence p where p.day<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed or v_counted<>v_doomed then
    raise exception 'prune_city_presence: counted %, then %, deleted %; rollback',v_doomed,v_counted,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed presence row; archive_city_presence_pruned keeps each dataset''s and city''s removed days');
end $fn$;
revoke all on function public.prune_city_presence(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_city_presence(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 4. Routine autovacuum, a reclaim receipt and an SLA, no rewrite
-- ---------------------------------------------------------------------------
do $$
begin
  if to_regclass('public.archive_daily_city_presence') is not null then
    alter table public.archive_daily_city_presence set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500);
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
    'derived_hit_forecasts','checkpoint_call_record','archive_daily_city_presence'];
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
  ('archive_city_presence', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
