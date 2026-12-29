-- ===========================================================================
-- MARKET RULE TEXTS OLDER THAN 14 DAYS LEAVE THROUGH THE ARCHIVE (Hassan,
-- 29 Dec: "keep going until its under 477"). market_rule_receipts held 2,304
-- rule texts since 30 Oct (6.9 MiB, 29 Dec), one per market. The nightly
-- mirror already has each; the export writes them once more, reads the file
-- back, and only then are those rows removed.
--
-- ITS READERS, each kept whole by the view below:
--   original_side_source / _freeze_receipt: the rule a saved call was made
--     under, for a call still in prediction_checkpoints or
--     day_max_day_ahead_calls. A receipt whose market such a call reaches
--     stays, whatever its age (v_prunable_market_rules relies on it too).
--   temperature_rules: calls in temperature_calls, kept 7 days. The same.
--   tools/wxpredict/pre_day_hourly.py reads the mirror.
--
-- A receipt stays immutable: DELETE passes only inside the prune, which names
-- this table in arbdesk.archiving. Re-runnable; nothing without the table.
-- ===========================================================================
do $migration$
declare v text;
begin
  if to_regclass('public.market_rule_receipts') is null then
    raise notice 'market rule receipts: none here; nothing to do';
    return;
  end if;

  execute $f$
create or replace function arbdesk_private.market_rule_receipt_guard()
returns trigger language plpgsql set search_path='' as $fn$
begin
  if tg_op = 'DELETE' and current_setting('arbdesk.archiving', true) = 'market_rule_receipts' then
    return old;
  end if;
  raise exception 'market rule receipts are immutable';
end
$fn$
$f$;
  revoke all on function arbdesk_private.market_rule_receipt_guard() from public;
  drop trigger if exists market_rule_receipt_immutable on public.market_rule_receipts;
  create trigger market_rule_receipt_immutable before update or delete on public.market_rule_receipts
    for each row execute function arbdesk_private.market_rule_receipt_guard();

  v := $v$
create or replace view public.v_prunable_market_rule_receipts as
select r.receipt_id, r.market_id, r.event_slug, r.received_at, r.rules_text, r.source_url
  from public.market_rule_receipts r
 where true$v$;
  if to_regclass('public.prediction_checkpoints') is not null and to_regclass('public.bands') is not null then
    v := v || $v$
   and not exists(select 1 from public.prediction_checkpoints p
                    join public.bands b on b.band_id::text = p.top_band_id
                   where b.market_id = r.market_id)$v$;
  end if;
  if to_regclass('public.day_max_day_ahead_calls') is not null and to_regclass('public.bands') is not null then
    v := v || $v$
   and not exists(select 1 from public.day_max_day_ahead_calls d
                    join public.bands b on b.band_id::text = d.record->>'top_band_id'
                   where b.market_id = r.market_id)$v$;
  end if;
  if to_regclass('public.temperature_calls') is not null then
    v := v || $v$
   and not exists(select 1 from public.temperature_calls t where t.market_id = r.market_id)$v$;
  end if;
  execute v;
  comment on view public.v_prunable_market_rule_receipts is
    'Market rule receipts no saved call in the database reaches, for the archive (dataset market_rule_receipts; cut on received_at, 14 days at least). Service role only.';
  revoke all on public.v_prunable_market_rule_receipts from public, anon, authenticated;
  grant select on public.v_prunable_market_rule_receipts to service_role;

  execute $f$
create or replace function public.prune_market_rule_receipts(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before timestamptz;
  -- Tonight's mirror copies every row received since this instant.
  v_unmirrored timestamptz := (date_trunc('day', now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_gone bigint; v_young bigint;
begin
  if p_keep_days is null or p_keep_days < 14 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 14: recent calls read their market''s rules');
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
    lock table public.market_rule_receipts in share row exclusive mode;
  end if;
  select count(*), count(*) filter (where received_at >= v_unmirrored) into v_doomed, v_young
    from public.v_prunable_market_rule_receipts where received_at < v_before;
  if v_young > 0 then
    return jsonb_build_object('ok', false, 'error', 'rows not in the repo mirror yet - nothing deleted', 'not_yet_mirrored', v_young);
  end if;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  perform set_config('arbdesk.archiving', 'market_rule_receipts', true);
  delete from public.market_rule_receipts r using public.v_prunable_market_rule_receipts p
   where p.receipt_id = r.receipt_id and r.received_at < v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving', '', true);
  if v_gone <> v_doomed then
    raise exception 'prune_market_rule_receipts: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_market_rule_receipts(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_market_rule_receipts(integer, boolean, timestamptz, bigint) to service_role;

  alter table public.market_rule_receipts set (autovacuum_vacuum_scale_factor=0.02, autovacuum_vacuum_threshold=50);
  if (select reltoastrelid from pg_class where oid='public.market_rule_receipts'::regclass) <> 0 then
    alter table public.market_rule_receipts set (toast.autovacuum_vacuum_scale_factor=0.02, toast.autovacuum_vacuum_threshold=50);
  end if;

  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_market_rule_receipts', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
      cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
  end if;
end $migration$;
