-- ORDER BOOKS AND EDGES LEAVE THROUGH THE VERIFIED ARCHIVE; THE ROWS A READER
-- STILL NEEDS STAY (21 Dec; Hassan, 15 Dec: "Supabase keeps recent data only,
-- full history in the private archive, the platform reads history from the
-- archive"; 18 Dec: everything to the archive repositories before 28 Dec, and
-- no shorter keep that loses history).
--
-- Until now each table kept one row per band (or band-day) in Postgres FOREVER:
--   * book_snapshots kept every band-day's closing book and every book an edge
--     or a signal cites (sql/ad4_79_prune_book_redundancy.sql);
--   * edges kept the newest pricing of every band and side ever priced
--     (sql/ad4_80_prune_edge_history.sql).
-- Those forever-rows are what is left of both tables (101.5 and 40.1 MiB in the
-- 18 Dec storage receipt). Every one of them is already in the private archive
-- repository: the nightly mirror copies them (v_mirror_book_kept and
-- v_mirror_edge_latest, scripts/mirror_to_repo.py) and the raw-book mirror
-- copies every book (book_snapshots_full, scripts/private_raw_books.py).
--
-- THE READERS, read one by one (docs/PLAN_PROGRESS.md, 21 Dec):
--   books  v_latest_book, v_opportunities, v_signal_inputs, v_city_day_readiness,
--          v_band_price_history, v_opportunity_context, v_book_target_health:
--          open markets or the last 48 hours, inside the three-day keep. The
--          one exception is a band whose capture stopped early: its newest
--          book stays while its market's date is not yet two days past.
--          backtest_readiness (has_book), v_backtest_window (book_from) and
--          v_archive_inventory (cities, first_at) ask whether a market has any
--          book and when the first one was: the FIRST book of every market
--          stays, so all three answer exactly as before.
--          book_as_of (the backtest) is read through scripts/book_history.py,
--          which now takes any band's newer row from data/archive/books.
--          A snapshot an edge or a signal cites stays (foreign keys); a ladder
--          data/archive/ladders does not hold yet stays (v_unarchived_ladders).
--   edges  v_latest_edge -> v_opportunities, v_synthesis_findings (12 hours),
--          compute_edges, calc_recommendation, v_city_day_readiness: open
--          markets. v_hit_ladders and v_city_hit_history read the eve and day
--          marks from derived_edge_marks first; an unfrozen mark stays, as
--          before. scripts/databank.py banks the last YES price of a band
--          from v_latest_edge, up to 30 days late: the newest pricing of a
--          band fact_band_outcome has not banked stays.
--          mv_prediction_ladder reads yesterday on.
-- So a row may now leave once it is older than the keep, unless one of those
-- rules holds it. The rules only ever let a row go later, never bring one
-- back, so a row is either kept when the mirror copies it or exported by the
-- archive when it goes.
--
-- The guards are prune_s10_shadow's: the floor, an explicit dry run, the
-- archive's exact count, no signed manifest, no row the mirror may not have yet
-- (written since the start of yesterday, UTC; the raw-book mirror copies books
-- through last midnight before the prune runs), a lock held two seconds at most,
-- and a count that must match the delete or the transaction rolls back. The
-- append-only guard lets the DELETE through only while arbdesk.archiving names
-- the table, transaction-local (sql/ad4_70_archive_exemption.sql).
--
-- band_probabilities is NOT changed here: five readers (v_calibration_evidence,
-- v_probability_reliability, v_city_hit_history_live, v_hit_ladders,
-- v_trajectory_evidence) and scripts/databank.py read the rows it keeps across
-- all of history, and none of them reads the archive yet.
--
-- book_snapshots, edges and band_probabilities already have routine autovacuum
-- and a reclaim receipt (sql/ad4_66_reclaim_archived_tables.sql) and job_sla
-- rows (archive_books, archive_edges, archive_probabilities).
-- Idempotent. A fresh install from sql/ alone may lack derived_edge_marks,
-- v_edge_marks_live or v_unarchived_ladders (migrations create them); the views
-- wait for them.

do $migration$
begin
  if to_regclass('public.book_snapshots') is null or to_regclass('public.edges') is null
     or to_regclass('public.signals') is null or to_regclass('public.bands') is null
     or to_regclass('public.markets') is null or to_regclass('public.fact_band_outcome') is null
     or to_regclass('public.derived_edge_marks') is null
     or to_regclass('public.v_edge_marks_live') is null
     or to_regclass('public.v_unarchived_ladders') is null then
    raise notice 'books/edges history: a table or view it reads is not installed here; nothing to do';
    return;
  end if;

  -- ---------------------------------------------------------------- edges
  execute $view$create or replace view public.v_prunable_edges
