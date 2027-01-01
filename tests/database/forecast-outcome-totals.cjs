const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// FORECAST OUTCOMES KEEP 46 DAYS (sql/ad4_forecast_outcome_totals.sql, 26 Dec).
// Older fact_forecast_outcome rows leave only through the archive, with the
// floor, an explicit dry run, the archive's exact count, no signed manifest,
// no row the mirror may not have, no removed key back in the table, a lock,
// the DELETE-only archive exemption and count checks. Every whole-history
// reader, built from its own body in the repository (ad4_18, ad4_31,
// ad4_35, ad4_40, ad4_62, ad4_87, 20260913100000, 20261113103335), answers
// exactly what its old body answers over a copy of every row ever banked that
// nothing prunes: EXCEPT ALL both ways, after the prune, after the verified
// weather outcome of an archived day changes, after a removed key is written
// again (skipped, as the upsert skipped a held key), after a never-banked old
// key is banked and pruned, and as the browser's role.
//
// Part 2: mv_venue_band_resolution keeps bands resolving from current_date-3
// only when its readers are the stored ladder's chain, and the stored ladder
// (yesterday on) is the same row for row.

const between = (text, head, tail) => {
  const a = text.indexOf(head); assert.ok(a >= 0, head);
  const b = text.indexOf(tail, a); assert.ok(b >= 0, tail);
  return text.slice(a, b + tail.length);
};
const AD4_18 = read('sql/ad4_18_databank.sql');
const AD4_31 = read('sql/ad4_31_predictive.sql');
const AD4_35 = read('sql/ad4_35_databank_inventory.sql');
const AD4_40 = read('sql/ad4_40_synthesis.sql');
const AD4_62 = read('sql/ad4_62_settled_history_ungated.sql');
const AD4_70 = read('sql/ad4_70_archive_exemption.sql');
const AD4_87 = read('sql/ad4_87_market_settlement_gaps.sql');
const PHASE2A = read('supabase/migrations/20260913100000_phase2a_verified_outcome_truth.sql');
const HEALTH = read('supabase/migrations/20261113103335_outcome_health_shared_resolution.sql');

const TABLE = between(AD4_18, 'create table if not exists fact_forecast_outcome (', ');');
const IMMUTABLE = between(AD4_70, 'create or replace function arbdesk_private.immutable_record()', '$fn$;');
const WEATHER_OUTCOMES = between(PHASE2A, 'create or replace view public.v_verified_weather_outcomes', "record_status = 'verified';");
const VERIFIED = between(PHASE2A, 'create or replace view public.v_verified_fact_forecast_outcome', '<= 0.01;');
const SCORECARD = between(PHASE2A, 'create or replace view public.v_prediction_scorecard', 'order by city_key, model, lead_days;');
const SCORECARD_31 = between(AD4_31, 'create or replace view v_prediction_scorecard as', 'order by city_key, model, lead_days;');
const SCORECARD_ALL = between(AD4_62, 'create or replace view v_prediction_scorecard_all as', 'order by city_key, model, lead_days;');
const COVERAGE = between(AD4_18, 'create or replace view v_databank_coverage as', 'from fact_signal_outcome;');
const FINDINGS = between(AD4_40, 'create view v_synthesis_findings as', 'join synthesis_thresholds t on t.kind = f.kind;');
const LEARNING = between(AD4_40, 'create view v_learning_state as', 'from pred;');
const PLURAL = between(AD4_40, 'create or replace function ad4_plural', '$$;');
const THRESHOLDS = between(AD4_40, 'create table if not exists synthesis_thresholds', 'note = excluded.note;');
const GAPS = between(AD4_87, 'create or replace view v_market_settlement_gaps as', 'where issue is not null;');
const EVIDENCE_HEALTH = between(HEALTH, 'create or replace view public.v_outcome_evidence_health', 'from venue_stats cross join weather_stats;');
const INVENTORY = between(AD4_35, "do $ad4$\ndeclare\n  v_parts text[] := array[]::text[];", "order by p.ord $v$, array_to_string(v_parts, ' union all '));\nend\n$ad4$;");

const TARGETS = ['v_prediction_scorecard_all', 'v_prediction_scorecard', 'v_synthesis_findings', 'v_learning_state',
  'v_databank_coverage', 'v_outcome_evidence_health', 'v_market_settlement_gaps', 'v_synthesis_inventory'];

