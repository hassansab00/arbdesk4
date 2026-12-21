-- THE PAPER DESK LEDGER'S BULKY PAYLOAD KEYS LEAVE THROUGH THE VERIFIED
-- ARCHIVE; EVERY LEDGER ROW AND EVERY OTHER KEY STAYS (26 Dec; Hassan, 15 Dec:
-- "Supabase keeps recent data only, full history in the private archive, the
-- platform reads history from the archive"; 18 Dec: all history out of
-- Supabase before 28 Dec, no shorter keep that loses history).
--
-- On the 19 Dec storage receipt paper_orders took 15.3 MiB (about 1,367 rows),
-- paper_trade_plans 12.0 MiB (about 2,236) and paper_activity 10.7 MiB (about
-- 3,867): wide rows. What makes them wide was read from the newest paper
-- snapshots in data/mirror (paper_orders and paper_trade_plans of 16 Nov,
-- paper_activity of 19 Nov; JSON text bytes, not Postgres storage, which
-- compresses):
--
--   paper_orders.result->'venue_metadata'      15,329,111 of 24,349,607 bytes
--   paper_orders.context->'quotes'              4,961,788
--   paper_orders.context->'signal'              1,856,236
--   paper_trade_plans.evidence->'signal'       12,194,136 of 20,621,553
--   paper_trade_plans.evidence->'quotes'        6,725,771
--   paper_activity.payload->'venue_metadata'   15,329,111 of 16,952,557
--
-- venue_metadata is the venue's market record the worker saw at the fill
-- (scripts/paper_worker.py:135); quotes and signal are the books and signal a
-- plan was priced from, copied onto each order of the plan as its context
-- (queue_plan, 20260928090000:139-143).
--
-- WHAT MOVES. For a ledger row that is final, older than the keep, and outside
-- its desk's newest 100 (below), exactly those keys leave through the
-- archive and the row keeps everything else:
--
--   paper_orders       result - 'venue_metadata', context - 'quotes','signal'
--                      (dataset paper_order_payloads)
--   paper_trade_plans  evidence - 'quotes','signal'
--                      (dataset paper_plan_payloads)
--
-- The archive file holds each moved part as Postgres's own text of the jsonb
-- object of the moved keys, its sha256, and the sha256 of the whole column as
-- it was. paper_ledger_payloads_archived keeps, per row and column, the keys
-- moved, both sha256s and the part's length, written in the same transaction
-- as the update. The whole column is restored exactly by
--   column || part::jsonb
-- (the moved keys are top-level and gone from the column), and the prune
-- checks that, by sha256, for every row it changed before it commits.
--
-- WHO READS THESE COLUMNS, read one by one (docs/PLAN_PROGRESS.md, 26 Dec),
-- and why each answer is unchanged:
--
--   web/app/api/paper-desk/route.ts:202-205   select * of a desk's newest 100
--   supabase/functions/paper-desk/index.ts      orders (requested_at), plans
--     :75-78 (the same three resources)        (created_at) and activity; the
--   web/components/PaperAutomation.tsx:26,55   page shows a plan's legs and
--                                              evidence. A row is offered only
--                                              when 100 or more rows of its
--                                              desk were made after it before
--                                              today's UTC midnight, so it is
--                                              in no desk's newest 100 now or
--                                              later (rows are only added, and
--                                              their clocks never change).
--   web/app/api/paper-desk/route.ts:141,156    Day Max orders' result notional
--                                              and fee; Day Max orders are
--                                              never offered.
--   supabase/migrations/20261030080013:41-63   day_max_order_guard, before every
--                                              update of an order: refuses any
--                                              change to a Day Max order but
--                                              its status, lease or result, and
--                                              reads other Day Max orders'
--                                              context->>'checkpoint_id'. Day
--                                              Max orders are never offered;
--                                              for any other order it returns
--                                              at once.
--   scripts/paper_worker.py:105-120           result->>snapshot_id, depth_hash
--                                              and result->'fills' of earlier
--                                              orders on the same book: kept.
--   20260927210000:135-170, 20260927220000:   result->>'shares','notional',
--     114-150, 20260916140000:228,            'fee', context->>'decision_id',
--     20260920150000:140, 20260924070000:75   context->'legs_p': triggers
--                                              "after update of status", which
--                                              the strip does not fire, and
--                                              keys it keeps.
--   queue_plan (20260928090000:29-52,143),     plan.evidence->>
--     20260912083728 approve/reject            'net_edge_per_share' and the
--                                              evidence copied into context:
--                                              pending_approval plans only;
--                                              a final plan is never queued.
--   sql/ad4_original_side_retire_sealed.sql   result->'shares','notional',
--     :333-338, web/lib/server/              'fee','simulated_at',
--     originalSideSql.json                    'snapshot_id','reason': kept.
--     (original_side_projection),
--     20261204100548:127
--   sql/ad4_81_paper_desk_integrity.sql       paper_orders.cash_ceiling of live
--                                              orders; paper_activity: not
--                                              touched.
--   sql/ad4_76_strategy_desk_board.sql,       status, reason, cash_ceiling:
--     scripts/paper_plans.py:193,234,          no payload.
--     scripts/paper_exits.py:189,
--     scripts/engine_shadow.py:591,
--     scripts/engine_orders.py:347,
--     n8n/P2.2_paper_maintenance
--   scripts/mirror_to_repo.py:247-251,        copies of the current rows: the
--     scripts/private_recovery_tables.py:34,  earlier copies hold the moved
--     legacy_recovery_table_v1,               keys, the later ones do not, and
--     tools/retire_desks.py:52-60             the archive's files hold them.
--   Every other mention of context, result or evidence on these tables in
--   sql/, supabase/, scripts/, web/ and tools/ writes them or reads another
--   table's column of that name.
--
-- The views are stable for a night: a row enters only on what was there
-- before today's UTC midnight, and leaves only when the prune strips it.
--
-- Left out, and why (docs/PLAN_PROGRESS.md, 26 Dec):
--   * paper_activity.payload->'venue_metadata' (the same 15.3 MB of text as
--     the orders' results). paper_activity is append-only
--     (20260912083705:170) and the guard's archive exemption allows a whole
--     row DELETE only, never an UPDATE (sql/ad4_70_archive_exemption.sql:42,
--     62-66); and its rows cannot go whole: the integrity view sums every
--     row's cash_delta and payload (sql/ad4_81_paper_desk_integrity.sql:97-152)
--     and the desk page reads the newest 100. Stripping the key would mean
--     loosening the guard on every append-only table; that is Hassan's call.
--   * ledger rows of every table: nothing is deleted. The desk's record may
--     not be deleted (tests/test_nothing_can_delete_a_desks_record.py), the
--     integrity view sums whole histories, and foreign keys point at orders
--     and plans (paper_activity.order_id, paper_orders.plan_id).
--   * paper_positions, paper_position_settlements, paper_trades, ledger: no
--     wide column (the same snapshots: under 0.7 MB of text each).
--   * Day Max orders (day_max_order_guard above).
--
-- Idempotent and re-runnable. Deletes no row.

-- ---------------------------------------------------------------------------
-- 1. What left: per row and column, the keys, both sha256s and the length
-- ---------------------------------------------------------------------------
create table if not exists public.paper_ledger_payloads_archived (
  source_table   text        not null check (source_table in ('paper_orders','paper_trade_plans')),
  row_id         uuid        not null,
  column_name    text        not null check (column_name in ('result','context','evidence')),
  moved_keys     text[]      not null check (cardinality(moved_keys) > 0),
  full_sha256    text        not null check (full_sha256 ~ '^[0-9a-f]{64}$'),
  moved_sha256   text        not null check (moved_sha256 ~ '^[0-9a-f]{64}$'),
  moved_bytes    integer     not null check (moved_bytes > 0),
  archived_at    timestamptz not null default clock_timestamp(),
  primary key (source_table, row_id, column_name)
);
comment on table public.paper_ledger_payloads_archived is
  'For every paper_orders or paper_trade_plans column whose bulky keys left through the verified archive (datasets paper_order_payloads, paper_plan_payloads): the keys moved, the sha256 (UTF-8 text) of the whole column as it was and of the moved part, and the part''s length. The column is restored exactly as column || part::jsonb. Written only by prune_paper_order_payloads and prune_paper_plan_payloads, in the same transaction as the update. Append-only; never pruned. Service role reads only (sql/ad4_paper_ledger_history.sql).';

drop trigger if exists paper_ledger_payloads_archived_immutable on public.paper_ledger_payloads_archived;
create trigger paper_ledger_payloads_archived_immutable before update or delete on public.paper_ledger_payloads_archived
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists paper_ledger_payloads_archived_no_truncate on public.paper_ledger_payloads_archived;
create trigger paper_ledger_payloads_archived_no_truncate before truncate on public.paper_ledger_payloads_archived
  for each statement execute function arbdesk_private.immutable_record();
alter table public.paper_ledger_payloads_archived enable row level security;
revoke all on public.paper_ledger_payloads_archived from public, anon, authenticated, service_role;
grant select on public.paper_ledger_payloads_archived to service_role;

-- ---------------------------------------------------------------------------
-- 2. What the ledger tables hold, read when called (logged once below)
-- ---------------------------------------------------------------------------
create or replace function public.paper_ledger_receipt()
returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  out jsonb := jsonb_build_object('read_at',clock_timestamp());
  t text; rel regclass;
begin
  foreach t in array array['paper_orders','paper_trade_plans','paper_activity','paper_positions',
                           'paper_position_settlements','paper_trades','ledger'] loop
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
  if to_regclass('public.paper_orders') is not null then
    out := out || jsonb_build_object('paper_orders_payload',(select jsonb_build_object(
      'rows',count(*),
      'result_stored_bytes',coalesce(sum(pg_column_size(result)),0),
      'context_stored_bytes',coalesce(sum(pg_column_size(context)),0),
      'venue_metadata_text_bytes',coalesce(sum(octet_length((result->'venue_metadata')::text)),0),
      'quotes_text_bytes',coalesce(sum(octet_length((context->'quotes')::text)),0),
      'signal_text_bytes',coalesce(sum(octet_length((context->'signal')::text)),0))
      from public.paper_orders));
  end if;
  if to_regclass('public.paper_trade_plans') is not null then
    out := out || jsonb_build_object('paper_trade_plans_payload',(select jsonb_build_object(
      'rows',count(*),
      'evidence_stored_bytes',coalesce(sum(pg_column_size(evidence)),0),
      'quotes_text_bytes',coalesce(sum(octet_length((evidence->'quotes')::text)),0),
      'signal_text_bytes',coalesce(sum(octet_length((evidence->'signal')::text)),0))
      from public.paper_trade_plans));
  end if;
  if to_regclass('public.paper_activity') is not null then
    out := out || jsonb_build_object('paper_activity_payload',(select jsonb_build_object(
      'rows',count(*),
      'payload_stored_bytes',coalesce(sum(pg_column_size(payload)),0),
      'venue_metadata_text_bytes',coalesce(sum(octet_length((payload->'venue_metadata')::text)),0))
      from public.paper_activity));
  end if;
  if to_regclass('public.v_prunable_paper_order_payloads') is not null then
    out := out || jsonb_build_object('archivable_orders_30_days',(select jsonb_build_object(
      'rows',count(*),
      'text_bytes',coalesce(sum(coalesce(octet_length(result_moved),0)+coalesce(octet_length(context_moved),0)),0))
      from public.v_prunable_paper_order_payloads where requested_at<now()-interval '30 days'));
  end if;
  if to_regclass('public.v_prunable_paper_plan_payloads') is not null then
    out := out || jsonb_build_object('archivable_plans_30_days',(select jsonb_build_object(
      'rows',count(*),'text_bytes',coalesce(sum(octet_length(evidence_moved)),0))
      from public.v_prunable_paper_plan_payloads where created_at<now()-interval '30 days'));
  end if;
  out := out || jsonb_build_object('parts_archived',(select count(*) from public.paper_ledger_payloads_archived));
  return out;
end $fn$;
comment on function public.paper_ledger_receipt() is
  'Read-only: what the paper ledger tables hold (heap, toast, indexes, live and dead rows), what the bulky payload keys take (stored column bytes and the keys'' text bytes), what the archive may take at a 30-day keep and how many parts it has taken. Changes nothing (sql/ad4_paper_ledger_history.sql).';
revoke all on function public.paper_ledger_receipt() from public,anon,authenticated;
grant execute on function public.paper_ledger_receipt() to service_role;

-- ---------------------------------------------------------------------------
-- 3. What the archive exports and the prunes strip
-- ---------------------------------------------------------------------------
-- A part is the jsonb object of the moved keys a column holds (null when it
-- holds none), exported as its text. Rows count toward a desk's newest 100
-- whatever their status or strategy, as the desk page reads them.
do $migration$
begin
  if to_regclass('public.paper_orders') is null then return; end if;
  execute $view$create or replace view public.v_prunable_paper_order_payloads
with (security_invoker=true) as
select o.order_id,o.account_id,o.strategy_id,o.status,o.requested_at,o.expires_at,
       encode(sha256(convert_to(o.result::text,'UTF8')),'hex') as result_sha256,
       r.part::text as result_moved,
       encode(sha256(convert_to(r.part::text,'UTF8')),'hex') as result_moved_sha256,
       encode(sha256(convert_to(o.context::text,'UTF8')),'hex') as context_sha256,
       c.part::text as context_moved,
       encode(sha256(convert_to(c.part::text,'UTF8')),'hex') as context_moved_sha256
  from (select x.*,rank() over (partition by x.account_id order by x.requested_at desc) as desk_rank
          from public.paper_orders x
         where x.requested_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')) o
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(o.result)='object' then o.result end) e
                       where e.key in ('venue_metadata')) r
  cross join lateral (select jsonb_object_agg(e.key,e.value) as part
                        from jsonb_each(case when jsonb_typeof(o.context)='object' then o.context end) e
                       where e.key in ('quotes','signal')) c
 where o.desk_rank > 100
   and o.status in ('filled','partial','rejected','expired','canceled')
   and o.strategy_id is distinct from 's14_day_max_prediction'
   and o.expires_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')
   and (r.part is not null or c.part is not null)$view$;
  comment on view public.v_prunable_paper_order_payloads is
    'Final paper orders (not Day Max) made before today''s UTC midnight with 100 or more orders of their desk made after them before it, whose result holds venue_metadata or whose context holds quotes or signal: the moved parts as text with their sha256 and the sha256 of each whole column. The caller cuts on requested_at (7 days at least). What the archive exports (dataset paper_order_payloads) and prune_paper_order_payloads strips. Service role only (sql/ad4_paper_ledger_history.sql).';
  revoke all on public.v_prunable_paper_order_payloads from public,anon,authenticated;
  grant select on public.v_prunable_paper_order_payloads to service_role;
