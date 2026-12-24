-- ===========================================================================
-- THE PAUSED RESEARCH PANELS' RECORDS LEAVE THROUGH THE ARCHIVE (Hassan,
-- 23 Dec: "Yes archive proceed"). The shared-weather and temperature panels
-- are off Predictive and their collectors are paused. Each call is exported
-- with its score in one row, verified in the private archive, and only then
-- removed with that score. Models and fits stay.
--
-- The evidence stays immutable: a DELETE is allowed only inside a prune that
-- names that exact table in arbdesk.archiving. Seven days are kept, so that a
-- resumed experiment's calls are scored before they can leave.
--
-- Same text as supabase/migrations/20261231000000_research_records_leave.sql.
-- Re-runnable.
-- ===========================================================================
do $migration$
begin
  if to_regclass('public.temperature_calls') is null
     or to_regclass('public.shared_weather_calls') is null then
    raise notice 'research records archive: no research tables here; nothing to do';
    return;
  end if;

  execute $f$
create or replace function arbdesk_private.temperature_immutable()
returns trigger language plpgsql set search_path='' as $fn$
begin
  if tg_op = 'DELETE' and tg_table_name in ('temperature_calls', 'temperature_scores')
     and current_setting('arbdesk.archiving', true) = tg_table_name then
    return old;
  end if;
  raise exception 'temperature evidence is immutable';
end
$fn$
$f$;

  execute $v$
create or replace view public.v_prunable_temperature_calls as
select c.call_id,
       c.model_sha256,
       c.city_key,
       c.target_date,
       c.market_id,
       c.checkpoint,
       c.decided_at,
       c.frozen_at,
       c.record,
       c.prediction,
       c.comparisons,
       (select to_jsonb(s) from public.temperature_scores s where s.call_id = c.call_id) as score
  from public.temperature_calls c
$v$;
  comment on view public.v_prunable_temperature_calls is
    'Each temperature call with its score, for the archive (cut on frozen_at, 7 days at least). Service role only.';
  revoke all on public.v_prunable_temperature_calls from public, anon, authenticated;
  grant select on public.v_prunable_temperature_calls to service_role;

  execute $f$
create or replace function public.prune_temperature_calls(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before timestamptz;
  v_doomed bigint; v_gone bigint; v_scores bigint;
begin
  if p_keep_days is null or p_keep_days < 7 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 7: a call is scored after its date settles');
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
    lock table public.temperature_calls, public.temperature_scores in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.temperature_calls where frozen_at < v_before;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  -- A score written since the export is not in the file: keep everything.
  if exists (select 1 from public.temperature_scores s join public.temperature_calls c using (call_id)
              where c.frozen_at < v_before and s.scored_at > now() - interval '1 day') then
    return jsonb_build_object('ok', false, 'error', 'a doomed call was scored in the last day; export again');
  end if;
  perform set_config('arbdesk.archiving', 'temperature_scores', true);
  delete from public.temperature_scores s using public.temperature_calls c
   where c.call_id = s.call_id and c.frozen_at < v_before;
  get diagnostics v_scores = row_count;
  perform set_config('arbdesk.archiving', 'temperature_calls', true);
  delete from public.temperature_calls where frozen_at < v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving', '', true);
  if v_gone <> v_doomed then
    raise exception 'prune_temperature_calls: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'scores_deleted', v_scores, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_temperature_calls(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_temperature_calls(integer, boolean, timestamptz, bigint) to service_role;

  execute $f$
create or replace function arbdesk_private.shared_weather_immutable()
returns trigger language plpgsql set search_path='' as $fn$
begin
  if tg_op = 'DELETE' and tg_table_name in ('shared_weather_calls', 'shared_weather_scores')
     and current_setting('arbdesk.archiving', true) = tg_table_name then
    return old;
  end if;
  raise exception 'shared weather original evidence is immutable';
end
$fn$
$f$;

  execute $v$
create or replace view public.v_prunable_shared_weather_calls as
select c.call_id,
       c.model_sha256,
       c.city_key,
       c.target_date,
       c.checkpoint,
       c.source_checkpoint_id,
       c.decided_at,
       c.frozen_at,
       c.probs,
       c.incumbent,
       c.market,
       c.top_band_id,
       c.incumbent_top,
       c.context,
       (select to_jsonb(s) from public.shared_weather_scores s where s.call_id = c.call_id) as score
  from public.shared_weather_calls c
$v$;
  comment on view public.v_prunable_shared_weather_calls is
    'Each shared weather call with its score, for the archive (cut on frozen_at, 7 days at least). Service role only.';
  revoke all on public.v_prunable_shared_weather_calls from public, anon, authenticated;
  grant select on public.v_prunable_shared_weather_calls to service_role;

  execute $f$
create or replace function public.prune_shared_weather_calls(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before timestamptz;
  v_doomed bigint; v_gone bigint; v_scores bigint;
begin
  if p_keep_days is null or p_keep_days < 7 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 7: a call is scored after its date settles');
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
    lock table public.shared_weather_calls, public.shared_weather_scores in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.shared_weather_calls where frozen_at < v_before;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  -- A score written since the export is not in the file: keep everything.
  if exists (select 1 from public.shared_weather_scores s join public.shared_weather_calls c using (call_id)
              where c.frozen_at < v_before and s.scored_at > now() - interval '1 day') then
    return jsonb_build_object('ok', false, 'error', 'a doomed call was scored in the last day; export again');
  end if;
  perform set_config('arbdesk.archiving', 'shared_weather_scores', true);
  delete from public.shared_weather_scores s using public.shared_weather_calls c
   where c.call_id = s.call_id and c.frozen_at < v_before;
  get diagnostics v_scores = row_count;
  perform set_config('arbdesk.archiving', 'shared_weather_calls', true);
  delete from public.shared_weather_calls where frozen_at < v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving', '', true);
  if v_gone <> v_doomed then
    raise exception 'prune_shared_weather_calls: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'scores_deleted', v_scores, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_shared_weather_calls(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_shared_weather_calls(integer, boolean, timestamptz, bigint) to service_role;

  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_temperature_calls', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
      ('archive_shared_weather_calls', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
      cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
  end if;
end $migration$;
