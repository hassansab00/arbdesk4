const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');

// The daily rewrite rounds (supabase/migrations/20261227115000, 21 Dec).
// Without pg_cron the migration and the round planner schedule nothing. With a
// stand-in for pg_cron's cron.job and cron.schedule, the migration plans the
// rounds still ahead, and a planner called by its own _plan job schedules one
// VACUUM FULL per table of 1 MiB or more, biggest first, then the size receipt.
const SQL = fs.readFileSync(path.join(root, 'supabase/migrations/20261227115000_daily_rewrite_rounds.sql'), 'utf8');
// The last week's round (20270102090000): same slots, job names the 31 Dec
// cleanup unschedules, tables of 256 KiB or more.
const FINAL = fs.readFileSync(path.join(root, 'supabase/migrations/20270102090000_sealed_calls_are_not_asked_again.sql'), 'utf8')
  .match(/create or replace function arbdesk_private\.schedule_final_rewrite_round[\s\S]*?end \$fn\$;/)[0];
const ROLES = 'create role anon; create role authenticated; create role service_role;';

(async () => {
  {
    const db = new PGlite();
    await db.exec(`create schema if not exists arbdesk_private; ${ROLES}`);
    await db.exec(SQL);
    await db.exec(SQL); // re-runnable
    const planned = await db.query(
      "select arbdesk_private.schedule_rewrite_round('d22', timestamptz '2026-12-22 04:50:00+00') as n");
    assert.equal(planned.rows[0].n, 0, 'nothing is scheduled without pg_cron');
    await assert.rejects(
      db.query("select arbdesk_private.schedule_rewrite_round('d22; drop', now())"),
      /bad round name/);
    await db.close();
  }
  {
    const db = new PGlite();
    await db.exec(`create schema if not exists arbdesk_private; ${ROLES}
      create schema cron;
      create table cron.job (jobid serial primary key, jobname text unique, schedule text, command text);
      create function cron.schedule(n text, s text, c text) returns bigint language sql as
        $$ insert into cron.job (jobname, schedule, command) values (n, s, c) returning jobid::bigint $$;
      insert into cron.job (jobname, schedule, command) values ('ad4_rewrite_dec_cleanup', '50 23 27 12 *', 'x');
      create function public.log_ingest(text, text, integer, jsonb) returns void language sql as $$ select $$;
      create function public.storage_pressure() returns jsonb language sql as $$ select '{}'::jsonb $$;
      create table public.big_one (x text);
      insert into public.big_one select repeat(md5(g::text), 40) from generate_series(1, 2000) g;
      create table arbdesk_private.big_two (x text);
      insert into arbdesk_private.big_two select repeat(md5(g::text), 20) from generate_series(1, 2000) g;
      create table public.small_one (x int);`);
    await db.exec(SQL);
    const plans = (await db.query(
      "select jobname, command from cron.job where jobname like '%\\_plan' order by jobname")).rows;
    // applied now (21 Dec or later in a test run): only rounds whose planner is over an hour ahead
    for (const p of plans) assert.match(p.jobname, /^ad4_rewrite_dec_d2[2356]_plan$/);
    // the planner, as its own _plan job calls it: that job must not read as already scheduled
    await db.exec(`insert into cron.job (jobname, schedule, command)
      values ('ad4_rewrite_dec_d99_plan', '40 4 22 12 *', 'x')`);
    const n = (await db.query(
      "select arbdesk_private.schedule_rewrite_round('d99', timestamptz '2026-12-22 04:50:00+00') as n")).rows[0].n;
    assert.equal(n, 2, 'one slot for each table of 1 MiB or more');
    const jobs = (await db.query(
      "select jobname, schedule, command from cron.job where jobname like 'ad4\\_rewrite\\_dec\\_d99\\_%' order by jobid")).rows;
    assert.deepEqual(jobs.map(j => j.jobname),
      ['ad4_rewrite_dec_d99_plan', 'ad4_rewrite_dec_d99_1', 'ad4_rewrite_dec_d99_2', 'ad4_rewrite_dec_d99_size']);
    assert.equal(jobs[1].command, 'VACUUM (FULL, ANALYZE) public.big_one');
    assert.equal(jobs[2].command, 'VACUUM (FULL, ANALYZE) arbdesk_private.big_two');
    assert.equal(jobs[1].schedule, '50 4 22 12 *');
    assert.equal(jobs[2].schedule, '53 4 22 12 *');
    assert.match(jobs[3].command, /'rewrite_rounds'/);
    // a second call finds the round scheduled and adds nothing
    const again = (await db.query(
      "select arbdesk_private.schedule_rewrite_round('d99', timestamptz '2026-12-22 04:50:00+00') as n")).rows[0].n;
    assert.equal(again, 0);
    await db.exec(FINAL);
    await db.exec("insert into cron.job (jobname, schedule, command) values ('ad4_rewrite_fin_r28_plan', '28 5 28 12 *', 'x')");
    const final = async () => (await db.query(
      "select arbdesk_private.schedule_final_rewrite_round('r28', timestamptz '2026-12-28 05:28:00+00') as n")).rows[0].n;
    assert.equal(await final(), 2);
    assert.equal(await final(), 0, 'a second call adds nothing');
    assert.deepEqual((await db.query(
      "select jobname, schedule, command from cron.job where jobname ~ '^ad4_rewrite_fin_r28_([0-9]+|size)$' order by jobid")).rows.map(j => [j.jobname, j.schedule]),
      [['ad4_rewrite_fin_r28_1', '28 5 28 12 *'], ['ad4_rewrite_fin_r28_2', '50 5 28 12 *'], ['ad4_rewrite_fin_r28_size', '0 6 28 12 *']]);
    await db.close();
  }
  console.log('daily rewrite rounds: nothing without pg_cron; a planner called by its own job schedules the round');
})().catch(e => { console.error(e); process.exit(1); });
