// ===========================================================================
// A BANKED BAND'S PRICES LEAVE; THE MARKS THE WHOLE-HISTORY READERS USE STAY,
// FROZEN (26 Dec, 20261227150000_band_price_marks.sql = sql/ad4_band_price_marks.sql).
//
// Three cities - London, Tokyo and one with no timezone (UTC) - with market
// days ten and nine days back and one yesterday: banked and unbanked bands, a
// city-day priced by two markets whose newest published rows disagree, two
// rows of one band at the same instant at its eve, before its day, at the
// instant fact_band_outcome priced it and at the published instant, a row an
// edge cites, and a band banked late. The five readers are built as they stood
// (the files' own text) under an _old name and under their own, then the
// migration replaces the latter:
//
//   * each new view returns exactly the old view's rows (EXCEPT ALL both
//     ways) before anything is frozen, once the marks are frozen and nothing
//     deleted, and after the prune against the old view's rows read just
//     before it; the old view, reading the table, no longer does, so each of
//     the five reads rows the prune took. A late band's marks are frozen by
//     the prune itself, in its own transaction, before it deletes;
//   * the view offers what it offered before, plus the pre-day, eve and
//     priced rows of every due band and the published ladder of every due
//     city-day; never a band's newest row, nor a row an edge cites, nor a
//     disagreeing city-day's ladder, nor a band not banked;
//   * the marks are the right rows (ties by prob_id, as the readers order),
//     written once: a second freeze writes nothing, an update or delete is
//     refused; a late-banked band's marks freeze at the next prune, and the
//     readers read what they read before it;
//   * the export and the prune count the same rows; the prune keeps the
//     verified count, the mirror and the floor; a freeze that leaves a due
//     band unmarked, or a delete that differs from the count, rolls back
//     everything, marks included;
//   * a city's timezone changed after its bands were frozen and pruned: each
//     reader still returns the frozen history (a band's mark is taken by
//     band_id, at the cutoff it was frozen at), only the cutoff columns it
//     computes from today's timezone move, and a second freeze rewrites
//     nothing; the old views, reading the table, lose it;
//   * a city with no timezone is never frozen (v_hit_ladders has no cutoff
//     for it); once one is set its bands freeze at it and read as before;
//   * the replaced views keep their options (security_invoker read as anon
//     returns the same rows); the view, the freeze and the prune are the
//     service role's; under Supabase's default privileges no role but the
//     freeze (SECURITY DEFINER) writes the marks, the service role included;
//     the migration re-runs.
// ===========================================================================
const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');

const ROOT = path.join(__dirname, '..', '..');
const src = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf-8');
const MIG = src('supabase/migrations/20261227150000_band_price_marks.sql');
assert.equal(MIG, src('sql/ad4_band_price_marks.sql'), 'the migration is sql/ad4_band_price_marks.sql byte for byte');
const between = (text, opener, closer) => {
  const i = text.indexOf(opener);
  assert.ok(i >= 0, `not found: ${opener}`);
  const j = text.indexOf(closer, i + opener.length);
  assert.ok(j >= 0, `not found after ${opener}: ${closer}`);
  return text.slice(i, j + closer.length);
};

// THE READERS AS THEY STAND BEFORE THIS MIGRATION, from the files.
const OLD = {
  v_calibration_evidence: between(src('supabase/migrations/20260926100000_calibration_learns_frozen_calls.sql'),
    'create or replace view public.v_calibration_evidence as', ') p on true;'),
  v_city_hit_history_live: between(src('supabase/migrations/20260930004500_the_hit_record_shows_the_priced_centre.sql'),
    'create or replace view public.v_city_hit_history_live as', 'order by m.for_date desc, m.city_key;'),
  v_hit_ladders: between(src('sql/ad4_88_hit_tournament.sql'),
    'create or replace view public.v_hit_ladders as', 'and k.cutoff_at = d.cutoff_at;'),
  v_probability_reliability: between(src('sql/ad4_75_probability_reliability.sql'),
    'create or replace view public.v_probability_reliability as', 'order by b.bucket;'),
  v_trajectory_evidence: between(src('sql/ad4_86_trajectory.sql'),
    'create or replace view v_trajectory_evidence as', 'and cp.climb_left_sd_c is not null;'),
};
const READERS = Object.keys(OLD);
const asOld = (name) => OLD[name].replace(new RegExp(`(public\\.)?${name} as`), `public.${name}_old as`);
const asIs = (name) => OLD[name].replace(new RegExp(`(public\\.)?${name} as`), `public.${name} as`);

// A local wall-clock time on a day relative to today, in a city's zone.
const at = (day, hhmm, tz) => `(((current_date + ${day})::timestamp + interval '${hhmm}') at time zone '${tz}')`;

