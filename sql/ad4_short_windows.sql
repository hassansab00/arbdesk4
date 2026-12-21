-- SHORTER WINDOWS WHERE NO READER NEEDS MORE (26 Dec; Hassan, 15 Dec:
-- "Supabase keeps recent data only, full history in the private archive, the
-- platform reads history from the archive"; 18 Dec: the database under
-- 425 MiB before 28 Dec). Rows still leave only through the verified archive:
-- exported, committed, read back, counted, then pruned. Nothing here deletes a
-- row by itself.
--
-- Four windows were examined (docs/PLAN_PROGRESS.md, 26 Dec). Two change here.
--
-- 1. book_snapshots keeps 2 days, not 3 (prune_books' floor 3 -> 2; the
--    archive's books dataset keep_days and min_keep_days 3 -> 2).
--    The cutoff is an instant, not a date: scripts/archive_observations.py
--    cutoff_for() (2130-2136) gives now() minus the keep for a dataset that is
--    neither cutoff_is_date nor whole_utc_days, the export and the prune carry
--    that same instant (p_before, 2219 and 2326), and prune_books clamps it to
--    its own now() minus the keep (below). So a book leaves only once it is
--    more than 48 hours old at the moment of the prune, whatever the hour the
--    run starts, and at any later moment t a reader that reads
--    "observed_at > now() - 48 hours" needs only books newer than t - 48 h,
--    which is later than the cutoff. The readers older than a day, read one by
--    one (supabase/migrations/20261221100000 lists every book reader):
--      v_band_price_history   sql/ad4_26_temp_trend.sql:324-346,
--                             observed_at > now() - interval '48 hours'
--      v_opportunity_context  sql/ad4_22_opportunity_context.sql:108-130,
--                             four probes, each > now() - interval '48 hours'
--    Every other book reader is held by v_prunable_books itself, which this
--    file does not change: a book an edge or a signal cites, each market's
--    first book, a live band's newest (v_latest_book, v_band_book) and a
--    ladder data/archive/ladders does not hold yet stay at any age; the
--    backtest (book_as_of) reads older books from the archive
--    (scripts/book_history.py). The mirror guard is unchanged: a book observed
--    since yesterday's UTC midnight is refused, and now() - 2 days is always
--    before that midnight. Two outputs depend on what book_snapshots holds
--    rather than on a window, and move one night earlier, exactly as they
--    moved when the keep became 3 on 21 Dec: recompute_capacity_city
--    (sql/ad4_64_capacity_per_city.sql:48-75) sums every band's newest book,
--    so a decided band's last book stops counting a night sooner; and the
--    install-time backfill of book_ladder_cache (sql/ad4_13_reconcile.sql:
--    551-571) takes three days of books when the file is re-run.
--
-- 2. live_capture: NOT CHANGED. No database code reads the 'books' or
--    'focus_book' kinds: live_capture_asof reads report, hourly, hourly2,
--    models1, models2, hourly0, models0 and awc_metar
--    (sql/ad4_live_capture_asof.sql:36); contract_inputs reads awc_metar,
--    predictive_product and current_shadow read wx_features, morning_ensemble
--    models0, the forward engines hourly0 and awc_metar by capture_id; the
--    tools that read books (tools/frozen6_study.py, tools/codex_trade_check.py,
--    tools/wxpredict/live_reader.py, sdyes) read the mirror's CSVs. But
--    prune_live_capture already cuts every kind at yesterday's UTC midnight
--    (supabase/migrations/20261015132932_archived_record_windows.sql:71-74),
--    and that midnight is also the guard: the mirror copies a day only after
--    the prune, so a row captured since then is refused. No kind can leave
--    earlier without changing when the mirror copies, which is out of scope.
--
-- 3. derived_capacity: superseded computations leave through the archive (new
--    dataset 'capacity'). recompute_capacity_city inserts one row per city and
--    UTC hour with one computed_at per call (sql/ad4_64_capacity_per_city.sql:
--    48-75), daily from pipeline_daily (scripts/capacity.py), and nothing ever
--    removed the old ones. Every reader, read one by one (git grep of sql/,
--    supabase/migrations/, scripts/, tools/, web/, n8n/):
--      v_city_stats  supabase/migrations/20261018171559_monitoring_city_clocks_
--                    and_daily_maximum.sql:44-47 (and its sql/ forebears
--                    ad4_17_city_stats.sql:149-153, ad4_19_stats_cache.sql:
--                    170-173): distinct on (city_key) order by computed_at
--                    desc - a row of the city's newest computation
--      signal_engine._context  scripts/signal_engine.py:386-392: the 500
--                    newest rows by computed_at, the first per city
--      v_data_freshness  sql/ad4_39_freshness.sql:112: max(computed_at)
--      the Analytics page names the table for provenance only; it reads
--                    v_city_stats (web/app/analytics/page.tsx:387)
--    So v_prunable_capacity offers a row only when its city has a newer
--    computation (the newest computation of every city stays, at any age) AND
--    it is older than the 500th-newest row of the table (so the rows
--    signal_engine's limit 500 can return are never offered, and a pruned row
--    can never enter a later read's 500 newest: those 500 only get newer). The
--    caller cuts on computed_at, two days at least. The mirror copies the table
--    by computed_at a whole UTC day a night, after the prune
--    (scripts/mirror_to_repo.py:125); a row computed since yesterday's UTC
--    midnight is refused, and two days back is always before it. The prune
--    rolls back unless every city's newest computation and the 500 newest rows
--    are exactly as they were.
--
-- 4. mv_forecast_convergence_all, 45 -> 30 days: NOT CHANGED. The Predictive
--    page's "Actual against predicted" panel (web/app/predictive/page.tsx:
--    337-345, 472-559) reads every settled lead-1 row of the selected cities,
--    newest first, up to 1,000, and its error, bias and within-a-bucket figures
--    are computed over all it gets; the funnel (page.tsx:328-335) reads one
--    city's newest 1,000. For a selection whose rows in the 45-day window are
--    fewer than 1,000, days 31-45 are on the page today and a 30-day view
--    would drop them. How many rows each selection has is not measured, so 30
--    is not shown to serve every reader. derived_forecast_latest keeps 46 days
--    for these views and is not changed either.
--
-- Re-runnable. A database without book_snapshots' views or derived_capacity
-- installs this file and the prune refuses rather than fail.

-- ---------------------------------------------------------------------------
-- 1. prune_books: the floor is 2 days. The body is 20261221100000's but for
--    the floor and its message.
-- ---------------------------------------------------------------------------
create or replace function public.prune_books(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<2 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 2: v_band_price_history and v_opportunity_context read 48 hours, and the cutoff is now() minus the keep');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('books','book_snapshots')) then
    return jsonb_build_object('ok',false,'error','a signed books dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_books') is null then
    return jsonb_build_object('ok',false,'error','v_prunable_books is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),
                    now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.book_snapshots in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where observed_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_books where observed_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  perform set_config('arbdesk.archiving','book_snapshots',true);
  delete from public.book_snapshots s
   where s.observed_at<v_before
     and s.snapshot_id in (select p.snapshot_id from public.v_prunable_books p where p.observed_at<v_before);
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed then
    raise exception 'prune_books: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed book');
end $fn$;
revoke all on function public.prune_books(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_books(integer,boolean,timestamptz,bigint) to service_role;

do $migration$
begin
  if to_regclass('public.v_prunable_books') is null then return; end if;
  execute $c$comment on view public.v_prunable_books is
  'Book snapshots the archive may take (the caller cuts on observed_at, two days at least: the 48-hour readers read newer books only): not cited by an edge or a signal, not their market''s first book, not their band''s newest while the market date is under two days past, and not a ladder data/archive/ladders does not hold yet. What the archive exports and prune_books deletes. Service role only.'$c$;
end $migration$;

-- ---------------------------------------------------------------------------
-- 3. derived_capacity: superseded computations, below the 500 newest rows
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.derived_capacity') is null then return; end if;
  execute 'alter table public.derived_capacity set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)';
  execute $view$create or replace view public.v_prunable_capacity
with (security_invoker=true) as
select jsonb_build_array(f.city_key,
         to_char(f.computed_at at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US'),f.hour_utc)::text as capacity_key,
       f.city_key,f.computed_at,f.hour_utc,f.usd_at_2c,f.usd_at_5c,f.usd_at_10c,f.usd_full,f.live_bands
from public.derived_capacity f
where exists(select 1 from public.derived_capacity n           -- its city has a newer computation
              where n.city_key=f.city_key and n.computed_at>f.computed_at)
  and f.computed_at<(select k.computed_at from public.derived_capacity k   -- older than the 500th-newest row
                      order by k.computed_at desc offset 499 limit 1)$view$;
  execute $c$comment on view public.v_prunable_capacity is
  'derived_capacity rows of a computation its city has since superseded and older than the table''s 500th-newest row, with the primary key joined into one text key to page on. Every city''s newest computation stays at any age (v_city_stats reads it) and so does every row signal_engine''s 500 newest can return. The caller cuts on computed_at (two days at least: the mirror copies a day after it ends). What the archive exports and prune_capacity deletes. Service role only.'$c$;
  revoke all on public.v_prunable_capacity from public,anon,authenticated;
  grant select on public.v_prunable_capacity to service_role;
end $migration$;

create or replace function public.prune_capacity(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
  v_latest jsonb; v_latest_after jsonb;
  v_top jsonb; v_top_after jsonb;
begin
  if p_keep_days is null or p_keep_days<2 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 2: the repo mirror copies a day after it ends');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('capacity','derived_capacity')) then
    return jsonb_build_object('ok',false,'error','a signed capacity dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_capacity') is null then
    return jsonb_build_object('ok',false,'error','derived_capacity is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),
                    now()-make_interval(days=>p_keep_days));
  -- A recompute landing between the count and the delete would supersede
  -- more rows and move the 500 newest; it must become a count mismatch.
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_capacity in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where computed_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_capacity where computed_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- What the readers read, before: every city's newest computation, and every
  -- row at or after the 500th-newest computed_at.
  select jsonb_agg(to_jsonb(c) order by c.city_key,c.hour_utc) into v_latest
    from public.derived_capacity c
   where c.computed_at=(select max(m.computed_at) from public.derived_capacity m where m.city_key=c.city_key);
  select jsonb_agg(to_jsonb(c) order by c.computed_at,c.city_key,c.hour_utc) into v_top
    from public.derived_capacity c
   where c.computed_at>=(select k.computed_at from public.derived_capacity k
                          order by k.computed_at desc offset 499 limit 1);
  delete from public.derived_capacity f
  using public.v_prunable_capacity p
  where f.city_key=p.city_key and f.computed_at=p.computed_at and f.hour_utc=p.hour_utc
    and p.computed_at<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_capacity: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  select jsonb_agg(to_jsonb(c) order by c.city_key,c.hour_utc) into v_latest_after
    from public.derived_capacity c
   where c.computed_at=(select max(m.computed_at) from public.derived_capacity m where m.city_key=c.city_key);
  select jsonb_agg(to_jsonb(c) order by c.computed_at,c.city_key,c.hour_utc) into v_top_after
    from public.derived_capacity c
   where c.computed_at>=(select k.computed_at from public.derived_capacity k
                          order by k.computed_at desc offset 499 limit 1);
  if v_latest is distinct from v_latest_after or v_top is distinct from v_top_after then
    raise exception 'prune_capacity: the rows the readers read changed; rollback';
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed capacity row');
end $fn$;
revoke all on function public.prune_capacity(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_capacity(integer,boolean,timestamptz,bigint) to service_role;

-- request_reclaim is NOT re-stated here: the capacity dataset asks for no
-- receipt (scripts/archive_observations.py, "reclaim": False), and other open
-- changes re-state that list. The table is on ad4_66's lists for a fresh
-- install; its autovacuum is set above.

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_capacity', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
