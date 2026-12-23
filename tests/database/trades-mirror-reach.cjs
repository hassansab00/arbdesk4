// ===========================================================================
// A TRADE LEAVES ONCE THE MIRROR HAS IT, NOT A NIGHT LATER (27 Dec,
// 20261229020000_trades_leave_at_the_mirrors_reach.sql).
//
// prune_trades takes an optional p_ingested_before: the mirror's reach, a UTC
// midnight no later than the one that ends the cutoff's UTC day. Without it
// the function answers exactly what 20260929000000 answered. With it, trades
// ingested the day before leave a night sooner; the traded_at cutoff is
// unchanged, so the two 24-hour volume reads return the same rows, and the
// prune refuses until refresh_derived has counted every leaving trade, so the
// stored band-days and city-days are unchanged too. Every earlier guard holds,
// service role only, re-runnable.
// ===========================================================================
const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');

const ROOT = path.join(__dirname, '..', '..');
const mig = (name) => fs.readFileSync(path.join(ROOT, 'supabase', 'migrations', name), 'utf-8');
const DAY_VOLUME = mig('20260928190000_a_days_volume_never_goes_down.sql');
const ONE_DAY = mig('20260928210000_trades_keep_one_day.sql');
const MIRROR = mig('20260929000000_a_trade_leaves_after_the_mirror_has_it.sql');
const REACH = mig('20261229020000_trades_leave_at_the_mirrors_reach.sql');
const RECONCILE = fs.readFileSync(path.join(ROOT, 'sql', 'ad4_13_reconcile.sql'), 'utf-8');
const TS_EXPR = RECONCILE.slice(RECONCILE.indexOf('create or replace function ad4_trades_ts_expr'),
  RECONCILE.indexOf('$ad4$;', RECONCILE.indexOf('create or replace function ad4_trades_ts_expr')) + 6);

const BAND = '00000000-0000-0000-0000-000000000001';
const BAND2 = '00000000-0000-0000-0000-000000000002';

assert.equal(fs.readFileSync(path.join(ROOT, 'sql', 'ad4_trades_mirror_reach.sql'), 'utf-8'), REACH,
  'sql/ad4_trades_mirror_reach.sql differs from its migration');