with (security_invoker=true) as
select e.*
  from public.edges e
 where not exists (            -- a mark derived_edge_marks does not hold yet
         select 1 from public.v_edge_marks_live m
          where m.edge_id = e.edge_id
            and not exists (select 1 from public.derived_edge_marks d
                             where d.band_id = m.band_id and d.mark = m.mark
                               and d.cutoff_at = m.cutoff_at))
   and (exists (               -- a later pricing of the band and side replaced it
          select 1 from public.edges n
           where n.band_id = e.band_id and n.side = e.side
             and (n.computed_at, n.edge_id) > (e.computed_at, e.edge_id))
        or (exists (           -- or its market's date is two days past ...
              select 1 from public.bands b
                join public.markets m on m.market_id = b.market_id
               where b.band_id = e.band_id
                 and m.resolution_date < current_date - 2)
            and exists (       -- ... and the databank has banked the band
              select 1 from public.fact_band_outcome f where f.band_id = e.band_id)))$view$;
  execute $c$comment on view public.v_prunable_edges is
  'Edge rows the archive may take (the caller cuts on computed_at, two days at least): a pricing a later one replaced, or the newest pricing of a band whose market date is two days past and which fact_band_outcome has banked; never a mark (v_edge_marks_live) derived_edge_marks does not hold yet. What the archive exports and prune_edges deletes. Service role only.'$c$;
  revoke all on public.v_prunable_edges from public, anon, authenticated;
  grant select on public.v_prunable_edges to service_role;

  -- The mirror copies exactly the rest, as before (plan v2.1 P1.7). Dropped
  -- and made again: the old view's e.* was expanded when edges had fewer
  -- columns, and create or replace cannot put a column before
  -- mirror_resolution_date. Nothing else reads either mirror view.
  drop view if exists public.v_mirror_edge_latest;
  execute $view$create view public.v_mirror_edge_latest as
select e.*, m.resolution_date as mirror_resolution_date
  from public.edges e
  join public.bands b   on b.band_id   = e.band_id
  join public.markets m on m.market_id = b.market_id
 where not exists (select 1 from public.v_prunable_edges p where p.edge_id = e.edge_id)$view$;
  execute $c$comment on view public.v_mirror_edge_latest is
  'The edges the archive does not take - the complement of v_prunable_edges, which the nightly mirror copies to the repo (plan v2.1 P1.7; 21 Dec).'$c$;
  revoke all on public.v_mirror_edge_latest from public, anon, authenticated;
  grant select on public.v_mirror_edge_latest to service_role;

  -- ---------------------------------------------------------------- books
  execute $view$create or replace view public.v_prunable_books
with (security_invoker=true) as
select s.*
  from public.book_snapshots s
 where not exists (select 1 from public.edges   e where e.book_snapshot_id = s.snapshot_id)
   and not exists (select 1 from public.signals g where g.book_snapshot_id = s.snapshot_id)
   and exists (                -- not its market's first book
         select 1 from public.bands b
           join public.bands o on o.market_id = b.market_id
           join public.book_snapshots k on k.band_id = o.band_id
          where b.band_id = s.band_id
            and (k.observed_at, k.snapshot_id) < (s.observed_at, s.snapshot_id))
   and (exists (               -- not its band's newest while the market is live
          select 1 from public.book_snapshots n
           where n.band_id = s.band_id
             and (n.observed_at, n.snapshot_id) > (s.observed_at, s.snapshot_id))
        or exists (
          select 1 from public.bands b
            join public.markets m on m.market_id = b.market_id
           where b.band_id = s.band_id
             and m.resolution_date < current_date - 1))
   and not exists (select 1 from public.v_unarchived_ladders u where u.snapshot_id = s.snapshot_id)$view$;
  execute $c$comment on view public.v_prunable_books is
  'Book snapshots the archive may take (the caller cuts on observed_at, three days at least): not cited by an edge or a signal, not their market''s first book, not their band''s newest while the market date is under two days past, and not a ladder data/archive/ladders does not hold yet. What the archive exports and prune_books deletes. Service role only.'$c$;
  revoke all on public.v_prunable_books from public, anon, authenticated;
  grant select on public.v_prunable_books to service_role;

  drop view if exists public.v_mirror_book_kept;
  execute $view$create view public.v_mirror_book_kept as
select s.*, m.resolution_date as mirror_resolution_date
  from public.book_snapshots s
  join public.bands b   on b.band_id   = s.band_id
  join public.markets m on m.market_id = b.market_id
 where not exists (select 1 from public.v_prunable_books p where p.snapshot_id = s.snapshot_id)$view$;
  execute $c$comment on view public.v_mirror_book_kept is
  'The book snapshots the archive does not take - the complement of v_prunable_books, which the nightly mirror copies to the repo (plan v2.1 P1.7; 21 Dec).'$c$;
  revoke all on public.v_mirror_book_kept from public, anon, authenticated;
  grant select on public.v_mirror_book_kept to service_role;
end $migration$;

create or replace function public.prune_edges(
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
    return jsonb_build_object('ok',false,'error','keep_days must be at least 2: the readiness views read twelve hours');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests where dataset in ('edges')) then
    return jsonb_build_object('ok',false,'error','a signed edges dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_edges') is null then
    return jsonb_build_object('ok',false,'error','v_prunable_edges is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),
                    now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.edges in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where computed_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_edges where computed_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  perform set_config('arbdesk.archiving','edges',true);
  delete from public.edges e
   where e.computed_at<v_before
     and e.edge_id in (select p.edge_id from public.v_prunable_edges p where p.computed_at<v_before);
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed then
    raise exception 'prune_edges: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed edge');
end $fn$;
revoke all on function public.prune_edges(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_edges(integer,boolean,timestamptz,bigint) to service_role;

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
  if p_keep_days is null or p_keep_days<3 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 3: v_band_price_history reads 48 hours');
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
