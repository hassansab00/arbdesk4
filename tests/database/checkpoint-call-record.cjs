const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The scoreboard, hit record, city status and calibration views read a narrow,
// append-only record of every call, copied in the same transaction as the call,
// so they keep every day even once old full ladders leave through the archive
// (sql/ad4_checkpoint_call_record.sql).
const MIG = read('supabase/migrations/20261213160000_checkpoint_call_record.sql');
assert.equal(MIG, read('sql/ad4_checkpoint_call_record.sql'), 'migration and reinstall are the same SQL');
const CALLS = read('supabase/migrations/20261030094246_reuse_frozen_checkpoint_market_scores.sql')
  .match(/execute \$view\$([\s\S]*?)\$view\$;/)[1];

(async () => {
  // A fresh install from sql/ alone has no prediction_checkpoints: it stops cleanly.
  const bare = new PGlite();
  await bare.exec(`create role anon; create role authenticated; create role service_role;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql as $$begin return null; end$$;`);
  await bare.exec(MIG);
  await bare.close();

  const db = new PGlite();
  const rows = async s => (await db.query(s)).rows;
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
    begin
      if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
      raise exception 'Append-only record; write a linked correction instead';
    end $$;`);
  await db.exec(read('supabase/migrations/20260924000000_prediction_checkpoints.sql'));
  await db.exec(`alter table public.prediction_checkpoints add column if not exists priced_from text;
    create table public.cities(city_key text primary key,timezone text);
    insert into cities values('milan','Europe/Rome'),('nyc','America/New_York');
    create table public.bands(band_id uuid primary key,band_label text);
    create function public.book_mark(b numeric,a numeric,l numeric) returns numeric language sql immutable as
      $$select coalesce((b+a)/2,l)$$;
    create table public.fact_checkpoint_outcome(checkpoint_id uuid primary key,winner_band_id text,hit boolean,
      n_bands int,ladder_has_winner boolean,model_prob_on_winner numeric,brier_model numeric,log_loss_model numeric,
      brier_uniform numeric,log_loss_uniform numeric,settled_at timestamptz,market_top_band_id text,market_hit boolean,
      market_complete boolean,market_prob_on_winner numeric,brier_market numeric,log_loss_market numeric);
    create view public.v_checkpoint_outcome as select * from public.fact_checkpoint_outcome;`);
  await db.exec(CALLS + ';');
  await db.exec(`grant select on public.v_checkpoint_calls to anon,authenticated,service_role;`);
  await db.exec(read('sql/ad4_city_calibration_forward.sql'));

  const b1 = '11111111-1111-1111-1111-111111111111', b2 = '22222222-2222-2222-2222-222222222222';
  await db.query(`insert into bands values($1,'20-21C'),($2,'22-23C')`, [b1, b2]);
  const add = async (city, ageDays, cp, decidedHoursAgo, version, priced, ok = true) => (await db.query(
    `insert into prediction_checkpoints(city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
       model_path,probs,top_band_id,top_prob,centre_c,sigma_c,running_max_c,market,inputs_ok,block_reason,priced_from)
     values($1,current_date-$2::int,$3,now()-make_interval(hours=>$4),now()::timestamp,$5,'m',
       jsonb_build_object('${b1}',0.6,'${b2}',0.4),'${b1}',0.6,20.6,1.2,19.4,
       jsonb_build_object('${b1}',jsonb_build_object('bid',0.5,'ask',0.6,'last',0.55),'${b2}',jsonb_build_object('bid',0.3,'ask',0.4)),
       $6,case when $6 then null else 'stale inputs' end,$7) returning checkpoint_id`,
    [city, ageDays, cp, decidedHoursAgo, version, ok, priced])).rows[0].checkpoint_id;
  const w = 'city-blend-width:2026-01-01:abc';
  const ids = [
    await add('milan', 90, 'noon', 90 * 24, 'v1', w), await add('milan', 90, 'noon', 90 * 24 - 1, 'v2', w),
    await add('milan', 60, 'morning', 60 * 24, 'v1', 'legacy'), await add('nyc', 5, 'noon', 5 * 24, 'v1', w),
    await add('nyc', 2, 'noon', 2 * 24, 'v1', w, false), await add('nyc', -1, 'noon', 1, 'v1', w),
  ];
  for (const [i, id] of ids.slice(0, 5).entries())
    await db.query(`insert into fact_checkpoint_outcome values($1,$2,$3,2,true,0.6,0.1,0.5,0.5,0.7,now(),$4,true,true,0.55,0.2,0.6)`,
      [id, b1, i % 2 === 0, i === 3 ? b2 : b1]);
  await db.exec(`create table before_calls as select * from v_checkpoint_calls;
    create table before_cal as select * from v_city_calibration_forward;`);
  const same = async (view, snap) => (await rows(`select count(*)::int n from ((select * from ${view} except all select * from ${snap})
      union all (select * from ${snap} except all select * from ${view})) d`))[0].n;
  assert.ok((await rows('select count(*)::int n from before_calls'))[0].n >= 5);
  assert.ok((await rows('select count(*)::int n from before_cal'))[0].n >= 1);

  await db.exec(MIG);
  await db.exec(MIG);   // re-runnable: no duplicate copies, same views
  assert.equal((await rows('select count(*)::int n from checkpoint_call_record'))[0].n, 6);
  assert.equal(await same('v_checkpoint_calls', 'before_calls'), 0);
  assert.equal(await same('v_city_calibration_forward', 'before_cal'), 0);

  // A new call is copied with it, in the same statement.
  const fresh = await add('milan', 0, 'noon', 0, 'v1', w);
  assert.equal((await rows(`select count(*)::int n from checkpoint_call_record where checkpoint_id='${fresh}'`))[0].n, 1);
  // The ladder is kept too: banking and the nightly learner read it.
  assert.equal((await rows(`select count(*)::int n from checkpoint_call_record r join prediction_checkpoints p using (checkpoint_id)
      where r.probs = p.probs and r.market is not distinct from p.market`))[0].n, 7);
  // The record is append-only.
  await assert.rejects(db.query(`update checkpoint_call_record set top_prob=1 where checkpoint_id='${fresh}'`));
  await assert.rejects(db.query(`delete from checkpoint_call_record where checkpoint_id='${fresh}'`));
  await assert.rejects(db.query(`truncate checkpoint_call_record`));
  // A failed call leaves no copy behind (one transaction).
  await assert.rejects(db.query(`insert into prediction_checkpoints(city_key,target_date,checkpoint,local_decision_time,engine_version,
     model_path,probs,top_band_id,top_prob) values('milan',current_date,'noon',now()::timestamp,'v1','m','{"x":0.5}','x',0.5)`));
  assert.equal((await rows('select count(*)::int n from checkpoint_call_record'))[0].n, 7);
  await db.exec(`drop table before_calls; drop table before_cal;
    create table before_calls as select * from v_checkpoint_calls;
    create table before_cal as select * from v_city_calibration_forward;`);

  // The point of it: with the old full ladders gone, every view keeps its history.
  await db.exec(`begin; select set_config('arbdesk.archiving','prediction_checkpoints',true);
    delete from prediction_checkpoints where target_date < current_date-30; commit;`);
  assert.equal((await rows('select count(*)::int n from prediction_checkpoints'))[0].n, 4);
  assert.equal(await same('v_checkpoint_calls', 'before_calls'), 0);
  assert.equal(await same('v_city_calibration_forward', 'before_cal'), 0);

  // Access is unchanged: the pages read the views, nobody else reads the record.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select * from checkpoint_call_record'));
    assert.ok((await rows('select * from v_city_calibration_forward')).length >= 1);
    assert.ok((await rows('select * from v_checkpoint_calls')).length >= 5);
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  await rows('select * from checkpoint_call_record');
  await assert.rejects(db.query(`insert into checkpoint_call_record select * from checkpoint_call_record limit 0; insert into checkpoint_call_record(checkpoint_id) values(gen_random_uuid())`));
  await db.exec('reset role');
  await db.close();
  console.log('checkpoint-call-record: ok');
})().catch(e => { console.error(e); process.exit(1); });
