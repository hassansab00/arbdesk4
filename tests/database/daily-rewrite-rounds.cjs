const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');

// The daily rewrite rounds (supabase/migrations/20261226160000, 21 Dec) apply
// cleanly on a database without pg_cron and schedule nothing there: the
// migration and the round planner both stop at the missing scheduler.
const SQL = fs.readFileSync(path.join(root, 'supabase/migrations/20261226160000_daily_rewrite_rounds.sql'), 'utf8');

(async () => {
  const db = new PGlite();
  await db.exec("create schema if not exists arbdesk_private; create role anon; create role authenticated; create role service_role;");
  await db.exec(SQL);
  await db.exec(SQL); // re-runnable
  const planned = await db.query(
    "select arbdesk_private.schedule_rewrite_round('d22', timestamptz '2026-12-22 04:50:00+00') as n");
  assert.equal(planned.rows[0].n, 0, 'nothing is scheduled without pg_cron');
  await assert.rejects(
    db.query("select arbdesk_private.schedule_rewrite_round('d22; drop', now())"),
    /bad round name/);
  console.log('daily rewrite rounds: applies and schedules nothing without pg_cron');
  await db.close();
})().catch(e => { console.error(e); process.exit(1); });
