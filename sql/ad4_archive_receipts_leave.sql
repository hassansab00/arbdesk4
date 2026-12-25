-- ===========================================================================
-- THE ARCHIVE'S OWN RECEIPTS AND THE PAUSED PAPER DESK'S VENUE DETAILS LEAVE
-- (Hassan, 25 Dec: "Yes move them, get it under 500 by 31 Dec").
--
-- 1. archived_payload_parts and archived_guarded_payload_parts hold one
--    receipt (keys, sha256s, length) per payload the archive took. 13.8 and
--    3.3 MiB on 25 Dec. The archived payload files carry the same sha256s
--    beside each part, and nothing reads these two tables but the counters in
--    payload_strip_receipt() and guarded_payload_receipt(). Each receipt now
--    leaves through the same verified archive once it is a whole UTC day old.
--    archived_more_payload_parts stays: scripts/checkpoint_history.py reads it.
-- 2. The newest 100 orders and activity rows of a desk kept result or payload
--    venue_metadata, context quotes and signal, because the desk page selects
--    whole rows. The page shows none of those keys (web/components/
--    PaperAutomation.tsx prints a plan's evidence only, and plans keep their
--    rule), so the two views no longer hold the newest 100 back. Every other
--    condition is unchanged: final, expired, not Day Max, 7 days at least.
--
-- Same text as supabase/migrations/20261231040000_archive_receipts_leave.sql.
-- Re-runnable.
-- ===========================================================================
do $migration$
begin
  if to_regclass('public.archived_payload_parts') is null
     or to_regclass('public.archived_guarded_payload_parts') is null then
    raise notice 'archive receipts: no receipt tables here; nothing to do';
    return;
  end if;

  execute $v$
create or replace view public.v_prunable_payload_receipts with (security_invoker=true) as
select encode(sha256(convert_to(jsonb_build_array(f.dataset, f.row_key, f.column_name,
                                                  extract(epoch from f.archived_at))::text, 'UTF8')), 'hex') as receipt_id,
       f.dataset, f.row_key, f.column_name, to_json(f.moved_keys)::text as moved_keys,
       f.full_sha256, f.moved_sha256, f.moved_bytes, f.archived_at
  from public.archived_payload_parts f
 where f.archived_at < (date_trunc('day', now() at time zone 'UTC') at time zone 'UTC')
$v$;
  comment on view public.v_prunable_payload_receipts is
    'Receipts of archived_payload_parts written before today''s UTC midnight, for the archive (cut on archived_at, 1 day at least). Service role only.';
  revoke all on public.v_prunable_payload_receipts from public, anon, authenticated;
  grant select on public.v_prunable_payload_receipts to service_role;

  execute $f$
create or replace function public.prune_payload_receipts(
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
  if p_keep_days is null or p_keep_days < 1 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 1');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok', false, 'error', 'p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok', false, 'error', 'p_expected_rows is required for a committed prune');
  end if;
  v_before := least(coalesce(p_before, now() - make_interval(days => p_keep_days)),
                    now() - make_interval(days => p_keep_days),
                    date_trunc('day', now() at time zone 'UTC') at time zone 'UTC');
  if not p_dry_run then
    perform set_config('lock_timeout', '2s', true);
    lock table public.archived_payload_parts in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.v_prunable_payload_receipts where archived_at < v_before;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  perform set_config('arbdesk.archiving', 'archived_payload_parts', true);
  delete from public.archived_payload_parts where archived_at < v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving', '', true);
  if v_gone <> v_doomed then
    raise exception 'prune_payload_receipts: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_payload_receipts(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_payload_receipts(integer, boolean, timestamptz, bigint) to service_role;
  alter table public.archived_payload_parts set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000);

  execute $v$
create or replace view public.v_prunable_guarded_payload_receipts with (security_invoker=true) as
select encode(sha256(convert_to(jsonb_build_array(f.dataset, f.row_key, f.column_name,
                                                  extract(epoch from f.archived_at))::text, 'UTF8')), 'hex') as receipt_id,
       f.dataset, f.row_key, f.column_name, to_json(f.moved_keys)::text as moved_keys,
       f.full_sha256, f.moved_sha256, f.moved_bytes, f.archived_at
  from public.archived_guarded_payload_parts f
 where f.archived_at < (date_trunc('day', now() at time zone 'UTC') at time zone 'UTC')
