const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The job log leaves only through the archive, and never with a row a reader
// still asks for: the newest per job and status, an archive receipt, the
// trade ingest mark (sql/ad4_ingest_log_archive.sql).
(async () => {
  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create table public.ingest_log(log_id bigint primary key,job text,started_at timestamptz,finished_at timestamptz,
      status text,rows_written integer,detail jsonb,rows integer,logged_at timestamptz default now());
    create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);`);
  const sql = read('sql/ad4_ingest_log_archive.sql');
  assert.equal(read('supabase/migrations/20261212170000_ingest_log_archive.sql'), sql);
  await db.exec(sql); await db.exec(sql);
  const stable = read('sql/ad4_job_log_stable_cutoff.sql');
  assert.equal(read('supabase/migrations/20261212180000_job_log_stable_cutoff.sql'), stable);
  await db.exec(stable); await db.exec(stable);
  let id = 0;
  const add = (job, status, age, detail = {}, finished = true) => db.query(
    `insert into public.ingest_log(log_id,job,status,detail,started_at,finished_at,logged_at)
     values($1,$2,$3,$4,now()-make_interval(days=>$5),
            case when $6 then now()-make_interval(days=>$5) end,now()-make_interval(days=>$5))`,
    [++id, job, status, JSON.stringify(detail), age, finished]);
  // tick: four old ok runs and one recent; only old ones not newest may go.
  for (const age of [40, 35, 30, 25]) await add('tick', 'ok', age);
  await add('tick', 'ok', 1);
  // a retired job: its only rows are old; the newest per status stays.
  await add('old_job', 'ok', 90); await add('old_job', 'ok', 80); await add('old_job', 'error', 85);
  // archive receipts stay at any age; an archive attention row may go.
  await add('archive_trades', 'ok', 60, { archived_through: '2026-01-01', asset: 'a' });
  await add('archive_trades', 'ok', 50, { asset: 'b' });
  await add('archive_trades', 'attention', 55);
  await add('archive_trades', 'attention', 45);
  await add('archive_trades', 'ok', 2, { archived_through: '2026-02-01' });
  // the trade ingest mark: the newest row with `since` stays even when a newer row lacks it.
  await add('P0.4_trade_history', 'ok', 70, { since: '2026-01-01' });
  await add('P0.4_trade_history', 'ok', 65, { since: '2026-01-02' });
  await add('P0.4_trade_history', 'ok', 20);
  await add('P0.4_trade_history', 'ok', 3);
  // a run with no finished_at: newest under nulls-first orders stays.
  await add('page', 'running', 30, {}, false); await add('page', 'running', 29);
  const one = async q => (await db.query(q)).rows[0];
  const prune = async args => (await one(`select public.prune_ingest_log(${args}) r`)).r;
  const ids = async () => (await db.query('select log_id from ingest_log order by log_id')).rows.map(r => Number(r.log_id));
  const before = await ids();
  assert.equal((await prune('15,true')).ok, false);
  assert.equal((await prune('16,null')).ok, false);
  assert.equal((await prune('16,false')).ok, false);
  const cut = (await one(`select (now()-interval '16 days')::text c`)).c;
  const dry = await prune(`16,true,'${cut}'`);
  // A row goes only when a row superseding it is itself past the cutoff:
  // tick 40, 35, 30 (25 is the newest before the cutoff, 1 the newest); old_job
  // ok 90 (80 supersedes it); the older archive attention row; P0.4 at 70 days
  // (65 is the mark). P0.4 at 20 stays: only the 3-day row supersedes it.
  // Both page rows stay.
  const offeredAt = async c => (await db.query(`select log_id from v_prunable_ingest_log
    where prunable_after < '${c}' order by log_id`)).rows.map(r => Number(r.log_id));
  const offered = await offeredAt(cut);
  assert.equal(dry.would_delete, offered.length);
  assert.deepEqual(offered, [1, 2, 3, 6, 11, 14]);
  // New runs after the export change nothing at that cutoff: a recurring error
  // for old_job, a new tick, a new trade ingest without `since`.
  await add('old_job', 'error', 0); await add('tick', 'ok', 0); await add('P0.4_trade_history', 'ok', 0);
  await add('page', 'running', 0);
  assert.deepEqual(await offeredAt(cut), offered);
  assert.equal((await prune(`16,true,'${cut}'`)).would_delete, offered.length);
  assert.equal((await prune(`16,false,null,${offered.length + 1}`)).ok, false);
  assert.deepEqual((await ids()).filter(x => before.includes(x)), before);
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select * from v_prunable_ingest_log'));
    await assert.rejects(db.query('select prune_ingest_log(16,true)'));
    await db.exec('reset role');
  }
  const added = (await ids()).filter(x => !before.includes(x));
  const done = await prune(`16,false,'${cut}',${offered.length}`);
  assert.equal(done.deleted, offered.length);
  assert.deepEqual(await ids(), before.filter(x => !offered.includes(x)).concat(added));
  assert.equal((await prune(`16,true,'${cut}'`)).would_delete, 0);
  // what readers ask for is unchanged
  assert.equal((await one(`select detail->>'since' s from ingest_log where job='P0.4_trade_history'
    and detail->>'since' is not null order by logged_at desc nulls last, log_id desc limit 1`)).s, '2026-01-02');
  assert.equal((await one(`select count(*)::int n from ingest_log where job='archive_trades' and status='ok'`)).n, 3);
  assert.equal((await one(`select count(*)::int n from ingest_log where job='old_job' and logged_at < now()-interval '1 day'`)).n, 2);
  assert.equal((await one(`select cadence_minutes::int c from job_sla where job='archive_job_log'`)).c, 1440);
  await assert.rejects(db.query(`select request_reclaim('bands')`), /not a table the archive prunes/);
  await db.close();
  console.log('job-log-archive: window, stable cutoff, newest per job and status, archive receipts, trade mark, exact count and role contracts passed');
})().catch(e => { console.error(e); process.exit(1); });
