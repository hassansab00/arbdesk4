const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// A non-served city validation report stores only the parts that differ from
// the served report of its city and checkpoint, and v_city_prediction_validation
// puts the rest back (sql/ad4_city_validation_trim.sql, 24 Dec). Three proofs:
// the migration's trim of rows already in the table leaves the view's text
// unchanged; it trims exactly what the writer's rule
// (scripts/city_validation_share.py) trims; and the writer's stored rows read
// back through the view, as the browser's role, as the full reports.
const SQL = read('sql/ad4_city_validation_trim.sql');
assert.equal(read('supabase/migrations/20261224110000_city_validation_trim.sql'), SQL,
  'migration and reinstall are the same SQL');
const ORIGIN = read('supabase/migrations/20261017170738_frozen_city_learning.sql');
const TABLE = ORIGIN.slice(ORIGIN.indexOf('create table if not exists public.derived_city_prediction_validation'),
  ORIGIN.indexOf('create or replace view public.v_wx_frozen_learning'));
assert.match(TABLE, /create or replace view public\.v_city_prediction_validation/);

// Kept as JSON text throughout: JavaScript would read 1.0 as 1, and whether
// the view hands back 1.0 or 1 is part of what is tested.
const ct = (hit, raw = '21.5') => `{"policy":"before-expected-peak-v1","calls":2,"recent_calls":[
  {"date":"2026-12-18","checkpoint":"noon","hit":${hit},"forecast_input":{"raw_max_c":${raw},"source_model":"m\u00e9t\u00e9o"}}],
  "strict":{"n":1,"hits":${hit},"recent_dates":[]}}`;
const report = (city, scope, o = {}) => `{"city":"${city}","scope":"${scope}","horizon":"noon","n":3,"hits":2,
  "hit_rate":0.6666666666666666,"interval95":[0.2,0.9],
  "learning":${o.learning ?? '[{"phase":"noon","params":{"a":1.0,"b":-0.0}}]'},
  "model_selection":${o.selection ?? '{"selected":"wxrd3","fit_at":"2026-12-18","effective":{"active":true}}'},
  "capture_timing":${o.timing ?? ct(1)},
  "observed_peak_timing":${o.peak ?? '{"policy":"reviewed-station-peak-v1","before":{"n":1,"hits":1}}'},
  "recent_dates":${o.dates ?? '[{"date":"2026-12-18","n":1,"hits":1,"pending":null}]'},
  "regression":${o.regression ?? '{"flags":[],"recent":{"n":1}}'},
  "ensemble":[],"early_learning":[],"why":{"weather":{}},"versions":{},
  "learning_pipeline":{"raw_model_fit_through":"2026-10-11"},
  "_payload_sha256":"${scope}-${city}"}`;
const rows = v => `[
  {"city_key":"alpha","checkpoint":"noon","scope":"served","report":${report('alpha', 'served', v)}},
  {"city_key":"alpha","checkpoint":"noon","scope":"wxrd3","report":${report('alpha', 'wxrd3', v)}},
  {"city_key":"alpha","checkpoint":"noon","scope":"wxrd3_raw","report":${report('alpha', 'wxrd3_raw',
    { ...v, learning: '[{"phase":"noon","params":{"a":1,"b":-0.0}}]', timing: ct(0),
      regression: '{"flags":["hit_rate_drop"],"recent":{"n":1}}' })}},
  {"city_key":"alpha","checkpoint":"overall","scope":"served","report":${report('alpha', 'served', { ...v, learning: '[]' })}},
  {"city_key":"alpha","checkpoint":"overall","scope":"wxrd3","report":${report('alpha', 'wxrd3', { ...v, learning: '[]', dates: '[]' })}},
  {"city_key":"beta","checkpoint":"noon","scope":"wxrd3","report":${report('beta', 'wxrd3', v)}},
  {"city_key":"beta","checkpoint":"noon","scope":"wxrd3_raw","report":${report('beta', 'wxrd3_raw', v)}}
]`;
const FIRST = rows({});
const SECOND = rows({ selection: '{"selected":"baseline","fit_at":"2026-12-19","effective":{"active":false}}',
  peak: '{"policy":"reviewed-station-peak-v1","before":{"n":2,"hits":1}}' });

function writer(text) {
  const out = spawnSync('python3', [path.join(root, 'scripts/city_validation_share.py')],
    { input: text, encoding: 'utf8' });
  assert.equal(out.status, 0, out.stderr);
  return out.stdout;
}

const BASE = `create role anon; create role authenticated; create role service_role bypassrls;`;
const LOAD = `insert into public.derived_city_prediction_validation(city_key,checkpoint,scope,as_of,report)
  select r->>'city_key', r->>'checkpoint', r->>'scope', '2026-12-19T02:36:00Z', r->'report'
    from jsonb_array_elements($1::jsonb) r
  on conflict (city_key,checkpoint,scope) do update set report=excluded.report, as_of=excluded.as_of`;