(async () => {
  const db = new PGlite();
  await db.exec(`
    set timezone = 'UTC';
    create role anon; create role authenticated; create role service_role;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path = '' as $$
    begin
      if tg_op = 'DELETE' and current_setting('arbdesk.archiving', true) = tg_table_name then return old; end if;
      raise exception 'Append-only record; write a linked correction instead';
    end $$;
    create table public.cities(city_key text primary key, timezone text, display_name text, unit text, status text);
    create table public.markets(market_id uuid primary key, city_key text, resolution_date date);
    create table public.bands(band_id uuid primary key, market_id uuid, band_lo numeric, band_hi numeric,
      open_low boolean, open_high boolean, band_label text);
    create table public.band_probabilities(prob_id bigserial primary key,band_id uuid not null,
      computed_at timestamptz not null default now(),forecast_version uuid,calibration_version uuid,
      raw_prob numeric,calibrated_prob numeric,input_forecast_run timestamptz,input_book_snapshot bigint,
      forecast_max_c numeric,bias_applied_c numeric,sigma_c numeric,lead_days integer,
      lattice_applied boolean default false,confidence numeric,regime_label text,skill_lead_days integer,
      skill_proxy boolean not null default false,skill_source text not null default 'legacy',
      pricing_eligible boolean not null default true,pricing_block_reason text,observed_floor_c numeric,
      centre_c numeric,forecast_sigma_c numeric,station_width_c numeric);
    create table public.edges(edge_id bigint primary key, band_id uuid, computed_at timestamptz,
      side text, prob_id bigint references public.band_probabilities(prob_id), market_price numeric);
    create table public.fact_band_outcome(band_id uuid primary key, city_key text, for_date date,
      band_lo numeric, band_hi numeric, open_low boolean, open_high boolean,
      priced_at timestamptz, observed_max_c numeric, settled_yes boolean not null);
    create table public.derived_edge_marks(band_id uuid not null, mark text not null, cutoff_at timestamptz not null,
      computed_at timestamptz not null, market_price numeric, edge_id bigint, source text not null default 'edges',
      frozen_at timestamptz not null default now(), primary key (band_id, mark));
    create view public.v_fact_band_outcome_clean as select * from public.fact_band_outcome;
    create view public.v_verified_fact_band_outcome as select * from public.v_fact_band_outcome_clean;
    create view public.v_canonical_bands as
      select band_id, market_id, band_lo, band_hi, open_low, open_high, band_label from public.bands;
    create view public.v_canonical_markets as
      select m.market_id, c.unit from public.markets m join public.cities c using (city_key);
    create table public.v_verified_weather_outcomes(city_key text, for_date date, observed_max_c numeric);
    create table public.weather_observations(city_key text, valid_at timestamptz, temp_c numeric);
    create table public.derived_city_day_hours(city_key text, obs_date date, temp_c numeric[], n_hours int,
      computed_at timestamptz default now(), primary key (city_key, obs_date));
    create table public.derived_climb_profile(city_key text, local_hour int, typical_climb_left_c numeric,
      climb_left_sd_c numeric, n_days int);
    grant select on all tables in schema public to service_role;
    grant select on public.cities, public.markets, public.bands, public.band_probabilities,
      public.fact_band_outcome, public.v_fact_band_outcome_clean to anon;
  `);
  // The prune and the view as production has them before this migration.
  await db.exec(src('supabase/migrations/20260929140000_the_prices_readers_use_stay.sql'));
  await db.exec(src('supabase/migrations/20261008190000_the_prices_keep_three_days_and_models_two.sql'));
  for (const name of READERS) {
    await db.exec(asOld(name));
    await db.exec(asIs(name));
  }
  // The browser reads v_probability_reliability with the anon key; make it
  // security_invoker here, so the options and the anon read are both tested.
  await db.exec(`alter view public.v_probability_reliability set (security_invoker = true);
                 grant select on public.v_probability_reliability, public.v_probability_reliability_old to anon;`);
  const oldOffered = async () => (await db.query(
    `select prob_id from public.v_prunable_band_probabilities where resolution_date < current_date - 3 order by prob_id`))
    .rows.map((r) => Number(r.prob_id));

  // ------------------------------------------------------------- the fixture
  const L = 'Europe/London', T = 'Asia/Tokyo', U = 'UTC';
  const uid = (n) => `00000000-0000-0000-0000-${String(n).padStart(12, '0')}`;
  const mid = (n) => `10000000-0000-0000-0000-${String(n).padStart(12, '0')}`;
  await db.exec(`
    insert into public.cities values ('london', '${L}', 'London', 'C', 'active'), ('tokyo', '${T}', 'Tokyo', 'C', 'active'),
                                     ('nowhere', null, 'Nowhere', 'C', 'active');
    insert into public.markets values
      ('${mid(1)}', 'london', current_date - 10), ('${mid(2)}', 'london', current_date - 9),
      ('${mid(7)}', 'london', current_date - 9),  ('${mid(3)}', 'tokyo', current_date - 10),
      ('${mid(6)}', 'tokyo', current_date - 9),   ('${mid(4)}', 'nowhere', current_date - 10),
      ('${mid(5)}', 'london', current_date - 1);`);
  // band: [id, market, lo, hi, label]
  const BANDS = [
    [11, 1, null, 20, '19 or below'], [12, 1, 20, 21, '20'], [13, 1, 21, null, '21 or above'],
    [21, 2, null, 20, '19 or below'], [22, 2, 20, null, '20 or above'], [71, 7, 20, 21, '20 (second market)'],
    [31, 3, null, 25, '24 or below'], [32, 3, 25, null, '25 or above'],
    [61, 6, null, 25, '24 or below'], [62, 6, 25, null, '25 or above'],
    [41, 4, null, 30, '29 or below'], [51, 5, null, 20, '19 or below'],
  ];
  await db.exec(`insert into public.bands values ${BANDS.map(([b, m, lo, hi, lab]) =>
    `('${uid(b)}', '${mid(m)}', ${lo ?? 'null'}, ${hi ?? 'null'}, ${lo === null}, ${hi === null}, '${lab}')`).join(', ')};`);

  // Every band's prices: [suffix, local day offset from its market day, time,
  // published?]. prob_id = band * 100 + suffix. A band in TIES has a second
  // row at the same instant (suffix + 50).
  const SCHEDULE = [
    [1, -2, '12:00', true],  // nobody's
    [2, -1, '17:00', true],  // nobody's (an edge cites band 13's)
    [3, -1, '18:00', true],  // the eve, exactly 18:00 local
    [4, -1, '23:00', true],  // the newest before the local day
    [5, 0, '10:00', true],   // nobody's
    [6, 0, '12:00', true],   // the city-day's newest published instant
    [7, 1, '01:00', false],  // the newest (unpublished)
  ];
  const TIES = { 11: [3, 4, 6] };
  const CITY = { 1: ['london', L, -10], 2: ['london', L, -9], 7: ['london', L, -9], 3: ['tokyo', T, -10],
                 6: ['tokyo', T, -9], 4: ['nowhere', U, -10], 5: ['london', L, -1] };
  const rows = [];
  for (const [b, m] of BANDS) {
    const [, tz, d] = CITY[m];
    for (const [s, off, hhmm, pub] of SCHEDULE) {
      for (const id of [b * 100 + s].concat((TIES[b] || []).includes(s) ? [b * 100 + s + 50] : [])) {
        // band 71 (the second London market of day -9) publishes another centre at the instant;
        // the newest published instant (6) moves the centre 0.1, so a reader that falls back to
        // an earlier published instant once the prune took it answers differently.
        const fmax = (m === 7 ? 21.4 : 20.5) + (s === 6 ? 0.1 : 0);
        // A tie's second row carries the first row's raw_prob: the priced
        // mark must count both, not one value.
        const cal = id % 3 === 0 ? 'null' : `${(id % 97) / 200}`;
        rows.push(`(${id}, '${uid(b)}', ${at(d + off, hhmm, tz)}, ${((b * 100 + s) % 89) / 100}, ${cal},
          ${pub ? fmax : 'null'}, ${pub ? 0.3 : 'null'}, ${pub ? 1.4 : 'null'}, ${pub ? 1.6 : 'null'},
          ${(id % 7) / 10}, 'regime_${id % 3}', ${fmax - 0.3})`);
      }
    }
  }
  await db.exec(`insert into public.band_probabilities (prob_id, band_id, computed_at, raw_prob, calibrated_prob,
      forecast_max_c, bias_applied_c, sigma_c, forecast_sigma_c, confidence, regime_label, centre_c)
    values ${rows.join(',\n')};`);
  // An edge cites band 13's 17:00 price; derived_edge_marks is empty.
  await db.exec(`insert into public.edges values (1, '${uid(13)}', ${at(-11, '17:00', L)}, 'YES', 1302, 0.3);`);
  // Banked: every band but tokyo -10's 32 and tokyo -9's (banked late, below).
  // priced_at: the published instant (two rows for band 11), or the newest.
  const bank = (b, m, yes, priced) => {
    const [city, tz, d] = CITY[m];
    return `('${uid(b)}', '${city}', current_date + ${d}, null, null, null, null, ${at(d + priced[0], priced[1], tz)}, 20.7, ${yes})`;
  };
  const P6 = [0, '12:00'], P7 = [1, '01:00'];
  await db.exec(`insert into public.fact_band_outcome values
    ${bank(11, 1, false, P6)}, ${bank(12, 1, true, P6)}, ${bank(13, 1, false, P7)},
    ${bank(21, 2, true, P7)}, ${bank(22, 2, false, P6)}, ${bank(71, 7, false, P7)},
    ${bank(31, 3, true, P6)}, ${bank(41, 4, true, P7)}, ${bank(51, 5, true, P6)};`);
  // The day's readings: 24 local hours for every city-day, and a climb profile.
  const obs = [];
  for (const [city, tz, d] of [['london', L, -10], ['london', L, -9], ['london', L, -1], ['tokyo', T, -10],
                               ['tokyo', T, -9], ['nowhere', U, -10]]) {
    for (let h = 0; h < 24; h++) {
      obs.push(`('${city}', ${at(d, `${String(h).padStart(2, '0')}:10`, tz)}, ${15 + Math.round(6 * Math.sin((h - 8) / 7.6) * 10) / 10})`);
    }
  }
  // One earlier reading, so every city-day above is whole (v_trajectory_evidence's whole_from).
  obs.push(`('london', ${at(-12, '12:00', L)}, 14)`);
  await db.exec(`insert into public.weather_observations values ${obs.join(', ')};
    insert into public.derived_climb_profile
      select c, h, 0.1 * (23 - h), 0.5, 30 from unnest(array['london','tokyo','nowhere']) c, generate_series(0, 23) h;
    insert into public.v_verified_weather_outcomes values ('london', current_date - 10, 20.7), ('tokyo', current_date - 10, 25.3);`);

  const OFFERED_BEFORE = await oldOffered();

  // ------------------------------------------------------- the migration
  // Supabase's default privileges: every role gets everything on a new table.
  await db.exec('alter default privileges in schema public grant all on tables to anon, authenticated, service_role;');
  await db.exec(MIG);
  await db.exec(MIG);                                            // re-runnable
  assert.deepEqual((await db.query(`select reloptions from pg_class where oid = 'public.v_probability_reliability'::regclass`)).rows[0].reloptions,
    ['security_invoker=true'], 'the reader kept its options');

  const n = async (sql) => Number((await db.query(sql)).rows[0].n);
  const diff = async (a, b) => await n(`select count(*) as n from (select * from ${a} except all select * from ${b}) x`)
    + await n(`select count(*) as n from (select * from ${b} except all select * from ${a}) x`);
  // london -9's newest published rows carry two centres, and v_trajectory_
  // evidence takes any one of them (distinct on with no tie-break): the old
  // view's answer there is not one row but either, so that city-day is
  // compared as "one of the two", and its rows are never frozen nor offered.
  const SPLIT = `(city_key = 'london' and local_date = current_date - 9)`;
  const rel = (r, x) => (r === 'v_trajectory_evidence' ? `(select * from ${x} where not ${SPLIT})` : x);
  const sameAsOld = async (stage, against = (r) => `public.${r}_old`) => {
    for (const r of READERS) {
      assert.ok(await n(`select count(*) as n from public.${r}`) > 0, `${stage}: ${r} is empty - the fixture tests nothing`);
      assert.equal(await diff(rel(r, `public.${r}`), rel(r, against(r))), 0, `${stage}: ${r} differs from what it returned before`);
    }
    for (const x of ['public.v_trajectory_evidence', `${against('v_trajectory_evidence')}`]) {
      const split = (await db.query(`select distinct forecast_c::text as c from ${x} where ${SPLIT}`)).rows.map((r) => r.c);
      assert.ok(split.length === 1 && ['20.3', '21.2'].includes(split[0]), `${stage}: ${x} on the split city-day: ${split}`);
      assert.equal(await n(`select count(*) as n from ${x} where ${SPLIT}`), 24);
    }
  };
  // The fixture exercises every reader's mark, not only its fallback.
  assert.ok(await n(`select count(*) as n from public.v_hit_ladders where live_prob is not null`) >= 6);
  assert.ok(await n(`select count(*) as n from public.v_calibration_evidence`) >= 8);
  assert.ok(await n(`select count(*) as n from public.v_city_hit_history_live`) >= 4);
  assert.ok(await n(`select count(distinct (city_key, local_date)) as n from public.v_trajectory_evidence`) >= 6);
  assert.ok(await n(`select sum(n) as n from public.v_probability_reliability`) >= 9);
  await sameAsOld('nothing frozen');

  // WHAT IS OFFERED: what was, plus the pre-day, eve and priced rows of the
  // due bands and the published ladder of the due city-days. The recent
  // market (day -1) stays inside the keep.
  const offered = async () => (await db.query(
    `select prob_id from public.v_prunable_band_probabilities where resolution_date < current_date - 3 order by prob_id`))
    .rows.map((r) => Number(r.prob_id));
  const now0 = await offered();
  for (const id of OFFERED_BEFORE) assert.ok(now0.includes(id), `${id} was offered and is not now`);
  const extra = now0.filter((id) => !OFFERED_BEFORE.includes(id));
  const expectExtra = [];
  // Due bands (banked, old, of a city with a timezone): 11, 12, 13, 21, 22,
  // 71, 31 - pre-day (4, and 54 for 11's tie), eve (3, 53), priced rows (6, 56
  // / the newest 7, never offered); the published instant (6) only where the
  // city-day is due: london -10, tokyo -10, nowhere -10 - not london -9 (two
  // centres), nor tokyo -9 (6x bands: due as a city-day, but their own rows
  // stay for their bands). Band 41 (nowhere, no timezone) is banked but not
  // due: its pre-day and eve rows stay; its published row goes with the
  // city-day, which does not depend on a timezone.
  for (const b of [11, 12, 13, 21, 22, 71, 31, 41]) {
    for (const s of (b === 41 ? [6] : [3, 4, 6])) {
      const ids = [b * 100 + s].concat((TIES[b] || []).includes(s) ? [b * 100 + s + 50] : []);
      for (const id of ids) {
        if (OFFERED_BEFORE.includes(id)) continue;
        if (s === 6 && [21, 22, 71].includes(b)) continue;     // london -9 disagrees: the ladder stays
        expectExtra.push(id);
      }
    }
  }
  // tokyo -9 is a due city-day: its published row of each unbanked band goes,
  // the band's own pre-day and eve rows stay (not banked).
  for (const b of [61, 62]) expectExtra.push(b * 100 + 6);
  // band 32 (tokyo -10, never banked): its published row goes with the city-day.
  expectExtra.push(3206);
  assert.deepEqual(extra, expectExtra.sort((a, b) => a - b));
  for (const b of BANDS.map(([x]) => x)) assert.ok(!now0.includes(b * 100 + 7), `band ${b}'s newest row is offered`);
  assert.ok(!now0.includes(1302), 'the row an edge cites is offered');
  assert.ok(!now0.some((id) => Math.floor(id / 100) === 51), 'the market inside the keep is offered');

  // ------------------------------------------------------- the dry run
  const prune = async (args) => (await db.query(`select public.prune_band_probabilities(${args}) as r`)).rows[0].r;
  const marks = async () => await n('select count(*) as n from public.derived_band_price_marks')
    + await n('select count(*) as n from public.derived_city_day_price');
  const dry = await prune('3, true');
  assert.equal(dry.ok, true, JSON.stringify(dry));
  assert.equal(Number(dry.would_delete), now0.length);
  // eight banked bands are due (51 too: its day began; not 41, whose city has
  // no timezone); city-days due: every one two days past whose published rows
  // agree - london -10, tokyo -10, tokyo -9, nowhere -10 (london -1 is not two
  // days past).
  assert.deepEqual(dry.marks_to_freeze, { bands: 8, city_days: 4 });
  assert.equal(await marks(), 0, 'a dry run froze something');
  assert.equal((await prune('2')).ok, false, 'the floor moved');
  assert.match((await prune('3, false')).error, /p_expected_rows is required/);
  const wrong = await prune(`3, false, null, ${now0.length - 1}`);
  assert.match(wrong.error, /count mismatch/);
  assert.equal(await marks(), 0, 'a refused prune froze something');

  // ------------------------------------------- the prune freezes, then deletes
  for (const r of READERS) await db.exec(`create table public.snap_${r} as select * from public.${r}_old`);
  const total0 = await n('select count(*) as n from public.band_probabilities');
  const bands0 = await n('select count(distinct band_id) as n from public.band_probabilities');

  // A freeze that leaves a due band without its mark rolls everything back.
  await db.exec(`create function skip_mark() returns trigger language plpgsql as
                   $$ begin if new.band_id = '${uid(12)}' then return null; end if; return new; end $$;
                 create trigger skip_mark before insert on public.derived_band_price_marks for each row execute function skip_mark();`);
  await assert.rejects(db.query(`select public.prune_band_probabilities(3, false, null, ${now0.length})`),
    /1 due band\(s\) or city-day\(s\) have no frozen mark/);
  assert.equal(await marks(), 0, 'a rolled-back prune kept its marks');
  assert.equal(await n('select count(*) as n from public.band_probabilities'), total0);
  await db.exec('drop trigger skip_mark on public.derived_band_price_marks');

  // A delete that takes a different set from the count rolls back whole.
  await db.exec(`create function skip_one() returns trigger language plpgsql as
                   $$ begin if old.prob_id = 1101 then return null; end if; return old; end $$;
                 create trigger skip_one before delete on public.band_probabilities for each row execute function skip_one();`);
  await assert.rejects(db.query(`select public.prune_band_probabilities(3, false, null, ${now0.length})`),
    new RegExp(`counted ${now0.length} rows but the delete took ${now0.length - 1}`));
  assert.equal(await marks(), 0, 'a rolled-back prune kept its marks');
  await db.exec('drop trigger skip_one on public.band_probabilities');

  // The archive freezes once before its export (freeze_rpc): the marks are
  // written, nothing is deleted, the readers read the same rows from them, and
  // the view offers the same rows as before.
  const pre = (await db.query('select public.freeze_band_price_marks() as r')).rows[0].r;
  assert.deepEqual([pre.bands_frozen, pre.city_days_frozen], [8, 4]);
  await sameAsOld('marks frozen, nothing deleted');
  assert.deepEqual(await offered(), now0, 'the freeze changed what is offered');
  assert.equal(Number((await prune('3, true')).would_delete), now0.length);

  const done = await prune(`3, false, null, ${now0.length}`);
  assert.equal(done.ok, true, JSON.stringify(done));
  assert.equal(Number(done.deleted), now0.length);
  assert.deepEqual([done.marks.bands_frozen, done.marks.city_days_frozen], [0, 0], 'the prune found its marks frozen');
  assert.equal(Number(done.bands_priced_before), bands0);
  assert.equal(Number(done.bands_priced_after), bands0, 'a band lost its newest row');
  assert.equal(await n('select count(*) as n from public.band_probabilities'), total0 - now0.length);

  // THE READERS, after the prune, against what the old views read before it.
  await sameAsOld('after the prune', (r) => `public.snap_${r}`);
  // ... and the old views, reading the table, no longer do: each of the five
  // read rows the prune took, so the comparison above has teeth.
  for (const r of READERS) {
    assert.ok(await diff(`public.${r}_old`, `public.snap_${r}`) > 0, `the prune took nothing ${r} reads - the fixture is too weak`);
  }
  // The browser's role reads the same rows through the invoker view.
  const asAnon = async (sql) => { await db.exec('set role anon'); try { return (await db.query(sql)).rows; } finally { await db.exec('reset role'); } };
  assert.deepEqual(await asAnon('select * from public.v_probability_reliability order by bucket'),
    (await db.query('select * from public.snap_v_probability_reliability order by bucket')).rows);

  // THE MARKS ARE THE RIGHT ROWS: ties go to the higher prob_id, as every
  // reader orders; every row at priced_at counts; no pre-day row is a null.
  const m11 = (await db.query(`select * from public.derived_band_price_marks where band_id = '${uid(11)}'`)).rows[0];
  assert.deepEqual([Number(m11.pre_prob_id), Number(m11.eve_prob_id), m11.priced_rows], [1154, 1153, 2]);
  assert.deepEqual(m11.priced_raw_probs.map(Number), [1106 % 89 / 100, 1106 % 89 / 100]);
  // A city with no timezone: v_hit_ladders has no cutoff for it, so nothing
  // is frozen at UTC and its band's pre-day and eve rows stay in the table.
  assert.equal(await n(`select count(*) as n from public.derived_band_price_marks where band_id = '${uid(41)}'`), 0,
    'a band of a city with no timezone was frozen');
  assert.equal(await n(`select count(*) as n from public.band_probabilities where prob_id in (4103, 4104)`), 2);
  assert.equal(await n(`select count(*) as n from public.derived_city_day_price where city_key = 'london' and for_date = current_date - 9`), 0,
    'a city-day whose published rows disagree was frozen');
  // Once frozen, never rewritten.
  const again = (await db.query('select public.freeze_band_price_marks() as r')).rows[0].r;
  assert.deepEqual([again.bands_frozen, again.city_days_frozen], [0, 0]);
  await assert.rejects(db.query(`update public.derived_band_price_marks set pre_raw_prob = 0`), /Append-only record/);
  await assert.rejects(db.query(`delete from public.derived_city_day_price`), /Append-only record/);
  await assert.rejects(db.query(`truncate public.derived_band_price_marks`), /Append-only record/);

  // ------------------------------------------- a band banked late
  // tokyo -9's ladder is confirmed after the first prune. Until the next
  // prune its rows stay and the readers read them; then its marks freeze and
  // the readers read the same rows from them.
  await db.exec(`insert into public.fact_band_outcome values ${bank(61, 6, true, P7)}, ${bank(62, 6, false, P7)};`);
  const lateRows = { v_calibration_evidence: `band_id in ('${uid(61)}', '${uid(62)}')`,
                     v_hit_ladders: `band_id in ('${uid(61)}', '${uid(62)}')`,
                     v_city_hit_history_live: `city_key = 'tokyo' and for_date = current_date - 9`,
                     v_trajectory_evidence: `city_key = 'tokyo' and local_date = current_date - 9` };
  // tokyo -9's published day was frozen as a city-day at the first prune and
  // its newest published rows taken: the old view now reads an earlier
  // instant, so the trajectory is held to what the old view read before that.
  const lateAgainst = (r) => (r === 'v_trajectory_evidence' ? `public.snap_${r}` : `public.${r}_old`);
  for (const [r, where] of Object.entries(lateRows)) {
    assert.ok(await n(`select count(*) as n from public.${r} where ${where}`) > 0, `${r} has no late-banked row`);
    assert.equal(await diff(`(select * from public.${r} where ${where})`, `(select * from ${lateAgainst(r)} where ${where})`), 0,
      `late banking: ${r} differs before the freeze`);
  }
  for (const r of READERS) {
    await db.exec(`drop table public.snap_${r}; create table public.snap_${r} as select * from public.${r}`);
  }
  const now1 = await offered();
  assert.deepEqual(now1.filter((id) => Math.floor(id / 100) === 61 || Math.floor(id / 100) === 62),
    [6103, 6104, 6203, 6204], 'the late band\'s pre-day and eve rows are offered once it is banked');
  // This time nothing froze them first: the prune does, in its own transaction.
  const second = await prune(`3, false, null, ${now1.length}`);
  assert.equal(second.ok, true, JSON.stringify(second));
  assert.equal(second.marks.bands_frozen, 2);
  await sameAsOld('after the late band\'s prune', (r) => `public.snap_${r}`);
  for (const [r, where] of Object.entries(lateRows)) {
    assert.ok(await diff(`(select * from public.${r}_old where ${where})`, `(select * from public.snap_${r} where ${where})`) > 0
      || r === 'v_trajectory_evidence', `the second prune took nothing ${r} reads for the late band`);
  }

  // ------------------------------------------- a timezone corrected later
  // London's timezone is corrected after its bands were frozen and their rows
  // pruned (sql/ad4_55_city_coordinates.sql once set Hong Kong's after it was
  // NULL). Every cutoff the readers compute from today's timezone moves; the
  // frozen history does not. Each reader returns what it returned before, but
  // for the cutoff columns it computes; the old views, reading the table,
  // lose it. Five hours later, so the fixture's one edge still counts.
  const NY = 'America/New_York';
  const MOVES = { v_calibration_evidence: ['day_starts_at'], v_city_hit_history_live: ['hours_before_day'],
                  v_hit_ladders: ['cutoff_at'], v_probability_reliability: [] };
  const cols = async (r, drop) => (await db.query(
    `select string_agg(column_name, ', ' order by ordinal_position) as c from information_schema.columns
      where table_schema = 'public' and table_name = '${r}' and column_name <> all($1::text[])`, [drop])).rows[0].c;
  const frozenBefore = (await db.query(`select band_id, day_starts_at, eve_at from public.derived_band_price_marks order by band_id`)).rows;
  await db.exec(`update public.cities set timezone = '${NY}' where city_key = 'london'`);
  for (const [r, drop] of Object.entries(MOVES)) {
    const c = await cols(r, drop);
    assert.ok(await n(`select count(*) as n from public.${r}`) > 0, `${r} is empty after the timezone change`);
    assert.equal(await diff(`(select ${c} from public.${r})`, `(select ${c} from public.snap_${r})`), 0,
      `timezone changed: ${r} lost or changed frozen history`);
    if (drop.length) {
      assert.ok(await diff(`(select ${c} from public.${r}_old)`, `(select ${c} from public.snap_${r})`) > 0,
        `timezone changed: the old ${r} still reads it - the case tests nothing`);
    }
  }
  assert.ok(await n(`select count(*) as n from public.v_hit_ladders where city_key = 'london' and live_prob is not null`) >= 6,
    'the eve prices of London\'s frozen bands are gone');
  // The published day is keyed by market date, not by a cutoff.
  const TRAJ = `select distinct city_key, local_date, forecast_c, forecast_sigma_c from %s where not ${SPLIT}`;
  assert.equal(await diff(`(${TRAJ.replace('%s', 'public.v_trajectory_evidence')})`,
                          `(${TRAJ.replace('%s', 'public.snap_v_trajectory_evidence')})`), 0,
    'timezone changed: v_trajectory_evidence lost a frozen published day');
  // A mark is never rewritten at the new cutoff.
  const tzFreeze = (await db.query('select public.freeze_band_price_marks() as r')).rows[0].r;
  assert.deepEqual([tzFreeze.bands_frozen, tzFreeze.city_days_frozen], [0, 0]);
  assert.deepEqual((await db.query(`select band_id, day_starts_at, eve_at from public.derived_band_price_marks order by band_id`)).rows,
    frozenBefore);
  await db.exec(`update public.cities set timezone = '${L}' where city_key = 'london'`);
  await sameAsOld('London\'s timezone put back', (r) => `public.snap_${r}`);

  // ------------------------------------------- the mirror and the edge
  // A late price for an old band, computed since yesterday's UTC midnight and
  // then superseded, is offered but not in the repo mirror yet: nothing goes.
  const midnight = `((date_trunc('day', now() at time zone 'UTC') - interval '1 day') at time zone 'UTC')`;
  await db.exec(`insert into public.band_probabilities (prob_id, band_id, computed_at) values
                   (9001, '${uid(12)}', ${midnight}), (9002, '${uid(12)}', ${midnight} + interval '1 microsecond')`);
  const young = await prune('3, true');
  assert.equal(young.ok, false, JSON.stringify(young));
  assert.match(young.error, /not in the repo mirror yet/);
  await db.exec('delete from public.band_probabilities where prob_id in (9001, 9002)');
  // The edge's price stays while the edge does, and goes the night after.
  assert.ok(!(await offered()).includes(1302));
  await db.exec('delete from public.edges where edge_id = 1');
  assert.deepEqual(await offered(), [1302]);

  // ------------------------------------------- who may
  for (const role of ['anon', 'authenticated']) {
    for (const v of ['v_prunable_band_probabilities', 'v_band_price_marks_due', 'v_city_day_price_live', 'v_city_day_price_due']) {
      assert.equal((await db.query(`select has_table_privilege('${role}', 'public.${v}', 'select') as ok`)).rows[0].ok, false, `${role} reads ${v}`);
    }
    for (const f of ['prune_band_probabilities(integer,boolean,date,bigint)', 'freeze_band_price_marks()']) {
      assert.equal((await db.query(`select has_function_privilege('${role}', 'public.${f}', 'execute') as ok`)).rows[0].ok, false, `${role} runs ${f}`);
    }
  }
  // Supabase's default privileges gave every role everything on the marks
  // tables; the triggers stop an update, a delete and a truncate, not an
  // insert. Only the freeze (SECURITY DEFINER) writes.
  for (const role of ['anon', 'authenticated', 'service_role']) {
    for (const t of ['derived_band_price_marks', 'derived_city_day_price']) {
      for (const priv of ['insert', 'update', 'delete', 'truncate']) {
        assert.equal((await db.query(`select has_table_privilege('${role}', 'public.${t}', '${priv}') as ok`)).rows[0].ok, false,
          `${role} may ${priv} ${t}`);
      }
      assert.equal((await db.query(`select has_table_privilege('${role}', 'public.${t}', 'select') as ok`)).rows[0].ok, true,
        `${role} cannot read ${t}`);
    }
  }
  const asRole = async (role, sql) => { await db.exec(`set role ${role}`); try { return (await db.query(sql)).rows; } finally { await db.exec('reset role'); } };
  await assert.rejects(asRole('service_role', `insert into public.derived_city_day_price (city_key, for_date, published_at, centre_c, forecast_sigma_c, n_rows)
                                               values ('x', current_date, now(), 1, 1, 1)`), /permission denied/);
  await assert.rejects(asRole('service_role', `insert into public.derived_band_price_marks (band_id, city_key, for_date, day_starts_at, eve_at, priced_rows, priced_raw_probs)
                                               values ('${uid(99)}', 'x', current_date, now(), now(), 0, '{}')`), /permission denied/);
  for (const f of ['prune_band_probabilities(integer,boolean,date,bigint)', 'freeze_band_price_marks()']) {
    assert.equal((await db.query(`select has_function_privilege('service_role', 'public.${f}', 'execute') as ok`)).rows[0].ok, true);
  }
  assert.equal((await db.query(`select has_table_privilege('service_role', 'public.v_prunable_band_probabilities', 'select') as ok`)).rows[0].ok, true);

  // ------------------------------------------- a timezone set where none was
  // The city with no timezone gets one. Its band is due from then, frozen at
  // that timezone's cutoffs by the service role through the freeze alone,
  // and each reader returns what the old view returns there.
  assert.equal(await n(`select count(*) as n from public.v_band_price_marks_due where band_id = '${uid(41)}'`), 0);
  await db.exec(`update public.cities set timezone = '${NY}' where city_key = 'nowhere'`);
  const set = (await asRole('service_role', 'select public.freeze_band_price_marks() as r'))[0].r;
  assert.deepEqual([set.bands_frozen, set.city_days_frozen], [1, 0]);
  const m41 = (await db.query(`select * from public.derived_band_price_marks where band_id = '${uid(41)}'`)).rows[0];
  assert.equal(m41.eve_at.toISOString(), (await db.query(`select ${at(-11, '18:00', NY)} as t`)).rows[0].t.toISOString(),
    'the eve at the timezone set, not at UTC');
  for (const [r, where] of [['v_calibration_evidence', `band_id = '${uid(41)}'`], ['v_hit_ladders', `band_id = '${uid(41)}'`],
                            ['v_city_hit_history_live', `city_key = 'nowhere'`]]) {
    assert.ok(await n(`select count(*) as n from public.${r} where ${where}`) > 0, `${r} has no row for the city given a timezone`);
    assert.equal(await diff(`(select * from public.${r} where ${where})`, `(select * from public.${r}_old where ${where})`), 0,
      `timezone set: ${r} differs from the old view`);
  }
  assert.equal(await n(`select count(*) as n from public.v_hit_ladders where band_id = '${uid(41)}' and live_prob is not null`), 1);
  // Its pre-day and eve rows are history the mark now holds, and go.
  assert.deepEqual((await offered()).filter((id) => Math.floor(id / 100) === 41), [4103, 4104]);

  // ------------------------------------------- the marks keep 30 days (24 Dec)
  // price-marks-window: applied over everything above.
  const WINDOW = src('supabase/migrations/20261231010000_price_marks_keep_thirty_days.sql');
  for (const r of Object.keys(MOVES)) {
    await db.exec(`drop table if exists public.w_${r}; create table public.w_${r} as select * from public.${r}`);
  }
  // An old banked band: 40 days back, priced the day before, never frozen.
  await db.exec(`insert into public.markets values ('${mid(8)}', 'london', current_date - 40);
    insert into public.bands values ('${uid(81)}', '${mid(8)}', null, 20, true, false, 'old');
    insert into public.band_probabilities (prob_id, band_id, computed_at, raw_prob, sigma_c, forecast_sigma_c, forecast_max_c)
      values (8101, '${uid(81)}', now() - interval '41 days', 0.4, 1, 1, 20);
    insert into public.fact_band_outcome values ('${uid(81)}', 'london', current_date - 40, null, null, null, null,
      now() - interval '41 days', 20.7, true);
    insert into public.v_verified_weather_outcomes values ('london', current_date - 40, 20.7);`);
  await db.exec(WINDOW);
  await db.exec(WINDOW); // re-runnable
  // Inside the window each reader returns what it did; the old day is in none.
  for (const r of ['v_calibration_evidence', 'v_city_hit_history_live', 'v_hit_ladders']) {
    assert.equal(await diff(`public.${r}`, `public.w_${r}`), 0, `window: ${r} changed inside the window`);
  }
  assert.equal(await diff('public.v_probability_reliability', 'public.w_v_probability_reliability'), 0);
  assert.equal(await n(`select count(*) as n from public.v_band_price_marks_due where band_id = '${uid(81)}'`), 0,
    'a day older than the window is never frozen again');
  // A mark older than the window: hidden by the readers, taken by the prune.
  await db.exec(`insert into public.derived_band_price_marks (band_id, city_key, for_date, day_starts_at, eve_at,
      pre_prob_id, pre_computed_at, pre_raw_prob, priced_rows, priced_raw_probs)
    values ('${uid(81)}', 'london', current_date - 40, now() - interval '40 days', now() - interval '41 days',
      8101, now() - interval '41 days', 0.4, 0, '{}')`);
  assert.equal(await n(`select count(*) as n from public.v_calibration_evidence where band_id = '${uid(81)}'`), 0);
  const markCount = await n('select count(*) as n from public.derived_band_price_marks');
  const cut = async (args) => (await db.query(`select public.prune_band_price_marks(${args}) as r`)).rows[0].r;
  assert.equal((await cut('31')).ok, false, 'the floor holds');
  assert.equal((await cut('32, false')).ok, false, 'a commit needs the count');
  assert.equal((await cut('32, false, null, 2')).ok, false, 'a wrong count deletes nothing');
  assert.equal((await cut('32, false, current_date, 1')).deleted, 1, 'a later cutoff is held at the floor');
  assert.equal(await n('select count(*) as n from public.derived_band_price_marks'), markCount - 1);
  await assert.rejects(db.query('delete from public.derived_band_price_marks'), /Append-only|immutable|append/i);
  assert.equal((await db.query(`select has_table_privilege('anon', 'public.v_prunable_band_price_marks', 'select') as ok`)).rows[0].ok, false);
  assert.ok((await asRole('anon', 'select count(*) as n from public.v_probability_reliability'))[0].n >= 0);
  console.log('PASS: price-marks-window: the readers keep 31 days, older marks leave and are not frozen again');

  // ------------------------------- a long-settled band's last price (26 Dec)
  {
  // old-prices-leave: applied over everything above.
  const OLD = src('supabase/migrations/20261231100000_old_prices_leave.sql');
  assert.equal(OLD, src('sql/ad4_old_prices_leave.sql'), 'the migration is sql/ad4_old_prices_leave.sql byte for byte');
  // Market 9, 40 days back: 91 banked and marked by day, 92 not banked, 93
  // banked and cited by an edge. Market 10, 34 days back: 101 banked, inside.
  await db.exec(`insert into public.markets values
      ('${mid(9)}', 'london', current_date - 40), ('${mid(10)}', 'london', current_date - 34);
    insert into public.bands values
      ('${uid(91)}', '${mid(9)}', null, 20, true, false, 'a'), ('${uid(92)}', '${mid(9)}', 20, 21, false, false, 'b'),
      ('${uid(93)}', '${mid(9)}', 21, null, false, true, 'c'), ('${uid(101)}', '${mid(10)}', null, 20, true, false, 'a');
    insert into public.band_probabilities (prob_id, band_id, computed_at, raw_prob)
      values (9101, '${uid(91)}', now() - interval '42 days', 0.4), (9102, '${uid(91)}', now() - interval '41 days', 0.4),
             (9201, '${uid(92)}', now() - interval '41 days', 0.4), (9301, '${uid(93)}', now() - interval '41 days', 0.2),
             (10101, '${uid(101)}', now() - interval '35 days', 0.4);
    insert into public.fact_band_outcome (band_id, city_key, for_date, settled_yes) values
      ('${uid(91)}', 'london', current_date - 40, true), ('${uid(93)}', 'london', current_date - 40, false),
      ('${uid(101)}', 'london', current_date - 34, true);`);
  await db.exec(`insert into public.edges (edge_id, prob_id) values (999301, 9301)`);
  const offers = async () => (await db.query('select prob_id from public.v_prunable_band_probabilities order by 1')).rows.map((r) => Number(r.prob_id));
  const before = await offers();
  for (const id of [9102, 9201, 9301, 10101]) assert.ok(!before.includes(id), `${id} is held by the rule as it was`);
  for (const r of Object.keys(MOVES)) {
    await db.exec(`drop table if exists public.w_${r}; create table public.w_${r} as select * from public.${r}`);
  }
  await db.exec(OLD);
  await db.exec(OLD); // re-runnable
  const after = await offers();
  assert.deepEqual(before.filter((id) => !after.includes(id)), [], 'nothing offered before is held now');
  assert.ok(after.includes(9101) && after.includes(9102), 'a long-settled banked band leaves whole');
  assert.ok(!after.includes(9201), 'a band not banked keeps its price at any age');
  assert.ok(!after.includes(9301), 'a price an edge cites stays');
  assert.ok(!after.includes(10101), 'inside 35 days the last price stays');
  const extra = after.filter((id) => !before.includes(id));
  assert.equal(await n(`select count(*) as n from public.band_probabilities p join public.bands b using (band_id)
      join public.markets m using (market_id) where p.prob_id in (${extra.join(',')}) and m.resolution_date >= current_date - 35`), 0,
    'only markets older than 35 days let more go');
  const cutP = async (args) => (await asRole('service_role', `select public.prune_band_probabilities(${args}) as r`))[0].r;
  const count = await n('select count(*) as n from public.v_prunable_band_probabilities where resolution_date < current_date - 3');
  assert.equal((await cutP(`3, false, null, ${count + 1}`)).ok, false, 'a wrong count deletes nothing');
  assert.equal((await cutP(`3, false, null, ${count}`)).deleted, count);
  for (const r of Object.keys(MOVES)) {
    assert.equal(await diff(`public.${r}`, `public.w_${r}`), 0, `old prices: ${r} changed when they left`);
  }
  assert.equal((await db.query(`select has_table_privilege('anon', 'public.v_prunable_band_probabilities', 'select') as ok`)).rows[0].ok, false);
  console.log('PASS: old-prices-leave: a banked band over 35 days old leaves whole and no reader changes');
  }

  console.log('PASS: band-price-marks: the five whole-history readers return the old rows before any freeze, after the prune that froze the marks and deleted their rows, and for a band banked late; the view offers the old set plus the due bands\' pre-day, eve and priced rows and the due city-days\' published ladder, never a newest row, an edge\'s row, a disagreeing ladder or an unbanked band\'s own rows; ties by prob_id; the marks are written once and refuse an edit; the prune keeps its floor, its verified count and the mirror, and rolls back an unmarked freeze or a different delete; options kept, anon reads the same; service role only; re-runnable');
})().catch((e) => { console.error(e); process.exit(1); });
