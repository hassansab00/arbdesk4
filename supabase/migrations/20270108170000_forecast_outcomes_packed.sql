-- FORECAST OUTCOMES KEEP 46 DAYS; THE OLDER ROWS LEAVE THROUGH THE VERIFIED
-- ARCHIVE, AND EVERY WHOLE-HISTORY READER READS A COMPACT COPY OF WHAT IT
-- NEEDS (26 Dec; Hassan, 15 Dec: "Supabase keeps recent data only, full
-- history in the private archive, the platform reads history from the
-- archive"; 18 Dec: all history out of Supabase before 28 Dec, no shorter
-- keep that loses history). Part 2: the stored copy of the band verdicts
-- keeps the days its one consumer reads.
--
-- PART 1. fact_forecast_outcome (sql/ad4_18) holds one row per city, date,
-- model and lead, written once by scripts/databank.py (an upsert that ignores
-- a key already there) and never updated (the append-only guard,
-- 20260912200000; its one exemption is the archive's DELETE, sql/ad4_70).
-- Its readers, read one by one (docs/PLAN_PROGRESS.md, 26 Dec):
--
--   v_prediction_scorecard_all (ad4_62)  365 days: n, verified n, all
--                                        verified, mean |e|, mean e, sd e,
--                                        max |e|, floor hits, within 1 C,
--                                        first and last date  -> /predictive
--   v_prediction_scorecard (20260913100000 over the verified view; ad4_31
--                                        over the table)      365 days
--   v_synthesis_findings (ad4_40)        180 days, lead <= 1  -> /synthesis
--   v_learning_state (ad4_40)            count, newest captured_at, first and
--                                        last date (the synthesis capture)
--   v_databank_coverage (ad4_18)         count, dates, cities -> Data Bank
--   v_outcome_evidence_health (20261113103335) every row and every verified
--                                        row counted -> Data Bank (and its
--                                        half-hourly page sample)
--   v_market_settlement_gaps (ad4_87)    each city's first day with an
--                                        observed maximum, and any ended
--                                        market's banked maximum
--   v_synthesis_inventory (ad4_35)       count and newest captured_at
--                                        -> Data Bank
--   v_verified_fact_forecast_outcome     every row, joined to the verified
--   (20260913100000)                     weather outcome
--     scripts/forecast_postprocess.py    365 days of it, row by row: now
--                                        through scripts/forecast_outcome_
--                                        history.py, the database's rows plus
--                                        the archive's forecast_outcomes files
--     v_forecast_convergence             45 days (inside the keep)
--   v_forecast_convergence_all(_live)    45 days (inside the keep)
--   scripts/databank.py _already_banked  the last 7 days (inside the keep)
--   v_data_freshness                     the table's own row count and newest
--                                        captured_at, as for every table the
--                                        archive prunes
--   web/lib/proprietaryExport.ts         a manual export by captured_at range
--                                        of the rows the table holds
--
-- So the table keeps 46 days by for_date (the convergence views read 45;
-- databank rewrites 7; the mirror copies a day once it is 9 days old), and:
--
--   fact_forecast_outcome_packs     the removed rows: city, model, lead,
--                                   forecast, observed and captured_at, the
--                                   columns the readers above read, as equal
--                                   arrays in one row per date and prune (1
--                                   Jan: the same rows, one by one, took 8.1
--                                   MiB; 53,529 archived ones measured 7.66
--                                   MiB apart and 0.41 packed). Written only
--                                   by the prune, in the same transaction as
--                                   the delete; append-only.
--   fact_forecast_outcome_compact   those rows one by one: the view over the
--                                   packs. It was the table until 1 Jan; this
--                                   file moves its rows into the packs,
--                                   checks them equal both ways, and only
--                                   then drops the table.
--   v_fact_forecast_outcome_whole   the table's rows and the compact rows,
--                                   with error_c and abs_error_c computed as
--                                   the table's generated columns compute
--                                   them. No other column: where a reader's
--                                   stored f.* names run_at, obs_source or
--                                   n_obs as a select-list item it is
--                                   dropped, and a reader that reads one
--                                   fails at install instead of reading a
--                                   null.
--   v_verified_fact_forecast_       v_verified_fact_forecast_outcome's rows
--   outcome_whole                   (those columns) and the compact rows the
--                                   same verified weather outcome confirms,
--                                   joined as that view joins, so a later
--                                   verification reaches old rows too.
--   the eight readers above         rebuilt from their own live definitions
--                                   with the table read as the whole view
--                                   and the verified view as the verified
--                                   whole view; each install refuses unless
--                                   the view returns exactly what its old
--                                   body returns over the whole history
--                                   (the table plus the compact rows; EXCEPT
--                                   ALL both ways) with the same options, so
--                                   a re-run after a prune repairs a reader
--                                   re-created from its sql/ body. A view
--                                   that does not exist here, or that names
--                                   neither, is left as it is.
--   a key once removed              is never written again: an insert of a
--                                   key the compact copy holds is skipped,
--                                   which is what databank's upsert did with
--                                   a key the table held.
--
-- prune_forecast_outcomes has the floor (46), an explicit dry run, the
-- archive's exact count for a commit, no signed manifest, no view reading
-- the table or the verified view but the listed 46-day and whole-history
-- ones (a reader re-created from its sql/ body after a prune would lose the
-- pruned days), no row captured since yesterday's UTC midnight (the
-- mirror's copy of its day would be older), a two-second lock limit and a
-- lock, the DELETE-only archive exemption, and count checks that roll back.
--
-- PART 2. mv_venue_band_resolution, the hourly stored copy of
-- v_venue_band_resolution, is read by one view, v_prediction_ladder_bands;
-- that view by one, v_prediction_ladder_live (service role); and that by one,
-- mv_prediction_ladder, which stores for_date >= current_date-1 (20261007150000)
-- and which v_prediction_ladder, the pages' view, reads. The copy now holds
-- bands whose market resolves from current_date-3 (two days of margin for
-- the hourly refresh and a session time zone). It is rebuilt only when the
-- live dependents are exactly that chain, and the install refuses unless every
-- band the stored ladder can show has the same verdict row in the new copy as
-- in v_venue_band_resolution; otherwise the copy is left as it is, with a
-- warning.
--
-- Idempotent and re-runnable. A database without fact_forecast_outcome (a
-- fresh install from sql/ before ad4_18) leaves part 1 out and the prune
-- refuses. Nothing is dropped but the replaced stored copy.

-- ---------------------------------------------------------------------------
-- 1a. The compact copy of every removed row
-- ---------------------------------------------------------------------------
create table if not exists public.fact_forecast_outcome_packs (
  for_date         date          not null,
  pack             int           not null,
  city_keys        text[]        not null,
  models           text[]        not null,
  leads            int[]         not null,
  forecast_maxes   numeric[]     not null,
  observed_maxes   numeric[]     not null,
  captured_ats     timestamptz[] not null,
  primary key (for_date, pack),
  check (cardinality(city_keys) > 0
         and cardinality(models) = cardinality(city_keys) and cardinality(leads) = cardinality(city_keys)
         and cardinality(forecast_maxes) = cardinality(city_keys) and cardinality(observed_maxes) = cardinality(city_keys)
         and cardinality(captured_ats) = cardinality(city_keys)
         and array_position(city_keys, null) is null and array_position(models, null) is null
         and array_position(leads, null) is null and array_position(forecast_maxes, null) is null
         and array_position(observed_maxes, null) is null and array_position(captured_ats, null) is null)
);
comment on table public.fact_forecast_outcome_packs is
  'What the whole-history readers read of every fact_forecast_outcome row the archive removed (city, model, lead, forecast, observed, captured_at), as equal arrays in one row per date and prune. Read it through fact_forecast_outcome_compact, one row per outcome. Written only by prune_forecast_outcomes, in the same transaction as the delete; append-only. The whole rows are in the archive''s forecast_outcomes files (sql/ad4_forecast_outcome_totals.sql).';
alter table public.fact_forecast_outcome_packs enable row level security;
revoke all on public.fact_forecast_outcome_packs from public, anon, authenticated, service_role;
-- The browser reads the readers as anon, and several check their tables as
-- the reader (security_invoker), as fact_forecast_outcome itself is read.
grant select on public.fact_forecast_outcome_packs to anon, authenticated, service_role;
drop policy if exists fact_forecast_outcome_packs_read on public.fact_forecast_outcome_packs;
create policy fact_forecast_outcome_packs_read on public.fact_forecast_outcome_packs
  for select to anon, authenticated using (true);

-- The table this replaced, moved row for row. It is set aside under another
-- name so that the views above it can be re-stated, and dropped at the end of
-- 1c, once nothing reads it.
do $migration$
begin
  if (select relkind from pg_class where oid=to_regclass('public.fact_forecast_outcome_compact'))='r' then
    lock table public.fact_forecast_outcome_compact in access exclusive mode;
    insert into public.fact_forecast_outcome_packs
      (for_date,pack,city_keys,models,leads,forecast_maxes,observed_maxes,captured_ats)
    select c.for_date,1+coalesce((select max(p.pack) from public.fact_forecast_outcome_packs p where p.for_date=c.for_date),0),
           array_agg(c.city_key order by c.model,c.lead_days,c.city_key),
           array_agg(c.model order by c.model,c.lead_days,c.city_key),
           array_agg(c.lead_days order by c.model,c.lead_days,c.city_key),
           array_agg(c.forecast_max_c order by c.model,c.lead_days,c.city_key),
           array_agg(c.observed_max_c order by c.model,c.lead_days,c.city_key),
           array_agg(c.captured_at order by c.model,c.lead_days,c.city_key)
      from public.fact_forecast_outcome_compact c group by c.for_date;
    alter table public.fact_forecast_outcome_compact rename to fact_forecast_outcome_compact_rows;
  end if;
end $migration$;

create or replace view public.fact_forecast_outcome_compact
with (security_invoker=true) as
select u.city_key, p.for_date, u.model, u.lead_days, u.forecast_max_c, u.observed_max_c, u.captured_at
from public.fact_forecast_outcome_packs p
cross join lateral unnest(p.city_keys, p.models, p.leads, p.forecast_maxes, p.observed_maxes, p.captured_ats)
  as u(city_key, model, lead_days, forecast_max_c, observed_max_c, captured_at);
comment on view public.fact_forecast_outcome_compact is
  'What the whole-history readers read of every fact_forecast_outcome row the archive removed, one row per outcome: fact_forecast_outcome_packs unpacked (sql/ad4_forecast_outcome_totals.sql).';
revoke all on public.fact_forecast_outcome_compact from public, anon, authenticated, service_role;
grant select on public.fact_forecast_outcome_compact to anon, authenticated, service_role;

do $migration$
begin
  if to_regprocedure('arbdesk_private.immutable_record()') is null then return; end if;
  drop trigger if exists fact_forecast_outcome_packs_immutable on public.fact_forecast_outcome_packs;
  create trigger fact_forecast_outcome_packs_immutable before update or delete
    on public.fact_forecast_outcome_packs for each row execute function arbdesk_private.immutable_record();
  drop trigger if exists fact_forecast_outcome_packs_no_truncate on public.fact_forecast_outcome_packs;
  create trigger fact_forecast_outcome_packs_no_truncate before truncate
    on public.fact_forecast_outcome_packs for each statement execute function arbdesk_private.immutable_record();
end $migration$;

-- ---------------------------------------------------------------------------
-- 1b. A removed key is never written again
-- ---------------------------------------------------------------------------
create or replace function public.fact_forecast_outcome_skip_archived()
returns trigger language plpgsql security definer
set search_path = public, pg_temp as $fn$
begin
  -- databank writes with an upsert that ignores a key the table holds; a key
  -- the archive removed is ignored the same way, so no row is counted twice.
  if exists (select 1 from public.fact_forecast_outcome_compact c
              where c.city_key = new.city_key and c.for_date = new.for_date
                and c.model = new.model and c.lead_days = new.lead_days) then
    return null;
  end if;
  return new;
end $fn$;
revoke all on function public.fact_forecast_outcome_skip_archived() from public, anon, authenticated;
do $migration$
begin
  if to_regclass('public.fact_forecast_outcome') is null then return; end if;
  drop trigger if exists fact_forecast_outcome_skip_archived on public.fact_forecast_outcome;
  create trigger fact_forecast_outcome_skip_archived before insert on public.fact_forecast_outcome
    for each row execute function public.fact_forecast_outcome_skip_archived();
end $migration$;

-- ---------------------------------------------------------------------------
-- 1c. The whole history, in the columns its readers read
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.fact_forecast_outcome') is null then return; end if;
  execute $view$create or replace view public.v_fact_forecast_outcome_whole
with (security_invoker=true) as
select f.city_key, f.for_date, f.model, f.lead_days, f.forecast_max_c, f.observed_max_c,
       f.error_c, f.abs_error_c, f.captured_at
from public.fact_forecast_outcome f
union all
-- The table's generated columns, computed as the table computes them.
select c.city_key, c.for_date, c.model, c.lead_days, c.forecast_max_c, c.observed_max_c,
       c.forecast_max_c - c.observed_max_c, abs(c.forecast_max_c - c.observed_max_c), c.captured_at
from public.fact_forecast_outcome_compact c$view$;
  execute $c$comment on view public.v_fact_forecast_outcome_whole is
  'Every forecast outcome ever banked, in the columns the whole-history readers read: the rows fact_forecast_outcome holds and the compact copy of the rows the archive removed (sql/ad4_forecast_outcome_totals.sql).'$c$;
  revoke all on public.v_fact_forecast_outcome_whole from public;
  grant select on public.v_fact_forecast_outcome_whole to anon, authenticated, service_role;

  if to_regclass('public.v_verified_fact_forecast_outcome') is null
     or to_regclass('public.v_verified_weather_outcomes') is null then return; end if;
  execute $view$create or replace view public.v_verified_fact_forecast_outcome_whole
with (security_invoker=true) as
select v.city_key, v.for_date, v.model, v.lead_days, v.forecast_max_c, v.observed_max_c,
       v.error_c, v.abs_error_c, v.captured_at
from public.v_verified_fact_forecast_outcome v
union all
-- Joined as v_verified_fact_forecast_outcome joins the table.
select c.city_key, c.for_date, c.model, c.lead_days, c.forecast_max_c, c.observed_max_c,
       c.forecast_max_c - c.observed_max_c, abs(c.forecast_max_c - c.observed_max_c), c.captured_at
from public.fact_forecast_outcome_compact c
join public.v_verified_weather_outcomes w
  on w.city_key = c.city_key and w.for_date = c.for_date
where abs(c.observed_max_c - w.observed_max_c) <= 0.01$view$;
  execute $c$comment on view public.v_verified_fact_forecast_outcome_whole is
  'Every forecast outcome ever banked that the verified weather outcome confirms, in the columns the whole-history readers read: v_verified_fact_forecast_outcome''s rows and the compact rows the same join confirms (sql/ad4_forecast_outcome_totals.sql).'$c$;
  revoke all on public.v_verified_fact_forecast_outcome_whole from public;
  grant select on public.v_verified_fact_forecast_outcome_whole to anon, authenticated, service_role;
end $migration$;

-- The set-aside table goes only when the packs hold its rows, exactly.
do $migration$
declare v_differences bigint;
begin
  if to_regclass('public.fact_forecast_outcome_compact_rows') is null then return; end if;
  select count(*) into v_differences from (
    (select city_key,for_date,model,lead_days,forecast_max_c,observed_max_c,captured_at from public.fact_forecast_outcome_compact_rows
      except all select * from public.fact_forecast_outcome_compact)
    union all
    (select * from public.fact_forecast_outcome_compact
      except all select city_key,for_date,model,lead_days,forecast_max_c,observed_max_c,captured_at from public.fact_forecast_outcome_compact_rows)) d;
  if v_differences<>0 then
    raise exception 'fact_forecast_outcome_packs differs from the table it replaces: % rows',v_differences;
  end if;
  drop table public.fact_forecast_outcome_compact_rows;   -- refuses if anything still reads it
end $migration$;

-- ---------------------------------------------------------------------------
-- 1d. The whole-history readers read the whole history
-- ---------------------------------------------------------------------------
-- Each reader's old body is checked over the WHOLE history, not over what the
-- table holds now: ad4_ffo_history is the table's rows and the compact rows
-- in the table's own columns (run_at, obs_source and n_obs null; error_c and
-- abs_error_c by the table's own generated-column expressions, cast to their
-- types), and ad4_ffo_verified_history is v_verified_fact_forecast_outcome's
-- own body over it. Before the first prune they are the table and the
-- verified view exactly. After a prune, a reader that was re-created from
-- its sql/ body (re-running INSTALL_ORDER, or a later migration) reads the
-- 46-day table again; this step is then the repair: its old body over the
-- whole history is what the reader answered before any prune, and the
-- rebuilt view must answer exactly that. A body that reads run_at, obs_source
-- or n_obs fails the create below, so a null there cannot change an answer
-- the check accepts. Both are temporary, dropped at the end of this step.
do $migration$
declare
  v_name text; v_old text; v_new text; v_whole text; v_alias text; v_options text[]; v_with text;
  v_differences bigint; v_cols text; v_verified_ok boolean := false; v_compact_rows boolean;
