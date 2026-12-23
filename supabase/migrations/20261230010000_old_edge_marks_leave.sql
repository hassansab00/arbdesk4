-- ===========================================================================
-- OLD EDGE MARKS LEAVE THROUGH THE ARCHIVE (Hassan, 23 Dec: "Yes, keep 30
-- days" - Predictive may show the last 30 days, older history is archived).
--
-- derived_edge_marks (sql/ad4_80) holds each band's YES price at its eve and
-- pre-day cutoffs, for ever. Its readers: v_city_hit_history_live and
-- v_hit_ladders. The edge engine's against-market gate reads 30 days of the
-- former. A day whose mark has left shows the same price where edges still
-- holds that row, and no market price otherwise - never another one, because
-- edges keeps only each band and side's newest row of an old market.
--
-- v_edge_marks_live offers only cutoffs of the last 31 days, so the nightly
-- freeze_edge_marks cannot re-create a mark that has left. The prune's floor
-- is 32 days, outside that window.
--
-- Same text as supabase/migrations/20261230010000_old_edge_marks_leave.sql.
-- Re-runnable.
-- ===========================================================================
do $migration$
begin
  if to_regclass('public.derived_edge_marks') is null
     or to_regclass('public.v_edge_marks_live') is null then
    raise notice 'edge marks archive: no derived_edge_marks here; nothing to do';
    return;
  end if;

  execute $v$
create or replace view public.v_edge_marks_live as
select k.band_id, k.mark, k.cutoff_at, x.edge_id, x.computed_at, x.market_price
  from (
    select b.band_id, v.mark, v.cutoff_at
      from public.bands b
      join public.markets m on m.market_id = b.market_id
      left join public.cities c on c.city_key = m.city_key
      cross join lateral (values
        ('eve'::text, (((m.resolution_date - 1)::timestamp + interval '18 hours')
                        at time zone coalesce(c.timezone, 'UTC'))),
        ('day'::text, (m.resolution_date::timestamp at time zone coalesce(c.timezone, 'UTC')))
      ) v(mark, cutoff_at)
     where m.resolution_date is not null
       and v.cutoff_at > now() - interval '31 days'
  ) k
  cross join lateral (
    select e.edge_id, e.computed_at, e.market_price
      from public.edges e
     where e.band_id = k.band_id
       and e.side = 'YES'
       and e.computed_at <= k.cutoff_at
       and (k.mark = 'eve' or e.computed_at < k.cutoff_at)
     order by e.computed_at desc
     limit 1) x
$v$;

  execute $v$
create or replace view public.v_prunable_edge_marks as
select f.band_id::text || ':' || f.mark as mark_key,
       f.band_id, f.mark, f.cutoff_at, f.computed_at, f.market_price,
       f.edge_id, f.source, f.frozen_at
  from public.derived_edge_marks f
$v$;
  comment on view public.v_prunable_edge_marks is
    'Edge price marks with the key the archive pages on; the archiver cuts on cutoff_at (32 days at least). Service role only.';
  revoke all on public.v_prunable_edge_marks from public, anon, authenticated;
  grant select on public.v_prunable_edge_marks to service_role;

  execute $f$
create or replace function public.prune_edge_marks(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before timestamptz;
  v_doomed bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days < 32 then
    return jsonb_build_object('ok', false,
      'error', 'keep_days must be at least 32: the market gate reads 30 days and marks are frozen for 31');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok', false, 'error', 'p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok', false, 'error', 'p_expected_rows is required for a committed prune');
  end if;
  v_before := least(coalesce(p_before, now() - make_interval(days => p_keep_days)),
                    now() - make_interval(days => p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout', '2s', true);
    lock table public.derived_edge_marks in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.derived_edge_marks where cutoff_at < v_before;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  delete from public.derived_edge_marks where cutoff_at < v_before;
  get diagnostics v_gone = row_count;
  if v_gone <> v_doomed then
    raise exception 'prune_edge_marks: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_edge_marks(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_edge_marks(integer, boolean, timestamptz, bigint) to service_role;

  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_edge_marks', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
      cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
  end if;
end $migration$;
