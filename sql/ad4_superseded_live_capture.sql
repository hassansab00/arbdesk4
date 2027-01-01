-- ===========================================================================
-- THE LIVE RECORD KEEPS ONLY WHAT A RUN STILL READS OF YESTERDAY (Hassan,
-- 1 Jan: "Keep going until its under 477").
--
-- public.live_capture was 24.1 MiB on 1 Jan (sizes notebook, 17:48 UTC):
-- today and the whole of yesterday. Yesterday is read only as "the newest
-- value of each kind and key by this instant":
--   live_capture_put       the newest row of a kind and key (changed or not);
--                          an exact-receipt check on the value just received
--   live_capture_asof      the newest at each instant asked: this tick
--                          (predictive_primary) or a call at most 6 hours old
--                          (wxrd_live RETRY_HOURS)
--   morning_ensemble       the newest models0 of a city, 8 hours back at most
--   contract_inputs        90 minutes
--   the weather panels     the newest at a call made in the last 5 minutes
-- and nothing reads an older 'books' or 'wx_features' row here at all
-- (current_shadow and predictive_product ask for the packets of calls just
-- made; every study reads the repository's copy).
--
-- So a row of yesterday leaves the same night, once the private mirror has
-- the day, when it was captured before 18:00 UTC and either its kind is
-- 'books' or 'wx_features', or a newer row of its kind and key had arrived by
-- 18:00 too. Every instant a run can ask for is after that. On two archived
-- days (22 and 28 Dec) the newest rows alone are 7% and 8% of the payload.
-- What stays of yesterday leaves the next night as before (dataset
-- live_capture, prune_live_capture, unchanged).
--
-- THE ORDER THAT MAKES IT SAFE: private_preservation copies every row before
-- today's UTC midnight into the private mirror; private_retirement runs after
-- it in a fresh clone, refuses while the mirror is behind that midnight
-- (mirrored_on), exports these rows, commits and reads the file back, and only
-- then calls the prune with the file's exact count.
--
-- The 18:00 line moves once a day, at 02:00 UTC, so the export and the prune
-- of one night see the same rows. Re-runnable. Service role only.
-- ===========================================================================
do $migration$
begin
  if to_regclass('public.live_capture') is null then return; end if;
  execute $v$create or replace view public.v_superseded_live_capture with (security_invoker = true) as
with line as materialized (
  select (date_trunc('day', now() at time zone 'UTC' - interval '2 hours') - interval '1 day') at time zone 'UTC' as first_at,
         (date_trunc('day', now() at time zone 'UTC' - interval '2 hours') - interval '6 hours') at time zone 'UTC' as until_at
)
select c.capture_id, c.kind, c.key, c.captured_at, c.payload, c.written_at
  from line cross join public.live_capture c
 where c.captured_at >= line.first_at and c.captured_at < line.until_at
   and (c.kind in ('books', 'wx_features')
        or exists (select 1 from public.live_capture n
                    where n.kind = c.kind and n.key = c.key
                      and n.captured_at >= c.captured_at and n.capture_id > c.capture_id
                      and greatest(n.captured_at, n.written_at) >= greatest(c.captured_at, c.written_at)
                      and greatest(n.captured_at, n.written_at) < line.until_at))$v$;
  comment on view public.v_superseded_live_capture is
    'Yesterday''s live_capture rows no run reads again: captured before 18:00 UTC, and a books or wx_features row or one a newer row of its kind and key replaced by 18:00. What the archive exports (dataset live_capture_superseded) and prune_superseded_live_capture deletes. Service role only.';
  revoke all on public.v_superseded_live_capture from public, anon, authenticated;
  grant select on public.v_superseded_live_capture to service_role;
end $migration$;

create or replace function public.prune_superseded_live_capture(
  p_keep_days     integer,
  p_dry_run       boolean     default true,
  p_before        timestamptz default null,
  p_expected_rows bigint      default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_midnight timestamptz := date_trunc('day', now() at time zone 'UTC') at time zone 'UTC';
  v_before timestamptz := least(coalesce(p_before, v_midnight), v_midnight);
  v_mirrored timestamptz := date_trunc('day', v_before at time zone 'UTC') at time zone 'UTC';
  v_doomed bigint;
  v_gone   bigint;
begin
  if p_keep_days is null or p_keep_days < 0 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be 0 or more');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok', false, 'error', 'p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok', false, 'error', 'p_expected_rows is required for a committed prune - it is the count read back from the committed archive file');
  end if;
  if to_regclass('public.v_superseded_live_capture') is null then
    return jsonb_build_object('ok', false, 'error', 'live_capture is not installed here');
  end if;
  -- The count and the delete see the same rows.
  if not p_dry_run then
    perform set_config('lock_timeout', '5s', true);
    lock table public.live_capture in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.v_superseded_live_capture
   where captured_at < v_before and captured_at < v_mirrored;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false,
      'error', format('archive row count mismatch: verified %s rows but prune would delete %s', p_expected_rows, v_doomed),
      'expected_rows', p_expected_rows, 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  delete from public.live_capture l
   where l.capture_id in (select v.capture_id from public.v_superseded_live_capture v
                           where v.captured_at < v_before and v.captured_at < v_mirrored);
  get diagnostics v_gone = row_count;
  if v_gone <> v_doomed then
    raise exception 'prune_superseded_live_capture: counted % rows, the delete took % - nothing deleted', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before,
                            'note', 'the private mirror and the verified archive hold every removed row; the newest row of each kind and key stays');
end $fn$;
revoke all on function public.prune_superseded_live_capture(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
grant execute on function public.prune_superseded_live_capture(integer, boolean, timestamptz, bigint) to service_role;
comment on function public.prune_superseded_live_capture(integer, boolean, timestamptz, bigint) is
  'Delete exactly the rows v_superseded_live_capture offers before the cutoff, only when the caller''s count read back from the committed archive file matches.';

do $$
begin
  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_live_capture_superseded', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
     cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
  end if;
end $$;

notify pgrst, 'reload schema';
