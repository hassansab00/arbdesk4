// Labels no row names, and the paused study's questions, leave through the archive (26 Dec).
const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs'), path = require('path'), assert = require('node:assert/strict');
const SQL = fs.readFileSync(path.join(__dirname, '..', '..', 'supabase/migrations/20261231090000_labels_and_polls_leave.sql'), 'utf-8');

(async () => {
  const db = new PGlite(), q = async (s) => (await db.query(s)).rows;
  await db.exec(`create role anon; create role authenticated; create role service_role;`);
  await db.exec(SQL);                       // an empty database: nothing to do, no error
  await db.exec(`
    create table model_versions (version_id uuid primary key default gen_random_uuid(), kind text, label text, config jsonb default '{}',
      structural boolean, active boolean, created_at timestamptz default now());
    create table band_probabilities (prob_id bigserial primary key, forecast_version uuid references model_versions, calibration_version uuid);
    create table marks (id int, forecast_version uuid);
    create table odd_name (id int, came_from uuid references model_versions);
    create table text_name (id int, forecast_version text);
    insert into model_versions (kind, label, config, created_at) values
      ('forecast','free','{}',now()-interval '9 days'), ('forecast','free too','{}',now()-interval '8 days'),
      ('forecast','young','{}',now()-interval '3 days'), ('forecast','priced','{}',now()-interval '9 days'),
      ('forecast','marked','{}',now()-interval '9 days'), ('forecast','by key','{}',now()-interval '9 days'),
      ('forecast','has config','{"a":1}',now()-interval '9 days'), ('calibration','T','{}',now()-interval '9 days');
    insert into band_probabilities (forecast_version) select version_id from model_versions where label='priced';
    insert into marks select 1, version_id from model_versions where label='marked';
    insert into odd_name select 1, version_id from model_versions where label='by key';
    create table focus_obs_polls (request_id bigint primary key, source text, stations text[], asked_at timestamptz, answered_at timestamptz,
      status_code int, timed_out boolean, error text, n_reports int, n_new int, read_at timestamptz, n_asked int, books_error text);
    insert into focus_obs_polls (request_id, source, stations, asked_at) values
      (1,'awc','{KSEA,"K A"}',now()-interval '5 days'), (2,'clob_books','{KSEA}',now()-interval '4 days'), (3,'awc','{KSEA}',now()-interval '1 day');
    create table settings (key text, value jsonb);
    insert into settings values ('workflow_schedules','{"P2.11_focus_obs":{"mode":"auto","every_minutes":0},"other":{"mode":"auto"}}');`);
  await db.exec(SQL);
  const mode = async () => (await q(`select value->'P2.11_focus_obs' v from settings`))[0].v;
  assert.deepEqual(await mode(), { mode: 'manual', every_minutes: 0, paused_26_dec: true });
  await db.exec(`update settings set value=jsonb_set(value,'{P2.11_focus_obs,mode}','"auto"')`);
  await db.exec(SQL);                       // re-runnable, and it does not undo his switch
  assert.equal((await mode()).mode, 'auto');
  assert.equal((await q(`select value->'other'->>'mode' m from settings`))[0].m, 'auto');

  assert.deepEqual((await q('select label from v_prunable_model_labels order by 1')).map((r) => r.label), ['free', 'free too', 'young']);
  assert.equal(JSON.parse((await q(`select record from v_prunable_model_labels where label='free'`))[0].record).label, 'free');
  assert.deepEqual(JSON.parse((await q('select stations from v_prunable_focus_polls where request_id=1'))[0].stations), ['KSEA', 'K A']);
  assert.equal((await q(`select count(*)::int n from pg_indexes where indexname in ('idx_ver_band_probabilities_forecast_version','idx_ver_odd_name_came_from')`))[0].n, 2);

  for (const [fn, view, floor, gone, table, left] of [
    ['prune_model_labels', 'v_prunable_model_labels', 7, 2, 'model_versions', 6],
    ['prune_focus_polls', 'v_prunable_focus_polls', 2, 2, 'focus_obs_polls', 1]]) {
    const call = async (args) => (await q(`select ${fn}(${args}) r`))[0].r;
    assert.equal((await call(`${floor - 1}`)).ok, false, 'the floor holds');
    assert.equal((await call(`${floor}, null`)).ok, false);
    assert.equal((await call(`${floor}, false`)).ok, false, 'a commit needs the count');
    assert.equal((await call(`${floor}, false, null, 9`)).ok, false, 'a wrong count deletes nothing');
    assert.equal((await call(`${floor}`)).would_delete, gone);
    assert.equal((await call(`${floor}, false, null, ${gone}`)).deleted, gone);
    assert.equal((await q(`select count(*)::int n from ${table}`))[0].n, left);
    for (const role of ['anon', 'authenticated']) {
      assert.equal((await q(`select has_function_privilege('${role}','${fn}(integer,boolean,timestamptz,bigint)','execute') x`))[0].x, false);
      assert.equal((await q(`select has_table_privilege('${role}','${view}','select') x`))[0].x, false);
    }
  }
  console.log('labels and polls contracts passed');
  await db.close();
})().catch((e) => { console.error(e); process.exit(1); });