$v$;
  comment on view public.v_prunable_guarded_payload_receipts is
    'Receipts of archived_guarded_payload_parts written before today''s UTC midnight, for the archive (cut on archived_at, 1 day at least). Service role only.';
  revoke all on public.v_prunable_guarded_payload_receipts from public, anon, authenticated;
  grant select on public.v_prunable_guarded_payload_receipts to service_role;

  execute $f$
create or replace function public.prune_guarded_payload_receipts(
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
  if p_keep_days is null or p_keep_days < 1 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 1');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok', false, 'error', 'p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok', false, 'error', 'p_expected_rows is required for a committed prune');
  end if;
  v_before := least(coalesce(p_before, now() - make_interval(days => p_keep_days)),
                    now() - make_interval(days => p_keep_days),
                    date_trunc('day', now() at time zone 'UTC') at time zone 'UTC');
  if not p_dry_run then
    perform set_config('lock_timeout', '2s', true);
    lock table public.archived_guarded_payload_parts in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.v_prunable_guarded_payload_receipts where archived_at < v_before;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  perform set_config('arbdesk.archiving', 'archived_guarded_payload_parts', true);
  delete from public.archived_guarded_payload_parts where archived_at < v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving', '', true);
  if v_gone <> v_doomed then
    raise exception 'prune_guarded_payload_receipts: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_guarded_payload_receipts(integer, boolean, timestamptz, bigint) from public, anon, authenticated;
  grant execute on function public.prune_guarded_payload_receipts(integer, boolean, timestamptz, bigint) to service_role;
  alter table public.archived_guarded_payload_parts set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000);

  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_payload_receipts', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
      ('archive_guarded_payload_receipts', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
      cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
  end if;
end $migration$;

do $migration$
begin
  if to_regclass('public.v_prunable_paper_order_payloads') is null then return; end if;
  execute $view$create or replace view public.v_prunable_paper_order_payloads
with (security_invoker=true) as
select o.order_id,o.account_id,o.strategy_id,o.status,o.requested_at,o.expires_at,
       encode(sha256(convert_to(o.result::text,'UTF8')),'hex') as result_sha256,
       r.part::text as result_moved,
       encode(sha256(convert_to(r.part::text,'UTF8')),'hex') as result_moved_sha256,
       encode(sha256(convert_to(o.context::text,'UTF8')),'hex') as context_sha256,
       c.part::text as context_moved,
       encode(sha256(convert_to(c.part::text,'UTF8')),'hex') as context_moved_sha256
  from (select x.*
          from public.paper_orders x
         where x.requested_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')) o
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(o.result)='object' then o.result end) e
                       where e.key in ('venue_metadata')) r
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(o.context)='object' then o.context end) e
                       where e.key in ('quotes','signal')) c
 where o.status in ('filled','partial','rejected','expired','canceled')
   and o.strategy_id is distinct from 's14_day_max_prediction'
   and o.expires_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')
   and (r.part is not null or c.part is not null)$view$;
  comment on view public.v_prunable_paper_order_payloads is
    'Final paper orders (not Day Max) made and expired before today''s UTC midnight whose result holds venue_metadata or whose context holds quotes or signal: the moved parts as text with their sha256 and the sha256 of each whole column. The caller cuts on requested_at (7 days at least). Service role only (sql/ad4_archive_receipts_leave.sql).';
end $migration$;

do $migration$
begin
  if to_regclass('public.v_prunable_paper_activity_payloads') is null then return; end if;
  execute $view$create or replace view public.v_prunable_paper_activity_payloads
with (security_invoker=true) as
select a.event_id,a.account_id,a.order_id,a.event_type,a.occurred_at,
       encode(sha256(convert_to(a.payload::text,'UTF8')),'hex') as payload_sha256,
       m.part::text as payload_moved,
       encode(sha256(convert_to(m.part::text,'UTF8')),'hex') as payload_moved_sha256
  from (select x.*
          from public.paper_activity x
         where x.occurred_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')) a
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(a.payload)='object' then a.payload end) e
                       where e.key in ('venue_metadata')) m
 where m.part is not null$view$;
  comment on view public.v_prunable_paper_activity_payloads is
    'Paper activity rows made before today''s UTC midnight whose payload holds venue_metadata: the moved part as text with its sha256 and the sha256 of the whole payload. The caller cuts on occurred_at (7 days at least). Service role only (sql/ad4_archive_receipts_leave.sql).';
end $migration$;
