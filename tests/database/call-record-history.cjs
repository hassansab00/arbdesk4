const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The call record's ladders and books leave through the verified archive
// (sql/ad4_call_record_history.sql, 23 Dec): every call's scoreboard columns
// stay in checkpoint_call_summary, the favourite's quote of each removed call
// in checkpoint_call_market_top, and the scoreboard and calibration views
// answer exactly as if nothing had been removed. The prune takes only banked
// calls whose full row has left prediction_checkpoints, with the floor, an
// explicit dry run, the archive's exact count, no signed manifest, no row the
// mirror may not have yet, the summary's exact copy, and a count check.
const SQL = read('sql/ad4_call_record_history.sql');
assert.equal(read('supabase/migrations/20261223100000_call_record_history.sql'), SQL,
  'migration and reinstall are the same SQL');
const PACKED = read('sql/ad4_market_top_packed.sql');
assert.equal(read('supabase/migrations/20270108190000_market_top_packed.sql'), PACKED,
  'migration and reinstall are the same SQL');
const FIX = read('supabase/migrations/20260926090000_hit_and_miss_scores_frozen_calls.sql');
const BOOK_MARK = FIX.slice(FIX.indexOf('create or replace function public.book_mark('),
  FIX.indexOf('-- The views below call it'));
const CALLS = read('supabase/migrations/20261030094246_reuse_frozen_checkpoint_market_scores.sql')
  .match(/execute \$view\$([\s\S]*?)\$view\$;/)[1];

const GUARD = `create schema if not exists arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
  begin
    if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
    raise exception 'Append-only record; write a linked correction instead';
  end $$;`;
