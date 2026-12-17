const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The checkpoint tables keep a week (sql/ad4_checkpoint_tables_keep_a_week.sql):
// over the 13 Dec archive functions, both prunes refuse a keep under 7 (the
// window v_prediction_lineup reads, current_date-7) and accept 7, offering only
// rows dated before current_date-7, so every date the lineup reads stays. Every
// other guard is unchanged: the mirror guard still holds back yesterday's calls.
const WEEK = read('sql/ad4_checkpoint_tables_keep_a_week.sql');
assert.equal(read('supabase/migrations/20261215120000_checkpoint_tables_keep_a_week.sql'), WEEK);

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
      as $$ insert into public.ingest_log values(j,s,d) $$;
    create table public.v_venue_market_resolution (market_id uuid, city_key text, resolution_date date,
      resolution_state text, winning_band_id uuid, confirmed_at timestamptz);
    create table arbdesk_private.original_side_calls(call_id uuid primary key);`);
  for (const m of ['20260924000000_prediction_checkpoints.sql', '20261004180000_engine_variants_in_shadow.sql'])
    await db.exec(read(`supabase/migrations/${m}`));
  await db.exec(`alter table public.variant_shadow_checkpoints
    add column station text, add column corrected_centre_c numeric, add column corrected_width_c numeric,
    add column corrected_version text, add column corrected_width_version text,
    add column corrected_computed_at timestamptz, add column corrected_lead_days integer,
    add column corrected_n_sources integer`);
  await db.exec(`alter table public.prediction_checkpoints add column priced_from text, add column raw_forecast_c numeric,
    add column station text, add column frozen_at timestamptz, add column input_as_of timestamptz,
    add column input_key text, add column input_sha256 text, add column raw_probs jsonb, add column baseline_probs jsonb,
    add column baseline_model text, add column calibration jsonb, add column predictive_context jsonb;`);
  await db.exec(read('supabase/migrations/20260924020000_checkpoint_outcomes.sql'));
  await db.exec(read('supabase/migrations/20261213160000_checkpoint_call_record.sql'));
  await db.exec(read('supabase/migrations/20261213190000_checkpoint_readers_on_record.sql'));
  await db.exec(read('sql/ad4_variant_shadow_archive.sql'));
  await db.exec(read('sql/ad4_checkpoint_archive.sql'));

  const one = async q => (await db.query(q)).rows[0];
  const vs = async args => (await one(`select public.prune_variant_shadow(${args}) r`)).r;
  const pc = async args => (await one(`select public.prune_prediction_checkpoints(${args}) r`)).r;

  // Before: the 13 Dec floor refuses a week.
  assert.equal((await vs('7,true')).ok, false);
  assert.equal((await pc('7,true')).ok, false);

  await db.exec(WEEK); await db.exec(WEEK);   // idempotent

  // A call decided a day after its date, as the mirror shows (15 Dec).
  const shadow = async ageDays => (await db.query(`insert into public.variant_shadow_checkpoints
      (city_key,target_date,checkpoint,variant,variant_version,engine_version,
       day_ahead_centre_c,day_ahead_sigma_c,day_ahead_priced_at,unit,probs,top_band_id,top_prob,decided_at)
      values('london',current_date-$1::int,'noon','wxrd3','wxrd3:v1','git:abc',21.2,1.4,
             (current_date-$1::int)::timestamptz-interval '1 day','C',
             '{"b1":0.5,"b2":0.5}','b1',0.5,(current_date-$1::int)::timestamptz+interval '1 day')
      returning shadow_id`, [ageDays])).rows[0].shadow_id;
  const call = async ageDays => (await db.query(
    `insert into prediction_checkpoints(city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
       model_path,probs,top_band_id,top_prob,market)
     values('london',current_date-$1::int,'noon',(current_date-$1::int)::timestamptz+interval '1 day',now()::timestamp,
       'v1','m','{"b1":0.6,"b2":0.4}','b1',0.6,'{"b1":{"bid":0.5,"ask":0.6}}') returning checkpoint_id`, [ageDays]))
    .rows[0].checkpoint_id;
  const s = {}, c = {};
  for (const age of [30, 9, 8, 7, 6, 1]) { s[age] = await shadow(age); c[age] = await call(age); }
  for (const age of [30, 9, 8]) await db.query('insert into arbdesk_private.original_side_calls values($1)', [c[age]]);

  for (const prune of [vs, pc]) {
    const low = await prune('6,true');
    assert.equal(low.ok, false); assert.match(low.error, /at least 7: v_prediction_lineup reads 7 days/);
    assert.equal((await prune('null,true')).ok, false);
    assert.equal((await prune('7,null')).ok, false);
    assert.equal((await prune('7,false')).ok, false);   // the archive's count is still required
    const dry = await prune('7,true');
    assert.equal(dry.ok, true); assert.equal(dry.would_delete, 3);   // dated 30, 9 and 8 days back
    assert.equal((await prune('7,true,current_date')).would_delete, 3);   // p_before clamps to the floor
  }

  // The committed prunes delete exactly the offered rows; current_date-7 and later stay.
  assert.equal((await vs('7,false,null,3')).deleted, 3);
  assert.equal((await pc('7,false,null,3')).deleted, 3);
  const leftS = (await db.query('select shadow_id id from variant_shadow_checkpoints')).rows.map(r => r.id);
  const leftC = (await db.query('select checkpoint_id id from prediction_checkpoints')).rows.map(r => r.id);
  for (const age of [7, 6, 1]) { assert.ok(leftS.includes(s[age])); assert.ok(leftC.includes(c[age])); }
  for (const age of [30, 9, 8]) { assert.ok(!leftS.includes(s[age])); assert.ok(!leftC.includes(c[age])); }
  assert.equal((await one(`select min(target_date) = current_date-7 ok from prediction_checkpoints`)).ok, true);
  // The call record still keeps every call.
  assert.equal((await one('select count(*)::int n from checkpoint_call_record')).n, 6);

  // The mirror guard is unchanged: a doomed call decided since yesterday (UTC) holds the prune.
  await db.query(`insert into public.variant_shadow_checkpoints
      (city_key,target_date,checkpoint,variant,variant_version,engine_version,
       day_ahead_centre_c,day_ahead_sigma_c,day_ahead_priced_at,unit,probs,top_band_id,top_prob,decided_at)
      values('oslo',current_date-10,'noon','wxrd3','wxrd3:v1','git:abc',21.2,1.4,now()-interval '1 hour','C',
             '{"b1":1}','b1',1,now())`);
  const young = await vs('7,false,null,1');
  assert.equal(young.ok, false); assert.equal(young.error, 'rows have not reached the mirror');

  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select prune_variant_shadow(7,true)'));
    await assert.rejects(db.query('select prune_prediction_checkpoints(7,true)'));
    await db.exec('reset role');
  }

  // 17 Dec: a first call frozen into a registered source part
  // (sql/ad4_original_side_source_parts.sql) no longer holds the prune; an
  // uncovered one still does, and without the registry the guard is the old one.
  const fnBody = (text, fn) => { const b = text.slice(text.indexOf(`create or replace function public.${fn}(`)); return b.slice(0, b.indexOf('end $fn$;')); };
  const ADDED = `
      || case when to_regclass('arbdesk_private.private_original_side_source_calls') is null then ''
         else $q$
        and not exists(select 1 from arbdesk_private.private_original_side_source_calls s where s.call_id=p.checkpoint_id)$q$ end`;
  const PARTS = read('sql/ad4_original_side_source_parts.sql');
  assert.ok(fnBody(PARTS, 'prune_prediction_checkpoints').includes(ADDED));
  assert.equal(fnBody(PARTS, 'prune_prediction_checkpoints').replace(ADDED, ''), fnBody(WEEK, 'prune_prediction_checkpoints'),
    'every other guard and the refusal text are those of 20261215120000');
  const slot = async (city, ageDays, version, hour) => (await db.query(
    `insert into prediction_checkpoints(city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
       model_path,probs,top_band_id,top_prob,market)
     values($1,current_date-$2::int,'d1_eve',(current_date-$2::int)::timestamptz-interval '1 day'+$4::int*interval '1 hour',now()::timestamp,
       $3,'m','{"b1":0.6,"b2":0.4}','b1',0.6,'{}') returning checkpoint_id`, [city, ageDays, version, hour])).rows[0].checkpoint_id;
  const first = await slot('paris', 20, 'v1', 18), later = await slot('paris', 20, 'v2', 19), other = await slot('lima', 19, 'v1', 18);
  const held = async () => {
    const dry = await pc('7,true');
    const run = await pc(`7,false,null,${dry.would_delete}`);
    return { dry, run };
  };
  let r = await held();   // the 15 Dec function: two unregistered first calls (paris, lima)
  assert.equal(r.dry.unregistered_first_calls, 2); assert.equal(r.run.ok, false);
  assert.match(r.run.error, /first calls in this range have no original-side record yet/);
  await db.exec(PARTS); await db.exec(PARTS);
  r = await held();
  assert.equal(r.dry.unregistered_first_calls, 2, 'a later call of a slot never counted; nothing is covered yet');
  assert.equal(r.run.ok, false); assert.equal(r.run.unregistered_first_calls, 2);
  await db.exec(`insert into arbdesk_private.private_original_side_source_parts(part_sha256,period,part_number,file,bytes,call_count,tables)
    values(repeat('a',64),'2026-W01',1,'data/original_sides/sources/'||repeat('a',64)||'.json.gz',10,1,'{}')`);
  await db.query(`insert into arbdesk_private.private_original_side_source_calls(call_id,part_sha256,readable,error) values($1,repeat('a',64),true,null)`, [first]);
  r = await held();
  assert.equal(r.dry.unregistered_first_calls, 1, 'paris is covered by its source part');
  assert.equal(r.run.ok, false, 'lima, uncovered, still holds the prune');
  await db.exec('alter table arbdesk_private.private_original_side_source_calls rename to private_original_side_source_calls_away');
  r = await held();
  assert.equal(r.dry.unregistered_first_calls, 2, 'without the registry the guard is the old one');
  assert.equal(r.run.ok, false);
  await db.exec('alter table arbdesk_private.private_original_side_source_calls_away rename to private_original_side_source_calls');
  await db.query(`insert into arbdesk_private.private_original_side_source_calls(call_id,part_sha256,readable,error)
    values($1,repeat('a',64),false,'original_band_unavailable')`, [other]);
  r = await held();
  assert.equal(r.dry.unregistered_first_calls, 0); assert.equal(r.dry.would_delete, 3);
  assert.equal(r.run.ok, true); assert.equal(r.run.deleted, 3, 'both slots go, the later paris call with its first');
  const gone = (await db.query('select checkpoint_id id from prediction_checkpoints')).rows.map(x => x.id);
  for (const id of [first, later, other]) assert.ok(!gone.includes(id));
  assert.equal((await one('select count(*)::int n from arbdesk_private.private_original_side_source_calls')).n, 2, 'the registry keeps both calls');
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select prune_prediction_checkpoints(7,true)'));
    await db.exec('reset role');
  }
  console.log('checkpoint-tables-keep-a-week: ok');
})().catch(e => { console.error(e); process.exit(1); });
