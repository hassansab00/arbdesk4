-- A TRADE LEAVES ONCE THE MIRROR HAS IT, NOT A NIGHT LATER (27 Dec; Hassan,
-- 18 Dec: the database under 425 MiB before 28 Dec without losing history).
--
-- prune_trades (20260929000000, sql/ad4_65_prune_trades.sql) deletes a trade
-- only if it traded before the cutoff (the archiver's now() less one day) AND
-- was ingested before the UTC midnight that opens the cutoff's day. That
-- midnight was the mirror's reach when scripts/mirror_to_repo.py ran AFTER the
-- prune. Since 30 Nov the legacy archive job is off; the private preservation
-- job (scripts/private_archive_incremental.py) copies trades_observed a whole
-- UTC day by ingested_at up to THIS night's midnight, and the retirement job
-- (scripts/private_retirement.py) runs after it. So every night the trades
-- ingested the day before stay a second night with the mirror already holding
-- them. Read from the private archive's mirror files of 13-17 Dec: of the
-- 35,678-48,564 trades ingested each day, 9,523-13,355 had traded before 02:36
-- UTC that day, so the next night's cutoff already passed them and only the
-- ingest bound kept them.
--
-- p_ingested_before (new, optional) is the ingest bound the caller's mirror
-- has reached: a UTC midnight, never past the midnight that ends the
-- cutoff's UTC day, never in the future. Without it the bound is the one
-- before, unchanged, so a caller that does not pass it (an older archiver, a
-- stranded export's probe, private_retirement's nightly count) gets exactly
-- what it got. The archiver passes it only when its committed mirror manifest
-- has reached it (archive_observations.mirrored_before) and this database
-- answers prune_trades_takes_mirror_reach(), so code and database can arrive
-- in either order.
--
-- Readers, one by one:
--   v_band_volume, v_city_volume   read coalesce(traded_at, observed_at,
--                                  ingested_at) >= now() - lookback_hours
--                                  (24; sql/ad4_13_reconcile.sql:714, 757).
--                                  Only trades that traded before the cutoff
--                                  (no later than the prune's own now() less
--                                  lookback_hours) leave, as before, so no
--                                  later read could have counted one. The
--                                  traded_at bound is unchanged.
--   refresh_derived                recounts each band-day and city-day it
--                                  still holds and never lowers a stored day
--                                  (20260928190000). A trade ingested late on
--                                  the day before can now leave a few hours
--                                  after it arrived, where before it had a
--                                  day. With p_ingested_before the prune
--                                  refuses unless both derived volume tables
--                                  were written by a refresh at or after the
--                                  newest ingest it would delete, so every
--                                  leaving trade is in the stored days.
--   archive_daily_city_presence    every city-day losing trades still needs
--                                  its 'Trades seen' row (unchanged guard).
--   whole-table readers            data_integrity.py's fingerprints and the
--                                  databank's proprietary export read what
--                                  the table holds, by ingested_at, as after
--                                  every prune.
-- The floor, the volume window, the ingest mark, the exact count, the lock and
-- service-role-only execute are unchanged.
--
-- The old four-argument function is dropped so PostgREST sees one
-- prune_trades; the new one takes every call the old one took. Re-runnable.
drop function if exists public.prune_trades(integer, boolean, timestamptz, bigint);

create or replace function public.prune_trades(
  p_keep_days       integer,
  p_dry_run         boolean     default true,
  p_before          timestamptz default null,
  p_expected_rows   bigint      default null,
  p_ingested_before timestamptz default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $function$
declare
  -- A cutoff may be older than the floor, never newer (plan v2 P1.1).
  v_before timestamptz := least(coalesce(p_before, (current_date - p_keep_days)::timestamptz),
                                now() - make_interval(days => p_keep_days));
  v_cut date := (v_before at time zone 'UTC')::date;
  v_doomed bigint;
  v_keep bigint;
  v_uncovered bigint;
  v_presence bigint;
  v_freed text;
  v_lookback int;
  v_mark timestamptz;
  -- The midnight that opens the cutoff's UTC day: the bound without
  -- p_ingested_before, as in 20260929000000.
  v_day_start timestamptz := (date_trunc('day', v_before at time zone 'UTC')) at time zone 'UTC';
  v_mirrored timestamptz := v_day_start;
  v_newest_ingest timestamptz;
  v_band_refresh timestamptz;
  v_city_refresh timestamptz;
begin
  -- ONE DAY, NEVER LESS THAN WHAT READS IT (unchanged).
  v_lookback := coalesce(((select value from settings where key = 'volume_thresholds')
                          ->> 'lookback_hours')::int, 24);
  if p_keep_days < 1 or p_keep_days * 24 < v_lookback then
    return jsonb_build_object(
      'ok', false,
      'error', format('keep_days must be at least 1 and cover the %s h the volume views read', v_lookback),
      'lookback_hours', v_lookback
    );
  end if;

  -- THE MIRROR'S REACH (27 Dec). A whole UTC day, at most the one the cutoff
  -- falls on, never a time still to come.
  if p_ingested_before is not null then
    if p_ingested_before <> (date_trunc('day', p_ingested_before at time zone 'UTC')) at time zone 'UTC' then
      return jsonb_build_object(
        'ok', false,
        'error', format('p_ingested_before %s is not a UTC midnight; the mirror copies whole UTC days', p_ingested_before),
        'ingested_before', p_ingested_before
      );
    end if;
    if p_ingested_before > v_day_start + interval '1 day' or p_ingested_before > now() then
      return jsonb_build_object(
        'ok', false,
        'error', format('p_ingested_before %s is past the end of the cutoff''s UTC day (%s) or still to come',
                        p_ingested_before, v_day_start + interval '1 day'),
        'ingested_before', p_ingested_before,
        'older_than', v_before
      );
    end if;
    v_mirrored := p_ingested_before;
  end if;

  -- NEVER A TRADE THE INGEST MAY READ AGAIN (unchanged).
  select (l.detail ->> 'since')::timestamptz into v_mark
    from ingest_log l
   where l.job = 'P0.4_trade_history' and l.detail ->> 'since' is not null
   order by l.logged_at desc nulls last, l.log_id desc
   limit 1;
  if v_mark is not null and v_before > v_mark then
    return jsonb_build_object(
      'ok', false,
      'error', format('the trade ingest still reads from %s; a cutoff of %s would prune trades it may insert again', v_mark, v_before),
      'ingest_mark', v_mark,
      'older_than', v_before
    );
  end if;

  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object(
      'ok', false,
      'error', 'p_expected_rows is required for a committed prune'
    );
  end if;

  if not p_dry_run then
    lock table public.trades_observed in share row exclusive mode;
  end if;

  select count(*) into v_doomed
    from public.trades_observed
   where traded_at < v_before and ingested_at < v_mirrored;

  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object(
      'ok', false,
      'error', format(
        'archive row count mismatch: verified %s rows but prune would delete %s',
        p_expected_rows,
        v_doomed
      ),
      'expected_rows', p_expected_rows,
      'would_delete', v_doomed
    );
  end if;

  if v_doomed = 0 then
    return jsonb_build_object(
      'ok', true,
      'deleted', 0,
      'note', format('nothing older than %s that the mirror has (ingested before %s)', v_before, v_mirrored)
    );
  end if;

  -- THE GUARD. Every city-day losing its raw trades must already be summarised
  -- in the presence rollup, which is what survives this delete (unchanged).
  select count(*) into v_uncovered
  from (
    select distinct t.city_key, (t.traded_at at time zone 'UTC')::date as d
      from public.trades_observed t
     where t.traded_at < v_before
       and t.ingested_at < v_mirrored
       and t.city_key is not null
  ) x
  where not exists (
    select 1
      from public.archive_daily_city_presence p
     where p.dataset = 'Trades seen'
       and p.city_key = x.city_key
       and p.day = x.d
  );

  if v_uncovered > 0 then
    return jsonb_build_object(
      'ok', false,
      'error', format(
        '%s city-day(s) older than %s have trades but no row in archive_daily_city_presence. The presence rollup is what survives this prune - deleting now would destroy the only record the desk was watching those cities. Backfill it first.',
        v_uncovered,
        v_cut
      ),
      'uncovered_city_days', v_uncovered,
      'would_delete', v_doomed
    );
  end if;

  -- EVERY LEAVING TRADE IS IN THE STORED DAYS (27 Dec). refresh_derived never
  -- lowers a stored band-day or city-day, so a trade it never counted would be
  -- missing from its day for good. With the mirror's reach a trade can leave
  -- a few hours after its ingest, so the newest refresh (each table's newest
  -- computed_at: a refresh writes every day the table still holds) must be at
  -- or after the newest ingest leaving. Without p_ingested_before the bound
  -- is a day older and this is not asked, as before. A database without the
  -- volume tables has no stored day to keep.
  if p_ingested_before is not null
     and to_regclass('public.derived_band_day_volume') is not null
     and to_regclass('public.derived_city_day_volume') is not null then
    select max(ingested_at) into v_newest_ingest
      from public.trades_observed
     where traded_at < v_before and ingested_at < v_mirrored;
    select max(computed_at) into v_band_refresh from public.derived_band_day_volume;
    select max(computed_at) into v_city_refresh from public.derived_city_day_volume;
    if v_band_refresh is null or v_city_refresh is null
       or v_band_refresh < v_newest_ingest or v_city_refresh < v_newest_ingest then
      return jsonb_build_object(
        'ok', false,
        'error', format('refresh_derived has not run since the newest trade this would delete was ingested (%s; band-days written %s, city-days %s); it never lowers a stored day, so that trade would be missing from it',
                        v_newest_ingest, v_band_refresh, v_city_refresh),
        'newest_ingest', v_newest_ingest,
        'band_day_refresh', v_band_refresh,
        'city_day_refresh', v_city_refresh,
        'would_delete', v_doomed
      );
    end if;
  end if;

  select count(*) into v_presence
    from public.archive_daily_city_presence
   where dataset = 'Trades seen';

  select count(*) into v_keep
    from public.trades_observed
   where not (traded_at < v_before and ingested_at < v_mirrored) or traded_at is null;

  if p_dry_run then
    return jsonb_build_object(
      'ok', true,
      'dry_run', true,
      'would_delete', v_doomed,
      'would_keep', v_keep,
      'older_than', v_before,
      'ingested_before', v_mirrored,
      'presence_rows', v_presence,
      'expected_rows', p_expected_rows,
      'note', 'call again with p_dry_run => false to actually delete'
    );
  end if;

  delete from public.trades_observed
   where traded_at < v_before and ingested_at < v_mirrored;

  v_freed := pg_size_pretty(pg_total_relation_size('public.trades_observed'));

  return jsonb_build_object(
    'ok', true,
    'deleted', v_doomed,
    'kept', v_keep,
    'older_than', v_before,
    'ingested_before', v_mirrored,
    'presence_rows', v_presence,
    'expected_rows', p_expected_rows,
    'table_now', v_freed,
    'note', 'run VACUUM FULL trades_observed to return the space to the OS'
  );
end;
$function$;

-- SECURITY DEFINER and deletes rows: service_role only (plan v2 P1.1).
revoke execute on function public.prune_trades(integer, boolean, timestamptz, bigint, timestamptz) from public, anon, authenticated;
grant execute on function public.prune_trades(integer, boolean, timestamptz, bigint, timestamptz) to service_role;

comment on function public.prune_trades(integer, boolean, timestamptz, bigint, timestamptz) is
  'Delete trades_observed rows older than the cutoff and ingested before the mirror''s reach (p_ingested_before, a UTC midnight no later than the end of the cutoff''s UTC day; by default the midnight that opens it), only when archive_daily_city_presence covers every affected city-day, refresh_derived has counted every leaving trade (with p_ingested_before), and the caller''s verified archive row count matches exactly.';

-- The archiver passes p_ingested_before only where this answers.
create or replace function public.prune_trades_takes_mirror_reach()
returns boolean language sql stable security invoker
set search_path = pg_catalog, pg_temp
as $$ select true $$;
revoke all on function public.prune_trades_takes_mirror_reach() from public, anon, authenticated;
grant execute on function public.prune_trades_takes_mirror_reach() to service_role;

notify pgrst, 'reload schema';
