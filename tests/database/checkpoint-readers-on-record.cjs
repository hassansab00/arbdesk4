const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The outcome banking and the outcome table's key read the call record, so the
// full prediction_checkpoints rows can leave through the archive without the
// scores, or the calls still waiting for their market, losing anything
// (supabase/migrations/20261213190000_checkpoint_readers_on_record.sql).
const MIG = read('supabase/migrations/20261213190000_checkpoint_readers_on_record.sql');
const FIX = read('supabase/migrations/20260926090000_hit_and_miss_scores_frozen_calls.sql');
const BOOK_MARK = FIX.slice(FIX.indexOf('create or replace function public.book_mark('),
  FIX.indexOf('-- The views below call it'));
const BANK_BEFORE = FIX.slice(FIX.indexOf('create or replace function public.bank_checkpoint_outcomes()'),
  FIX.indexOf('grant execute on function public.bank_checkpoint_outcomes() to service_role;'));

(async () => {
  // A fresh install with neither table runs cleanly.
  const bare = new PGlite();
  await bare.exec(`create role anon; create role authenticated; create role service_role;`);
  await bare.exec(MIG);
  await bare.close();

  const db = new PGlite();
  const rows = async (s, p) => (await db.query(s, p)).rows;
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
    begin
      if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
      raise exception 'Append-only record; write a linked correction instead';
    end $$;
    create table public.v_venue_market_resolution (market_id uuid, city_key text, resolution_date date,
      resolution_state text, winning_band_id uuid, confirmed_at timestamptz);`);
  await db.exec(read('supabase/migrations/20260924000000_prediction_checkpoints.sql'));
  await db.exec(`alter table public.prediction_checkpoints add column if not exists priced_from text;`);
  await db.exec(read('supabase/migrations/20260924020000_checkpoint_outcomes.sql'));
  await db.exec(BOOK_MARK);
  await db.exec(BANK_BEFORE);   // the live banking, before this change

  const b1 = '11111111-1111-1111-1111-111111111111', b2 = '22222222-2222-2222-2222-222222222222',
        b3 = '33333333-3333-3333-3333-333333333333';
  const call = async (city, ageDays, cp) => (await rows(
    `insert into prediction_checkpoints(city_key,target_date,checkpoint,local_decision_time,engine_version,model_path,
       probs,top_band_id,top_prob,market,priced_from)
     values($1,current_date-$2::int,$3,now()::timestamp,'v1','m',
       jsonb_build_object('${b1}',0.2,'${b2}',0.5,'${b3}',0.3),'${b2}',0.5,
       jsonb_build_object('${b1}',jsonb_build_object('bid',0.18,'ask',0.22,'last',0.2),
                          '${b2}',jsonb_build_object('bid',0.58,'ask',0.62,'last',0.6),
                          '${b3}',jsonb_build_object('ask',0.001,'last',0.999)),'w')
     returning checkpoint_id`, [city, ageDays, cp]))[0].checkpoint_id;
  const settle = (city, ageDays, winner) => db.query(
    `insert into v_venue_market_resolution values(gen_random_uuid(),$1,current_date-$2::int,'confirmed',$3,now())`,
    [city, ageDays, winner]);

  const old1 = await call('milan', 60, 'noon'), old2 = await call('milan', 60, 'morning');
  const waits = await call('nyc', 60, 'noon');   // its market is confirmed only later
  const recent = await call('paris', 5, 'noon');
  await settle('milan', 60, b2); await settle('paris', 5, b1);
  assert.equal((await rows('select public.bank_checkpoint_outcomes() n'))[0].n, 3);
  const scores = `winner_band_id,n_bands,ladder_has_winner,model_prob_on_winner,hit,brier_model,log_loss_model,
    market_top_band_id,market_hit,market_complete,market_prob_on_winner,brier_market,log_loss_market,
    brier_uniform,log_loss_uniform`;
  const before = await rows(`select checkpoint_id,${scores} from fact_checkpoint_outcome order by checkpoint_id`);

  // Before this change the key refuses to let an old banked call leave.
  await assert.rejects(db.exec(`begin; select set_config('arbdesk.archiving','prediction_checkpoints',true);
    delete from prediction_checkpoints where checkpoint_id='${old1}'; commit;`), /foreign key/);
  await db.exec('rollback');

  await db.exec(read('supabase/migrations/20261213160000_checkpoint_call_record.sql'));
  await db.exec(MIG);
  await db.exec(MIG);   // re-runnable
  const keys = await rows(`select confrelid::regclass::text t from pg_constraint
    where conrelid='public.fact_checkpoint_outcome'::regclass and contype='f'`);
  assert.deepEqual(keys.map(k => k.t), ['checkpoint_call_record']);
  assert.deepEqual(await rows(`select checkpoint_id,${scores} from fact_checkpoint_outcome order by checkpoint_id`), before);

  // The old full rows can now leave through the archive.
  await db.exec(`begin; select set_config('arbdesk.archiving','prediction_checkpoints',true);
    delete from prediction_checkpoints where target_date < current_date-30; commit;`);
  assert.equal((await rows('select count(*)::int n from prediction_checkpoints'))[0].n, 1);
  assert.equal((await rows('select count(*)::int n from checkpoint_call_record'))[0].n, 4);

  // A call whose market is confirmed after its full row left is still banked,
  // from the record, with exactly the scores the old banking gave the same ladder.
  await settle('nyc', 60, b2);
  assert.equal((await rows('select public.bank_checkpoint_outcomes() n'))[0].n, 1);
  const [late] = await rows(`select ${scores} from fact_checkpoint_outcome where checkpoint_id=$1`, [waits]);
  const [same] = await rows(`select ${scores} from fact_checkpoint_outcome where checkpoint_id=$1`, [old1]);
  assert.deepEqual(late, same);
  assert.equal((await rows('select public.bank_checkpoint_outcomes() n'))[0].n, 0);   // once only

  // A new call is banked from the record too, and the key holds.
  const fresh = await call('paris', 1, 'noon');
  await settle('paris', 1, b2);
  assert.equal((await rows('select public.bank_checkpoint_outcomes() n'))[0].n, 1);
  assert.equal((await rows(`select hit from fact_checkpoint_outcome where checkpoint_id=$1`, [fresh]))[0].hit, true);
  await assert.rejects(db.query(`insert into fact_checkpoint_outcome (checkpoint_id,city_key,target_date,checkpoint,
      engine_version,local_decision_time,decided_at,winner_band_id,n_bands,ladder_has_winner,model_prob_on_winner,hit,
      brier_model,log_loss_model,market_complete,brier_uniform,log_loss_uniform)
    values(gen_random_uuid(),'x',current_date,'noon','v1',now()::timestamp,now(),'a',1,true,1,true,0,0,false,0,0)`));
  void old2; void recent;
  console.log('checkpoint-readers-on-record: ok');
})().catch(e => { console.error(e); process.exit(1); });
