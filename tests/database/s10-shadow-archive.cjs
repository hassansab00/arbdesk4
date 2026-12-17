const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// S10's shadow calls leave only through the archive, only once the lineup's
// week is behind them, never a row the mirror may not have yet, never while a
// live decision names one (the offered set not moving when a decision
// retires), and only by claiming the append-only guard's archive exemption
// (sql/ad4_s10_shadow_archive.sql, 17 Dec).
(async () => {
  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
    begin
      if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
      raise exception 'Append-only record; write a linked correction instead';
    end $$;
    create table public.decisions(decision_id bigint primary key,prediction_id uuid,prediction_source text);
    create table public.proprietary_data_manifests(dataset text);
    create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
    create table public.ingest_log(job text,status text,detail jsonb);
    create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
      as $$ insert into public.ingest_log values(j,s,d) $$;`);

  // Without the table (a fresh install from sql/ alone) the file installs and
  // the prune refuses rather than fail.
  const sql = read('sql/ad4_s10_shadow_archive.sql');
  assert.equal(read('supabase/migrations/20261217110000_s10_shadow_archive.sql'), sql);
  await db.exec(sql);
  const one = async q => (await db.query(q)).rows[0];
  const prune = async args => (await one(`select public.prune_s10_shadow(${args}) r`)).r;
  const missing = await prune('7,true');
  assert.equal(missing.ok, false); assert.match(missing.error, /not installed/);

  for (const m of ['20260924000000_prediction_checkpoints.sql', '20260927090000_s10_shadow_observe.sql'])
    await db.exec(read(`supabase/migrations/${m}`));
  // frozen_at: 20261017170738 adds it to all three checkpoint tables.
  await db.exec(`alter table public.s10_shadow_checkpoints add column frozen_at timestamptz`);
  await db.exec(sql); await db.exec(sql);

  const add = async (city, ageDays, decidedDaysAgo = ageDays, version = 'rd1:2026-09-25:f5372ebb05') => {
    const r = await db.query(`insert into public.s10_shadow_checkpoints
      (city_key,target_date,checkpoint,decided_at,local_decision_time,model_hour,model_version,contract,
       probs,top_band_id,top_prob,median_c,q10_c,q90_c,running_max_c,inputs)
      values($1,current_date-$2::int,'noon',now()-make_interval(days=>$3),
             (now()-make_interval(days=>$3))::timestamp,12,$4,'s10-contract-v1',
             '{"b1":0.5,"b2":0.5}','b1',0.5,21.0,19.5,23.0,18.0,'{"hour":12}')
      returning checkpoint_id`, [city, ageDays, decidedDaysAgo, version]);
    return r.rows[0].checkpoint_id;
  };
  const a90 = await add('london', 90);
  const a40 = await add('paris', 40, 40, 'rd3:2026-09-25:555719d4a1');
  const named = await add('madrid', 20);
  const a8 = await add('rome', 8);
  const a7 = await add('oslo', 7);
  const a6 = await add('berlin', 6);
  await add('london', 1);
  await db.query(`insert into public.decisions values(1,$1,'s10_shadow_checkpoints'),
                   (2,$2,'prediction_checkpoints')`, [named, a40]);
  const left = async () => (await db.query('select checkpoint_id from s10_shadow_checkpoints')).rows.map(r => r.checkpoint_id);

  // The floor, an explicit dry run, and the archive's count are required.
  assert.equal((await prune('6,true')).ok, false);
  assert.equal((await prune('7,null')).ok, false);
  assert.equal((await prune('7,false')).ok, false);
  // The append-only guard still refuses a plain delete.
  await assert.rejects(db.query(`delete from s10_shadow_checkpoints where checkpoint_id='${a90}'`));

  // At 7 days: 90, 40 (rd3 too: every version leaves), the decision-named 20
  // and 8 are offered; 7 and 6 are inside the lineup's week.
  const offered = async c => (await db.query(`select checkpoint_id from v_prunable_s10_shadow
    where target_date < current_date-${c} order by target_date`)).rows.map(r => r.checkpoint_id);
  assert.deepEqual(await offered(7), [a90, a40, named, a8]);
  // Every column of the table is in the view, frozen_at included.
  const cols = async rel => (await db.query(`select column_name from information_schema.columns
    where table_schema='public' and table_name=$1 order by column_name`, [rel])).rows.map(r => r.column_name);
  assert.deepEqual(await cols('v_prunable_s10_shadow'), await cols('s10_shadow_checkpoints'));
  const dry = await prune('7,true');
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, 4); assert.equal(dry.named_by_decision, 1);
  // A later cutoff cannot widen the delete: p_before is clamped to the floor.
  assert.equal((await prune(`7,true,current_date`)).would_delete, 4);
  assert.equal((await prune('7,false,null,5')).ok, false);
  // While a live decision names a doomed call, a committed prune refuses and
  // deletes nothing (40's decision names another record and does not count).
  const held = await prune('7,false,null,4');
  assert.equal(held.ok, false); assert.equal(held.named_by_decision, 1);
  assert.equal((await left()).length, 7);
  // A manifest that hashed this dataset stops the prune.
  await db.exec(`insert into proprietary_data_manifests values('s10_shadow')`);
  assert.equal((await prune('7,true')).ok, false);
  await db.exec(`delete from proprietary_data_manifests`);

  // The decisions archive retires that decision between this export and this
  // prune: the same 4 are still offered, so the exported count goes through.
  await db.exec(`delete from public.decisions where decision_id=1`);
  assert.deepEqual(await offered(7), [a90, a40, named, a8]);
  const done = await prune('7,false,null,4');
  assert.equal(done.ok, true); assert.equal(done.deleted, 4);
  const after = await left();
  for (const gone of [a90, a40, named, a8]) assert.ok(!after.includes(gone));
  for (const kept of [a7, a6]) assert.ok(after.includes(kept));
  // The exemption was transaction-local: the guard refuses again.
  await assert.rejects(db.query(`delete from s10_shadow_checkpoints where checkpoint_id='${a7}'`));

  // A row dated past the cutoff but decided since yesterday's UTC midnight
  // may not be in the mirror yet: the prune refuses and deletes nothing.
  const young = await add('lima', 9, 0);
  const unmirrored = await prune('7,true');
  assert.equal(unmirrored.ok, false); assert.match(unmirrored.error, /mirror/);
  assert.equal((await prune('7,false,null,1')).ok, false);
  assert.ok((await left()).includes(young));

  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select * from v_prunable_s10_shadow'));
    await assert.rejects(db.query('select prune_s10_shadow(7,true)'));
    await db.exec('reset role');
  }
  assert.equal((await one(`select public.request_reclaim('s10_shadow_checkpoints') r`)).r.ok, true);
  assert.equal((await one(`select public.request_reclaim('prediction_checkpoints') r`)).r.ok, true);
  await assert.rejects(db.query(`select public.request_reclaim('s10_day1_inputs')`));
  assert.equal((await one(`select cadence_minutes c from job_sla where job='archive_s10_shadow'`)).c, 1440);
  console.log('s10-shadow-archive: ok');
})().catch(e => { console.error(e); process.exit(1); });