end $migration$;

do $migration$
begin
  if to_regclass('public.paper_trade_plans') is null or to_regclass('public.paper_orders') is null then return; end if;
  execute $view$create or replace view public.v_prunable_paper_plan_payloads
with (security_invoker=true) as
select p.plan_id,p.account_id,p.strategy_id,p.status,p.created_at,p.expires_at,
       encode(sha256(convert_to(p.evidence::text,'UTF8')),'hex') as evidence_sha256,
       e.part::text as evidence_moved,
       encode(sha256(convert_to(e.part::text,'UTF8')),'hex') as evidence_moved_sha256
  from (select x.*,rank() over (partition by x.account_id order by x.created_at desc) as desk_rank
          from public.paper_trade_plans x
         where x.created_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')) p
  cross join lateral (select jsonb_object_agg(j.key,j.value) as part
                        from jsonb_each(case when jsonb_typeof(p.evidence)='object' then p.evidence end) j
                       where j.key in ('quotes','signal')) e
 where p.desk_rank > 100
   and p.status in ('blocked','rejected','expired','filled','partial','canceled')
   and p.expires_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')
   and not exists(select 1 from public.paper_orders o
                   where o.plan_id=p.plan_id and o.status in ('queued','working'))
   and e.part is not null$view$;
  comment on view public.v_prunable_paper_plan_payloads is
    'Final paper plans (no live order) made and expired before today''s UTC midnight with 100 or more plans of their desk made after them before it, whose evidence holds quotes or signal: the moved part as text with its sha256 and the sha256 of the whole evidence. The caller cuts on created_at (7 days at least). What the archive exports (dataset paper_plan_payloads) and prune_paper_plan_payloads strips. Service role only (sql/ad4_paper_ledger_history.sql).';
  revoke all on public.v_prunable_paper_plan_payloads from public,anon,authenticated;
  grant select on public.v_prunable_paper_plan_payloads to service_role;
end $migration$;

-- ---------------------------------------------------------------------------
-- 4. The prunes: strip only what the archive holds, and prove it comes back
-- ---------------------------------------------------------------------------
create or replace function public.prune_paper_order_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  -- The mirror snapshots the ledger every night; a row that became final
  -- since the start of yesterday (UTC) may not be in a snapshot yet.
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint; v_parts bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: a desk''s orders are settled and its pages read the newest 100');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('paper_order_payloads','paper_orders')) then
    return jsonb_build_object('ok',false,'error','a signed paper_orders dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_paper_order_payloads') is null then
    return jsonb_build_object('ok',false,'error','paper_orders is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.paper_orders in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where expires_at >= v_unmirrored),
         count(result_moved)+count(context_moved)
    into v_doomed,v_young,v_parts
    from public.v_prunable_paper_order_payloads where requested_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- One statement: record each part, strip the same keys from the same rows,
  -- and check from the updated rows that column || part is the column as it
  -- was, by sha256.
  with v as materialized (
    select * from public.v_prunable_paper_order_payloads where requested_at<v_before
  ), parts as materialized (
    select v.order_id,x.col,x.full_sha256,x.moved,x.moved_sha256,
           (select array_agg(k order by k) from jsonb_object_keys(x.moved::jsonb) k) as keys
      from v cross join lateral (values
        ('result',v.result_sha256,v.result_moved,v.result_moved_sha256),
        ('context',v.context_sha256,v.context_moved,v.context_moved_sha256)) x(col,full_sha256,moved,moved_sha256)
     where x.moved is not null
  ), ins as (
    insert into public.paper_ledger_payloads_archived
      (source_table,row_id,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'paper_orders',order_id,col,keys,full_sha256,moved_sha256,octet_length(convert_to(moved,'UTF8'))
      from parts
    returning row_id
  ), upd as (
    update public.paper_orders o
       set result = case when r.keys is null then o.result else o.result - r.keys end,
           context = case when c.keys is null then o.context else o.context - c.keys end
      from v
      left join parts r on r.order_id=v.order_id and r.col='result'
      left join parts c on c.order_id=v.order_id and c.col='context'
     where o.order_id=v.order_id
    returning o.order_id,o.result,o.context
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from parts p join upd u on u.order_id=p.order_id
           where encode(sha256(convert_to(((case p.col when 'result' then u.result else u.context end)
                         || p.moved::jsonb)::text,'UTF8')),'hex') is distinct from p.full_sha256
              or encode(sha256(convert_to(p.moved,'UTF8')),'hex') is distinct from p.moved_sha256)
    into v_recorded,v_stripped,v_bad;
  if v_stripped<>v_doomed or v_recorded<>v_parts or v_bad<>0 then
    raise exception 'prune_paper_order_payloads: counted % rows and % parts, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_parts,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'parts',v_recorded,'older_than',v_before,
                           'note','verified archive retains every stripped key; every order row stays and paper_ledger_payloads_archived keeps each part''s keys, sha256 and length');
end $fn$;
comment on function public.prune_paper_order_payloads(integer,boolean,timestamptz,bigint) is
  'Strips result->venue_metadata and context->quotes,signal from the paper orders v_prunable_paper_order_payloads offers made before the cutoff, once the archive (dataset paper_order_payloads) holds them: 7-day floor, explicit dry run, the archive''s exact count for a commit, no signed paper_orders dataset, no order that became final since yesterday''s UTC midnight, a two-second lock limit and a lock, each part''s keys, sha256 and length recorded in the same statement, and a rollback unless every changed column || its part hashes to the column as it was. Deletes no row (sql/ad4_paper_ledger_history.sql).';
revoke all on function public.prune_paper_order_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_paper_order_payloads(integer,boolean,timestamptz,bigint) to service_role;

create or replace function public.prune_paper_plan_payloads(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC') - interval '1 day';
  v_doomed bigint; v_young bigint;
  v_recorded bigint; v_stripped bigint; v_bad bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: a desk''s plans are settled and its pages read the newest 100');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('paper_plan_payloads','paper_trade_plans')) then
    return jsonb_build_object('ok',false,'error','a signed paper_trade_plans dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_paper_plan_payloads') is null then
    return jsonb_build_object('ok',false,'error','paper_trade_plans is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    -- Only the plans: a final plan takes no new order (queue_plan wants
    -- pending_approval), and locking paper_orders too could deadlock with a
    -- fill, whose status trigger writes the plan after the order.
    lock table public.paper_trade_plans in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where expires_at >= v_unmirrored)
    into v_doomed,v_young
    from public.v_prunable_paper_plan_payloads where created_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  with v as materialized (
    select v.*,(select array_agg(k order by k) from jsonb_object_keys(v.evidence_moved::jsonb) k) as keys
      from public.v_prunable_paper_plan_payloads v where created_at<v_before
  ), ins as (
    insert into public.paper_ledger_payloads_archived
      (source_table,row_id,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes)
    select 'paper_trade_plans',plan_id,'evidence',keys,evidence_sha256,evidence_moved_sha256,
           octet_length(convert_to(evidence_moved,'UTF8'))
      from v
    returning row_id
  ), upd as (
    update public.paper_trade_plans p
       set evidence = p.evidence - v.keys
      from v
     where p.plan_id=v.plan_id
    returning p.plan_id,p.evidence
  )
  select (select count(*) from ins),(select count(*) from upd),
         (select count(*) from v join upd u on u.plan_id=v.plan_id
           where encode(sha256(convert_to((u.evidence || v.evidence_moved::jsonb)::text,'UTF8')),'hex')
                   is distinct from v.evidence_sha256
              or encode(sha256(convert_to(v.evidence_moved,'UTF8')),'hex') is distinct from v.evidence_moved_sha256)
    into v_recorded,v_stripped,v_bad;
  if v_stripped<>v_doomed or v_recorded<>v_doomed or v_bad<>0 then
    raise exception 'prune_paper_plan_payloads: counted %, recorded %, stripped %, % not restorable; rollback',
      v_doomed,v_recorded,v_stripped,v_bad;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_stripped,'older_than',v_before,
                           'note','verified archive retains every stripped key; every plan row stays and paper_ledger_payloads_archived keeps each part''s keys, sha256 and length');
end $fn$;
comment on function public.prune_paper_plan_payloads(integer,boolean,timestamptz,bigint) is
  'Strips evidence->quotes,signal from the paper plans v_prunable_paper_plan_payloads offers made before the cutoff, once the archive (dataset paper_plan_payloads) holds them: 7-day floor, explicit dry run, the archive''s exact count for a commit, no signed paper_trade_plans dataset, no plan that expired since yesterday''s UTC midnight, a two-second lock limit and a lock, each part''s keys, sha256 and length recorded in the same statement, and a rollback unless every changed evidence || its part hashes to the evidence as it was. Deletes no row (sql/ad4_paper_ledger_history.sql).';
revoke all on function public.prune_paper_plan_payloads(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_paper_plan_payloads(integer,boolean,timestamptz,bigint) to service_role;


-- The receipt, once, so the next step has numbers, not estimates.
do $migration$
begin
  if to_regprocedure('public.log_ingest(text,text,integer,jsonb)') is not null then
    perform public.log_ingest('paper_ledger_receipt','ok',0,public.paper_ledger_receipt());
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 5. Routine autovacuum, a reclaim receipt and an SLA, no rewrite
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['paper_orders','paper_trade_plans'] loop
    if to_regclass('public.'||t) is not null then
      execute format('alter table public.%I set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)',t);
    end if;
  end loop;
end $$;

create or replace function public.request_reclaim(p_table text)
returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $$
declare
  v_allowed constant text[] := array[
    'research_captures','paper_resolution_evidence','book_snapshots','edges',
    'weather_observations','weather_forecasts','trades_observed','decisions',
    'paper_book_evidence','weather_forecast_features','signals',
    'weather_forecast_models','band_probabilities','derived_city_correlation',
    'derived_model_forecast','live_capture','derived_forecast_skill_model',
    'ingest_log','variant_shadow_checkpoints','prediction_checkpoints',
    's10_shadow_checkpoints','derived_band_day_volume','weather_resolution_attempts',
    'derived_forecast_latest','derived_forecast_skill','resolution_verdicts',
    'derived_hit_forecasts','checkpoint_call_record','archive_daily_city_presence','markets',
    'paper_orders','paper_trade_plans'];
begin
  if p_table is null or not(p_table=any(v_allowed)) then
    raise exception 'request_reclaim: % is not a table the archive prunes',p_table using errcode='22023';
  end if;
  perform public.log_ingest('request_reclaim','ok',0,
    jsonb_build_object('table',p_table,'mode','autovacuum','completed',false));
  return jsonb_build_object('ok',true,'table',p_table,'mode','autovacuum','completed',false);
end $$;
comment on function public.request_reclaim(text) is
  'Acknowledges ordinary autovacuum maintenance after archive pruning. Does not schedule a full rewrite or claim completed space reclamation.';
revoke all on function public.request_reclaim(text) from public, anon, authenticated;
grant execute on function public.request_reclaim(text) to service_role;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_paper_order_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_paper_plan_payloads', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
