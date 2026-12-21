-- THE BULKY JSON OF OLD ROWS IN THREE APPEND-ONLY TABLES LEAVES THROUGH THE
-- VERIFIED ARCHIVE; EVERY ROW STAYS (26 Dec; Hassan, 15 Dec: "Supabase keeps
-- recent data only, full history in the private archive, the platform reads
-- history from the archive"; 18 Dec: all history out of Supabase before 28 Dec;
-- 21 Dec, about the paper desk activity rows' bulky detail: "Yes, move it too",
-- knowing it means those rows are no longer locked against every change).
--
-- On the 21 Dec storage receipt paper_activity took 10.3 MiB,
-- paper_resolution_evidence 23.8 MiB and s10_day1_inputs 5.5 MiB (each table
-- with its indexes). What this frees is NOT MEASURED; guarded_payload_receipt()
-- below reads what the moved parts take, and the migration logs it once.
--
-- THE GUARD. All three tables carry arbdesk_private.immutable_record(), which
-- refused every UPDATE (sql/ad4_70_archive_exemption.sql). Its one exemption
-- was a DELETE from an archive that names the table in the transaction-local
-- setting arbdesk.archiving. These rows cannot go whole (below), so this adds a
-- second exemption, as narrow as the first and restated here byte for byte as
-- in ad4_70:
--
--   * an UPDATE, row by row, only while the transaction-local setting
--     arbdesk.stripping names that exact table (tg_table_name), which only
--     the three prunes in this file set, around their own update and after
--     every refusal;
--   * every column that is not jsonb exactly as it was (to_jsonb of the row
--     minus its jsonb columns, compared as text, so even 1.0 -> 1.00 is
--     refused);
--   * every jsonb column of the same jsonb_typeof, contained in the old value
--     (old @> new), and, when it is an object, only top-level keys removed:
--     every key it keeps holds exactly the text it held. A non-object jsonb
--     value must not change at all. Containment alone is wider than "removed":
--     '[1]' @> '[1,1]' and '{"a":[1,2]}' @> '{"a":[2,1]}' are both true in
--     Postgres, so it would let a strip duplicate or reorder array elements.
--
-- Anything else still raises 'Append-only record; write a linked correction
-- instead': an UPDATE outside a prune, an UPDATE that adds a key, changes a
-- value or a non-jsonb column, an UPDATE of a table the setting does not name,
-- a DELETE outside the archive, a TRUNCATE. The function is shared by every
-- append-only table (about a hundred triggers), so the exemption reaches any
-- table only when a transaction names it in arbdesk.stripping; the service
-- role holds SELECT and INSERT only on these three tables, and the prunes are
-- SECURITY DEFINER with EXECUTE for the service role alone.
--
-- THE RECORD. archived_guarded_payload_parts keeps, per row and column, what
-- moved: the keys (null when the whole column was replaced by '{}'), the
-- sha256 (UTF-8 text) of the whole column as it was and of the moved part,
-- and the part's length, written in the same statement as the update. The
-- archive file holds each moved part as Postgres's own text with its sha256
-- and the whole column's sha256. The column is restored exactly by
--   column || part::jsonb
-- (a key strip: the keys are top-level and gone from the column; a whole
-- column: '{}' || part is the part, which is the column's own text), and each
-- prune checks that, by sha256, for every row it changed before it commits.
--
-- ---------------------------------------------------------------------------
-- 1. paper_activity_payloads: paper_activity.payload minus 'venue_metadata'
-- ---------------------------------------------------------------------------
-- complete_paper_order writes the fill's result as the execution_completed
-- row's payload (supabase/migrations/20260912083705:364-365), and the worker
-- puts the venue's market record into that result as venue_metadata
-- (scripts/paper_worker.py:135): the same record as the order's own result,
-- which ad4_paper_ledger_history.sql already archives. Offered: a row made
-- before today's UTC midnight with 100 or more rows of its desk (account_id)
-- made after it (by event_id, the order the desk page reads) before that
-- midnight, so it is in no desk's newest 100 now or later (rows are only
-- added and event_id only grows); the caller cuts on occurred_at, 7 days at
-- least. Every row stays: the desk's record is never deleted
-- (tests/test_nothing_can_delete_a_desks_record.py) and the integrity view
-- sums every row's cash_delta.
--
-- WHO READS paper_activity.payload, read one by one (grep of sql/,
-- supabase/, scripts/, web/, tools/ and n8n/ for paper_activity and for
-- venue_metadata):
--   sql/ad4_81_paper_desk_integrity.sql:97-98     sum(cash_delta): kept.
--   sql/ad4_81_paper_desk_integrity.sql:113-125,  payload realized_pnl,
--     141-155                                     basis_written_off and
--                                                 positions_cleared of
--                                                 trades_archived and
--                                                 account_reset rows, which
--                                                 hold no venue_metadata.
--   sql/ad4_33_control.sql:236-249 and           payload by_strategy, trades
--     supabase/migrations/20261009110100:86-100   and realized_pnl of
--                                                 trades_archived rows: kept.
--   supabase/migrations/20260924120000:51        count(*) only.
--   web/app/api/paper-desk/route.ts:204,         select * of a desk's newest
--     supabase/functions/paper-desk/index.ts:77   100 by event_id: never
--                                                 offered.
--   sql/ad4_paper_ledger_history.sql:197-201     the receipt's text bytes of
--                                                 venue_metadata: a size
--                                                 reading, lower afterwards.
--   scripts/mirror_to_repo.py:251 (a whole        copies of the current rows:
--     snapshot each night), tools/retire_desks.py  the earlier snapshots hold
--     :52-60                                       the key, later ones do not,
--                                                  and the archive's files
--                                                  hold it.
--   venue_metadata is read nowhere: its only other mentions are writers
--   (scripts/paper_worker.py:135; scripts/paper_plans.py:471 writes a plan's
--   quotes) and the paper ledger archive (sql/ad4_paper_ledger_history.sql).
-- The mirror snapshots paper_activity whole every night and has no `through`,
-- so the prune refuses a row made since yesterday's UTC midnight (never one
-- a 7-day cutoff offers) instead of the archive's `mirror_first`.
--
-- ---------------------------------------------------------------------------
-- 2. resolution_payloads: paper_resolution_evidence.gamma and clob -> '{}'
-- ---------------------------------------------------------------------------
-- The venue's two answers a proof carries (jsonb NOT NULL, no check
-- constraint: supabase/migrations/20260912083740:84-94). The `resolution`
-- dataset (sql/ad4_74_prune_resolution_evidence.sql:72-96) archives and
-- deletes every proof NO settlement cites; this one takes only the proofs it
-- keeps: a proof a paper_position_settlements row cites (its foreign key, so
-- the row cannot go), captured before the cutoff (1 day at least), both
-- columns objects, and no position on its band (same condition_id, token_yes
-- and token_no) holding shares and no queued or working order on it. Both
-- columns become '{}'; source_urls, the identity and the winner stay.
--
-- WHO READS gamma AND clob:
--   settle_paper_inventory (newest definition       proof.gamma and proof.clob
--     supabase/migrations/20261204100548:13-55)     of the proof it is given,
--                                                   before paying the band's
--                                                   positions with shares > 0.
--   scripts/paper_settlement.py:236-245, 289-299    calls it with the newest
--                                                   stored proof of a band it
--                                                   holds (paper_positions
--                                                   shares > 0) and raises if
--                                                   verify() fails on it; and
--     :338-344                                      with a fresh proof it just
--                                                   wrote.
--   A cited proof's settlement set its position to 0 shares (20261204100548:
--   40-47). A proof is offered only while no position on its band holds
--   shares and no live order could still open one (a fill after expires_at
--   is refused, 20260912083705:324), so the sweep never reads an offered
--   proof's payload. Unverified: a position opened on a band after its
--   proof was stripped (a new order on a market resolved a day before) would
--   make the sweep raise on the stripped proof (paper_settlement.py:297-298)
--   instead of capturing a new one; nothing in the code opens one, and the
--   failure would show as 'attention' in its job log.
--   v_venue_band_resolution (20260913100000:87-110)  identity and winner only;
--                                                    anon and authenticated
--                                                    may read only those
--                                                    columns (:65-66).
--   record_original_side_settlement                  reads its own p_evidence,
--     (20261204100548:72)                            not this table.
--   web/lib/proprietaryExport.ts:55                  the operator's export of
--                                                    the table as it stands,
--                                                    as after the deletes.
-- The table is not mirrored (scripts/mirror_to_repo.py, NOT_MIRRORED), so the
-- archive's file is the only copy of a stripped payload: it carries each
-- column's whole text and sha256, the prune refuses unless the archive's
-- exact count matches, and each recorded part's sha256 must equal the
-- column's as it was.
--
-- ---------------------------------------------------------------------------
-- 3. s10_inputs_payloads: s10_day1_inputs.hourly and models -> '{}'
-- ---------------------------------------------------------------------------
-- hourly is jsonb NOT NULL with check jsonb_typeof(hourly) = 'object', models
-- jsonb (supabase/migrations/20260927090000:23-32). Offered: a row whose
-- local_date is before the UTC date two days ago and before the cutoff (2
-- days at least); a row fetched since yesterday's UTC midnight is refused (the
-- mirror appends the table by fetched_at, scripts/mirror_to_repo.py:115, up to
-- the last UTC midnight, and the archive checks the mirror first).
-- models_spread_c, source and the key stay. Readers: scripts/s10_shadow.py
-- :280-284 (each city's local today) and :363-368 (the dates of the tick's due
-- checkpoints, all on the target day itself within 75 minutes of now:
-- scripts/tick.py:46, 52, 120-152), so the oldest date read is a city's local
-- yesterday, never before the UTC date two days ago. tools/fit_remaining_day.py
-- reads the mirror. Its trigger is s10_day1_inputs_immutable
-- (20260927090000:71-85) and the service role has SELECT and INSERT only, so
-- the prune is SECURITY DEFINER.
--
-- Left out: nothing of these three tables is deleted, so request_reclaim is
-- not asked (the archive's TABLES entries say reclaim False); routine
-- autovacuum is tuned below, and the space comes back when the table
-- rewrites rewrite these tables.
--
-- Idempotent and re-runnable. Deletes no row.

-- ---------------------------------------------------------------------------
-- 0. The append-only guard, with the strip exemption (as in ad4_70)
-- ---------------------------------------------------------------------------
create or replace function arbdesk_private.immutable_record()
returns trigger
language plpgsql
set search_path to ''
as $fn$
declare
  v_old  jsonb;
  v_new  jsonb;
  v_json text[];
  v_col  text;
begin
  -- THE FIRST EXEMPTION, and it is a move rather than an edit: an archive that
  -- has already exported these rows and counted them back. The header of
  -- sql/ad4_70_archive_exemption.sql says why this is four separate
  -- narrowings rather than a flag.
  if tg_op = 'DELETE'
     and current_setting('arbdesk.archiving', true) = tg_table_name then
    return old;
  end if;

  -- THE SECOND (26 Dec), a move too: a prune that has exported a row's bulky
  -- jsonb with its sha256 takes it out of the row and keeps the row. Only
  -- while arbdesk.stripping names this table, only an UPDATE, and only one
  -- that removes jsonb content: every other column exactly as it was, every
  -- jsonb column of the same type, contained in the old value, and when an
  -- object, only top-level keys removed (sql/ad4_guarded_payload_strips.sql).
  if tg_op = 'UPDATE' and tg_level = 'ROW'
     and current_setting('arbdesk.stripping', true) = tg_table_name then
    select coalesce(array_agg(a.attname::text order by a.attnum), '{}'::text[])
      into v_json
      from pg_catalog.pg_attribute a
     where a.attrelid = tg_relid
       and a.attnum > 0
       and not a.attisdropped
       and a.atttypid = 'pg_catalog.jsonb'::pg_catalog.regtype;
    v_old := pg_catalog.to_jsonb(old);
    v_new := pg_catalog.to_jsonb(new);
    if (v_old - v_json)::text is distinct from (v_new - v_json)::text then
      raise exception 'Append-only record; write a linked correction instead'
        using detail = 'a strip may change only jsonb columns';
    end if;
    foreach v_col in array v_json loop
      if pg_catalog.jsonb_typeof(v_old -> v_col) is distinct from pg_catalog.jsonb_typeof(v_new -> v_col)
         or not ((v_old -> v_col) @> (v_new -> v_col))
         or (case when pg_catalog.jsonb_typeof(v_old -> v_col) = 'object'
                  then exists (select 1 from pg_catalog.jsonb_each(v_new -> v_col) e
                                where ((v_old -> v_col) -> e.key)::text is distinct from e.value::text)
                  else (v_old -> v_col)::text is distinct from (v_new -> v_col)::text end) then
        raise exception 'Append-only record; write a linked correction instead'
          using detail = pg_catalog.format('a strip may only remove top-level keys of %s', v_col);
      end if;
    end loop;
    return new;
  end if;

  raise exception 'Append-only record; write a linked correction instead';
end
$fn$;

comment on function arbdesk_private.immutable_record() is
  'Refuses every UPDATE, DELETE and TRUNCATE on the append-only evidence tables, with two exemptions: a DELETE from an archive that has named this exact table in the transaction-local arbdesk.archiving setting, after the rows are verified in the repository; and an UPDATE that only removes jsonb content (every other column unchanged, every jsonb column the same type, contained in the old value and, when an object, only top-level keys removed) while the transaction-local arbdesk.stripping setting names this exact table, which only the prunes in sql/ad4_guarded_payload_strips.sql set, after the parts are verified in the repository.';

-- ---------------------------------------------------------------------------
-- 1. What left: per row and column, the keys, both sha256s and the length
-- ---------------------------------------------------------------------------
create table if not exists public.archived_guarded_payload_parts (
  dataset        text        not null check (dataset in ('paper_activity_payloads','resolution_payloads','s10_inputs_payloads')),
  row_key        text        not null check (row_key <> ''),
  column_name    text        not null check (column_name in ('payload','gamma','clob','hourly','models')),
  moved_keys     text[]               check (moved_keys is null or cardinality(moved_keys) > 0),
  full_sha256    text        not null check (full_sha256 ~ '^[0-9a-f]{64}$'),
  moved_sha256   text        not null check (moved_sha256 ~ '^[0-9a-f]{64}$'),
  moved_bytes    integer     not null check (moved_bytes > 0),
  archived_at    timestamptz not null default clock_timestamp(),
  primary key (dataset, row_key, column_name),
  -- a whole column moved: the part is the column's own text
  constraint archived_guarded_payload_parts_whole check (moved_keys is not null or moved_sha256 = full_sha256)
);
comment on table public.archived_guarded_payload_parts is
  'For every paper_activity, paper_resolution_evidence or s10_day1_inputs jsonb column whose bulky content left through the verified archive (datasets paper_activity_payloads, resolution_payloads, s10_inputs_payloads): the row (event_id, proof_id, or the jsonb array text of city_key and local_date), the keys moved (null when the whole column was replaced by ''{}''), the sha256 (UTF-8 text) of the whole column as it was and of the moved part, and the part''s length. The column is restored exactly as column || part::jsonb. Written only by the three prunes, in the same statement as the update. Append-only; never pruned. Service role reads only (sql/ad4_guarded_payload_strips.sql).';

drop trigger if exists archived_guarded_payload_parts_immutable on public.archived_guarded_payload_parts;
create trigger archived_guarded_payload_parts_immutable before update or delete on public.archived_guarded_payload_parts
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists archived_guarded_payload_parts_no_truncate on public.archived_guarded_payload_parts;
create trigger archived_guarded_payload_parts_no_truncate before truncate on public.archived_guarded_payload_parts
  for each statement execute function arbdesk_private.immutable_record();
alter table public.archived_guarded_payload_parts enable row level security;
revoke all on public.archived_guarded_payload_parts from public, anon, authenticated, service_role;
grant select on public.archived_guarded_payload_parts to service_role;

-- ---------------------------------------------------------------------------
-- 2. What the three tables hold, read when called (logged once below)
-- ---------------------------------------------------------------------------
create or replace function public.guarded_payload_receipt()
returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  out jsonb := jsonb_build_object('read_at',clock_timestamp());
  t text; rel regclass;
begin
  foreach t in array array['paper_activity','paper_resolution_evidence','s10_day1_inputs'] loop
    rel := to_regclass('public.'||t);
    if rel is null then continue; end if;
    out := out || jsonb_build_object(t,jsonb_build_object(
      'total_bytes',pg_total_relation_size(rel),
      'heap_bytes',pg_relation_size(rel),
      'toast_bytes',coalesce((select pg_total_relation_size(c.reltoastrelid) from pg_class c
                               where c.oid=rel and c.reltoastrelid<>0),0),
      'index_bytes',pg_indexes_size(rel),
      'live_rows',(select n_live_tup from pg_stat_user_tables where relid=rel),
      'dead_rows',(select n_dead_tup from pg_stat_user_tables where relid=rel)));
  end loop;
  if to_regclass('public.v_prunable_paper_activity_payloads') is not null then
    out := out || jsonb_build_object('archivable_activity_7_days',(select jsonb_build_object(
      'rows',count(*),'text_bytes',coalesce(sum(octet_length(payload_moved)),0))
      from public.v_prunable_paper_activity_payloads where occurred_at<now()-interval '7 days'));
  end if;
  if to_regclass('public.v_prunable_resolution_payloads') is not null then
    out := out || jsonb_build_object('archivable_proofs_1_day',(select jsonb_build_object(
      'rows',count(*),
      'text_bytes',coalesce(sum(coalesce(octet_length(gamma_moved),0)+coalesce(octet_length(clob_moved),0)),0))
      from public.v_prunable_resolution_payloads where captured_at<now()-interval '1 day'));
  end if;
  if to_regclass('public.v_prunable_s10_inputs_payloads') is not null then
    out := out || jsonb_build_object('archivable_s10_inputs_2_days',(select jsonb_build_object(
      'rows',count(*),
      'text_bytes',coalesce(sum(coalesce(octet_length(hourly_moved),0)+coalesce(octet_length(models_moved),0)),0))
      from public.v_prunable_s10_inputs_payloads));
  end if;
  out := out || jsonb_build_object('parts_archived',(select count(*) from public.archived_guarded_payload_parts));
  return out;
end $fn$;
comment on function public.guarded_payload_receipt() is
  'Read-only: what paper_activity, paper_resolution_evidence and s10_day1_inputs hold (heap, toast, indexes, live and dead rows), what the archive may take from each at its floor (rows and the moved parts'' text bytes) and how many parts it has taken. Changes nothing (sql/ad4_guarded_payload_strips.sql).';
revoke all on function public.guarded_payload_receipt() from public,anon,authenticated;
grant execute on function public.guarded_payload_receipt() to service_role;

-- ---------------------------------------------------------------------------
-- 3. The prunes: strip only what the archive holds, and prove it comes back
-- ---------------------------------------------------------------------------
-- They read the views of section 4 when called; each refuses while its view
-- is not installed.
create or replace function public.prune_paper_activity_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror snapshots paper_activity every night; a row made since the
  -- start of yesterday (UTC) may not be in a snapshot yet.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: a desk''s activity is settled and its page reads the newest 100');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('paper_activity_payloads','paper_activity')) then
    return jsonb_build_object('ok',false,'error','a signed paper_activity dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_paper_activity_payloads') is null then
    return jsonb_build_object('ok',false,'error','paper_activity is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.paper_activity in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where occurred_at >= v_unmirrored)
    into v_doomed,v_young
    from public.v_prunable_paper_activity_payloads where occurred_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- Claimed here, after every refusal, and given straight back. One
  -- statement: record each part, strip the same key from the same rows, and
  -- check from the updated rows that payload || part is the payload as it
  -- was, by sha256.
  perform set_config('arbdesk.stripping','paper_activity',true);
  with v as materialized (
    select v.*,(select array_agg(k order by k) from jsonb_object_keys(v.payload_moved::jsonb) k) as keys
      from public.v_prunable_paper_activity_payloads v where occurred_at<v_before
  ), ins as (
    insert into public.archived_guarded_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'paper_activity_payloads',event_id::text,'payload',keys,payload_sha256,payload_moved_sha256,
           octet_length(convert_to(payload_moved,'UTF8'))
      from v
    returning row_key
  ), upd as (
    update public.paper_activity a
       set payload = a.payload - v.keys
      from v
     where a.event_id=v.event_id
    returning a.event_id,a.payload
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from v join upd u on u.event_id=v.event_id
           where encode(sha256(convert_to((u.payload || v.payload_moved::jsonb)::text,'UTF8')),'hex')
                   is distinct from v.payload_sha256
              or encode(sha256(convert_to(v.payload_moved,'UTF8')),'hex') is distinct from v.payload_moved_sha256
              or u.payload ?| v.keys)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.stripping','',true);
  if v_stripped<>v_doomed or v_recorded<>v_doomed or v_bad<>0 then
    raise exception 'prune_paper_activity_payloads: counted %, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped key; every activity row stays and archived_guarded_payload_parts keeps each part''s keys, sha256 and length');
end $fn$;
comment on function public.prune_paper_activity_payloads(integer,boolean,timestamptz,bigint) is
  'Strips payload->venue_metadata from the paper activity rows v_prunable_paper_activity_payloads offers made before the cutoff, once the archive (dataset paper_activity_payloads) holds them: 7-day floor, explicit dry run, the archive''s exact count for a commit, no signed paper_activity dataset, no row made since yesterday''s UTC midnight, a two-second lock limit and a lock, the transaction-local arbdesk.stripping exemption claimed only around its own update, each part''s keys, sha256 and length recorded in the same statement, and a rollback unless every changed payload || its part hashes to the payload as it was. Deletes no row (sql/ad4_guarded_payload_strips.sql).';
revoke all on function public.prune_paper_activity_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_paper_activity_payloads(integer,boolean,timestamptz,bigint) to service_role;

create or replace function public.prune_resolution_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_doomed bigint; v_parts bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<1 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 1: a proof captured this morning is still being settled against');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('resolution_payloads','resolution','paper_resolution_evidence')) then
    return jsonb_build_object('ok',false,'error','a signed paper_resolution_evidence dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_resolution_payloads') is null then
    return jsonb_build_object('ok',false,'error','paper_resolution_evidence is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.paper_resolution_evidence in share row exclusive mode;
  end if;
  select count(*),count(gamma_moved)+count(clob_moved)
    into v_doomed,v_parts
    from public.v_prunable_resolution_payloads where captured_at<v_before;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- The archive's file is the only copy (the table is not mirrored): each
  -- part is the column's whole text, so its sha256 must be the column's, and
  -- '{}' || part must hash to it too.
  perform set_config('arbdesk.stripping','paper_resolution_evidence',true);
  with v as materialized (
    select * from public.v_prunable_resolution_payloads where captured_at<v_before
  ), parts as materialized (
    select v.proof_id,x.col,x.full_sha256,x.moved
      from v cross join lateral (values
        ('gamma',v.gamma_sha256,v.gamma_moved),
        ('clob',v.clob_sha256,v.clob_moved)) x(col,full_sha256,moved)
     where x.moved is not null
  ), ins as (
    insert into public.archived_guarded_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'resolution_payloads',proof_id,col,null,full_sha256,encode(sha256(convert_to(moved,'UTF8')),'hex'),
           octet_length(convert_to(moved,'UTF8'))
      from parts
    returning row_key
  ), upd as (
    update public.paper_resolution_evidence e
       set gamma = case when v.gamma_moved is null then e.gamma else '{}'::jsonb end,
           clob = case when v.clob_moved is null then e.clob else '{}'::jsonb end
      from v
     where e.proof_id=v.proof_id
    returning e.proof_id,e.gamma,e.clob
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from parts p join upd u on u.proof_id=p.proof_id
           where (case p.col when 'gamma' then u.gamma else u.clob end) <> '{}'::jsonb
              or encode(sha256(convert_to(((case p.col when 'gamma' then u.gamma else u.clob end)
                         || p.moved::jsonb)::text,'UTF8')),'hex') is distinct from p.full_sha256
              or encode(sha256(convert_to(p.moved,'UTF8')),'hex') is distinct from p.full_sha256)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.stripping','',true);
  if v_stripped<>v_doomed or v_recorded<>v_parts or v_bad<>0 then
    raise exception 'prune_resolution_payloads: counted % proofs and % parts, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_parts,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every emptied column; every proof row stays with its identity, winner and source_urls, and archived_guarded_payload_parts keeps each column''s sha256 and length');
end $fn$;
comment on function public.prune_resolution_payloads(integer,boolean,timestamptz,bigint) is
  'Replaces gamma and clob with ''{}'' on the cited proofs v_prunable_resolution_payloads offers captured before the cutoff, once the archive (dataset resolution_payloads) holds their text: 1-day floor, explicit dry run, the archive''s exact count for a commit, no signed paper_resolution_evidence dataset, a two-second lock limit and a lock, the transaction-local arbdesk.stripping exemption claimed only around its own update, each column''s sha256 and length recorded in the same statement, and a rollback unless every moved part hashes to the column as it was. Deletes no row (sql/ad4_guarded_payload_strips.sql).';
revoke all on function public.prune_resolution_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_resolution_payloads(integer,boolean,timestamptz,bigint) to service_role;

create or replace function public.prune_s10_inputs_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_today date := (now() at time zone 'UTC')::date;
  v_before date;
  -- The mirror appends the table by fetched_at up to the last UTC midnight; a
  -- row fetched since the start of yesterday (UTC) may not be in it yet.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint; v_parts bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<2 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 2: the tick reads a city''s local today and yesterday');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('s10_inputs_payloads','s10_day1_inputs')) then
    return jsonb_build_object('ok',false,'error','a signed s10_day1_inputs dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_s10_inputs_payloads') is null then
    return jsonb_build_object('ok',false,'error','s10_day1_inputs is not installed here');
  end if;
  v_before := least(coalesce(p_before,v_today-p_keep_days),v_today-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.s10_day1_inputs in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where fetched_at >= v_unmirrored),count(hourly_moved)+count(models_moved)
    into v_doomed,v_young,v_parts
    from public.v_prunable_s10_inputs_payloads where local_date<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  perform set_config('arbdesk.stripping','s10_day1_inputs',true);
  with v as materialized (
    select * from public.v_prunable_s10_inputs_payloads where local_date<v_before
  ), parts as materialized (
    select v.city_key,v.local_date,v.input_key,x.col,x.full_sha256,x.moved
      from v cross join lateral (values
        ('hourly',v.hourly_sha256,v.hourly_moved),
        ('models',v.models_sha256,v.models_moved)) x(col,full_sha256,moved)
     where x.moved is not null
  ), ins as (
    insert into public.archived_guarded_payload_parts
      (dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 's10_inputs_payloads',input_key,col,null,full_sha256,encode(sha256(convert_to(moved,'UTF8')),'hex'),
           octet_length(convert_to(moved,'UTF8'))
      from parts
    returning row_key
  ), upd as (
    update public.s10_day1_inputs i
       set hourly = case when v.hourly_moved is null then i.hourly else '{}'::jsonb end,
           models = case when v.models_moved is null then i.models else '{}'::jsonb end
      from v
     where i.city_key=v.city_key and i.local_date=v.local_date
    returning i.city_key,i.local_date,i.hourly,i.models
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from parts p join upd u on u.city_key=p.city_key and u.local_date=p.local_date
           where (case p.col when 'hourly' then u.hourly else u.models end) <> '{}'::jsonb
              or encode(sha256(convert_to(((case p.col when 'hourly' then u.hourly else u.models end)
                         || p.moved::jsonb)::text,'UTF8')),'hex') is distinct from p.full_sha256
              or encode(sha256(convert_to(p.moved,'UTF8')),'hex') is distinct from p.full_sha256)
    into v_recorded,v_stripped,v_bad;
  perform set_config('arbdesk.stripping','',true);
  if v_stripped<>v_doomed or v_recorded<>v_parts or v_bad<>0 then
    raise exception 'prune_s10_inputs_payloads: counted % rows and % parts, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_parts,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every emptied column; every input row stays with its key, models_spread_c and source, and archived_guarded_payload_parts keeps each column''s sha256 and length');
end $fn$;
comment on function public.prune_s10_inputs_payloads(integer,boolean,date,bigint) is
  'Replaces hourly and models with ''{}'' on the S10 day-before inputs v_prunable_s10_inputs_payloads offers dated before the cutoff, once the archive (dataset s10_inputs_payloads) holds their text: 2-day floor, explicit dry run, the archive''s exact count for a commit, no signed s10_day1_inputs dataset, no row fetched since yesterday''s UTC midnight, a two-second lock limit and a lock, the transaction-local arbdesk.stripping exemption claimed only around its own update, each column''s sha256 and length recorded in the same statement, and a rollback unless every moved part hashes to the column as it was. Deletes no row (sql/ad4_guarded_payload_strips.sql).';
revoke all on function public.prune_s10_inputs_payloads(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_s10_inputs_payloads(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 4. What the archive exports and the prunes strip
-- ---------------------------------------------------------------------------
-- A part is Postgres's own text of what moves (null when nothing does), with
-- its sha256, beside the sha256 of the whole column.
do $migration$
begin
  if to_regclass('public.paper_activity') is null then return; end if;
  execute $view$create or replace view public.v_prunable_paper_activity_payloads
with (security_invoker=true) as
select a.event_id,a.account_id,a.order_id,a.event_type,a.occurred_at,
       encode(sha256(convert_to(a.payload::text,'UTF8')),'hex') as payload_sha256,
       m.part::text as payload_moved,
       encode(sha256(convert_to(m.part::text,'UTF8')),'hex') as payload_moved_sha256
  from (select x.*,row_number() over (partition by x.account_id order by x.event_id desc) as desk_rank
          from public.paper_activity x
         where x.occurred_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')) a
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(a.payload)='object' then a.payload end) e
                       where e.key in ('venue_metadata')) m
 where a.desk_rank > 100
   and m.part is not null$view$;
  comment on view public.v_prunable_paper_activity_payloads is
    'Paper activity rows made before today''s UTC midnight with 100 or more rows of their desk made after them (by event_id) before it, whose payload holds venue_metadata: the moved part as text with its sha256 and the sha256 of the whole payload. The caller cuts on occurred_at (7 days at least). What the archive exports (dataset paper_activity_payloads) and prune_paper_activity_payloads strips. Service role only (sql/ad4_guarded_payload_strips.sql).';
  revoke all on public.v_prunable_paper_activity_payloads from public,anon,authenticated;
  grant select on public.v_prunable_paper_activity_payloads to service_role;
end $migration$;

do $migration$
begin
  if to_regclass('public.paper_resolution_evidence') is null
     or to_regclass('public.paper_position_settlements') is null
     or to_regclass('public.paper_positions') is null
     or to_regclass('public.paper_orders') is null
     or to_regclass('public.bands') is null then return; end if;
  execute $view$create or replace view public.v_prunable_resolution_payloads
with (security_invoker=true) as
select e.proof_id,e.condition_id,e.token_yes,e.token_no,e.winning_token,e.captured_at,
       encode(sha256(convert_to(e.gamma::text,'UTF8')),'hex') as gamma_sha256,
       case when e.gamma <> '{}'::jsonb then e.gamma::text end as gamma_moved,
       encode(sha256(convert_to(e.clob::text,'UTF8')),'hex') as clob_sha256,
       case when e.clob <> '{}'::jsonb then e.clob::text end as clob_moved
  from public.paper_resolution_evidence e
 where jsonb_typeof(e.gamma)='object' and jsonb_typeof(e.clob)='object'
   and (e.gamma <> '{}'::jsonb or e.clob <> '{}'::jsonb)
   and exists(select 1 from public.paper_position_settlements s where s.proof_id=e.proof_id)
   and not exists(select 1 from public.bands b join public.paper_positions p on p.band_id=b.band_id
                   where b.condition_id=e.condition_id and b.token_yes=e.token_yes and b.token_no=e.token_no
                     and p.shares > 0)
   and not exists(select 1 from public.bands b join public.paper_orders o on o.band_id=b.band_id
                   where b.condition_id=e.condition_id and b.token_yes=e.token_yes and b.token_no=e.token_no
                     and o.status in ('queued','working'))$view$;
  comment on view public.v_prunable_resolution_payloads is
    'Resolution proofs a settlement cites (the ones the resolution dataset never takes) whose band has no position holding shares and no queued or working order, with gamma and clob objects not yet emptied: each column''s whole text with its sha256. The caller cuts on captured_at (1 day at least). What the archive exports (dataset resolution_payloads) and prune_resolution_payloads replaces with ''{}''. Service role only (sql/ad4_guarded_payload_strips.sql).';
  revoke all on public.v_prunable_resolution_payloads from public,anon,authenticated;
  grant select on public.v_prunable_resolution_payloads to service_role;
end $migration$;

do $migration$
begin
  if to_regclass('public.s10_day1_inputs') is null then return; end if;
  execute $view$create or replace view public.v_prunable_s10_inputs_payloads
with (security_invoker=true) as
select jsonb_build_array(f.city_key,f.local_date)::text as input_key,
       f.city_key,f.local_date,f.fetched_at,
       encode(sha256(convert_to(f.hourly::text,'UTF8')),'hex') as hourly_sha256,
       case when f.hourly <> '{}'::jsonb then f.hourly::text end as hourly_moved,
       encode(sha256(convert_to(f.models::text,'UTF8')),'hex') as models_sha256,
       case when f.models <> '{}'::jsonb then f.models::text end as models_moved
  from public.s10_day1_inputs f
 where f.local_date < (now() at time zone 'UTC')::date - 2
   and jsonb_typeof(f.hourly)='object'
   and (f.models is null or jsonb_typeof(f.models)='object')
   and (f.hourly <> '{}'::jsonb or f.models <> '{}'::jsonb)$view$;
  comment on view public.v_prunable_s10_inputs_payloads is
    'S10 day-before inputs whose local date is before the UTC date two days ago, with hourly or models not yet emptied: each column''s whole text with its sha256 (models null stays null). input_key is the key''s two columns as a jsonb array''s text, to page on. The caller cuts on local_date (2 days at least). What the archive exports (dataset s10_inputs_payloads) and prune_s10_inputs_payloads replaces with ''{}''. Service role only (sql/ad4_guarded_payload_strips.sql).';
  revoke all on public.v_prunable_s10_inputs_payloads from public,anon,authenticated;
  grant select on public.v_prunable_s10_inputs_payloads to service_role;
end $migration$;

-- The receipt, once, so the next step has numbers, not estimates.
do $migration$
begin
  if to_regprocedure('public.log_ingest(text,text,integer,jsonb)') is not null then
    perform public.log_ingest('guarded_payload_receipt','ok',0,public.guarded_payload_receipt());
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 5. Routine autovacuum and an SLA; no reclaim request, no rewrite
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['paper_activity','paper_resolution_evidence','s10_day1_inputs'] loop
    if to_regclass('public.'||t) is not null then
      execute format('alter table public.%I set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)',t);
    end if;
  end loop;
end $$;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_paper_activity_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_resolution_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_s10_inputs_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
