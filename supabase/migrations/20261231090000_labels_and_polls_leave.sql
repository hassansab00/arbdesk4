-- ===========================================================================
-- OLD MODEL LABELS AND THE STATION-POLL LOG LEAVE THROUGH THE ARCHIVE (Hassan,
-- 25 Dec: the migration "needs to be done before dec 28 so keep moving").
-- Live on 26 Dec 06:47 UTC: model_versions 7.1 MiB (18,534 rows),
-- focus_obs_polls 5.6 MiB (36,245 rows).
--
-- 1. model_versions registers a label for every priced city-day. Its readers
--    look a label up through a price's forecast_version, or read the last 36
--    hours. A 'forecast' label older than 7 days that no row names any more
--    leaves whole; its config left earlier (dataset model_configs). What names
--    a version is read from the database when this file runs: every foreign key
--    to model_versions, and every public uuid column called forecast_version,
--    calibration_version, cost_version or model_version. Each gets an index if
--    it has none, so that the check stays quick.
-- 2. focus_obs_polls logs each question the station-report study asked. Its
--    one reader, focus_obs_day(), reads one day. Rows leave after 2 days;
--    focus_obs_reports, the reports themselves, stay.
-- 3. That study is set to manual on its own switch (Hassan, 23 Dec: keep
--    FreezeLedger and Predictive live, "pause te rest, keep it on demand"). Set
--    P2.11_focus_obs back to auto on the Workflows page to resume it.
--
-- Same text as supabase/migrations/20261231090000_labels_and_polls_leave.sql.
-- Re-runnable.
-- ===========================================================================
do $migration$
declare
  r record;
  v_refs text := '';
begin
  if (select count(*) from pg_attribute where attrelid = to_regclass('public.model_versions')
          and attname in ('version_id', 'kind', 'label', 'config', 'created_at') and not attisdropped) < 5 then
    raise notice 'labels leave: model_versions is not the live shape here; nothing to do';
    return;
  end if;
  for r in
    select distinct c.oid as rel, format('%I.%I', n.nspname, c.relname) as tbl, a.attname as col, a.attnum as num,
           c.relname
      from pg_attribute a
      join pg_class c on c.oid = a.attrelid and c.relkind in ('r', 'p')
      join pg_namespace n on n.oid = c.relnamespace
     where not a.attisdropped and a.attnum > 0
       and ((n.nspname = 'public' and a.atttypid = 'uuid'::regtype
             and a.attname in ('forecast_version', 'calibration_version', 'cost_version', 'model_version'))
            or exists (select 1 from pg_constraint k where k.contype = 'f' and k.conrelid = c.oid
                          and k.confrelid = 'public.model_versions'::regclass and a.attnum = any (k.conkey)))
     order by 2, 3
  loop
    if not exists (select 1 from pg_index i where i.indrelid = r.rel and i.indkey[0] = r.num
                      and i.indpred is null and i.indisvalid) then
      perform set_config('lock_timeout', '5s', true);
      execute format('create index if not exists %I on %s (%I)', left('idx_ver_' || r.relname || '_' || r.col, 63), r.tbl, r.col);
    end if;
    v_refs := v_refs || format(E'\n   and not exists (select 1 from %s x where x.%I = v.version_id)', r.tbl, r.col);
  end loop;

  execute $v$create or replace view public.v_prunable_model_labels with (security_invoker = true) as
select v.version_id, v.kind, v.label, v.created_at, to_jsonb(v)::text as record
  from public.model_versions v
 where v.kind = 'forecast' and coalesce(v.config, '{}'::jsonb) = '{}'::jsonb$v$ || v_refs;
  comment on view public.v_prunable_model_labels is
    'Forecast labels of model_versions that no price, trade or score names any more and whose config has left: the whole row as text. The caller cuts on created_at (7 days at least). What the archive exports (dataset model_labels) and prune_model_labels deletes. Service role only (sql/ad4_labels_and_polls_leave.sql).';
  revoke all on public.v_prunable_model_labels from public, anon, authenticated;
  grant select on public.v_prunable_model_labels to service_role;

  execute $f$
create or replace function public.prune_model_labels(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror copies model_versions by created_at the night after.
  v_unmirrored timestamptz := (date_trunc('day', now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days < 7 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 7: a label is read through the prices of the last days');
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
    lock table public.model_versions in share row exclusive mode;
  end if;
  select count(*), count(*) filter (where created_at >= v_unmirrored) into v_doomed, v_young
    from public.v_prunable_model_labels where created_at < v_before;
  if v_young > 0 then
    return jsonb_build_object('ok', false, 'error', 'rows have not reached the mirror', 'would_delete', v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  delete from public.model_versions t using public.v_prunable_model_labels p
   where p.created_at < v_before and t.version_id = p.version_id;
  get diagnostics v_gone = row_count;
  if v_gone <> v_doomed then
    raise exception 'prune_model_labels: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_model_labels(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_model_labels(integer, boolean, timestamptz, bigint) to service_role;
end $migration$;

do $migration$
begin
  if to_regclass('public.focus_obs_polls') is null then return; end if;
  execute $v$create or replace view public.v_prunable_focus_polls with (security_invoker = true) as
select p.request_id, p.source, to_json(p.stations)::text as stations, p.asked_at, p.answered_at, p.status_code,
       p.timed_out, p.error, p.n_reports, p.n_new, p.read_at, p.n_asked, p.books_error
  from public.focus_obs_polls p$v$;
  comment on view public.v_prunable_focus_polls is
    'The station-report study''s questions and how each was answered, for the archive (dataset focus_polls, cut on asked_at, 2 days at least). Service role only (sql/ad4_labels_and_polls_leave.sql).';
  revoke all on public.v_prunable_focus_polls from public, anon, authenticated;
  grant select on public.v_prunable_focus_polls to service_role;

  execute $f$
create or replace function public.prune_focus_polls(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror copies focus_obs_polls by asked_at the night after.
  v_unmirrored timestamptz := (date_trunc('day', now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days < 2 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 2: the day report reads one day');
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
    lock table public.focus_obs_polls in share row exclusive mode;
  end if;
  select count(*), count(*) filter (where asked_at >= v_unmirrored) into v_doomed, v_young
    from public.v_prunable_focus_polls where asked_at < v_before;
  if v_young > 0 then
    return jsonb_build_object('ok', false, 'error', 'rows have not reached the mirror', 'would_delete', v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  delete from public.focus_obs_polls t using public.v_prunable_focus_polls p
   where p.asked_at < v_before and t.request_id = p.request_id;
  get diagnostics v_gone = row_count;
  if v_gone <> v_doomed then
    raise exception 'prune_focus_polls: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_focus_polls(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_focus_polls(integer, boolean, timestamptz, bigint) to service_role;

  -- once: a later switch back to auto is not undone by running this file again
  if to_regclass('public.settings') is not null
     and not exists (select 1 from public.settings where key = 'workflow_schedules'
                        and value -> 'P2.11_focus_obs' ? 'paused_26_dec') then
    update public.settings
       set value = jsonb_set(value, '{P2.11_focus_obs}',
                             (value -> 'P2.11_focus_obs') || '{"mode": "manual", "paused_26_dec": true}'::jsonb)
     where key = 'workflow_schedules' and jsonb_typeof(value -> 'P2.11_focus_obs') = 'object';
  end if;
end $migration$;

do $migration$
begin
  if to_regclass('public.job_sla') is null then return; end if;
  insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
    ('archive_model_labels', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
    ('archive_focus_polls', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
  on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
    cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
end $migration$;
notify pgrst, 'reload schema';