(async () => {
  const db = new PGlite();
  await db.exec(`
    create role anon; create role authenticated; create role service_role;
    set timezone = 'UTC';
    create table public.trades_observed (trade_id bigint primary key, band_id uuid, city_key text,
      traded_at timestamptz, observed_at timestamptz, ingested_at timestamptz not null default now(),
      price numeric, size numeric);
    create table public.derived_city_day_volume (city_key text, trade_date date, volume_usd numeric,
      n_trades int, computed_at timestamptz, primary key (city_key, trade_date));
    create table public.derived_band_day_volume (band_id uuid, city_key text, trade_date date,
      volume_usd numeric, n_trades int, computed_at timestamptz, primary key (band_id, trade_date));
    create table public.bands (band_id uuid primary key, market_id uuid);
    create table public.markets (market_id uuid primary key, city_key text);
    create table public.archive_daily_city_presence (dataset text, day date, city_key text,
      primary key (dataset, day, city_key));
    create table public.settings (key text primary key, value jsonb);
    create table public.ingest_log (log_id bigserial primary key, job text not null,
      started_at timestamptz not null default now(), finished_at timestamptz, status text,
      rows_written int, detail jsonb, rows int, logged_at timestamptz default now());
    insert into public.settings values ('volume_thresholds', '{"lookback_hours": 24}');
  `);
  await db.exec(TS_EXPR);
  await db.exec(DAY_VOLUME);
  await db.exec(ONE_DAY);
  await db.exec(MIRROR);

  // The run: now(). The archiver's cutoff is its now() less a day; S opens
  // the cutoff's UTC day and M (today's midnight) ends it: the private mirror
  // has every trade ingested before M by the time the retirement runs.
  const t0 = (await db.query(`select now() as now, now() - interval '1 day' as c,
    date_trunc('day', (now() - interval '1 day') at time zone 'UTC') at time zone 'UTC' as s,
    date_trunc('day', now() at time zone 'UTC') at time zone 'UTC' as m`)).rows[0];
  const iso = (d) => `'${d.toISOString()}'::timestamptz`;
  const C = iso(t0.c), S = iso(t0.s), M = iso(t0.m);
  // 1 traded and ingested before S: the old bound takes it.
  // 2 traded before the cutoff, ingested yesterday (after S, whatever the
  //   hour this runs): only the reach.
  // 3 traded two days back, ingested late yesterday: only the reach.
  // 4 traded before the cutoff, ingested today (after M): neither.
  // 5 and 6 inside the 24 hours the volume views read: neither.
  // 7 traded before the cutoff, no band: city-day only; only the reach.
  await db.exec(`insert into public.trades_observed (trade_id, band_id, city_key, traded_at, ingested_at, price, size) values
    (1, '${BAND}',  'london', ${S} - interval '2 hours',    ${S} - interval '1 hour',      0.5, 10),
    (2, '${BAND}',  'london', ${C} - interval '1 hour',     greatest(${C} - interval '50 minutes', ${S} + interval '1 minute'), 0.4, 10),
    (3, '${BAND2}', 'paris',  ${S} - interval '3 hours',    ${M} - interval '30 minutes',  0.6, 5),
    (4, '${BAND2}', 'paris',  ${C} - interval '2 hours',    ${M} + (now() - ${M}) / 2,     0.3, 4),
    (5, '${BAND}',  'london', now() - interval '23 hours',  now() - interval '23 hours',   0.7, 3),
    (6, '${BAND2}', 'paris',  now() - interval '2 hours',   now() - interval '1 hour',     0.2, 8),
    (7, null,       'london', ${C} - interval '3 hours',    greatest(${C} - interval '2 hours', ${S} + interval '2 minutes'), 0.9, 1);
    insert into public.archive_daily_city_presence
      select distinct 'Trades seen', (traded_at at time zone 'UTC')::date, city_key from public.trades_observed;`);

  // What 20260929000000 answers, for the no-argument comparison below.
  const prune = async (args) => (await db.query(`select public.prune_trades(${args}) as r`)).rows[0].r;
  const oldAnswers = {};
  for (const [k, args] of Object.entries({ dry: `1, true, ${C}`, none: `1, true, ${S} - interval '3 days'`,
                                            mismatch: `1, false, ${C}, 5`, floor: '0, true' })) {
    oldAnswers[k] = await prune(args);
  }
  assert.equal(Number(oldAnswers.dry.would_delete), 1, JSON.stringify(oldAnswers.dry));

  await db.exec(REACH);
  await db.exec(REACH);                                            // re-runnable

  // One prune_trades, the old signature gone; service role only.
  const sigs = (await db.query(`select p.oid::regprocedure::text as s from pg_proc p
    where p.proname = 'prune_trades' and p.pronamespace = 'public'::regnamespace`)).rows.map((r) => r.s);
  assert.deepEqual(sigs, ['prune_trades(integer,boolean,timestamp with time zone,bigint,timestamp with time zone)']);
  for (const fn of ['public.prune_trades(integer,boolean,timestamptz,bigint,timestamptz)',
                    'public.prune_trades_takes_mirror_reach()']) {
    for (const role of ['anon', 'authenticated']) {
      assert.equal((await db.query(`select has_function_privilege('${role}', '${fn}', 'execute') as ok`)).rows[0].ok,
        false, `${role} can execute ${fn}`);
    }
    assert.equal((await db.query(`select has_function_privilege('service_role', '${fn}', 'execute') as ok`)).rows[0].ok, true);
  }
  assert.equal((await db.query('select public.prune_trades_takes_mirror_reach() as r')).rows[0].r, true);

  // Without p_ingested_before: exactly the old answers.
  assert.deepEqual(await prune(`1, true, ${C}`), oldAnswers.dry);
  assert.deepEqual(await prune(`1, true, ${S} - interval '3 days'`), oldAnswers.none);
  assert.deepEqual(await prune(`1, false, ${C}, 5`), oldAnswers.mismatch);
  assert.deepEqual(await prune('0, true'), oldAnswers.floor);
  // ... and with the bound the old one used, the same rows.
  await db.exec('select public.refresh_derived()');
  const same = await prune(`1, true, ${C}, null, ${S}`);
  assert.equal(same.ok, true, JSON.stringify(same));
  assert.equal(Number(same.would_delete), 1);

  // The bound must be a whole UTC day the mirror can have reached.
  const late = await prune(`1, true, ${C}, null, ${M} + interval '1 day'`);
  assert.equal(late.ok, false); assert.match(late.error, /past the end of the cutoff's UTC day/);
  const odd = await prune(`1, true, ${C}, null, ${M} - interval '1 minute'`);
  assert.equal(odd.ok, false); assert.match(odd.error, /not a UTC midnight/);

  // THE READERS, before: the two volume views' trade half (their own
  // timestamp expression and window, sql/ad4_13_reconcile.sql) and the
  // stored band-days and city-days.
  const ts = (await db.query(`select ad4_trades_ts_expr('t') as e`)).rows[0].e;
  const lb = `coalesce(((select value from settings where key = 'volume_thresholds')->>'lookback_hours')::int, 24)`;
  await db.exec(`
    create view band_volume_trades as select t.band_id, sum(t.price * t.size)::numeric as volume_usd,
      count(*)::int as n_trades, max(${ts}) as last_trade_at from trades_observed t
      where t.band_id is not null and ${ts} >= now() - make_interval(hours => ${lb}) group by t.band_id;
    create view city_volume_trades as select t.city_key, sum(t.price * t.size)::numeric as volume_usd,
      count(*)::int as n_trades, max(${ts}) as last_trade_at from trades_observed t
      where t.city_key is not null and ${ts} >= now() - make_interval(hours => ${lb}) group by t.city_key;
    create table before_band as select * from band_volume_trades;
    create table before_city as select * from city_volume_trades;
    create table before_band_days as select band_id, city_key, trade_date, volume_usd, n_trades from derived_band_day_volume;
    create table before_city_days as select city_key, trade_date, volume_usd, n_trades from derived_city_day_volume;`);
  assert.ok((await db.query('select count(*)::int as n from before_band')).rows[0].n > 0, 'nothing for the views to read');

  // EVERY LEAVING TRADE IS IN THE STORED DAYS: a refresh older than the
  // newest leaving ingest refuses, in the dry run as in the prune.
  await db.exec(`update derived_band_day_volume set computed_at = ${M} - interval '31 minutes'`);
  const stale = await prune(`1, true, ${C}, null, ${M}`);
  assert.equal(stale.ok, false, JSON.stringify(stale));
  assert.match(stale.error, /refresh_derived has not run since/);
  await db.exec('select public.refresh_derived()');
  await db.exec(`update derived_city_day_volume set computed_at = null`);
  assert.match((await prune(`1, true, ${C}, null, ${M}`)).error, /refresh_derived has not run since/);
  await db.exec('select public.refresh_derived()');

  // The mirror's reach: trades 1, 2, 3 and 7 go; 4, 5 and 6 stay.
  const dry = await prune(`1, true, ${C}, null, ${M}`);
  assert.equal(dry.ok, true, JSON.stringify(dry));
  assert.equal(Number(dry.would_delete), 4);
  assert.equal(Number(dry.would_keep), 3);
  assert.equal(new Date(dry.ingested_before).getTime(), t0.m.getTime());
  const wrong = await prune(`1, false, ${C}, 1, ${M}`);          // the old bound's count
  assert.equal(wrong.ok, false); assert.match(wrong.error, /count mismatch/);
  assert.equal((await db.query('select count(*)::int as n from trades_observed')).rows[0].n, 7);

  // The presence guard still holds under the reach.
  await db.exec(`delete from archive_daily_city_presence where city_key = 'paris'
    and day = ((${S} - interval '3 hours') at time zone 'UTC')::date`);
  const bare = await prune(`1, true, ${C}, null, ${M}`);
  assert.equal(bare.ok, false); assert.match(bare.error, /archive_daily_city_presence/);
  await db.exec(`insert into archive_daily_city_presence values
    ('Trades seen', ((${S} - interval '3 hours') at time zone 'UTC')::date, 'paris')`);

  // And the ingest mark.
  await db.exec(`insert into ingest_log (job, status, detail) values
    ('P0.4_trade_history', 'ok', jsonb_build_object('since', (now() - interval '30 hours')::text))`);
  const held = await prune(`1, true, ${C}, null, ${M}`);
  assert.equal(held.ok, false); assert.match(held.error, /trade ingest still reads from/);
  await db.exec(`insert into ingest_log (job, status, detail) values
    ('P0.4_trade_history', 'ok', jsonb_build_object('since', (now() - interval '1 hour')::text))`);

  const done = await prune(`1, false, ${C}, 4, ${M}`);
  assert.equal(done.ok, true, JSON.stringify(done));
  assert.equal(Number(done.deleted), 4);
  const left = (await db.query(`select string_agg(trade_id::text, ',' order by trade_id) as ids from trades_observed`)).rows[0].ids;
  assert.equal(left, '4,5,6');

  // THE READERS, after: the same rows both ways.
  await db.exec('select public.refresh_derived()');
  const diff = async (a, b) => (await db.query(`select
    (select count(*) from (select * from ${a} except all select * from ${b}) x)::int as ab,
    (select count(*) from (select * from ${b} except all select * from ${a}) x)::int as ba`)).rows[0];
  assert.deepEqual(await diff('before_band', 'band_volume_trades'), { ab: 0, ba: 0 });
  assert.deepEqual(await diff('before_city', 'city_volume_trades'), { ab: 0, ba: 0 });
  await db.exec(`create view band_days_now as select band_id, city_key, trade_date, volume_usd, n_trades from derived_band_day_volume;
    create view city_days_now as select city_key, trade_date, volume_usd, n_trades from derived_city_day_volume;`);
  assert.deepEqual(await diff('before_band_days', 'band_days_now'), { ab: 0, ba: 0 });
  assert.deepEqual(await diff('before_city_days', 'city_days_now'), { ab: 0, ba: 0 });

  // A second night with nothing new: nothing more goes.
  assert.equal(Number((await prune(`1, true, ${C}, null, ${M}`)).deleted), 0);

  console.log('PASS: trades-mirror-reach: without p_ingested_before prune_trades answers as 20260929000000; with the mirror\'s reach (a UTC midnight, at most the end of the cutoff\'s day) the trades ingested the day before leave a night sooner, the 24-hour volume reads and the stored band-days and city-days are unchanged (EXCEPT ALL both ways), a stale refresh, a missing presence row and the ingest mark refuse, one signature, service role only, re-runnable');
})().catch((e) => { console.error(e); process.exit(1); });