const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  set timezone='UTC';
  create table public.proprietary_data_manifests(dataset text);
  create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
  create table public.ingest_log(job text,status text,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,d) $$;
  ${GUARD}`;

(async () => {
  // A fresh install from sql/ alone: the record (ad4_checkpoint_call_record.sql)
  // but no prediction_checkpoints or fact_checkpoint_outcome. It installs,
  // twice, and the prune refuses rather than fail.
  {
    const db = new PGlite();
    await db.exec(BASE);
    await db.exec(read('sql/ad4_checkpoint_call_record.sql'));
    await db.exec(SQL); await db.exec(SQL);
    const r = (await db.query(`select public.prune_call_record(7,true) r`)).rows[0].r;
    assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    await db.close();
  }

  const db = new PGlite();
  const rows = async (q, p) => (await db.query(q, p)).rows;
  const one = async (q, p) => (await rows(q, p))[0];
  const prune = async args => (await one(`select public.prune_call_record(${args}) r`)).r;
  await db.exec(BASE);
  await db.exec(read('supabase/migrations/20260924000000_prediction_checkpoints.sql'));
  await db.exec(`alter table public.prediction_checkpoints add column if not exists priced_from text;
    create table public.cities(city_key text primary key,timezone text);
    insert into cities values('milan','Europe/Rome'),('nyc','America/New_York'),('paris','Europe/Paris');
    create table public.bands(band_id uuid primary key,band_label text);
    create table public.v_venue_market_resolution (market_id uuid, city_key text, resolution_date date,
      resolution_state text, winning_band_id uuid, confirmed_at timestamptz);`);
  await db.exec(read('supabase/migrations/20260924020000_checkpoint_outcomes.sql'));
  await db.exec(BOOK_MARK);
  await db.exec(read('supabase/migrations/20260930003000_the_market_scores_banked_before_the_fix.sql'));
  await db.exec(CALLS + ';');
  await db.exec(`grant select on public.v_checkpoint_calls to anon,authenticated,service_role;`);
  await db.exec(read('sql/ad4_city_calibration_forward.sql'));
  await db.exec(read('supabase/migrations/20261213160000_checkpoint_call_record.sql'));
  await db.exec(read('supabase/migrations/20261213190000_checkpoint_readers_on_record.sql'));

  const b1 = '11111111-1111-1111-1111-111111111111', b2 = '22222222-2222-2222-2222-222222222222',
        b3 = '33333333-3333-3333-3333-333333333333';
  await db.query(`insert into bands values($1,'20-21C'),($2,'22-23C'),($3,'24-25C')`, [b1, b2, b3]);
  const w = 'city-blend-width:2026-01-01:abc';
  // A call `age` days before today's date, decided `age` days ago; two engine
  // versions make a second call at the same checkpoint.
  const call = async (city, age, cp, version = 'v1', priced = w, ok = true) => (await one(
    `insert into prediction_checkpoints(city_key,target_date,checkpoint,decided_at,local_decision_time,engine_version,
       model_path,probs,top_band_id,top_prob,centre_c,sigma_c,running_max_c,market,inputs_ok,block_reason,priced_from)
     values($1,current_date-$2::int,$3,now()-make_interval(days=>$2::int,hours=>case when $4='v2' then 0 else 1 end),
       now()::timestamp,$4,'m',
       jsonb_build_object('${b1}',0.2,'${b2}',0.5,'${b3}',0.3),'${b2}',0.5,21.6,1.2,19.4,
       jsonb_build_object('${b1}',jsonb_build_object('bid',0.18,'ask',0.22,'last',0.2),
                          '${b2}',jsonb_build_object('bid',0.58,'ask',0.62,'last',0.6),
                          '${b3}',jsonb_build_object('ask',0.001,'last',0.999)),
       $6,case when $6 then null else 'stale inputs' end,$5)
     returning checkpoint_id`, [city, age, cp, version, priced, ok])).checkpoint_id;
  const settle = (city, age, winner) => db.query(
    `insert into v_venue_market_resolution values(gen_random_uuid(),$1,current_date-$2::int,'confirmed',$3,now())`,
    [city, age, winner]);

  const old = [await call('milan', 60, 'noon'), await call('milan', 60, 'noon', 'v2'),
               await call('milan', 60, 'morning', 'v1', 'legacy'), await call('paris', 40, 'noon', 'v1', w, false),
               await call('paris', 20, 'd1_eve')];
  const waits = await call('nyc', 60, 'noon');            // its market is confirmed only later
  const recent = [await call('nyc', 5, 'noon'), await call('paris', 1, 'noon')];
  const today = await call('milan', 0, 'noon');           // banked today: not offered tonight
  await settle('milan', 60, b2); await settle('paris', 40, b1); await settle('paris', 20, b3);
  await settle('nyc', 5, b1); await settle('paris', 1, b2);
  assert.equal((await one('select public.bank_checkpoint_outcomes() n')).n, 7);
  // The fixture's calls were banked days ago, as the live ones were; the
  // table refuses updates, so the fixture lifts its guard for this one line.
  await db.exec(`alter table fact_checkpoint_outcome disable trigger fact_checkpoint_outcome_immutable;
    update fact_checkpoint_outcome set banked_at=banked_at-interval '2 days';
    alter table fact_checkpoint_outcome enable trigger fact_checkpoint_outcome_immutable;`);
  await settle('milan', 0, b1);
  assert.equal((await one('select public.bank_checkpoint_outcomes() n')).n, 1);
  // One call's favourite was corrected after banking (v_checkpoint_outcome):
  // the saved quote must be the corrected favourite's.
  await db.query(`insert into fact_checkpoint_outcome_market_fix(checkpoint_id,market_top_band_id,market_hit,
      market_complete,reason) values($1,$2,false,false,'fixture')`, [old[0], b3]);

  const same = async (a, b) => {
    for (const [x, y] of [[a, b], [b, a]])
      assert.equal(Number((await one(`select count(*) n from ((${x}) except all (${y})) d`)).n), 0, `${x}\n-- vs --\n${y}`);
  };
  await db.exec(`create table before_calls as select * from v_checkpoint_calls;
    create table before_cal as select * from v_city_calibration_forward;
    create table ref_record as select * from checkpoint_call_record;`);
  assert.equal(Number((await one('select count(*) n from before_calls')).n), 8);
  assert.ok(Number((await one('select count(*) n from before_cal')).n) >= 2);
  // The corrected call is priced at its corrected favourite (the one-sided book).
  assert.equal(Number((await one(`select market_price p from before_calls c join ref_record r
      on r.city_key=c.city_key and r.target_date=c.for_date and r.checkpoint=c.checkpoint and r.decided_at=c.decided_at
      where r.checkpoint_id=$1`, [old[0]])).p), 0.001);

  await db.exec(SQL); await db.exec(SQL);   // re-runnable
  assert.equal(Number((await one('select count(*) n from checkpoint_call_summary')).n), 9);
  const keys = await rows(`select confrelid::regclass::text t from pg_constraint
    where conrelid='public.fact_checkpoint_outcome'::regclass and contype='f'`);
  assert.deepEqual(keys.map(k => k.t), ['checkpoint_call_summary']);
  await same('select * from v_checkpoint_calls', 'select * from before_calls');
  await same('select * from v_city_calibration_forward', 'select * from before_cal');
  // A new call lands in both, in its own statement.
  const fresh = await call('nyc', 0, 'morning');
  for (const t of ['checkpoint_call_summary', 'checkpoint_call_record'])
    assert.equal(Number((await one(`select count(*) n from ${t} where checkpoint_id=$1`, [fresh])).n), 1);
  await db.exec(`drop table before_calls; drop table before_cal; drop table ref_record;
    create table before_calls as select * from v_checkpoint_calls;
    create table before_cal as select * from v_city_calibration_forward;
    create table ref_record as select * from checkpoint_call_record;`);

  // While a call's full row is still in prediction_checkpoints, its record
  // row stays: that prune compares the two exactly before the row may go.
  assert.deepEqual(await prune('7,true'), { ok: true, dry_run: true, would_delete: 0,
    older_than: (await one(`select (current_date-7)::text d`)).d });
  // The checkpoint archive takes the full rows older than 30 days.
  await db.exec(`begin; select set_config('arbdesk.archiving','prediction_checkpoints',true);
    delete from prediction_checkpoints where target_date < current_date-30; commit;`);

  // Guards, each refusing without deleting.
  const count = async () => Number((await one('select count(*) n from checkpoint_call_record')).n);
  const held = await count();
  assert.match((await prune('6,true')).error, /at least 7/);
  assert.match((await prune('null,true')).error, /at least 7/);
  assert.match((await prune('7,null')).error, /explicit/);
  assert.match((await prune('7,false')).error, /p_expected_rows/);
  // Offered: the four milan and paris calls older than 30 days that were banked
  // before today. Not offered: the one still waiting for its market, the
  // 20-day call (its full row is still in prediction_checkpoints), the recent ones.
  const dry = await prune('7,true');
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, 4);
  assert.deepEqual((await rows(`select checkpoint_id from v_prunable_call_record where target_date<current_date-7
      order by checkpoint_id`)).map(r => r.checkpoint_id), old.slice(0, 4).sort());
  // A cutoff can be older than the floor, never newer.
  assert.equal((await prune(`7,true,current_date-50`)).would_delete, 3);
  assert.equal((await prune(`7,true,current_date`)).would_delete, 4);
  assert.match((await prune('7,false,null,3')).error, /count mismatch/);
  await db.exec(`insert into proprietary_data_manifests values('call_record')`);
  assert.match((await prune('7,false,null,4')).error, /signed/);
  await db.exec(`delete from proprietary_data_manifests`);
  // A row the mirror may not have yet (decided since yesterday's UTC midnight).
  await db.exec('begin');
  const young = await call('nyc', 45, 'morning');
  await db.exec(`alter table prediction_checkpoints disable trigger prediction_checkpoints_immutable;
    alter table fact_checkpoint_outcome disable trigger fact_checkpoint_outcome_immutable;
    alter table checkpoint_call_record disable trigger checkpoint_call_record_immutable;
    alter table checkpoint_call_summary disable trigger checkpoint_call_summary_immutable;`);
  await db.query(`update checkpoint_call_record set decided_at=now() where checkpoint_id=$1`, [young]);
  await db.query(`update checkpoint_call_summary set decided_at=now() where checkpoint_id=$1`, [young]);
  await settle('nyc', 45, b1);
  await db.query('select public.bank_checkpoint_outcomes()');
  await db.exec(`update fact_checkpoint_outcome set banked_at=now()-interval '2 days';
    delete from prediction_checkpoints where checkpoint_id='${young}';`);
  assert.match((await prune('7,false,null,5')).error, /mirror/);
  await db.exec('rollback');
  // A summary row that differs from its call.
  await db.exec(`begin; alter table checkpoint_call_summary disable trigger checkpoint_call_summary_immutable;
    update checkpoint_call_summary set top_prob=0.49 where checkpoint_id='${old[1]}';`);
  const differs = await prune('7,false,null,4');
  assert.match(differs.error, /not in checkpoint_call_summary exactly/); assert.equal(differs.not_in_summary, 1);
  await db.exec('rollback');
  assert.equal(await count(), held);
  assert.equal(Number((await one('select count(*) n from checkpoint_call_market_top')).n), 0);

  // The archive's file holds exactly what the view offers.
  await db.exec(`create table exported as select * from v_prunable_call_record where target_date<current_date-7`);
  const done = await prune('7,false,null,4');
  assert.equal(done.ok, true); assert.equal(done.deleted, 4);
  assert.equal(await count(), held - 4);
  assert.equal(Number((await one('select count(*) n from checkpoint_call_market_top')).n), 4);
  // The saved quote is the corrected favourite's, from the call's own book.
  assert.deepEqual((await one(`select market_top_band_id, quote from checkpoint_call_market_top where checkpoint_id=$1`,
    [old[0]])), { market_top_band_id: b3, quote: { ask: 0.001, last: 0.999 } });
  // Nothing anyone reads changed: the views, and the record with the archive's rows.
  await same('select * from v_checkpoint_calls', 'select * from before_calls');
  await same('select * from v_city_calibration_forward', 'select * from before_cal');
  await same('select * from checkpoint_call_record union all select * from exported', 'select * from ref_record');
  assert.equal(Number((await one('select count(*) n from checkpoint_call_summary')).n), 10);
  assert.equal((await prune('7,true')).would_delete, 0);

  // The call still waiting for its market keeps its ladder and is banked from
  // it once confirmed; the scoreboard then shows it.
  await settle('nyc', 60, b2);
  assert.equal((await one('select public.bank_checkpoint_outcomes() n')).n, 1);
  assert.equal((await one(`select hit from fact_checkpoint_outcome where checkpoint_id=$1`, [waits])).hit, true);
  assert.equal(Number((await one(`select count(*) n from v_checkpoint_calls`)).n), 9);
  // Banked today, so tonight's export and prune would not count it the same:
  // it waits for the next night.
  assert.equal((await prune('7,true')).would_delete, 0);

  // The guards hold: no direct delete or edit of any of the three tables.
  for (const t of ['checkpoint_call_record', 'checkpoint_call_summary', 'checkpoint_call_market_top']) {
    await assert.rejects(db.query(`delete from ${t}`), /Append-only/);
    await assert.rejects(db.query(`update ${t} set checkpoint_id=checkpoint_id`), /Append-only/);
    await assert.rejects(db.query(`truncate ${t}`), /Append-only|truncate/);
  }
  // The key holds: an outcome for a call nobody recorded is refused.
  await assert.rejects(db.query(`insert into fact_checkpoint_outcome (checkpoint_id,city_key,target_date,checkpoint,
      engine_version,local_decision_time,decided_at,winner_band_id,n_bands,ladder_has_winner,model_prob_on_winner,hit,
      brier_model,log_loss_model,market_complete,brier_uniform,log_loss_uniform)
    values(gen_random_uuid(),'x',current_date,'noon','v1',now()::timestamp,now(),'a',1,true,1,true,0,0,false,0,0)`),
    /foreign key/);

  // THE QUOTES PACKED (sql/ad4_market_top_packed.sql, 2 Jan): the same rows, one
  // row a date; the scoreboard answers the same; the next prune writes packs.
  const quotes = await rows('select * from checkpoint_call_market_top order by checkpoint_id');
  await db.exec(`drop table before_calls; create table before_calls as select * from v_checkpoint_calls;
    create table before_quotes as select * from checkpoint_call_market_top;`);
  await db.exec(PACKED); await db.exec(PACKED);   // re-runnable
  const n = async t => Number((await one(`select count(*) n from ${t}`)).n);
  assert.equal(await n('checkpoint_call_market_top'), 0);
  assert.equal(await n('checkpoint_call_market_top_packs'), 2);   // two dates
  assert.deepEqual(await rows('select * from v_checkpoint_call_market_top order by checkpoint_id'), quotes);
  await same('select * from v_checkpoint_call_market_top', 'select * from before_quotes');
  await same('select * from v_checkpoint_calls', 'select * from before_calls');
  // The call banked above is a day older: it leaves, and its quote is packed
  // beside the packs its date may already hold.
  await db.exec(`alter table fact_checkpoint_outcome disable trigger fact_checkpoint_outcome_immutable;
    update fact_checkpoint_outcome set banked_at=banked_at-interval '2 days' where checkpoint_id='${waits}';
    alter table fact_checkpoint_outcome enable trigger fact_checkpoint_outcome_immutable;`);
  const next = await prune('7,false,null,1');
  assert.equal(next.ok, true); assert.equal(next.deleted, 1);
  assert.equal(await n('checkpoint_call_market_top'), 0);
  assert.equal(await n('checkpoint_call_market_top_packs'), 3);
  assert.equal(await n('v_checkpoint_call_market_top'), 5);
  assert.deepEqual((await one('select market_top_band_id, quote from v_checkpoint_call_market_top where checkpoint_id=$1',
    [waits])), { market_top_band_id: b2, quote: { bid: 0.58, ask: 0.62, last: 0.6 } });
  await same('select * from v_checkpoint_calls', 'select * from before_calls');
  await assert.rejects(db.query('delete from checkpoint_call_market_top_packs'), /Append-only/);
  await assert.rejects(db.query('update checkpoint_call_market_top_packs set pack=9'), /Append-only/);
  await assert.rejects(db.query('truncate checkpoint_call_market_top_packs'), /Append-only/);
  await assert.rejects(db.query('truncate checkpoint_call_market_top'), /Append-only/);

  // Maintenance and the watchdog know the table.
  assert.equal((await one(`select public.request_reclaim('checkpoint_call_record') r`)).r.ok, true);
  await assert.rejects(db.query(`select public.request_reclaim('checkpoint_call_summary')`), /not a table the archive prunes/);
  assert.equal(Number((await one(`select count(*) n from job_sla where job='archive_call_record'`)).n), 1);

  // Access: the pages read the views; the tables, the export view and the
  // prune are the service role's.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    for (const t of ['checkpoint_call_summary', 'checkpoint_call_market_top', 'checkpoint_call_market_top_packs',
                     'v_checkpoint_call_market_top', 'v_prunable_call_record'])
      await assert.rejects(db.query(`select * from ${t}`), /permission denied/);
    await assert.rejects(db.query(`select public.prune_call_record(7,true)`), /permission denied/);
    assert.equal((await rows('select * from v_checkpoint_calls')).length, 9);
    assert.ok((await rows('select * from v_city_calibration_forward')).length >= 2);
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  assert.equal((await rows('select * from v_prunable_call_record')).length, 0);
  assert.equal((await rows('select * from checkpoint_call_summary')).length, 10);
  await db.exec('reset role');
  void recent; void today;
  await db.close();
  console.log('call-record-history: ok');
})().catch(e => { console.error(e); process.exit(1); });
