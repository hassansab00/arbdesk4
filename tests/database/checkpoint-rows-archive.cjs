const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The full prediction checkpoint rows leave only through the archive, only
// once forward_audit's 35 days are behind them, only once the call record
// holds every doomed call and no foreign key points at them, never while a
// first call still waits for its original-side record, the offered set never
// moving with any of those, and only by claiming the append-only guard's
// archive exemption (sql/ad4_checkpoint_archive.sql).
const SQL = read('sql/ad4_checkpoint_archive.sql');
assert.equal(read('supabase/migrations/20261213200000_checkpoint_archive.sql'), SQL);
const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  create schema arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
  begin
    if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
    raise exception 'Append-only record; write a linked correction instead';
  end $$;
  create table public.proprietary_data_manifests(dataset text);
  create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
  create table public.ingest_log(job text,status text,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,d) $$;`;

(async () => {
  // A fresh install from sql/ alone has no prediction_checkpoints: it installs, and the prune says so.
  const bare = new PGlite();
  await bare.exec(BASE);
  await bare.exec(SQL);
  assert.equal((await bare.query('select public.prune_prediction_checkpoints(40,true) r')).rows[0].r.ok, false);
  await bare.close();

  const db = new PGlite();
  await db.exec(BASE);
  await db.exec(`create table public.v_venue_market_resolution (market_id uuid, city_key text, resolution_date date,
      resolution_state text, winning_band_id uuid, confirmed_at timestamptz);
    create table arbdesk_private.original_side_calls(call_id uuid primary key);`);
  await db.exec(read('supabase/migrations/20260924000000_prediction_checkpoints.sql'));
  await db.exec(`alter table public.prediction_checkpoints add column priced_from text, add column raw_forecast_c numeric,
    add column station text, add column frozen_at timestamptz, add column input_as_of timestamptz,
    add column input_key text, add column input_sha256 text, add column raw_probs jsonb, add column baseline_probs jsonb,
    add column baseline_model text, add column calibration jsonb, add column predictive_context jsonb;`);
  await db.exec(read('supabase/migrations/20260924020000_checkpoint_outcomes.sql'));
  await db.exec(read('supabase/migrations/20261213160000_checkpoint_call_record.sql'));
  await db.exec(SQL); await db.exec(SQL);

  const one = async q => (await db.query(q)).rows[0];
  const prune = async args => (await one(`select public.prune_prediction_checkpoints(${args}) r`)).r;
  const add = async (city, ageDays, cp = 'noon', decidedDaysAgo = ageDays, engine = 'v1') => (await db.query(
    `insert into prediction_checkpoints(city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
       model_path,probs,top_band_id,top_prob,market,predictive_context)
     values($1,current_date-$2::int,$3,now()-($4::numeric*interval '1 day'),now()::timestamp,$5,'m','{"b1":0.6,"b2":0.4}','b1',0.6,
       '{"b1":{"bid":0.5,"ask":0.6}}','{"big":"context"}') returning checkpoint_id`, [city, ageDays, cp, decidedDaysAgo, engine]))
    .rows[0].checkpoint_id;
  const a90 = await add('london', 90), a60 = await add('paris', 60), a41 = await add('rome', 41);
  const a41b = await add('rome', 41, 'noon', 40.9, 'v2');   // a later engine's call in rome's slot: not its first call
  const a40 = await add('oslo', 40), a35 = await add('berlin', 35);
  await add('london', 1);
  await db.query(`insert into arbdesk_private.original_side_calls values($1),($2)`, [a90, a60]);
  await db.query(`insert into v_venue_market_resolution values(gen_random_uuid(),'london',current_date-90,'confirmed',null,now())`);
  await db.query(`insert into fact_checkpoint_outcome (checkpoint_id,city_key,target_date,checkpoint,engine_version,
      local_decision_time,decided_at,winner_band_id,n_bands,ladder_has_winner,model_prob_on_winner,hit,brier_model,
      log_loss_model,market_complete,brier_uniform,log_loss_uniform)
    values($1,'london',current_date-90,'noon','v1',now()::timestamp,now(),'b1',2,true,0.6,true,0.32,0.51,false,0.5,0.69)`, [a90]);
  const left = async () => (await db.query('select checkpoint_id from prediction_checkpoints')).rows.map(r => r.checkpoint_id);

  // The floor, an explicit dry run, and the archive's count are required.
  assert.equal((await prune('35,true')).ok, false);
  assert.equal((await prune('36,null')).ok, false);
  assert.equal((await prune('40,false')).ok, false);
  await assert.rejects(db.query(`delete from prediction_checkpoints where checkpoint_id='${a60}'`));

  // At 40 days: 90, 60 and both of rome's 41 are offered; 40 and 35 stay.
  const offered = async c => (await db.query(`select checkpoint_id from v_prunable_prediction_checkpoints
    where target_date < current_date-${c} order by target_date, decided_at`)).rows.map(r => r.checkpoint_id);
  assert.deepEqual(await offered(40), [a90, a60, a41, a41b]);
  const dry = await prune('40,true');
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, 4);
  assert.equal(dry.still_keyed, true); assert.equal(dry.not_in_call_record, 0);
  assert.equal(dry.unregistered_first_calls, 1);   // rome's first call; its second never registers
  assert.equal((await prune('40,true,current_date')).would_delete, 4);   // p_before clamps to the floor
  assert.equal((await prune('40,false,null,5')).ok, false);

  // Held while fact_checkpoint_outcome's key still points here.
  let held = await prune('40,false,null,4');
  assert.equal(held.ok, false); assert.match(held.error, /20261213190000/);
  await db.exec(read('supabase/migrations/20261213190000_checkpoint_readers_on_record.sql'));
  assert.equal((await prune('40,true')).still_keyed, false);

  // Held while rome's first call has no original-side record.
  held = await prune('40,false,null,4');
  assert.equal(held.ok, false); assert.equal(held.unregistered_first_calls, 1);
  await db.query(`insert into arbdesk_private.original_side_calls values($1)`, [a41]);

  // Held while a doomed call is not in the call record exactly.
  await db.exec(`alter table prediction_checkpoints disable trigger prediction_checkpoints_copy_call`);
  const stray = await add('madrid', 70);
  await db.exec(`alter table prediction_checkpoints enable trigger prediction_checkpoints_copy_call`);
  await db.query(`insert into arbdesk_private.original_side_calls values($1)`, [stray]);
  held = await prune('40,false,null,5');
  assert.equal(held.ok, false); assert.equal(held.not_in_call_record, 1);
  await db.query(`insert into checkpoint_call_record select checkpoint_id,city_key,target_date,checkpoint,decided_at,
    local_decision_time,engine_version,top_band_id,top_prob,centre_c,sigma_c,running_max_c,probs,market,inputs_ok,priced_from
    from prediction_checkpoints where checkpoint_id=$1`, [stray]);

  // A manifest that hashed this dataset stops the prune.
  await db.exec(`insert into proprietary_data_manifests values('checkpoint_rows')`);
  assert.equal((await prune('40,true')).ok, false);
  await db.exec(`delete from proprietary_data_manifests`);

  const done = await prune('40,false,null,5');
  assert.equal(done.ok, true); assert.equal(done.deleted, 5);
  const after = await left();
  for (const gone of [a90, a60, a41, a41b, stray]) assert.ok(!after.includes(gone));
  for (const kept of [a40, a35]) assert.ok(after.includes(kept));
  // The record and the banked score keep every call.
  assert.equal((await one('select count(*)::int n from checkpoint_call_record')).n, 8);
  assert.equal((await one(`select count(*)::int n from fact_checkpoint_outcome where checkpoint_id='${a90}'`)).n, 1);
  // The exemption was transaction-local: the guard refuses again.
  await assert.rejects(db.query(`delete from prediction_checkpoints where checkpoint_id='${a40}'`));

  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select * from v_prunable_prediction_checkpoints'));
    await assert.rejects(db.query('select prune_prediction_checkpoints(40,true)'));
    await db.exec('reset role');
  }
  assert.equal((await one(`select public.request_reclaim('prediction_checkpoints') r`)).r.ok, true);
  assert.equal((await one(`select cadence_minutes c from job_sla where job='archive_checkpoint_rows'`)).c, 1440);
  console.log('checkpoint-rows-archive: ok');
})().catch(e => { console.error(e); process.exit(1); });
