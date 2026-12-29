const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// Forecast history part 2 (sql/ad4_forecast_history_2.sql, 22 Dec): the
// weather model's forward predictions keep 3 days and the hit tournament's
// frozen forecasts 41; older rows leave only through the archive, with the
// floor, an explicit dry run, the archive's exact count, no signed manifest,
// no row the mirror may not have yet, and a count check. The skill view
// answers as if nothing had been pruned, through derived_model_forecast_scored.
const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  set timezone='UTC';
  create table public.cities(city_key text primary key);
  create table public.derived_model_promotion(city_key text, lead_days int, target text, state text);
  create table public.derived_city_day_features(city_key text, obs_date date, max_c numeric, n_obs int);
  create table public.proprietary_data_manifests(dataset text);
  create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
  create table public.ingest_log(job text,status text,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,d) $$;`;

// The original skill definition (ad4_25 before 22 Dec), over a given table.
const SKILL = t => `select m.city_key, m.lead_days, count(*)::int as n_days,
    round(avg(abs(m.predicted_max_c - o.max_c)), 2) as model_mae_c,
    round(avg(m.predicted_max_c - o.max_c), 2) as model_bias_c,
    round(avg(abs(m.nws_max_c - o.max_c)), 2) as nws_mae_c,
    round(avg(abs(m.prev_max_c - o.max_c)), 2) as persistence_mae_c,
    (avg(abs(m.predicted_max_c - o.max_c)) < avg(abs(m.nws_max_c - o.max_c))) as beat_nws,
    (avg(abs(m.predicted_max_c - o.max_c)) < avg(abs(m.prev_max_c - o.max_c))) as beat_persistence
  from ${t} m join public.derived_city_day_features o
    on o.city_key = m.city_key and o.obs_date = m.for_date and o.n_obs >= 12
  where m.predicted_max_c is not null group by m.city_key, m.lead_days`;

(async () => {
  const sql = read('sql/ad4_forecast_history_2.sql');
  assert.equal(read('supabase/migrations/20261222100000_forecast_history_2.sql'), sql);

  // Without the tables (a fresh install from sql/ alone) the file installs and
  // both prunes refuse rather than fail.
  {
    const db = new PGlite();
    await db.exec(BASE);
    await db.exec(sql); await db.exec(sql);
    for (const fn of ['prune_model_predictions(3,true)', 'prune_hit_forecasts(41,true)']) {
      const r = (await db.query(`select public.${fn} r`)).rows[0].r;
      assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    }
    await db.close();
  }

  const db = new PGlite();
  await db.exec(BASE);
  const one = async (q, p) => (await db.query(q, p)).rows[0];
  const rows = async (q, p) => (await db.query(q, p)).rows;

  // ad4_25 before this file (the scored copy absent: the plain definition),
  // then the page cache stores the skill view (ad4_89).
  await db.exec(read('sql/ad4_25_model_forecast.sql'));
  await db.exec(read('sql/ad4_89_page_cache.sql'));
  assert.ok((await one(`select to_regclass('public.mv_model_forecast_skill') is not null x`)).x);
  const liveOpts = async () => (await one(`select coalesce(reloptions::text,'') o from pg_class
    where oid='public.v_model_forecast_skill_live'::regclass`)).o;
  const optsBefore = await liveOpts();

  // The hit tournament's frozen forecasts (ad4_88's table) and the two
  // forecast tables freeze_hit_forecasts reads.
  await db.exec(`create table public.derived_hit_forecasts (
      city_key text not null, for_date date not null, lane text not null, model text not null,
      forecast_max_c numeric, known_at timestamptz not null, frozen_at timestamptz not null default now(),
      source_table text, primary key (city_key, for_date, lane, model, known_at));
    create table public.weather_forecasts(for_date date);
    create table public.weather_forecast_models(for_date date);`);

  // Predictions at ages 30, 10, 5, 4, 3, 2, 0 days, two leads; outcomes for
  // every day but one, one day with too few readings.
  const ages = [30, 10, 5, 4, 3, 2, 0];
  for (const city of ['nyc', 'chi']) {
    for (const age of ages) {
      for (const lead of [0, 1]) {
        await db.query(`insert into derived_model_forecast(city_key,for_date,run_at,lead_days,predicted_max_c,
            nws_max_c,prev_max_c,prev_source,contributions,inputs,model_mae_c,persistence_mae_c,beats_persistence,
            predicted_at,model_version)
          values($1,current_date-$2::int,now()-make_interval(days=>$2+$3),$3,20+$2*0.1+$3,21+$3*0.5,19.5,'observed',
            '{"nws":0.5}','{"lag":1}',1.1,1.4,true,now()-make_interval(days=>$2+$3+2),'v7')`,
          [city, age, lead]);
      }
      if (age !== 5 || city !== 'chi')
        await db.query(`insert into derived_city_day_features values($1,current_date-$2::int,$3,$4)`,
          [city, age, 20 + age * 0.05, age === 10 ? 6 : 24]);
    }
  }
  // A prediction with no number still lives in the table and is not scored.
  await db.query(`insert into derived_model_forecast(city_key,for_date,run_at,lead_days,predicted_max_c,predicted_at)
    values('nyc',current_date-30,now()-interval '40 days',2,null,now()-interval '40 days')`);
  await db.exec(`create table ref_dmf as select * from derived_model_forecast`);
  const reference = SKILL('ref_dmf');
  const same = async (a, b) => {
    for (const [x, y] of [[a, b], [b, a]])
      assert.equal(Number((await one(`select count(*) n from ((${x}) except all (${y})) d`)).n), 0, `${x}\n-- vs --\n${y}`);
  };
  await same('select * from v_model_forecast_skill_live', reference);
  await db.exec('refresh materialized view mv_model_forecast_skill');
  await same('select * from v_model_forecast_skill', reference);
  // Four scored city-leads, each over days the prune will take and days it keeps.
  assert.deepEqual((await rows(`select n_days from (${reference}) r order by city_key, lead_days`)).map(r => r.n_days),
    [5, 5, 6, 6]);

  await db.exec(sql); await db.exec(sql);
  // The definition the page cache stores is the union now, with its options kept.
  assert.match((await one(`select pg_get_viewdef('public.v_model_forecast_skill_live'::regclass) d`)).d,
    /derived_model_forecast_scored/);
  assert.equal(await liveOpts(), optsBefore);
  await same('select * from v_model_forecast_skill_live', reference);

  // Every column of each table is in its view, plus the joined key.
  const cols = async rel => (await rows(`select column_name from information_schema.columns
    where table_schema='public' and table_name=$1 order by column_name`, [rel])).map(r => r.column_name);
  assert.deepEqual(await cols('v_prunable_model_predictions'),
    [...await cols('derived_model_forecast'), 'model_prediction_key'].sort());
  assert.deepEqual(await cols('v_prunable_hit_forecasts'),
    [...await cols('derived_hit_forecasts'), 'hit_forecast_key'].sort());

  // ---- prune_model_predictions --------------------------------------------
  const pm = async args => (await one(`select public.prune_model_predictions(${args}) r`)).r;
  const total = async t => Number((await one(`select count(*) n from ${t}`)).n);
  const before = await total('derived_model_forecast');
  assert.equal((await pm('2,true')).ok, false);
  assert.equal((await pm('null,true')).ok, false);
  assert.equal((await pm('3,null')).ok, false);
  assert.match((await pm('3,false')).error, /p_expected_rows is required/);
  await db.exec(`insert into proprietary_data_manifests values('model_predictions')`);
  assert.match((await pm('3,true')).error, /signed/);
  await db.exec(`delete from proprietary_data_manifests`);

  // Ages 30, 10, 5 and 4 are older than 3 days: 2 cities x 4 ages x 2 leads + the null one.
  const doomed = Number((await one(`select count(*) n from derived_model_forecast where for_date<current_date-3`)).n);
  assert.equal(doomed, 17);
  const dry = await pm('3,true');
  assert.equal(dry.ok, true); assert.equal(dry.dry_run, true); assert.equal(dry.would_delete, doomed);
  // A later p_before is clamped to the floor; an earlier one is taken.
  assert.equal((await pm('3,true,current_date')).would_delete, doomed);
  assert.equal((await pm('3,true,current_date-6')).would_delete, 9);

  // A row written since yesterday's UTC midnight may not be in the mirror.
  await db.exec(`update derived_model_forecast set predicted_at=now() where city_key='nyc' and for_date=current_date-10 and lead_days=0`);
  const young = await pm(`3,false,null,${doomed}`);
  assert.equal(young.ok, false); assert.match(young.error, /mirror/);
  await db.exec(`update derived_model_forecast set predicted_at=now()-interval '3 days' where city_key='nyc' and for_date=current_date-10 and lead_days=0`);
  await db.exec(`update ref_dmf set predicted_at=now()-interval '3 days' where city_key='nyc' and for_date=current_date-10 and lead_days=0`);

  // The archive's count must be the prune's own.
  const off = await pm(`3,false,null,${doomed - 1}`);
  assert.equal(off.ok, false); assert.match(off.error, /count mismatch/);
  assert.equal(await total('derived_model_forecast'), before);
  assert.equal(await total('derived_model_forecast_scored'), 0);

  const done = await pm(`3,false,null,${doomed}`);
  assert.equal(done.ok, true); assert.equal(done.deleted, doomed);
  assert.equal(await total('derived_model_forecast'), before - doomed);
  assert.equal(Number((await one(`select count(*) n from derived_model_forecast where for_date<current_date-3`)).n), 0);
  // The scored copy is exactly the deleted rows' seven columns.
  await same('select city_key,for_date,run_at,lead_days,predicted_max_c,nws_max_c,prev_max_c from derived_model_forecast_scored',
    'select city_key,for_date,run_at,lead_days,predicted_max_c,nws_max_c,prev_max_c from ref_dmf where for_date<current_date-3');
  // The skill page answers as if nothing had been pruned: the live definition
  // at once, the stored copy after its refresh.
  await same('select * from v_model_forecast_skill_live', reference);
  await db.exec('refresh materialized view mv_model_forecast_skill');
  await same('select * from v_model_forecast_skill', reference);
  // A repaired outcome reaches the archived rows too.
  await db.exec(`insert into derived_city_day_features values('chi',current_date-5,25.5,24)`);
  await db.exec(`update derived_city_day_features set max_c=max_c+1.5 where obs_date=current_date-30`);
  await same('select * from v_model_forecast_skill_live', reference);
  assert.equal((await pm('3,true')).would_delete, 0);
  // Re-running the file leaves the copy as it is.
  await db.exec(sql);
  assert.equal(await total('derived_model_forecast_scored'), doomed);
  await same('select * from v_model_forecast_skill_live', reference);

  // ---- prune_hit_forecasts ------------------------------------------------
  const ph = async args => (await one(`select public.prune_hit_forecasts(${args}) r`)).r;
  for (const age of [200, 90, 50, 42, 41, 40, 5]) {
    for (const lane of ['asof', 'research']) {
      await db.query(`insert into derived_hit_forecasts values('nyc',current_date-$1::int,$2,'gfs',18.5,
        now()-make_interval(days=>$1+1),now()-make_interval(days=>$1),
        case when $1>100 then null else 'weather_forecasts' end)`, [age, lane]);
    }
  }
  const hitsBefore = await total('derived_hit_forecasts');
  assert.equal((await ph('40,true')).ok, false);
  assert.equal((await ph('41,null')).ok, false);
  assert.match((await ph('41,false')).error, /p_expected_rows is required/);
  await db.exec(`insert into proprietary_data_manifests values('derived_hit_forecasts')`);
  assert.match((await ph('41,true')).error, /signed/);
  await db.exec(`delete from proprietary_data_manifests`);
  // Ages 200, 90, 50 and 42 are older than 41 days, two lanes each.
  assert.equal((await ph('41,true')).would_delete, 8);
  // A forecast table that still holds a day before the cutoff: the freeze
  // would write it back.
  await db.exec(`insert into weather_forecasts values(current_date-45)`);
  assert.match((await ph('41,false,null,8')).error, /freeze_hit_forecasts/);
  await db.exec(`delete from weather_forecasts; insert into weather_forecasts values(current_date-3)`);
  await db.exec(`insert into weather_forecast_models values(current_date-50)`);
  assert.match((await ph('41,true')).error, /freeze_hit_forecasts/);
  await db.exec(`delete from weather_forecast_models; insert into weather_forecast_models values(current_date-2)`);
  // A row frozen since yesterday's UTC midnight may not be in the mirror.
  await db.exec(`update derived_hit_forecasts set frozen_at=now() where for_date=current_date-90 and lane='asof'`);
  assert.match((await ph('41,false,null,8')).error, /mirror/);
  await db.exec(`update derived_hit_forecasts set frozen_at=now()-interval '2 days' where for_date=current_date-90`);
  assert.match((await ph('41,false,null,7')).error, /count mismatch/);
  assert.equal(await total('derived_hit_forecasts'), hitsBefore);
  const hd = await ph('41,false,null,8');
  assert.equal(hd.ok, true); assert.equal(hd.deleted, 8);
  assert.deepEqual((await rows(`select distinct current_date-for_date age from derived_hit_forecasts order by 1`)).map(r => r.age),
    [5, 40, 41]);
  assert.equal((await ph('41,true')).would_delete, 0);

  // ---- 29 Dec: 11 days ----------------------------------------------------
  const eleven = read('sql/ad4_hit_forecasts_keep_eleven_days.sql');
  assert.equal(read('supabase/migrations/20270104110000_hit_forecasts_keep_eleven_days.sql'), eleven);
  await db.exec(eleven); await db.exec(eleven);
  assert.match((await ph('10,true')).error, /at least 11/);
  await db.exec(`insert into weather_forecasts values(current_date-12)`);
  assert.match((await ph('11,true')).error, /freeze_hit_forecasts/);
  await db.exec(`delete from weather_forecasts where for_date=current_date-12`);
  assert.equal((await ph('11,true')).would_delete, 4);
  assert.match((await ph('11,false,null,3')).error, /count mismatch/);
  assert.equal((await ph('11,false,null,4')).deleted, 4);
  assert.deepEqual((await rows(`select distinct current_date-for_date age from derived_hit_forecasts`)).map(r => r.age), [5]);

  // ---- reclaim, SLA, autovacuum, grants ----------------------------------
  for (const t of ['derived_hit_forecasts', 'derived_model_forecast', 's10_shadow_checkpoints'])
    assert.equal((await one(`select public.request_reclaim($1) r`, [t])).r.ok, true);
  await assert.rejects(db.query(`select public.request_reclaim('derived_model_forecast_scored')`), /not a table the archive prunes/);
  const list = text => { const b = text.slice(text.indexOf('v_allowed constant text[] := array[')); return b.slice(0, b.indexOf('];')).match(/'(\w+)'/g); };
  // ad4_66 is the newest list; a later dataset adds to its end. Every table
  // allowed here is still allowed there, and derived_hit_forecasts with them.
  const ours = list(sql), ad4_66 = list(read('sql/ad4_66_reclaim_archived_tables.sql'));
  assert.deepEqual(ad4_66.slice(0, ours.length), ours);
  assert.ok(ours.includes("'derived_hit_forecasts'"));
  assert.deepEqual((await rows(`select job from job_sla order by job`)).map(r => r.job),
    ['archive_hit_forecasts', 'archive_model_predictions']);
  for (const t of ['derived_model_forecast', 'derived_hit_forecasts'])
    assert.match((await one(`select reloptions::text o from pg_class where oid=$1::regclass`, [t])).o,
      /autovacuum_vacuum_scale_factor=0.05/);
  for (const rel of ['derived_model_forecast_scored', 'v_prunable_model_predictions', 'v_prunable_hit_forecasts']) {
    for (const role of ['anon', 'authenticated'])
      assert.equal((await one(`select has_table_privilege($1,$2,'select') x`, [role, rel])).x, false, `${role} ${rel}`);
    assert.equal((await one(`select has_table_privilege('service_role',$1,'select') x`, [rel])).x, true, rel);
  }
  for (const fn of ['prune_model_predictions(integer,boolean,date,bigint)', 'prune_hit_forecasts(integer,boolean,date,bigint)']) {
    for (const role of ['anon', 'authenticated'])
      assert.equal((await one(`select has_function_privilege($1,$2,'execute') x`, [role, fn])).x, false, `${role} ${fn}`);
    assert.equal((await one(`select has_function_privilege('service_role',$1,'execute') x`, [fn])).x, true);
  }
  // The page still reads the skill view as before.
  assert.equal((await one(`select has_table_privilege('anon','v_model_forecast_skill','select') x`)).x, true);
  assert.equal((await one(`select has_table_privilege('anon','v_model_forecast_skill_live','select') x`)).x, false);

  // ---- without the page cache: the view itself is the union ---------------
  {
    const plain = new PGlite();
    await plain.exec(BASE);
    await plain.exec(read('sql/ad4_25_model_forecast.sql'));
    await plain.exec(sql);
    const d = (await plain.query(`select pg_get_viewdef('public.v_model_forecast_skill'::regclass) d`)).rows[0].d;
    assert.match(d, /derived_model_forecast_scored/);
    // and ad4_25 run again after it keeps the union
    await plain.exec(read('sql/ad4_25_model_forecast.sql'));
    assert.match((await plain.query(`select pg_get_viewdef('public.v_model_forecast_skill'::regclass) d`)).rows[0].d,
      /derived_model_forecast_scored/);
    await plain.close();
  }

  await db.close();
  console.log('PASS: forecast-history-2: the weather model\'s predictions keep 3 days and the hit tournament\'s frozen forecasts 41; each prune refuses below its floor, without an explicit dry run, without the archive\'s count or with another, with a signed manifest, with a row the mirror may not have, and (hit forecasts) while a forecast table holds a day before the cutoff; it deletes exactly what it counted; the scored copy is exactly the deleted predictions\' columns, so the skill view (live and stored) answers as before, a repaired outcome included; reclaim, SLA, autovacuum and grants; re-runnable');
})().catch(e => { console.error(e); process.exit(1); });
