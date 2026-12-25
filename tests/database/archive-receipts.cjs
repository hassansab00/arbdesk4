// The archive's receipts leave through the archive, and a desk's newest orders and activity give up the venue
// details its page never shows (25 Dec).
const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs'), path = require('path'), assert = require('node:assert/strict');
const root = path.join(__dirname, '..', '..');
const SQL = fs.readFileSync(path.join(root, 'supabase/migrations/20261231040000_archive_receipts_leave.sql'), 'utf-8');
const section = (file, from, to) => { const s = fs.readFileSync(path.join(root, 'sql', file), 'utf-8');
  const i = s.indexOf(from); return s.slice(i, s.indexOf(to, i) + to.length); };

(async () => {
  const db = new PGlite(), q = async (s) => (await db.query(s)).rows;
  await db.exec(`create role anon; create role authenticated; create role service_role; create schema arbdesk_private;`);
  await db.exec(section('ad4_70_archive_exemption.sql', 'create or replace function arbdesk_private.immutable_record()', '$fn$;'));
  await db.exec(section('ad4_payload_strips.sql', 'create table if not exists public.archived_payload_parts', 'to service_role;'));
  await db.exec(section('ad4_guarded_payload_strips.sql', 'create table if not exists public.archived_guarded_payload_parts', 'to service_role;'));
  await db.exec(`
    create table paper_orders (order_id uuid primary key default gen_random_uuid(), account_id int, strategy_id text, status text,
      requested_at timestamptz, expires_at timestamptz, result jsonb, context jsonb);
    create table paper_activity (event_id bigserial primary key, account_id int, order_id uuid, event_type text,
      occurred_at timestamptz, payload jsonb);
    create view v_prunable_paper_order_payloads as select null::uuid order_id, null::int account_id, null::text strategy_id,
      null::text status, null::timestamptz requested_at, null::timestamptz expires_at, null::text result_sha256, null::text result_moved,
      null::text result_moved_sha256, null::text context_sha256, null::text context_moved, null::text context_moved_sha256;
    create view v_prunable_paper_activity_payloads as select null::bigint event_id, null::int account_id, null::uuid order_id,
      null::text event_type, null::timestamptz occurred_at, null::text payload_sha256, null::text payload_moved, null::text payload_moved_sha256;
    insert into paper_orders (account_id, strategy_id, status, requested_at, expires_at, result, context) values
      (1,'s1','filled',now()-interval '9 days',now()-interval '9 days','{"shares":5,"venue_metadata":{"a":1}}','{"quotes":[1],"legs_p":2}'),
      (1,'s1','working',now()-interval '9 days',now()-interval '9 days','{"venue_metadata":{"a":1}}','{}'),
      (1,'s14_day_max_prediction','filled',now()-interval '9 days',now()-interval '9 days','{"venue_metadata":{"a":1}}','{}');
    insert into paper_activity (account_id, event_type, occurred_at, payload) values
      (1,'x',now()-interval '9 days','{"venue_metadata":{"a":1},"cash":3}'),(1,'x',now()-interval '9 days','{"cash":3}');`);
  await db.exec(SQL); await db.exec(SQL);   // re-runnable
  // a desk with far fewer than 100 rows is offered; a live order and Day Max never are
  const orders = await q('select status, strategy_id, result_moved, context_moved from v_prunable_paper_order_payloads');
  assert.deepEqual(orders, [{ status: 'filled', strategy_id: 's1', result_moved: '{"venue_metadata": {"a": 1}}', context_moved: '{"quotes": [1]}' }]);
  assert.deepEqual((await q('select payload_moved p from v_prunable_paper_activity_payloads')).map((r) => r.p), ['{"venue_metadata": {"a": 1}}']);

  for (const [table, key, dataset, column] of [['archived_payload_parts', 'payload_receipts', 'model_configs', 'config'],
    ['archived_guarded_payload_parts', 'guarded_payload_receipts', 's10_inputs_payloads', 'hourly']]) {
    const sha = "repeat('a',64)";
    await db.exec(`insert into ${table}(dataset,row_key,column_name,moved_keys,full_sha256,moved_sha256,moved_bytes,archived_at) values
      ('${dataset}','["x","2026-12-01"]','${column}','{b,"c d"}',${sha},repeat('b',64),9,now()-interval '3 days'),
      ('${dataset}','k2','${column}',null,${sha},${sha},9,now()-interval '3 days'),
      ('${dataset}','k3','${column}',null,${sha},${sha},9,now())`);
    const call = async (args) => (await q(`select prune_${key}(${args}) r`))[0].r;
    const seen = await q(`select receipt_id,row_key,moved_keys from v_prunable_${key} order by row_key`);
    assert.equal(seen.length, 2); assert.equal(new Set(seen.map((r) => r.receipt_id)).size, 2);
    assert.deepEqual(JSON.parse(seen.find((r) => r.row_key !== 'k2').moved_keys), ['b', 'c d']);
    await assert.rejects(q(`delete from ${table}`), /Append-only/);
    assert.equal((await call('0')).ok, false, 'the floor holds');
    assert.equal((await call('1, null')).ok, false);
    assert.equal((await call('1, false')).ok, false, 'a commit needs the count');
    assert.equal((await call('1, false, null, 3')).ok, false, 'a wrong count deletes nothing');
    assert.equal((await call('1')).would_delete, 2);
    assert.equal((await call('1, false, null, 2')).deleted, 2);
    assert.deepEqual((await q(`select row_key from ${table}`)).map((r) => r.row_key), ['k3'], 'today stays');
    await assert.rejects(q(`delete from ${table}`), /Append-only/);
    for (const role of ['anon', 'authenticated']) {
      assert.equal((await q(`select has_function_privilege('${role}','prune_${key}(integer,boolean,timestamptz,bigint)','execute') x`))[0].x, false);
      assert.equal((await q(`select has_table_privilege('${role}','v_prunable_${key}','select') x`))[0].x, false);
    }
  }
  console.log('archive receipts contracts passed');
  await db.close();
})().catch((e) => { console.error(e); process.exit(1); });