begin
  if to_regclass('public.v_fact_forecast_outcome_whole') is null then return; end if;
  drop view if exists pg_temp.ad4_ffo_verified_history;
  drop view if exists pg_temp.ad4_ffo_history;
  select string_agg(case
           when a.attname in ('city_key','for_date','model','lead_days','forecast_max_c','observed_max_c','captured_at')
             then format('c.%I::%s', a.attname, format_type(a.atttypid,a.atttypmod))
           when a.attgenerated='s'
             then format('(%s)::%s', pg_get_expr(d.adbin,d.adrelid), format_type(a.atttypid,a.atttypmod))
           else format('null::%s', format_type(a.atttypid,a.atttypmod)) end
         ||' as '||quote_ident(a.attname), ', ' order by a.attnum)
    into v_cols
    from pg_attribute a left join pg_attrdef d on d.adrelid=a.attrelid and d.adnum=a.attnum
   where a.attrelid='public.fact_forecast_outcome'::regclass and a.attnum>0 and not a.attisdropped;
  execute format('create temporary view ad4_ffo_history as
    select * from public.fact_forecast_outcome
    union all
    select %s from public.fact_forecast_outcome_compact c', v_cols);
  if to_regclass('public.v_verified_fact_forecast_outcome') is not null then
    begin
      execute 'create temporary view ad4_ffo_verified_history as '||regexp_replace(
        regexp_replace(pg_get_viewdef('public.v_verified_fact_forecast_outcome'::regclass,true),';\s*$',''),
        '\m(public\.)?fact_forecast_outcome\M','ad4_ffo_history','g');
      v_verified_ok := true;
    exception when others then
      raise notice 'v_verified_fact_forecast_outcome cannot be rebuilt over the whole history here: %', sqlerrm;
    end;
  end if;
  v_compact_rows := exists (select 1 from public.fact_forecast_outcome_compact);

  foreach v_name in array array['v_prediction_scorecard_all','v_prediction_scorecard','v_synthesis_findings',
                                'v_learning_state','v_databank_coverage','v_outcome_evidence_health',
                                'v_market_settlement_gaps','v_synthesis_inventory'] loop
    continue when to_regclass('public.'||v_name) is null;
    continue when (select relkind from pg_class where oid=to_regclass('public.'||v_name))<>'v';
    v_old := regexp_replace(pg_get_viewdef(to_regclass('public.'||v_name),true),';\s*$','');
    v_new := regexp_replace(v_old,'\m(public\.)?v_verified_fact_forecast_outcome\M',
                            '\1v_verified_fact_forecast_outcome_whole','g');
    v_new := regexp_replace(v_new,'\m(public\.)?fact_forecast_outcome\M',
                            '\1v_fact_forecast_outcome_whole','g');
    -- Already reads the whole history, or never read the table: unchanged.
    continue when v_new=v_old;
    -- The old body over the whole history: what the reader answered before
    -- any prune.
    v_whole := regexp_replace(v_old,'\m(public\.)?v_verified_fact_forecast_outcome\M','ad4_ffo_verified_history','g');
    v_whole := regexp_replace(v_whole,'\m(public\.)?fact_forecast_outcome\M','ad4_ffo_history','g');
    if position('ad4_ffo_verified_history' in v_whole)>0 and not v_verified_ok then
      -- Not reconstructible here. With no compact rows the table is the
      -- whole history, so the old body itself is the reference; with compact
      -- rows there is no exact reference, and this reader's check is skipped
      -- (said below) rather than compared with a partial history.
      v_whole := case when v_compact_rows then null else v_old end;
    end if;
    -- Postgres stores `f.*` as every column by name, so a body that takes
    -- f.* in a subquery and reads a few of them names run_at, obs_source and
    -- n_obs too (v_prediction_scorecard_all). Those three leave a select list
    -- where they are an item of the whole views followed by another item;
    -- anywhere else, or read by an outer query, the create below fails on the
    -- missing column instead of reading a null.
    for v_alias in
      select distinct m[1] from regexp_matches(v_new,
        '\mv_(?:verified_)?fact_forecast_outcome_whole\s+(?:AS\s+)?([a-z_][a-z0-9_]*)','g') m
      union select 'v_fact_forecast_outcome_whole' union select 'v_verified_fact_forecast_outcome_whole'
    loop
      v_new := regexp_replace(v_new,'\m'||v_alias||'\.(run_at|obs_source|n_obs),\s*','','g');
    end loop;
    if position('v_verified_fact_forecast_outcome_whole' in v_new)>0
       and to_regclass('public.v_verified_fact_forecast_outcome_whole') is null then
      raise exception '% reads v_verified_fact_forecast_outcome, which is not installed with its weather outcomes',v_name;
    end if;
    select reloptions into v_options from pg_class where oid=to_regclass('public.'||v_name);
    -- create or replace sets the options it names: keep the ones it has.
    v_with := coalesce(' with ('||array_to_string(v_options,', ')||')','');
    execute format('create or replace view public.%I%s as %s',v_name,v_with,v_new);
    if v_whole is null then
      raise notice '% rebuilt over the whole history without the check: v_verified_fact_forecast_outcome cannot be rebuilt over the compact rows here',v_name;
    else
      execute format('with previous as materialized (%s), current as materialized (select * from public.%I)
        select count(*) from ((select * from previous except all select * from current)
          union all (select * from current except all select * from previous)) differences',v_whole,v_name)
        into v_differences;
      if v_differences<>0 then
        raise exception '% over the whole forecast outcome history differs from its old body over the same history: % rows',v_name,v_differences;
      end if;
    end if;
    if (select reloptions from pg_class where oid=to_regclass('public.'||v_name)) is distinct from v_options then
      raise exception '% options changed',v_name;
    end if;
  end loop;
  drop view if exists pg_temp.ad4_ffo_verified_history;
  drop view if exists pg_temp.ad4_ffo_history;
end $migration$;

-- ---------------------------------------------------------------------------
-- 1e. What the archive exports and the prune removes
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.fact_forecast_outcome') is null then return; end if;
  -- The numbers as Postgres's own text, so the archive holds them exactly
  -- (a JSON float would round a long one); the API returns the same digits.
  execute $view$create or replace view public.v_prunable_forecast_outcomes
with (security_invoker=true) as
select jsonb_build_array(f.city_key,f.for_date,f.model,f.lead_days)::text as forecast_outcome_key,
       f.city_key,f.for_date,f.model,f.lead_days,f.run_at,
       f.forecast_max_c::text as forecast_max_c,f.observed_max_c::text as observed_max_c,
       f.error_c::text as error_c,f.abs_error_c::text as abs_error_c,
       f.obs_source,f.n_obs,f.captured_at
from public.fact_forecast_outcome f$view$;
  execute $c$comment on view public.v_prunable_forecast_outcomes is
  'Every fact_forecast_outcome column, numbers as text, with the four-column key joined into one to page on; the caller cuts on for_date (46 days at least: the convergence views read 45). What the archive exports (dataset forecast_outcomes) and prune_forecast_outcomes deletes. Service role only.'$c$;
  revoke all on public.v_prunable_forecast_outcomes from public,anon,authenticated;
  grant select on public.v_prunable_forecast_outcomes to service_role;
end $migration$;

create or replace function public.prune_forecast_outcomes(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_back bigint; v_kept bigint; v_gone bigint;
  v_readers text;
begin
  if p_keep_days is null or p_keep_days<46 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 46: the convergence views read the last 45 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('forecast_outcomes','fact_forecast_outcome')) then
    return jsonb_build_object('ok',false,'error','a signed forecast outcome dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_forecast_outcomes') is null
     or to_regclass('public.v_fact_forecast_outcome_whole') is null then
    return jsonb_build_object('ok',false,'error','fact_forecast_outcome is not installed here');
  end if;
  -- Every view that reads the table or the verified view must be one that
  -- reads 46 days or less, or one that reads the whole history through the
  -- whole views. A whole-history reader re-created from its sql/ body after
  -- a prune (re-running INSTALL_ORDER, or a later migration) reads the table
  -- again and would silently lose every pruned day: the prune refuses until
  -- this file is re-run, which rebuilds it over the whole views (step 1d).
  -- The allowed readers, every one in sql/ and supabase/migrations that
  -- reads either relation directly (grep, 27 Dec):
  --   v_fact_forecast_outcome_whole,      this file: the whole history itself
  --   v_verified_fact_forecast_outcome_whole
  --   v_prunable_forecast_outcomes        this file: what the archive exports
  --                                       and this function deletes
  --   v_verified_fact_forecast_outcome    20260913100000: the table joined to
  --                                       the verified weather outcome, row by
  --                                       row; whole-history readers read it
  --                                       through v_verified_fact_forecast_
  --                                       outcome_whole
  --   v_forecast_convergence              ad4_31 (the table) and
  --                                       20260913100000 / 20260929180000 (the
  --                                       verified view): for_date >=
  --                                       current_date - 45
  --   v_forecast_convergence_all          ad4_62 (the table): for_date >=
  --                                       current_date - 45
  --   v_forecast_convergence_all_live     ad4_89 (ad4_62's body, renamed) and
  --                                       20260929180000: for_date >=
  --                                       current_date - 45
  --   v_data_freshness                    ad4_39: the table's own row count and
  --                                       newest captured_at, which describe
  --                                       the table as it is, as for every
  --                                       table the archive prunes
  -- The eight whole-history readers of step 1d are not on the list: rebuilt,
  -- they read only the whole views.
  select string_agg(distinct format('%I.%I',n.nspname,c.relname),', ')
    into v_readers
    from pg_depend d
    join pg_rewrite w on w.oid=d.objid
    join pg_class c on c.oid=w.ev_class
    join pg_namespace n on n.oid=c.relnamespace
   where d.classid='pg_rewrite'::regclass and d.refclassid='pg_class'::regclass
     and d.refobjid in (to_regclass('public.fact_forecast_outcome')::oid,
                        coalesce(to_regclass('public.v_verified_fact_forecast_outcome')::oid,0::oid))
     and c.oid<>d.refobjid and c.relkind in ('v','m')
     and not (n.nspname='public' and c.relname = any(array[
       'v_fact_forecast_outcome_whole','v_verified_fact_forecast_outcome_whole','v_prunable_forecast_outcomes',
       'v_verified_fact_forecast_outcome','v_forecast_convergence','v_forecast_convergence_all',
       'v_forecast_convergence_all_live','v_data_freshness']));
  if v_readers is not null then
    return jsonb_build_object('ok',false,
      'error','a view reads fact_forecast_outcome or v_verified_fact_forecast_outcome and is not a known 46-day or whole-history reader: re-run sql/ad4_forecast_outcome_totals.sql, or prove the reader reads 46 days or less and add it to the list',
      'readers',v_readers);
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.fact_forecast_outcome in share row exclusive mode;
    lock table public.fact_forecast_outcome_packs in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where captured_at>=v_unmirrored)
    into v_doomed,v_young from public.v_prunable_forecast_outcomes where for_date<v_before;
  -- The insert trigger skips a removed key, so none can be back; if one is,
  -- the whole view would count it twice and nothing is removed.
  select count(*) into v_back from public.fact_forecast_outcome f
    join public.fact_forecast_outcome_compact c using (city_key,for_date,model,lead_days);
  if v_back>0 then
    return jsonb_build_object('ok',false,'error','fact_forecast_outcome holds a key the compact copy already holds',
                              'would_delete',v_doomed,'keys_back',v_back);
  end if;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- The compact copy first, from the same rows the delete takes.
  with packed as (
    insert into public.fact_forecast_outcome_packs
      (for_date,pack,city_keys,models,leads,forecast_maxes,observed_maxes,captured_ats)
    select f.for_date,1+coalesce((select max(p.pack) from public.fact_forecast_outcome_packs p where p.for_date=f.for_date),0),
           array_agg(f.city_key order by f.model,f.lead_days,f.city_key),
           array_agg(f.model order by f.model,f.lead_days,f.city_key),
           array_agg(f.lead_days order by f.model,f.lead_days,f.city_key),
           array_agg(f.forecast_max_c order by f.model,f.lead_days,f.city_key),
           array_agg(f.observed_max_c order by f.model,f.lead_days,f.city_key),
           array_agg(f.captured_at order by f.model,f.lead_days,f.city_key)
      from public.fact_forecast_outcome f where f.for_date<v_before group by f.for_date
    returning cardinality(city_keys) as n)
  select coalesce(sum(n),0) into v_kept from packed;
  perform set_config('arbdesk.archiving','fact_forecast_outcome',true);
  delete from public.fact_forecast_outcome f where f.for_date<v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed or v_kept<>v_doomed then
    raise exception 'prune_forecast_outcomes: counted %, copied %, deleted %; rollback',v_doomed,v_kept,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed forecast outcome; fact_forecast_outcome_compact keeps the columns the whole-history readers read');
end $fn$;
revoke all on function public.prune_forecast_outcomes(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_forecast_outcomes(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 1f. Routine autovacuum and an SLA. No reclaim receipt is asked for
--     (archive_observations: "reclaim": False), so request_reclaim is not
--     re-stated here.
-- ---------------------------------------------------------------------------
do $$
begin
  if to_regclass('public.fact_forecast_outcome') is not null then
    alter table public.fact_forecast_outcome set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500);
  end if;
  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_forecast_outcomes', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
     cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
  end if;
end $$;

-- ---------------------------------------------------------------------------
-- 2. The stored copy of the band verdicts keeps the days its consumer reads
-- ---------------------------------------------------------------------------
do $migration$
declare
  v_old regclass := to_regclass('public.mv_venue_band_resolution');
  v_bands regclass := to_regclass('public.v_prediction_ladder_bands');
  v_live regclass := to_regclass('public.v_prediction_ladder_live');
  v_ladder regclass := to_regclass('public.mv_prediction_ladder');
  v_dep record;
  v_opts text;
  v_def text;
  v_differences bigint;
begin
  if v_old is null or v_bands is null or v_live is null or v_ladder is null
     or to_regclass('public.v_venue_band_resolution') is null or to_regclass('public.markets') is null
     or to_regclass('public.v_canonical_markets') is null or to_regclass('public.v_canonical_bands') is null then
    return;
  end if;
  -- Already holds the three days: a re-run changes nothing.
  if replace(pg_get_viewdef(v_old),' ','') like '%(CURRENT_DATE-3)%' then return; end if;
  -- The chain the bound is proved for, and nothing else: the copy's one
  -- dependent is v_prediction_ladder_bands, that view's is
  -- v_prediction_ladder_live, and that view's is mv_prediction_ladder, which
  -- stores yesterday on.
  if (select array_agg(distinct c.oid) from pg_depend d join pg_rewrite w on w.oid=d.objid
        join pg_class c on c.oid=w.ev_class
       where d.classid='pg_rewrite'::regclass and d.refobjid=v_old and c.oid<>v_old) is distinct from array[v_bands::oid]
     or (select array_agg(distinct c.oid) from pg_depend d join pg_rewrite w on w.oid=d.objid
           join pg_class c on c.oid=w.ev_class
          where d.classid='pg_rewrite'::regclass and d.refobjid=v_bands and c.oid<>v_bands) is distinct from array[v_live::oid]
     or (select array_agg(distinct c.oid) from pg_depend d join pg_rewrite w on w.oid=d.objid
           join pg_class c on c.oid=w.ev_class
          where d.classid='pg_rewrite'::regclass and d.refobjid=v_live and c.oid<>v_live) is distinct from array[v_ladder::oid]
     or replace(pg_get_viewdef(v_ladder),' ','') not like '%for_date>=(CURRENT_DATE-1)%'
     or replace(pg_get_viewdef(v_bands),' ','') not like '%m.resolution_dateASfor_date%' then
    raise warning 'mv_venue_band_resolution left as it is: its readers are not the chain this bound is proved for';
    return;
  end if;
  begin
    execute 'alter materialized view public.mv_venue_band_resolution rename to mv_venue_band_resolution_whole';
    execute 'alter index if exists public.mv_vbr_band rename to mv_vbr_band_whole';
    execute $mv$create materialized view public.mv_venue_band_resolution as
select v.*
from public.v_venue_band_resolution v
where v.market_id in (select m.market_id from public.markets m
                       where m.resolution_date >= (current_date - 3))$mv$;
    execute 'create unique index mv_vbr_band on public.mv_venue_band_resolution (band_id)';
    select coalesce(' with ('||string_agg(o,', ')||')','') into v_opts from unnest((select reloptions from pg_class where oid=v_bands)) o;
    v_def := rtrim(btrim(pg_get_viewdef(v_bands)),';');
    execute format('create or replace view public.v_prediction_ladder_bands%s as %s', v_opts,
                   replace(v_def,'mv_venue_band_resolution_whole','mv_venue_band_resolution'));
    -- Every band the stored ladder can show (its market resolves from
    -- yesterday, as v_prediction_ladder_bands names them) has the verdict row
    -- the live view gives it: what a refresh of the old copy would have held.
    execute $q$with shown as (
        select b.band_id from public.v_canonical_markets m
          join public.v_canonical_bands b on b.market_id=m.market_id
         where m.resolution_date >= (current_date - 1) and m.resolution_date <= (current_date + 16)),
      previous as materialized (select v.* from public.v_venue_band_resolution v where v.band_id in (select band_id from shown)),
      current as materialized (select n.* from public.mv_venue_band_resolution n where n.band_id in (select band_id from shown))
      select count(*) from ((select * from previous except all select * from current)
        union all (select * from current except all select * from previous)) differences$q$
      into v_differences;
    if v_differences<>0 then
      raise exception 'the three-day copy differs from the live verdicts on % row(s) the ladder shows',v_differences;
    end if;
    execute 'drop materialized view public.mv_venue_band_resolution_whole';
    execute $c$comment on materialized view public.mv_venue_band_resolution is
  'v_venue_band_resolution with statistics, for bands whose market resolves from current_date-3. Its one reader is v_prediction_ladder_bands, read only by v_prediction_ladder_live, read only by mv_prediction_ladder, which stores for_date >= current_date-1. Refreshed hourly; the live view keeps every band and remains the source for anything that must see a settlement immediately (sql/ad4_forecast_outcome_totals.sql).'$c$;
    execute 'revoke all on public.mv_venue_band_resolution from public';
    execute 'grant select on public.mv_venue_band_resolution to anon, authenticated, service_role';
    execute 'analyze public.mv_venue_band_resolution';
  exception when others then
    raise warning 'mv_venue_band_resolution left as it is: %', sqlerrm;
  end;
end $migration$;

notify pgrst,'reload schema';