const EXPECT = `create temp table expected as
  select r->>'city_key' city_key, r->>'checkpoint' checkpoint, r->>'scope' scope, (r->'report')::text report
    from jsonb_array_elements($1::jsonb) r`;
const DIFF = (relation) => `select count(*)::int n from (
  (select city_key,checkpoint,scope,report from expected
   except all select city_key,checkpoint,scope,report::text from ${relation})
  union all
  (select city_key,checkpoint,scope,report::text from ${relation}
   except all select city_key,checkpoint,scope,report from expected)) d`;

(async () => {
  // A database without the table: nothing to trim, the probe answers false.
  {
    const db = new PGlite();
    await db.exec(BASE);
    await db.exec(SQL); await db.exec(SQL);
    assert.equal((await db.query('select public.city_validation_trim_ready() r')).rows[0].r, false);
    await db.close();
  }

  const db = new PGlite();
  const one = async (q, p) => (await db.query(q, p)).rows[0];
  await db.exec(BASE);
  await db.exec(TABLE);
  await db.query(LOAD, [FIRST]);
  await db.query(EXPECT, [FIRST]);
  assert.equal((await one(DIFF('public.v_city_prediction_validation'))).n, 0, 'the old view returns the full reports');
  const size = async () => Number((await one(`select sum(pg_column_size(report)) n
    from public.derived_city_prediction_validation where scope<>'served'`)).n);
  const before = await size();

  // The migration trims the rows in place; the view's text is the same.
  await db.exec(SQL);
  assert.equal((await one(DIFF('public.v_city_prediction_validation'))).n, 0, 'the trim changes no reader');
  assert.ok(await size() < before, 'the non-served rows store less');
  assert.equal((await one(`select count(*)::int n from public.derived_city_prediction_validation
    where scope='served' and report ? '_shared_with_served'`)).n, 0, 'served reports stay whole');
  const shared = async (city, checkpoint, scope) => (await one(`select report->'_shared_with_served' s
    from public.derived_city_prediction_validation where city_key=$1 and checkpoint=$2 and scope=$3`,
    [city, checkpoint, scope])).s;
  assert.deepEqual(await shared('alpha', 'noon', 'wxrd3'), ['capture_timing', 'interval95', 'learning',
    'learning_pipeline', 'model_selection', 'observed_peak_timing', 'recent_dates', 'regression', 'why']);
  // 1 is not 1.0 as text (Python writes an int and a float apart); an empty
  // array or object is never shared.
  assert.deepEqual(await shared('alpha', 'noon', 'wxrd3_raw'), ['interval95', 'learning_pipeline',
    'model_selection', 'observed_peak_timing', 'recent_dates', 'why']);
  assert.equal(await shared('beta', 'noon', 'wxrd3'), null, 'no served row, nothing shared');
  assert.equal((await one(`select report->'learning' l from public.v_city_prediction_validation
    where city_key='alpha' and checkpoint='noon' and scope='wxrd3_raw'`)).l[0].params.a, 1);

  // The migration's trim is the writer's: the same stored text, row for row.
  await db.exec('drop table expected');
  await db.query(EXPECT, [writer(FIRST)]);
  assert.equal((await one(DIFF('public.derived_city_prediction_validation'))).n, 0,
    'the migration stores what city_validation_share.store_rows stores');

  // Re-run: nothing left to trim, nothing changes.
  const stored = (await db.query(`select * from public.derived_city_prediction_validation order by 1,2,3`)).rows;
  await db.exec(SQL);
  assert.deepEqual((await db.query(`select * from public.derived_city_prediction_validation order by 1,2,3`)).rows, stored);

  // The writer's next run: its stored rows, read as the browser reads them,
  // are the full reports.
  await db.query(LOAD, [writer(SECOND)]);
  await db.exec('drop table expected');
  await db.query(EXPECT, [SECOND]);
  await db.exec('grant select on expected to anon; set role anon');
  assert.equal((await one(DIFF('public.v_city_prediction_validation'))).n, 0, 'the browser reads the full reports');
  assert.equal((await one(`select report->'model_selection'->>'selected' s from public.v_city_prediction_validation
    where city_key='alpha' and checkpoint='noon' and scope='wxrd3'`)).s, 'baseline');
  await assert.rejects(db.query('select public.city_validation_trim_ready()'), /permission denied/);
  await db.exec('reset role');
  await db.exec('set role service_role');
  assert.equal((await one('select public.city_validation_trim_ready() r')).r, true);
  await db.exec('reset role');

  await db.close();
  console.log('city-validation-trim: ok');
})().catch(e => { console.error(e); process.exit(1); });
