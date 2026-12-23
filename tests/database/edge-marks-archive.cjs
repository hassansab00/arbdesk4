// Old edge marks leave through the archive (Hassan, 23 Dec: keep 30 days).
const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');

const SQL = fs.readFileSync(path.join(__dirname, '..', '..', 'supabase', 'migrations',
  '20261230010000_old_edge_marks_leave.sql'), 'utf-8');

(async () => {
  const db = new PGlite();
  await db.exec(`
    create role anon; create role authenticated; create role service_role;
    create table cities (city_key text primary key, timezone text);
    create table markets (market_id int primary key, city_key text, resolution_date date);
    create table bands (band_id uuid primary key, market_id int);
    create table edges (edge_id bigint, band_id uuid, side text, computed_at timestamptz, market_price numeric);
    create table derived_edge_marks (band_id uuid, mark text, cutoff_at timestamptz, computed_at timestamptz,
      market_price numeric, edge_id bigint, source text default 'edges', frozen_at timestamptz default now(),
      primary key (band_id, mark));
    create view v_edge_marks_live as select band_id, 'eve'::text mark, now() cutoff_at, edge_id, computed_at, market_price from edges;
    insert into cities values ('london','Europe/London');
    insert into markets values (1,'london',current_date-60), (2,'london',current_date-5);
    insert into bands values ('00000000-0000-0000-0000-000000000001',1), ('00000000-0000-0000-0000-000000000002',2);
    insert into edges select row_number() over (), band_id, 'YES', now() - interval '90 days', 0.4 from bands;
    insert into derived_edge_marks (band_id, mark, cutoff_at, computed_at, market_price) values
      ('00000000-0000-0000-0000-000000000001','eve', now()-interval '61 days', now()-interval '61 days', 0.4),
      ('00000000-0000-0000-0000-000000000001','day', now()-interval '60 days', now()-interval '60 days', 0.4),
      ('00000000-0000-0000-0000-000000000002','eve', now()-interval '6 days', now()-interval '6 days', 0.5);
  `);
  await db.exec(SQL);
  await db.exec(SQL); // re-runnable

  const q = async (sql) => (await db.query(sql)).rows;
  const call = async (args) => (await q(`select prune_edge_marks(${args}) r`))[0].r;

  // Only the last 31 days can be frozen again.
  const live = await q(`select distinct band_id::text b from v_edge_marks_live`);
  assert.deepEqual(live.map((r) => r.b), ['00000000-0000-0000-0000-000000000002']);
  assert.equal((await q(`select count(*)::int n from v_prunable_edge_marks where cutoff_at < now()-interval '32 days'`))[0].n, 2);

  assert.equal((await call('31')).ok, false, 'the floor holds');
  assert.equal((await call('32, false')).ok, false, 'a commit needs the count');
  assert.equal((await call('32, false, null, 3')).ok, false, 'a wrong count deletes nothing');
  assert.equal((await call(`32, false, now(), 3`)).ok, false, 'a later cutoff is held at the floor');
  assert.equal((await call('32')).would_delete, 2);
  assert.equal((await call('32, false, null, 2')).deleted, 2);
  assert.equal((await q('select count(*)::int n from derived_edge_marks'))[0].n, 1);
  assert.equal((await q(`select has_function_privilege('anon','prune_edge_marks(integer,boolean,timestamptz,bigint)','execute') x`))[0].x, false);
  console.log('edge marks archive contracts passed');
  await db.close();
})().catch((e) => { console.error(e); process.exit(1); });
