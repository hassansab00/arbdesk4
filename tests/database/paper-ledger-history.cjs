const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The paper ledger's bulky payload keys leave through the verified archive
// (sql/ad4_paper_ledger_history.sql, 26 Dec): orders' result venue_metadata and
// context quotes and signal, plans' evidence quotes and signal, for final rows
// a week old and outside their desk's newest 100. Every row and every other
// key stays; the archive's text of each part puts the column back exactly; the
// desk page's reads, Day Max orders and the status triggers see nothing change.
const SQL = read('sql/ad4_paper_ledger_history.sql');
assert.equal(read('supabase/migrations/20261226150000_paper_ledger_history.sql'), SQL,
  'migration and reinstall are the same SQL');
const DAY_MAX = read('supabase/migrations/20261030080013_day_max_prediction_paper.sql');
const GUARD_FN = DAY_MAX.slice(DAY_MAX.indexOf('create or replace function arbdesk_private.day_max_order_guard()'),
  DAY_MAX.indexOf('revoke all on function arbdesk_private.day_max_order_guard()'));

const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  set timezone='UTC';
  create schema if not exists arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
  begin
    if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
    raise exception 'Append-only record; write a linked correction instead';
  end $$;
  create table public.proprietary_data_manifests(dataset text);
  create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
  create table public.ingest_log(job text,status text,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,d) $$;`;

// The live columns these functions touch (20260912083705, 20260912083728,
// 20260920150000, 20260924090000), with their types and NOT NULLs.
const LEDGER = `
  create table public.paper_accounts(account_id uuid primary key,kind text,strategy_id text);
  create table public.paper_trade_plans(plan_id uuid primary key default gen_random_uuid(),
    account_id uuid not null references public.paper_accounts(account_id),
    created_at timestamptz not null default now(),expires_at timestamptz not null,status text not null,
    reason text not null default '',strategy_id text not null,legs jsonb not null default '[]',evidence jsonb not null,
    policy_version bigint not null default 1);
  create table public.paper_orders(order_id uuid primary key default gen_random_uuid(),
    account_id uuid not null references public.paper_accounts(account_id),
    plan_id uuid references public.paper_trade_plans(plan_id),strategy_id text,band_id uuid not null,
    side text not null default 'YES',action text not null default 'BUY',status text not null,reason text,
    cash_ceiling numeric not null default 5,context jsonb not null default '{}'::jsonb,
    requested_at timestamptz not null default now(),expires_at timestamptz not null,
    lease_token uuid,lease_until timestamptz,result jsonb);
  create table public.day_max_prediction_entries(checkpoint_id uuid,account_id uuid,decision_id bigint,
    snapshot jsonb,stake_ceiling numeric);
  grant all on public.paper_orders,public.paper_trade_plans,public.paper_accounts to service_role;
  ${GUARD_FN}
  create trigger day_max_order_guard before insert or update on public.paper_orders
    for each row execute function arbdesk_private.day_max_order_guard();
  -- Stands in for the four "after update of status" triggers: none may fire.
  create table public.status_fired(order_id uuid);
  create function public.status_fired() returns trigger language plpgsql as $$
    begin insert into public.status_fired values(new.order_id); return null; end $$;
  create trigger status_fired after update of status on public.paper_orders
    for each row execute function public.status_fired();`;

(async () => {
  // A fresh install without the paper tables: it installs, twice, and the
  // prunes refuse rather than fail.
  {
    const db = new PGlite();
    await db.exec(BASE);
    await db.exec(SQL); await db.exec(SQL);
    for (const fn of ['prune_paper_order_payloads', 'prune_paper_plan_payloads']) {
      const r = (await db.query(`select public.${fn}(7,true) r`)).rows[0].r;
      assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    }
    await db.close();
  }

  const db = new PGlite();
  const rows = async (q, p) => (await db.query(q, p)).rows;
  const one = async (q, p) => (await rows(q, p))[0];
  const n = async q => Number((await one(q)).n);
  await db.exec(BASE); await db.exec(LEDGER);

  const A = 'aaaaaaaa-0000-0000-0000-000000000001', B = 'bbbbbbbb-0000-0000-0000-000000000002',
        M = 'cccccccc-0000-0000-0000-000000000003';
  await db.query(`insert into paper_accounts values($1,'shadow',null),($2,'shadow',null),($3,'shadow','s14_day_max_prediction')`, [A, B, M]);
  const band = '11111111-1111-1111-1111-111111111111';
  // Day Max's own receipt, which its guard checks every Day Max order against.
  await db.query(`insert into day_max_prediction_entries values('dddddddd-0000-0000-0000-000000000004',$1,42,
    jsonb_build_object('top_band_id',$2::text),10)`, [M, band]);
  // A number Python's float would not keep, and a key order jsonb rewrites.
  const venue = `{"question":"Highest temperature?","clobTokenIds":"[\\"1\\",\\"2\\"]","volume":0.12345678901234567890123,"z":null,"a":[1,2]}`;
  const book = `[{"snapshot_id":"s1","preview":{"cost":1.000000000000000000001},"venue_metadata":{"x":1}}]`;
  const order = async (acct, age, status, ctx, res, strategy = null, plan = null) => (await one(
    `insert into paper_orders(account_id,plan_id,strategy_id,band_id,status,context,result,requested_at,expires_at)
     values($1,$2,$3,$4,$5,$6::jsonb,$7::jsonb,now()-make_interval(days=>$8::int),
            now()-make_interval(days=>$8::int)+interval '5 minutes') returning order_id`,
    [acct, plan, strategy, band, status, ctx, res, age])).order_id;
  const plan = async (acct, age, status, ev) => (await one(
    `insert into paper_trade_plans(account_id,created_at,expires_at,status,strategy_id,evidence)
     values($1,now()-make_interval(days=>$2::int),now()-make_interval(days=>$2::int)+interval '15 minutes',$3,'s12',$4::jsonb)
     returning plan_id`, [acct, age, status, ev])).plan_id;

  const wideCtx = `{"decision_id":"42","legs_p":{"x":{"p":0.4}},"checkpoint_id":"dddddddd-0000-0000-0000-000000000004","quotes":${book},"signal":{"signal_id":7,"payload":{"big":"${'x'.repeat(400)}"}}}`;
  const wideRes = `{"status":"filled","shares":"11.14","notional":"4.99","fee":"0.01","snapshot_id":"s1","fills":[{"price":"0.45","shares":"11.14"}],"venue_metadata":${venue}}`;
  const wideEv = `{"net_edge_per_share":0.07,"legs_p":{},"quotes":${book},"signal":{"signal_id":8,"payload":{"big":"${'y'.repeat(400)}"}}}`;

  const p1 = await plan(A, 40, 'blocked', wideEv);           // offered
  const p2 = await plan(A, 40, 'pending_approval', wideEv);  // live: kept
  const p3 = await plan(A, 40, 'expired', wideEv);           // a live order on it: kept
  const p4 = await plan(A, 30, 'filled', wideEv);            // offered
  const p5 = await plan(A, 3, 'blocked', wideEv);            // younger than the keep
  const p6 = await plan(B, 40, 'blocked', wideEv);           // in desk B's newest 100: kept
  const p7 = await plan(A, 40, 'rejected', '{"net_edge_per_share":0.01}');  // nothing to move

  const o1 = await order(A, 40, 'filled', wideCtx, wideRes, 's12', p4);     // both parts
  const o2 = await order(A, 40, 'expired', wideCtx, null, 's12');           // context only
  const o3 = await order(A, 40, 'filled', '{"decision_id":"9"}', wideRes);  // result only
  const o4 = await order(M, 40, 'filled', wideCtx, wideRes, 's14_day_max_prediction');  // Day Max: kept
  const o5 = await order(A, 40, 'queued', wideCtx, null, 's12', p3);        // live: kept
  const o6 = await order(A, 3, 'filled', wideCtx, wideRes);                 // younger than the keep
  const o7 = await order(B, 40, 'filled', wideCtx, wideRes);                // desk B's newest 100: kept
  // A hundred newer orders and plans on desk A, made yesterday, so the old
  // rows above are out of its newest 100; and one made today, which does not
  // count toward it.
  await db.exec(`insert into paper_orders(account_id,band_id,status,result,requested_at,expires_at)
    select '${A}','${band}','filled','{"shares":"1"}',(date_trunc('day',now())-interval '2 hours')-make_interval(secs=>g),
           (date_trunc('day',now())-interval '2 hours')-make_interval(secs=>g)+interval '5 minutes'
      from generate_series(1,100) g;
    insert into paper_trade_plans(account_id,created_at,expires_at,status,strategy_id,evidence)
    select '${A}',(date_trunc('day',now())-interval '2 hours')-make_interval(secs=>g),
           (date_trunc('day',now())-interval '2 hours')-make_interval(secs=>g)+interval '15 minutes','blocked','s12','{}'
      from generate_series(1,100) g;`);
  const o8 = await order(A, 41, 'canceled', wideCtx, null);   // the 101st newest before tonight... offered

  const same = async (a, b) => {
    for (const [x, y] of [[a, b], [b, a]])
      assert.equal(Number((await one(`select count(*) n from ((${x}) except all (${y})) d`)).n), 0, `${x}\n-- vs --\n${y}`);
  };
  // What each desk page reads (route.ts:202,205; the edge function the same).
  const pages = `select x.* from paper_accounts a cross join lateral
      (select * from paper_orders o where o.account_id=a.account_id order by o.requested_at desc limit 100) x`;
  const planPages = `select x.* from paper_accounts a cross join lateral
      (select * from paper_trade_plans p where p.account_id=a.account_id order by p.created_at desc limit 100) x`;
  await db.exec(`create table before_orders as select * from paper_orders;
    create table before_plans as select * from paper_trade_plans;
    create table before_pages as ${pages}; create table before_plan_pages as ${planPages};`);

  await db.exec(SQL); await db.exec(SQL);   // re-runnable
  const receipt = (await one(`select detail from ingest_log where job='paper_ledger_receipt'`)).detail;
  assert.ok(receipt.paper_orders && receipt.paper_trade_plans && receipt.paper_orders_payload);
  assert.equal(receipt.archivable_orders_30_days.rows, 4);

  const prune = async (fn, args) => (await one(`select public.${fn}(${args}) r`)).r;
  const po = args => prune('prune_paper_order_payloads', args);
  const pp = args => prune('prune_paper_plan_payloads', args);

  // Guards, each refusing without changing anything.
  for (const p of [po, pp]) {
    assert.match((await p('6,true')).error, /at least 7/);
    assert.match((await p('null,true')).error, /at least 7/);
    assert.match((await p('7,null')).error, /explicit/);
    assert.match((await p('7,false')).error, /p_expected_rows/);
  }
  // Offered: o1, o2, o3 and o8 (final, a week old, out of desk A's newest
  // 100, not Day Max); p1 and p4. Not: Day Max, live rows, desk B's, the
  // young ones, a plan with nothing to move, a plan with a live order.
  const dryO = await po('7,true'), dryP = await pp('7,true');
  assert.equal(dryO.ok, true); assert.equal(dryO.would_delete, 4);
  assert.equal(dryP.ok, true); assert.equal(dryP.would_delete, 2);
  assert.deepEqual((await rows(`select order_id from v_prunable_paper_order_payloads order by order_id`)).map(r => r.order_id),
    [o1, o2, o3, o6, o8].sort());
  assert.deepEqual((await rows(`select plan_id from v_prunable_paper_plan_payloads order by plan_id`)).map(r => r.plan_id),
    [p1, p4, p5].sort());
  // A cutoff can be older than the floor, never newer.
  assert.equal((await po(`7,true,now()-interval '40 days 12 hours'`)).would_delete, 1);
  assert.equal((await po(`7,true,now()`)).would_delete, 4);
  assert.match((await po('7,false,null,3')).error, /count mismatch/);
  assert.match((await pp('7,false,null,1')).error, /count mismatch/);
  await db.exec(`insert into proprietary_data_manifests values('paper_orders'),('paper_trade_plans')`);
  assert.match((await po('7,false,null,4')).error, /signed/);
  assert.match((await pp('7,false,null,2')).error, /signed/);
  await db.exec(`delete from proprietary_data_manifests`);
  // A row that became final after last night's mirror snapshot.
  await db.exec('begin');
  await db.query(`update paper_orders set expires_at=date_trunc('day',now())-interval '3 hours' where order_id=$1`, [o2]);
  await db.query(`update paper_trade_plans set expires_at=date_trunc('day',now())-interval '3 hours' where plan_id=$1`, [p1]);
  assert.match((await po('7,false,null,4')).error, /mirror/);
  assert.match((await pp('7,false,null,2')).error, /mirror/);
  await db.exec('rollback');
  await same('select * from paper_orders', 'select * from before_orders');
  await same('select * from paper_trade_plans', 'select * from before_plans');
  assert.equal(await n('select count(*) n from paper_ledger_payloads_archived'), 0);

  // The archive's files hold exactly what the views offer at the cutoff.
  await db.exec(`create table exported_orders as select * from v_prunable_paper_order_payloads where requested_at<now()-interval '7 days';
    create table exported_plans as select * from v_prunable_paper_plan_payloads where created_at<now()-interval '7 days';`);
  assert.equal(await n('select count(*) n from status_fired'), 0);
  const doneO = await po('7,false,null,4');
  assert.equal(doneO.ok, true); assert.equal(doneO.deleted, 4); assert.equal(doneO.parts, 5);
  const doneP = await pp('7,false,null,2');
  assert.equal(doneP.ok, true); assert.equal(doneP.deleted, 2);

  // No row left; no status trigger fired; the stripped keys are gone and the
  // kept ones are there.
  assert.equal(await n('select count(*) n from paper_orders'), await n('select count(*) n from before_orders'));
  assert.equal(await n('select count(*) n from paper_trade_plans'), await n('select count(*) n from before_plans'));
  assert.equal(await n('select count(*) n from status_fired'), 0);
  const s1 = await one(`select result,context from paper_orders where order_id=$1`, [o1]);
  assert.deepEqual(Object.keys(s1.result).sort(), ['fee', 'fills', 'notional', 'shares', 'snapshot_id', 'status']);
  assert.deepEqual(Object.keys(s1.context).sort(), ['checkpoint_id', 'decision_id', 'legs_p']);
  assert.deepEqual(Object.keys((await one(`select evidence from paper_trade_plans where plan_id=$1`, [p1])).evidence).sort(),
    ['legs_p', 'net_edge_per_share']);
  assert.equal((await one(`select result from paper_orders where order_id=$1`, [o2])).result, null);

  // Every column comes back exactly from the archive's text: the table with
  // each part put back is the table as it was, both ways.
  const restoredOrders = `select o.order_id,o.account_id,o.plan_id,o.strategy_id,o.band_id,o.side,o.action,o.status,o.reason,
      o.cash_ceiling,case when e.context_moved is null then o.context else o.context||e.context_moved::jsonb end context,
      o.requested_at,o.expires_at,o.lease_token,o.lease_until,
      case when e.result_moved is null then o.result else o.result||e.result_moved::jsonb end result
    from paper_orders o left join exported_orders e using(order_id)`;
  await same(restoredOrders, 'select * from before_orders');
  await same(`select p.plan_id,p.account_id,p.created_at,p.expires_at,p.status,p.reason,p.strategy_id,p.legs,
      case when e.evidence_moved is null then p.evidence else p.evidence||e.evidence_moved::jsonb end evidence,p.policy_version
    from paper_trade_plans p left join exported_plans e using(plan_id)`, 'select * from before_plans');
  // ... and the exported text is Postgres's own: the number keeps every digit.
  assert.match((await one(`select result_moved t from exported_orders where order_id=$1`, [o1])).t,
    /0\.12345678901234567890123/);
  // The record: the keys moved and the hashes, which the archive's text matches.
  assert.equal(await n(`select count(*) n from paper_ledger_payloads_archived`), 7);
  assert.deepEqual((await rows(`select column_name,moved_keys from paper_ledger_payloads_archived
      where row_id=$1 order by column_name`, [o1])),
    [{ column_name: 'context', moved_keys: ['quotes', 'signal'] }, { column_name: 'result', moved_keys: ['venue_metadata'] }]);
  assert.equal(await n(`select count(*) n from paper_ledger_payloads_archived a
      join exported_orders e on e.order_id=a.row_id
     where a.source_table='paper_orders'
       and a.moved_sha256<>encode(sha256(convert_to(case a.column_name when 'result' then e.result_moved else e.context_moved end,'UTF8')),'hex')`), 0);
  assert.equal(await n(`select count(*) n from paper_ledger_payloads_archived a join before_orders b on b.order_id=a.row_id
     where a.full_sha256<>encode(sha256(convert_to((case a.column_name when 'result' then b.result else b.context end)::text,'UTF8')),'hex')`), 0);

  // Nothing a page, Day Max or a live order reads changed.
  await same(pages, 'select * from before_pages');
  await same(planPages, 'select * from before_plan_pages');
  for (const id of [o4, o5, o6, o7])
    assert.equal(await n(`select count(*) n from paper_orders o join before_orders b using(order_id)
       where o.order_id='${id}' and o.context=b.context and o.result is not distinct from b.result`), 1);
  for (const id of [p2, p3, p5, p6, p7])
    assert.equal(await n(`select count(*) n from paper_trade_plans p join before_plans b using(plan_id)
       where p.plan_id='${id}' and p.evidence=b.evidence`), 1);
  // Nothing more to offer at the keep; a second run changes nothing.
  assert.equal((await po('7,true')).would_delete, 0);
  assert.equal((await pp('7,true')).would_delete, 0);

  // The Day Max guard still refuses a change to a Day Max order's context.
  await assert.rejects(db.query(`update paper_orders set context=context-'quotes' where order_id=$1`, [o4]),
    /Day Max order identity and size are fixed/);

  // The record is append-only.
  await assert.rejects(db.query(`delete from paper_ledger_payloads_archived`), /Append-only/);
  await assert.rejects(db.query(`update paper_ledger_payloads_archived set moved_bytes=1`), /Append-only/);
  await assert.rejects(db.query(`truncate paper_ledger_payloads_archived`), /Append-only|truncate/);

  // Maintenance and the watchdog know the tables.
  for (const t of ['paper_orders', 'paper_trade_plans', 'markets', 'archive_daily_city_presence', 'checkpoint_call_record'])
    assert.equal((await one(`select public.request_reclaim($1) r`, [t])).r.ok, true);
  for (const t of ['paper_activity', 'paper_ledger_payloads_archived'])
    await assert.rejects(db.query(`select public.request_reclaim($1)`, [t]), /not a table the archive prunes/);
  assert.equal(await n(`select count(*) n from job_sla where job in ('archive_paper_order_payloads','archive_paper_plan_payloads')`), 2);

  // Access: the record, the export views, the prunes and the receipt are the
  // service role's alone.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    for (const t of ['paper_ledger_payloads_archived', 'v_prunable_paper_order_payloads', 'v_prunable_paper_plan_payloads'])
      await assert.rejects(db.query(`select * from ${t}`), /permission denied/);
    for (const f of ['prune_paper_order_payloads(7,true)', 'prune_paper_plan_payloads(7,true)', 'paper_ledger_receipt()'])
      await assert.rejects(db.query(`select public.${f}`), /permission denied/);
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  assert.equal((await rows('select * from v_prunable_paper_order_payloads')).length, 1);   // o6, young
  assert.equal((await rows('select * from v_prunable_paper_plan_payloads')).length, 1);    // p5, young
  assert.equal((await rows('select * from paper_ledger_payloads_archived')).length, 7);
  assert.equal((await one('select public.paper_ledger_receipt() r')).r.parts_archived, 7);
  await db.exec('reset role');
  // Since 30 Dec (sql/ad4_day_max_snapshots_leave.sql) a finished Day Max
  // order's snapshots leave as well, and nothing else about it can change.
  {
    const LEAVE = read('sql/ad4_day_max_snapshots_leave.sql');
    assert.equal(read('supabase/migrations/20270108130000_day_max_snapshots_leave.sql'), LEAVE);
    await db.exec(read('sql/ad4_archive_receipts_leave.sql').match(/do \$migration\$\nbegin\n  if to_regclass\('public\.v_prunable_paper_order_payloads'\)[\s\S]*?end \$migration\$;/)[0]);
    assert.equal((await rows('select 1 from v_prunable_paper_order_payloads where order_id=$1', [o4])).length, 0);
    await db.exec(LEAVE); await db.exec(LEAVE);
    const strip = `update paper_orders set context=context-array['quotes','signal'],result=result-'venue_metadata' where order_id='${o4}'`;
    await assert.rejects(db.exec(strip), /identity and size are fixed/);          // no setting
    for (const bad of ["context=context-'checkpoint_id'", "context=context-array['quotes','signal']||'{\"x\":1}'",
      "context=context-'quotes'", "context=context-array['quotes','signal'],result=result-array['venue_metadata','fee']",
      "context=context-array['quotes','signal'],cash_ceiling=1"]) {
      await db.exec(`begin; select set_config('arbdesk.stripping','paper_orders',true)`);
      await assert.rejects(db.exec(`update paper_orders set ${bad} where order_id='${o4}'`), /identity and size are fixed/);
      await db.exec('rollback');
    }
    const dry = await po('7,true');
    const offer = await one('select * from v_prunable_paper_order_payloads where order_id=$1', [o4]);
    assert.ok(offer.result_moved && offer.context_moved);
    assert.match((await po(`7,false,null,${dry.would_delete + 1}`)).error, /count mismatch/);
    assert.equal((await po(`7,false,null,${dry.would_delete}`)).deleted, dry.would_delete);
    assert.equal(await n(`select count(*) n from paper_orders o join before_orders b using(order_id) where o.order_id='${o4}'
      and (o.context||'${offer.context_moved.replace(/'/g, "''")}'::jsonb)::text=b.context::text
      and (o.result||'${offer.result_moved.replace(/'/g, "''")}'::jsonb)::text=b.result::text
      and not o.context ?| array['quotes','signal'] and o.context ? 'checkpoint_id' and o.result ? 'notional'`), 1);
    assert.equal(await n(`select count(*) n from paper_orders`), await n(`select count(*) n from before_orders`));
    assert.equal(await n('select count(*) n from status_fired'), 0);
    assert.equal((await one(`select coalesce(current_setting('arbdesk.stripping',true),'') s`)).s, '');
    await assert.rejects(db.exec(`update paper_orders set context='{}' where order_id='${o4}'`), /identity and size are fixed/);
    assert.equal((await po('7,true')).would_delete, 0);
  }
  // Since 26 Dec (sql/ad4_old_details_leave_sooner.sql) a finished plan's
  // quotes leave at 7 days whatever its rank: desk B's p6 goes too. The live
  // plan, the one with an open order and the young one still stay.
  const SOONER = read('sql/ad4_old_details_leave_sooner.sql');
  await db.exec(SOONER); await db.exec(SOONER);
  assert.deepEqual((await rows(`select plan_id from v_prunable_paper_plan_payloads order by plan_id`)).map(r => r.plan_id),
    [p5, p6].sort());
  assert.equal((await pp('7,true')).would_delete, 1);
  const part6 = (await one(`select evidence_moved m from v_prunable_paper_plan_payloads where plan_id=$1`, [p6])).m;
  assert.equal((await pp('7,false,null,2')).ok, false);
  assert.equal((await pp('7,false,null,1')).deleted, 1);
  assert.equal((await one(`select p.evidence || $2::jsonb = b.evidence as same from paper_trade_plans p
    join before_plans b using(plan_id) where p.plan_id=$1`, [p6, part6])).same, true);
  await same(`select plan_id,status,reason,legs from paper_trade_plans`, `select plan_id,status,reason,legs from before_plans`);
  await same(`select * from paper_trade_plans where plan_id in ('${p2}','${p3}','${p5}')`,
    `select * from before_plans where plan_id in ('${p2}','${p3}','${p5}')`);
  await db.exec('set role anon');
  await assert.rejects(db.query('select * from v_prunable_paper_plan_payloads'), /permission denied/);
  await db.exec('reset role');
  await db.close();
  console.log('paper-ledger-history: ok');
})().catch(e => { console.error(e); process.exit(1); });
