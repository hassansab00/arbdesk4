const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The engine variants' shadow calls leave only through the archive, only once
// forward_audit's 35 days are behind them, never while a live decision names
// one, the offered set never moving when a decision retires, and only by claiming the append-only guard's archive exemption
// (sql/ad4_variant_shadow_archive.sql).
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
  for (const m of ['20260924000000_prediction_checkpoints.sql', '20261004180000_engine_variants_in_shadow.sql'])
    await db.exec(read(`supabase/migrations/${m}`));
  await db.exec(`alter table public.variant_shadow_checkpoints
    add column station text, add column corrected_centre_c numeric, add column corrected_width_c numeric,
    add column corrected_version text, add column corrected_width_version text,
    add column corrected_computed_at timestamptz, add column corrected_lead_days integer,
    add column corrected_n_sources integer`);
  const sql = read('sql/ad4_variant_shadow_archive.sql');
  assert.equal(read('supabase/migrations/20261213130000_variant_shadow_archive.sql'), sql);
  await db.exec(sql); await db.exec(sql);

  const ids = [];
  const add = async (city, ageDays, decidedDaysAgo = ageDays) => {
    const r = await db.query(`insert into public.variant_shadow_checkpoints
      (city_key,target_date,checkpoint,variant,variant_version,engine_version,
       day_ahead_centre_c,day_ahead_sigma_c,day_ahead_priced_at,unit,probs,top_band_id,top_prob,decided_at)
      values($1,current_date-$2::int,'noon','da_floor','da_floor:v1','git:abc',21.2,1.4,
             now()-make_interval(days=>$3)-interval '1 day','C','{"b1":0.5,"b2":0.5}','b1',0.5,
             now()-make_interval(days=>$3))
      returning shadow_id`, [city, ageDays, decidedDaysAgo]);
    ids.push(r.rows[0].shadow_id); return r.rows[0].shadow_id;
  };
  const a90 = await add('london', 90);
  const a60 = await add('paris', 60);
  const named = await add('madrid', 50);
  const a37 = await add('rome', 37);
  const a36 = await add('oslo', 36);
  const a35 = await add('berlin', 35);
  await add('london', 1);
  await db.query(`insert into public.decisions values(1,$1,'variant_shadow_checkpoints'),
                   (2,$2,'prediction_checkpoints')`, [named, a60]);
  const one = async q => (await db.query(q)).rows[0];
  const prune = async args => (await one(`select public.prune_variant_shadow(${args}) r`)).r;
  const left = async () => (await db.query('select shadow_id from variant_shadow_checkpoints')).rows.map(r => r.shadow_id);

  // The floor, an explicit dry run, and the archive's count are required.
  assert.equal((await prune('35,true')).ok, false);
  assert.equal((await prune('36,null')).ok, false);
  assert.equal((await prune('36,false')).ok, false);
  // The append-only guard still refuses a plain delete.
  await assert.rejects(db.query(`delete from variant_shadow_checkpoints where shadow_id='${a90}'`));

  // At 36 days: 90, 60, the decision-named 50 and 37 are offered; 36 and 35
  // are inside the window. Who names a call does not move the offered set.
  const offered = async c => (await db.query(`select shadow_id from v_prunable_variant_shadow
    where target_date < current_date-${c} order by target_date`)).rows.map(r => r.shadow_id);
  assert.deepEqual(await offered(36), [a90, a60, named, a37]);
  const dry = await prune('36,true');
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, 4); assert.equal(dry.named_by_decision, 1);
  // A later cutoff cannot widen the delete: p_before is clamped to the floor.
  assert.equal((await prune(`36,true,current_date`)).would_delete, 4);
  assert.equal((await prune('36,false,null,5')).ok, false);
  // While a live decision names a doomed call, a committed prune refuses and
  // deletes nothing (60's decision names another record and does not count).
  const held = await prune('36,false,null,4');
  assert.equal(held.ok, false); assert.equal(held.named_by_decision, 1);
  assert.equal((await left()).length, 7);
  // A manifest that hashed this dataset stops the prune.
  await db.exec(`insert into proprietary_data_manifests values('variant_shadow')`);
  assert.equal((await prune('36,true')).ok, false);
  await db.exec(`delete from proprietary_data_manifests`);

  // Codex on PR #571: the decisions archive retires that decision after this
  // export counted 4 rows and before this prune. The same 4 are still offered,
  // so the prune of the exported count goes through.
  await db.exec(`delete from public.decisions where decision_id=1`);
  assert.deepEqual(await offered(36), [a90, a60, named, a37]);
  const done = await prune('36,false,null,4');
  assert.equal(done.ok, true); assert.equal(done.deleted, 4);
  const after = await left();
  for (const gone of [a90, a60, named, a37]) assert.ok(!after.includes(gone));
  for (const kept of [a36, a35]) assert.ok(after.includes(kept));
  // The exemption was transaction-local: the guard refuses again.
  await assert.rejects(db.query(`delete from variant_shadow_checkpoints where shadow_id='${a36}'`));

  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select * from v_prunable_variant_shadow'));
    await assert.rejects(db.query('select prune_variant_shadow(36,true)'));
    await db.exec('reset role');
  }
  assert.equal((await one(`select public.request_reclaim('variant_shadow_checkpoints') r`)).r.ok, true);
  assert.equal((await one(`select cadence_minutes c from job_sla where job='archive_variant_shadow'`)).c, 1440);
  console.log('variant-shadow-archive: ok');
})().catch(e => { console.error(e); process.exit(1); });
