const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The scheduler's run history leaves only through the archive, a week after
// each run started (sql/ad4_scheduler_run_archive.sql). The harness has no
// pg_cron, so a stand-in cron schema with the two tables the view reads.
const SQL = read('sql/ad4_scheduler_run_archive.sql');
assert.equal(read('supabase/migrations/20261216090000_scheduler_run_archive.sql'), SQL);

(async () => {
  // Without pg_cron: no view, and the prune refuses.
  {
    const db = new PGlite();
    await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
      create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);`);
    await db.exec(SQL); await db.exec(SQL);
    const r = (await db.query(`select public.prune_scheduler_runs(7,true) r`)).rows[0].r;
    assert.equal(r.ok, false);
    assert.equal(r.error, 'pg_cron is not installed here');
  }

  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
    create schema cron;
    create table cron.job(jobid bigint primary key,jobname text);
    create table cron.job_run_details(jobid bigint,runid bigint primary key,job_pid int,database text,
      username text,command text,status text,return_message text,start_time timestamptz,end_time timestamptz);
    insert into cron.job values (1,'ad4_tick'),(2,'ad4_page_cache');`);
  await db.exec(SQL); await db.exec(SQL);
  let id = 0;
  const add = (job, age) => db.query(
    `insert into cron.job_run_details(jobid,runid,command,status,return_message,start_time,end_time)
     values($1,$2,'select 1','succeeded','1 row',now()-make_interval(days=>$3),now()-make_interval(days=>$3))`,
    [job, ++id, age]);
  for (const age of [30, 20, 10, 8]) await add(1, age);
  for (const age of [6, 1, 0]) await add(1, age);
  await add(9, 15);  // a job since unscheduled: offered, with no name
  await add(2, 3);
  await db.query(`insert into cron.job_run_details(jobid,runid,status) values (1,${++id},'starting')`);

  const one = async q => (await db.query(q)).rows[0];
  const prune = async args => (await one(`select public.prune_scheduler_runs(${args}) r`)).r;
  const ids = async () => (await db.query('select runid from cron.job_run_details order by runid')).rows.map(r => Number(r.runid));

  assert.equal((await prune('6,true')).ok, false);
  assert.equal((await prune('7,null')).ok, false);
  assert.equal((await prune('7,false')).ok, false);
  const dry = await prune('7,true');
  assert.equal(dry.ok, true);
  assert.equal(dry.would_delete, 5);
  const named = (await db.query(`select jobname from public.v_prunable_scheduler_runs where runid=8`)).rows[0];
  assert.equal(named.jobname, null);
  assert.equal((await one(`select jobname from public.v_prunable_scheduler_runs where runid=1`)).jobname, 'ad4_tick');

  // A later p_before cannot reach inside the week.
  const late = await prune(`7,true,now()`);
  assert.equal(late.would_delete, 5);

  const before = await ids();
  const wrong = await prune('7,false,null,4');
  assert.equal(wrong.ok, false);
  assert.equal(wrong.error, 'archive row count mismatch');
  assert.deepEqual(await ids(), before);

  const done = await prune('7,false,null,5');
  assert.equal(done.ok, true);
  assert.equal(done.deleted, 5);
  assert.deepEqual(await ids(), [5, 6, 7, 9, 10]);

  // Service role only.
  const g = await db.query(`select has_function_privilege('anon','public.prune_scheduler_runs(integer,boolean,timestamptz,bigint)','execute') a,
    has_function_privilege('service_role','public.prune_scheduler_runs(integer,boolean,timestamptz,bigint)','execute') s,
    has_table_privilege('anon','public.v_prunable_scheduler_runs','select') va,
    has_table_privilege('service_role','public.v_prunable_scheduler_runs','select') vs`);
  assert.deepEqual(g.rows[0], { a: false, s: true, va: false, vs: true });
  assert.equal((await one(`select cadence_minutes from public.job_sla where job='archive_scheduler_runs'`)).cadence_minutes, 1440);
  console.log('scheduler-run-archive: ok');
})().catch(e => { console.error(e); process.exit(1); });