const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  set timezone='UTC';
  create schema arbdesk_private;
  ${IMMUTABLE}
  create table public.proprietary_data_manifests(dataset text);
  create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
  create table public.ingest_log(job text,status text,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,d) $$;
  ${TABLE}
  create trigger proprietary_fact_immutable before update or delete on public.fact_forecast_outcome
    for each row execute function arbdesk_private.immutable_record();
  alter table public.fact_forecast_outcome enable row level security;
  create policy fact_forecast_outcome_read on public.fact_forecast_outcome for select using (true);
  grant select on public.fact_forecast_outcome to anon, authenticated;
  grant select, insert on public.fact_forecast_outcome to service_role;
  create table public.weather_resolution_evidence(evidence_id bigint primary key, city_key text, for_date date,
    observed_max_c numeric, unit text, source_authority text, station_id text, observed_at timestamptz,
    captured_at timestamptz, parser_version text, payload_sha256 text, supersedes_evidence_id bigint,
    record_status text);
  ${WEATHER_OUTCOMES}
  alter view public.v_verified_weather_outcomes set (security_invoker = false);
  ${VERIFIED}
  grant select on public.v_verified_weather_outcomes, public.v_verified_fact_forecast_outcome to anon, authenticated, service_role;`;

// What the other readers read beside the forecast outcomes: the columns their
// bodies name, empty or with a few rows.
const STUBS = `
  create table public.cities(city_key text primary key, display_name text, status text, timezone text);
  create table public.markets(market_id int primary key, city_key text, resolution_date date, event_slug text,
    closed boolean, closed_reason text, winning_band_id int);
  create table public.bands(band_id int primary key, market_id int);
  create table public.fact_band_outcome(band_id int, city_key text, for_date date, observed_max_c numeric,
    settled_yes boolean, captured_at timestamptz);
  create table public.fact_signal_outcome(signal_id int, city_key text, for_date date, captured_at timestamptz);
  create table public.weather_observations(city_key text, valid_at timestamptz);
  create table public.paper_resolution_evidence(captured_at timestamptz);
  create table public.derived_city_day_features(city_key text, obs_date date, morning_temp_c numeric, max_c numeric,
    min_c numeric, delta_max_c numeric, cloud_mean numeric, computed_at timestamptz);
  create table public.derived_city_climate(city_key text, normal_max_c numeric, sd_max_c numeric);
  create table public.derived_weather_peak(city_key text, n_days int, peak_hour_local numeric);
  create table public.weather_forecasts(city_key text, for_date date, forecast_max_c numeric, run_at timestamptz);
  create table public.derived_forecast_skill(computed_at timestamptz);
  create table public.derived_weather_model(fitted_at timestamptz, beats_persistence boolean);
  create table public.derived_model_forecast(run_at timestamptz);
  create view public.v_fact_band_outcome_clean as select band_id, city_key, for_date, settled_yes,
    null::numeric as model_prob, null::numeric as market_price from public.fact_band_outcome;
  create view public.v_latest_edge as select null::int as band_id, null::numeric as edge_net_pp,
    null::boolean as tradeable, null::timestamptz as computed_at where false;
  create table public.venue_state(market_id int primary key, resolution_state text);
  create view public.v_venue_market_resolution as select market_id, resolution_state, null::int as winning_band_id
    from public.venue_state;
  create view public.v_venue_band_resolution as select b.band_id, b.market_id, v.resolution_state, true as settled_yes
    from public.bands b join public.venue_state v using (market_id);
  create view public.v_band_outcome_coherence as select city_key, for_date, true as coherent from public.fact_band_outcome;
  create view public.v_station_day_max as select null::text as city_key, null::date as for_date,
    null::numeric as max_c_hourly where false;
  create function public.market_day_ended(c text, d date) returns boolean language sql stable as $$ select d < current_date $$;
  ${PLURAL}
  ${THRESHOLDS}
  grant select on all tables in schema public to anon, authenticated, service_role;`;

const READERS = [SCORECARD_ALL, SCORECARD, COVERAGE, FINDINGS, LEARNING, GAPS, EVIDENCE_HEALTH].join('\n') + '\n' + INVENTORY;

(async () => {
  const sql = read('sql/ad4_forecast_outcome_totals.sql');
  assert.equal(read('supabase/migrations/20270108170000_forecast_outcomes_packed.sql'), sql);

  // Without the table (a fresh install from sql/ before ad4_18) the file
  // installs, twice, and the prune refuses rather than fails.
  {
    const db = new PGlite();
    await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
      create table public.proprietary_data_manifests(dataset text);`);
    await db.exec(sql); await db.exec(sql);
    const r = (await db.query(`select public.prune_forecast_outcomes(46,true) r`)).rows[0].r;
    assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    assert.equal((await db.query(`select to_regclass('public.v_fact_forecast_outcome_whole') x`)).rows[0].x, null);
    await db.close();
  }

  // THE UPGRADE (1 Jan): a database where the old file ran and pruned, the live
  // case. Every row of the old table is in the packs, exactly; the old name is
  // the view over them; a re-run changes nothing; the next prune adds to it.
  {
    const up = new PGlite();
    const get = async q => (await up.query(q)).rows[0];
    await up.exec(BASE);
    await up.exec(read('supabase/migrations/20261227160000_forecast_outcome_totals.sql'));
    await up.exec(`insert into fact_forecast_outcome(city_key,for_date,model,lead_days,forecast_max_c,observed_max_c,captured_at)
      select c, current_date-a, m, l, (20+a*0.1+l)::numeric(6,2), case when a%5=0 then 20.2222222222222222 else 21.50 end,
             now()-interval '40 days'+a*interval '1 second'
        from unnest(array['x','y']) c, generate_series(40,70) a, unnest(array['gfs','icon']) m, unnest(array[0,1,3]) l`);
    const before = (await get(`select prune_forecast_outcomes(50,true) r`)).r.would_delete;
    assert.equal((await get(`select prune_forecast_outcomes(50,false,null,${before}) r`)).r.deleted, before);
    assert.equal((await get(`select relkind k from pg_class where oid='fact_forecast_outcome_compact'::regclass`)).k, 'r');
    await up.exec(`create table kept as select * from fact_forecast_outcome_compact; create table whole as select * from v_fact_forecast_outcome_whole`);
    const same = async (a, b) => Number((await get(`select count(*) n from ((select *, forecast_max_c::text, observed_max_c::text from ${a} except all select *, forecast_max_c::text, observed_max_c::text from ${b})
      union all (select *, forecast_max_c::text, observed_max_c::text from ${b} except all select *, forecast_max_c::text, observed_max_c::text from ${a})) d`)).n);
    await up.exec(sql); await up.exec(sql);
    assert.equal((await get(`select relkind k from pg_class where oid='fact_forecast_outcome_compact'::regclass`)).k, 'v');
    assert.equal((await get(`select to_regclass('fact_forecast_outcome_compact_rows') k`)).k, null);
    assert.equal(await same('kept', 'fact_forecast_outcome_compact'), 0);
    assert.equal(await same('whole', 'v_fact_forecast_outcome_whole'), 0);
    assert.ok(Number((await get(`select count(*) n from fact_forecast_outcome_packs`)).n) <= 31, 'one row a date');
    const next = (await get(`select prune_forecast_outcomes(46,true) r`)).r.would_delete;
    assert.ok(next > 0);
    assert.equal((await get(`select prune_forecast_outcomes(46,false,null,${next}) r`)).r.deleted, next);
    assert.equal(await same('whole', 'v_fact_forecast_outcome_whole'), 0);
    await up.exec('set role anon');
    assert.equal(Number((await get(`select count(*) n from fact_forecast_outcome_compact`)).n), before + next);
    await up.close();
  }

  const db = new PGlite();
  const one = async (q, p) => (await db.query(q, p)).rows[0];
  const rows = async (q, p) => (await db.query(q, p)).rows;
  await db.exec(BASE + STUBS + READERS);
  // The browser's grants on the readers (ad4_18, ad4_35, ad4_40, ad4_62,
  // 20260913100000), which create or replace keeps.
  await db.exec(`grant select on ${TARGETS.map(v => 'public.' + v).join(', ')} to anon, authenticated, service_role`);

  // THE ANSWERS AS THEY WERE: each reader's own body as Postgres stored it,
  // over ref.ffo, a copy of every outcome ever banked that nothing prunes, and
  // ref.vffo, the verified view's body over it.
  await db.exec(`create schema ref;
    ${TABLE.replace('fact_forecast_outcome', 'ref.ffo')}
    ${VERIFIED.replace('public.v_verified_fact_forecast_outcome', 'ref.vffo').replace('public.fact_forecast_outcome', 'ref.ffo')}`);
  const optionsBefore = {};
  for (const v of TARGETS) {
    const def = (await one(`select pg_get_viewdef($1::regclass, true) d`, [`public.${v}`])).d;
    const refDef = def.replace(/\b(public\.)?v_verified_fact_forecast_outcome\b/g, 'ref.vffo')
      .replace(/(?<![\w.])(public\.)?fact_forecast_outcome\b/g, 'ref.ffo');
    assert.notEqual(refDef, def, `${v} reads the forecast outcomes`);
    await db.exec(`create view ref.${v} as ${refDef}`);
    optionsBefore[v] = (await one(`select coalesce(reloptions::text,'') o from pg_class where oid=$1::regclass`, [`public.${v}`])).o;
  }
  assert.match(optionsBefore.v_prediction_scorecard, /security_invoker=true/);

  // Three cities; days from 400 to 1 back, with the window edges (45/46,
  // 180/181, 365/366) and every seventh day; two models, three leads;
  // maxima with long decimals; on one city-day the models bank different
  // observed values.
  await db.exec(`insert into cities values ('alpha','Alpha','active','UTC'),('beta','Beta','active','UTC'),
    ('gamma','Gamma','retired','UTC')`);
  const days = [...new Set([1, 2, 7, 44, 45, 46, 47, 48, 179, 180, 181, 182, 364, 365, 366, 367,
    ...Array.from({ length: 57 }, (_, i) => 7 * (i + 1))])].sort((a, b) => a - b);
  const bank = async (target, city, age, model, lead, forecast, observed, capturedAge) =>
    db.query(`insert into ${target}(city_key,for_date,model,lead_days,run_at,forecast_max_c,observed_max_c,obs_source,n_obs,captured_at)
      values($1,current_date-$2::int,$3,$4,(current_date-$2::int-$4::int)::timestamptz,$5::numeric,$6::numeric,'station_hourly',24,
             (current_date-$7::int)::timestamptz + interval '3 hours')
      on conflict do nothing`, [city, age, model, lead, forecast, observed, capturedAge]);
  const both = async (...a) => { await bank('public.fact_forecast_outcome', ...a); await bank('ref.ffo', ...a); };
  let n = 0;
  for (const [ci, city] of ['alpha', 'beta', 'gamma'].entries())
    for (const age of days)
      for (const model of ['gfs', 'ecmwf'])
        for (const lead of [0, 1, 3]) {
          const observed = age % 13 === 0 ? `${20 + ci}.2222222222222222` : (18 + ci + (age % 9) * 0.37).toFixed(2);
          const spread = (((age * 7 + lead * 3 + (model === 'gfs' ? 1 : 0)) % 11) - 5) * 0.3;
          const forecast = (Number(observed) + spread).toFixed(3);
          const banked = city === 'beta' && age === 91 && model === 'ecmwf' ? (Number(observed) + 0.5).toFixed(2) : observed;
          await both(city, age, model, lead, forecast, banked, Math.max(age - 1, 2));
          n++;
        }
  // The verified weather outcome: exact, off by exactly 0.01 (verified), off by
  // 0.011 (not), a day with none, and a superseded record.
  let eid = 0;
  for (const [ci, city] of ['alpha', 'beta', 'gamma'].entries())
    for (const age of days) {
      if (age % 3 === 1) continue;
      const base = age % 13 === 0 ? Number(`${20 + ci}.2222222222222222`) : Number((18 + ci + (age % 9) * 0.37).toFixed(2));
      const off = age % 5 === 0 ? 0.01 : age % 11 === 0 ? 0.011 : 0;
      await db.query(`insert into weather_resolution_evidence(evidence_id,city_key,for_date,observed_max_c,captured_at,record_status)
        values($1,$2,current_date-$3::int,$4::numeric + $5::numeric,now()-interval '1 day','verified')`,
        [++eid, city, age, age % 13 === 0 ? `${20 + ci}.2222222222222222` : base.toFixed(2), off.toFixed(3)]);
    }
  // Markets for /v_market_settlement_gaps: disputed ones (listed with their
  // banked maximum and collection start) and one with no temperature.
  await db.exec(`insert into markets values
    (1,'alpha',current_date-91,'a91',true,null,null),(2,'beta',current_date-91,'b91',true,null,null),
    (3,'alpha',current_date-3,'a3',true,null,null),(4,'beta',current_date-90,'b90',true,null,null),
    (5,'alpha',current_date-400,'a400',true,null,null),(6,'alpha',current_date-2,'a2',true,null,null);
    insert into venue_state values (1,'disputed'),(2,'disputed'),(3,'disputed'),(5,'disputed');
    insert into bands values (10,1),(20,2),(30,3),(40,4),(50,5),(60,6);
    insert into fact_band_outcome values (10,'alpha',current_date-91,null,true,now());
    insert into fact_signal_outcome values (1,'alpha',current_date-5,now());
    insert into derived_forecast_skill values (now()); insert into derived_model_forecast values (now());`);

  const differences = async v => Number((await one(`select count(*) n from ((select * from public.${v} except all select * from ref.${v})
    union all (select * from ref.${v} except all select * from public.${v})) d`)).n);
  const allSame = async (when) => {
    for (const v of TARGETS) {
      assert.equal(await differences(v), 0, `${v} ${when}`);
      assert.ok(Number((await one(`select count(*) n from public.${v}`)).n) > 0, `${v} has rows ${when}`);
    }
  };
  await allSame('before the install');

  // The install: every reader rebuilt and checked; options unchanged.
  await db.exec(sql);
  await db.exec(sql);    // every migration runs, every time
  for (const v of TARGETS) {
    const def = (await one(`select pg_get_viewdef($1::regclass, true) d`, [`public.${v}`])).d;
    assert.match(def, /fact_forecast_outcome_whole/, `${v} reads the whole history`);
    assert.doesNotMatch(def.replace(/\w*fact_forecast_outcome_whole/g, ''), /fact_forecast_outcome/, `${v} reads only the whole history`);
    assert.equal((await one(`select coalesce(reloptions::text,'') o from pg_class where oid=$1::regclass`, [`public.${v}`])).o,
      optionsBefore[v], `${v} keeps its options`);
  }
  await allSame('after the install');

  // The archive's export: every column, numbers as Postgres's own text, the
  // key built from all four columns; service role only.
  const ex = await one(`select * from v_prunable_forecast_outcomes where city_key='alpha' and for_date=current_date-91 and model='gfs' and lead_days=1`);
  assert.equal(ex.observed_max_c, '20.2222222222222222');
  assert.equal(ex.forecast_outcome_key, JSON.stringify(['alpha', ex.for_date.toISOString().slice(0, 10), 'gfs', 1]).replace(/,/g, ', '));
  await db.exec('set role anon');
  await assert.rejects(db.query('select * from v_prunable_forecast_outcomes'), /permission denied/);
  await assert.rejects(db.query('select public.prune_forecast_outcomes(46,true)'), /permission denied/);
  await db.exec('reset role');

  // THE GUARDS.
  const prune = async args => (await one(`select public.prune_forecast_outcomes(${args}) r`)).r;
  for (const [args, msg] of [['45,true', /at least 46/], ['46,null', /explicit/], ['46,false', /p_expected_rows/]]) {
    const r = await prune(args); assert.equal(r.ok, false); assert.match(r.error, msg);
  }
  const old = Number((await one(`select count(*) n from fact_forecast_outcome where for_date < current_date-46`)).n);
  assert.ok(old > 0);
  const dry = await prune('46,true');
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, old);
  assert.equal(dry.older_than.slice(0, 10), (await one(`select (current_date-46)::text d`)).d);
  // a later p_before is clamped to the floor
  assert.equal((await prune(`46,true,current_date`)).would_delete, old);
  const mismatch = await prune(`46,false,null,${old - 1}`);
  assert.equal(mismatch.ok, false); assert.match(mismatch.error, /count mismatch/);
  await db.exec(`insert into proprietary_data_manifests values ('fact_forecast_outcome')`);
  assert.match((await prune('46,true')).error, /signed/);
  await db.exec(`delete from proprietary_data_manifests`);
  // The append-only guard still refuses everything but the archive's delete.
  await assert.rejects(db.query(`delete from fact_forecast_outcome where for_date < current_date-46`), /Append-only/);
  await assert.rejects(db.query(`update fact_forecast_outcome set n_obs=1`), /Append-only/);
  // Nothing removed yet.
  assert.equal(Number((await one(`select count(*) n from fact_forecast_outcome`)).n), n);

  // THE PRUNE.
  const done = await prune(`46,false,null,${old}`);
  assert.equal(done.ok, true, JSON.stringify(done)); assert.equal(done.deleted, old);
  assert.equal(Number((await one(`select count(*) n from fact_forecast_outcome where for_date < current_date-46`)).n), 0);
  assert.equal(Number((await one(`select count(*) n from fact_forecast_outcome_compact`)).n), old);
  assert.equal(Number((await one(`select count(*) n from fact_forecast_outcome`)).n), n - old);
  assert.equal((await one(`select current_setting('arbdesk.archiving', true) s`)).s || '', '');
  // The compact copy is every removed row's read columns, exactly.
  assert.equal(Number((await one(`select count(*) n from ((select city_key,for_date,model,lead_days,forecast_max_c,observed_max_c,captured_at
      from ref.ffo where for_date < current_date-46 except all select * from fact_forecast_outcome_compact)
    union all (select * from fact_forecast_outcome_compact except all select city_key,for_date,model,lead_days,forecast_max_c,observed_max_c,captured_at
      from ref.ffo where for_date < current_date-46)) d`)).n), 0);
  await allSame('after the prune');
  // The copy is append-only too.
  await assert.rejects(db.query(`delete from fact_forecast_outcome_packs`), /Append-only/);
  await assert.rejects(db.query(`update fact_forecast_outcome_packs set pack=9`), /Append-only/);
  await assert.rejects(db.query(`truncate fact_forecast_outcome_packs`), /Append-only/);
  assert.equal((await prune('46,true')).would_delete, 0);

  // A later verification reaches the archived days: a day that had no
  // verified outcome gets one, and a verified day's record is superseded by
  // one that disagrees.
  await db.query(`insert into weather_resolution_evidence(evidence_id,city_key,for_date,observed_max_c,captured_at,record_status)
    select 9001,'alpha',current_date-364,observed_max_c,now(),'verified' from ref.ffo
     where city_key='alpha' and for_date=current_date-364 limit 1`);
  await db.query(`insert into weather_resolution_evidence(evidence_id,city_key,for_date,observed_max_c,captured_at,record_status)
    values (9002,'beta',current_date-180,99,now(),'verified')`);
  await allSame('after the verified outcomes changed');

  // A removed key written again is skipped, as the upsert skipped a key the
  // table held; ref.ffo ignores it the same way.
  await both('alpha', 91, 'gfs', 1, '1', '2', 90);
  assert.equal(Number((await one(`select count(*) n from fact_forecast_outcome where for_date=current_date-91`)).n), 0);
  // Only the prune writes the copy: the service role and the browser cannot.
  await db.exec('set role service_role');
  await assert.rejects(db.query(`insert into fact_forecast_outcome_packs values (current_date,1,'{x}','{m}','{0}','{1}','{1}',array[now()])`), /permission denied/);
  await db.exec('reset role');
  await db.exec('set role anon');
  await assert.rejects(db.query(`insert into fact_forecast_outcome_packs values (current_date,1,'{x}','{m}','{0}','{1}','{1}',array[now()])`), /permission denied/);
  await db.exec('reset role');
  // A key never banked before, banked late for an old day, is read at once
  // and removed by the next prune.
  await both('beta', 200, 'icon', 2, '30.5', '31.25', 3);
  await both('alpha', 10, 'icon', 1, '25', '24.5', 9);
  await allSame('after a late and a recent banking');
  const late = await prune('46,true');
  assert.equal(late.would_delete, 1);
  assert.equal((await prune('46,false,null,1')).deleted, 1);
  await allSame('after the second prune');

  // A WHOLE-HISTORY READER RE-CREATED FROM ITS sql/ BODY after a prune
  // (re-running sql/INSTALL_ORDER.txt, or a later migration) reads the 46-day
  // table again and loses every pruned day. The prune refuses, names it and
  // changes nothing; re-running this file rebuilds it over the whole views,
  // checked against its old body over the whole history (the table and the
  // compact rows), and the prune runs again.
  const viewdef = async v => (await one(`select pg_get_viewdef($1::regclass, true) d`, [`public.${v}`])).d;
  const REVERTED = ['v_prediction_scorecard_all', 'v_databank_coverage'];
  await db.exec(SCORECARD_ALL + '\n' + COVERAGE);   // ad4_62's and ad4_18's own bodies
  for (const v of REVERTED) {
    assert.doesNotMatch(await viewdef(v), /fact_forecast_outcome_whole/, `${v} re-created from sql/`);
    assert.ok(await differences(v) > 0, `${v} re-created from sql/ has lost the pruned days`);
  }
  const counts = async () => (await one(`select (select count(*) from fact_forecast_outcome)::int t,
    (select count(*) from fact_forecast_outcome_compact)::int c`));
  const countsBefore = await counts();
  for (const args of ['46,true', '46,false,null,0']) {
    const r = await prune(args);
    assert.equal(r.ok, false, JSON.stringify(r)); assert.match(r.error, /not a known 46-day or whole-history reader/);
    for (const v of REVERTED) assert.match(r.readers, new RegExp(`public\\.${v}\\b`));
    assert.doesNotMatch(r.readers, /v_forecast_convergence|v_verified_fact_forecast_outcome|v_prunable|_whole|ref\./);
  }
  assert.deepEqual(await counts(), countsBefore, 'the refused prune changed nothing');
  // The re-run repairs them: before this change step 1d compared the rebuilt
  // view with the old body over the pruned table and refused.
  await db.exec(sql);
  for (const v of REVERTED)
    assert.match(await viewdef(v), /fact_forecast_outcome_whole/, `${v} reads the whole history again`);
  await allSame('after the re-run repaired the re-created readers');
  const again = await prune('46,true');
  assert.equal(again.ok, true, JSON.stringify(again)); assert.equal(again.would_delete, 0);
  assert.equal((await prune('46,false,null,0')).ok, true);
  assert.equal((await one(`select to_regclass('pg_temp.ad4_ffo_history') x`)).x, null, 'step 1d drops its temporary views');

  // A row captured since yesterday's UTC midnight is refused: the mirror's
  // copy of its day is older.
  await both('gamma', 300, 'icon', 0, '10', '11', 0);
  const young = await prune('46,true');
  assert.equal(young.ok, false); assert.match(young.error, /mirror/);

  // The browser reads every reader, as anon and as authenticated.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    for (const v of TARGETS.concat(['v_fact_forecast_outcome_whole', 'v_verified_fact_forecast_outcome_whole']))
      await db.query(`select count(*) from public.${v}`);
    await db.exec('reset role');
  }
  await allSame('with a young late row');

  // sql/ad4_31's body of v_prediction_scorecard (over the table itself) is
  // rebuilt the same way.
  {
    const db2 = new PGlite();
    await db2.exec(BASE + SCORECARD_31);
    await db2.exec(`insert into fact_forecast_outcome(city_key,for_date,model,lead_days,forecast_max_c,observed_max_c,captured_at)
      select 'c'||(g%3), current_date-(g%120), 'm', g%2, 20+(g%7)*0.3, 20+(g%5)*0.41, (current_date-(g%120))::timestamptz
        from generate_series(1,500) g on conflict do nothing`);
    const before = (await db2.query('select * from v_prediction_scorecard')).rows;
    await db2.exec(sql);
    assert.match((await db2.query(`select pg_get_viewdef('v_prediction_scorecard'::regclass) d`)).rows[0].d, /v_fact_forecast_outcome_whole/);
    const r = (await db2.query(`select public.prune_forecast_outcomes(46,true) r`)).rows[0].r;
    await db2.query(`select public.prune_forecast_outcomes(46,false,null,$1)`, [r.would_delete]);
    assert.ok(r.would_delete > 0);
    assert.deepEqual((await db2.query('select * from v_prediction_scorecard')).rows, before);
    await db2.close();
  }

  // A fresh install of sql/ in INSTALL_ORDER.txt (this file is its last
  // entry, run again here as the migration): the views it leaves reading the
  // table or the verified view are on the prune's list, so the nightly prune
  // does not refuse. Files that need what PGlite lacks (pg_cron, the
  // migrations' tables) stop, as in sql-parses.cjs.
  {
    const db4 = new PGlite();
    await db4.exec(`create role anon; create role authenticated; create role service_role bypassrls;
      create table public.proprietary_data_manifests(dataset text);`);
    const order = read('sql/INSTALL_ORDER.txt').split('\n').map(l => l.replace(/#.*/, '').trim()).filter(l => l.endsWith('.sql'));
    assert.equal(order[order.length - 1], 'ad4_forecast_outcome_totals.sql');
    for (const f of order) {
      try { await db4.exec(read(`sql/${f}`)); } catch (e) { try { await db4.exec('rollback'); } catch (_) { /* none open */ } }
    }
    await db4.exec(sql);
    assert.ok((await db4.query(`select to_regclass('public.v_databank_coverage') x`)).rows[0].x, 'ad4_18 installed');
    assert.match((await db4.query(`select pg_get_viewdef('public.v_databank_coverage'::regclass) d`)).rows[0].d, /v_fact_forecast_outcome_whole/);
    const r = (await db4.query(`select public.prune_forecast_outcomes(46,true) r`)).rows[0].r;
    assert.equal(r.ok, true, JSON.stringify(r)); assert.equal(r.would_delete, 0);
    await db4.close();
  }

  // A reader that needs a column the compact copy does not hold fails the
  // install loudly rather than read a null.
  {
    const db3 = new PGlite();
    await db3.exec(BASE + `create view public.v_databank_coverage as select count(*) n, max(run_at) r from public.fact_forecast_outcome;`);
    await assert.rejects(db3.exec(sql), /run_at/);
    await db3.close();
  }
  console.log('forecast outcome totals part 1: 46-day keep, guards, compact copy, eight readers exact before and after the prune, later verification, re-banked and late keys, a reader re-created from sql/ refused by the prune and repaired by a re-run, a fresh sql/ install passes the reader guard, anon reads passed');

  // ------------------------------------------------------------------------
  // PART 2: the stored band verdicts keep the days the stored ladder shows.
  // ------------------------------------------------------------------------
  const CARD = read('supabase/migrations/20260927170000_the_card_shows_what_was_priced.sql');
  const BANDS_VIEW = between(CARD, 'create or replace view public.v_prediction_ladder_bands as', '(current_date + 16)\n');
  const LIVE_VIEW = between(CARD, 'create or replace view public.v_prediction_ladder_live as', ') e on true\n');
  const KEEPS = read('supabase/migrations/20261007150000_the_page_cache_keeps_the_days_it_shows.sql');
  const LADDER = between(KEEPS, 'create materialized view public.mv_prediction_ladder as', 'where v.for_date >= (current_date - 1)');
  const ladderDb = async (extra = '') => {
    const d = new PGlite();
    await d.exec(`create role anon; create role authenticated; create role service_role bypassrls;
      create table public.proprietary_data_manifests(dataset text);
      create table public.cities(city_key text primary key, status text);
      create table public.markets(market_id int primary key, city_key text, resolution_date date, closed boolean);
      create table public.bands(band_id int primary key, market_id int, band_index int, band_label text,
        band_lo numeric, band_hi numeric, open_low boolean, open_high boolean);
      create view public.v_canonical_markets as select market_id, city_key, resolution_date, closed from public.markets;
      create view public.v_canonical_bands as select * from public.bands;
      create table public.verdicts(band_id int primary key, market_id int, settled_yes boolean, resolution_state text,
        confirmed_at timestamptz);
      create view public.v_venue_band_resolution as select * from public.verdicts;
      create table public.band_probabilities(prob_id int, band_id int, raw_prob numeric, calibrated_prob numeric,
        forecast_max_c numeric, sigma_c numeric, confidence numeric, regime_label text, centre_c numeric,
        forecast_sigma_c numeric, observed_floor_c numeric, computed_at timestamptz, forecast_version int);
      create table public.model_versions(version_id int, label text);
      create table public.fact_band_outcome(band_id int, observed_max_c numeric, settled_yes boolean, captured_at timestamptz);
      create view public.v_fact_band_outcome_clean as select * from public.fact_band_outcome;
      create table public.edges(band_id int, side text, market_price numeric, edge_pp numeric, edge_net_pp numeric,
        fillable_usd_5c numeric, tradeable boolean, block_reason text, computed_at timestamptz);
      create materialized view public.mv_venue_band_resolution as select * from public.v_venue_band_resolution;
      create unique index mv_vbr_band on public.mv_venue_band_resolution (band_id);
      ${BANDS_VIEW};
      ${LIVE_VIEW};
      ${LADDER};
      create view public.v_prediction_ladder as select * from public.mv_prediction_ladder;
      ${extra}
      insert into cities values ('alpha','active'),('beta','active');`);
    // Markets from 60 days back to 5 ahead, two bands each; a verdict on every
    // band of a market that has resolved, a probability and an edge on each.
    let b = 0;
    for (let age = 60; age >= -5; age--) {
      const city = age % 2 ? 'alpha' : 'beta';
      await d.query(`insert into markets values ($1,$2,current_date-$3::int,$4)`, [100 + age, city, age, age > 0]);
      for (const side of [0, 1]) {
        b++;
        await d.query(`insert into bands values ($1,$2,$3,$4,$5,$6,false,false)`, [b, 100 + age, side, `b${side}`, 20 + side, 21 + side]);
        await d.query(`insert into band_probabilities values ($1,$1,0.4,0.45,20.5,1.1,0.8,'r',20.4,1.0,null,now(),null)`, [b]);
        await d.query(`insert into edges values ($1,'yes',0.3,5,4,10,true,null,now())`, [b]);
        if (age >= 0) await d.query(`insert into verdicts values ($1,$2,$3,'confirmed',now()-($4::int||' days')::interval)`,
          [b, 100 + age, side === 0, age]);
        if (age >= 1) await d.query(`insert into fact_band_outcome values ($1,20.7,$2,now())`, [b, side === 1]);
      }
    }
    await d.exec('refresh materialized view public.mv_venue_band_resolution; refresh materialized view public.mv_prediction_ladder;');
    return d;
  };
  {
    const d = await ladderDb();
    const ladder = async () => (await d.query('select * from v_prediction_ladder order by band_id, side')).rows;
    const before = await ladder();
    assert.ok(before.some(r => r.outcome_source === 'venue'));
    const wholeCount = Number((await d.query('select count(*) n from mv_venue_band_resolution')).rows[0].n);
    await d.exec(sql); await d.exec(sql);
    const def = (await d.query(`select definition d from pg_matviews where matviewname='mv_venue_band_resolution'`)).rows[0].d;
    assert.match(def.replace(/\s/g, ''), /\(CURRENT_DATE-3\)/);
    assert.equal(Number((await d.query(`select count(*) n from pg_matviews where matviewname like 'mv_venue_band_resolution%'`)).rows[0].n), 1);
    assert.ok((await d.query(`select 1 from pg_indexes where indexname='mv_vbr_band'`)).rows.length === 1);
    assert.match((await d.query(`select pg_get_viewdef('public.v_prediction_ladder_bands'::regclass) d`)).rows[0].d, /mv_venue_band_resolution vb/);
    const kept = Number((await d.query('select count(*) n from mv_venue_band_resolution')).rows[0].n);
    assert.ok(kept < wholeCount, `${kept} < ${wholeCount}`);
    assert.equal(Number((await d.query(`select count(*) n from mv_venue_band_resolution v join markets m using (market_id)
      where m.resolution_date < current_date-3`)).rows[0].n), 0);
    await d.exec('refresh materialized view concurrently public.mv_venue_band_resolution; refresh materialized view public.mv_prediction_ladder;');
    assert.deepEqual(await ladder(), before);
    // the browser's grant on the copy
    await d.exec('set role anon'); await d.query('select count(*) from mv_venue_band_resolution'); await d.exec('reset role');
    await d.close();
  }
  // Another reader of the copy, or of the bands view: the copy stays whole.
  for (const extra of ['create view public.other_reader as select band_id from public.mv_venue_band_resolution;',
                       'create view public.other_reader as select band_id from public.v_prediction_ladder_bands;']) {
    const d = await ladderDb(extra);
    const before = (await d.query(`select definition d from pg_matviews where matviewname='mv_venue_band_resolution'`)).rows[0].d;
    await d.exec(sql);
    assert.equal((await d.query(`select definition d from pg_matviews where matviewname='mv_venue_band_resolution'`)).rows[0].d, before);
    await d.close();
  }
  console.log('forecast outcome totals part 2: the band verdict copy keeps three days only under the stored ladder\'s chain, and the ladder is unchanged');
  await db.close();
})().catch(e => { console.error(e); process.exit(1); });
