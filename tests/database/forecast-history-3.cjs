const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// Forecast history part 3 (sql/ad4_forecast_history_3.sql, 24 Dec): the Data
// Bank's per-day city presence keeps 91 days; older rows leave only through
// the archive, with the floor, an explicit dry run, the archive's exact count,
// no signed manifest, no trade left that prune_trades still needs a presence
// row for, a lock and a count check. v_archive_by_city (the presence-reading
// body of 20260913091000) answers as if nothing had been pruned, through
// archive_city_presence_pruned, which keeps every removed day itself, so a
// late row for an old day never seen before is counted and a row written again
// for a removed day is not; v_archive_daily reads only days the table keeps.
const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  set timezone='UTC';
  create table public.proprietary_data_manifests(dataset text);
  create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
  create table public.ingest_log(job text,status text,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,d) $$;`;

// The tables the two views read, as 20260912213000 and 20260913091000 create
// them, and what the page's role may read.
const TABLES = `
  create table public.cities(city_key text primary key, display_name text, status text);
  create table public.weather_forecasts(city_key text, for_date date);
  create table public.trades_observed(city_key text, traded_at timestamptz);
  create table public.archive_daily_rollup (dataset text not null, day date not null,
    rows bigint not null check (rows >= 0), primary key (dataset, day));
  create table public.archive_daily_city_presence (dataset text not null, day date not null,
    city_key text not null, primary key (dataset, day, city_key));
  create table public.archive_city_rollup (dataset text not null, city_key text not null,
    rows bigint not null check (rows >= 0), first_at timestamptz, last_at timestamptz,
    primary key (dataset, city_key));
  alter table public.archive_daily_city_presence enable row level security;
  alter table public.archive_daily_rollup enable row level security;
  alter table public.archive_city_rollup enable row level security;
  create policy p1 on public.archive_daily_city_presence for select to anon, authenticated using (true);
  create policy p2 on public.archive_daily_rollup for select to anon, authenticated using (true);
  create policy p3 on public.archive_city_rollup for select to anon, authenticated using (true);
  grant select on public.cities, public.weather_forecasts, public.archive_daily_rollup,
    public.archive_daily_city_presence, public.archive_city_rollup to anon, authenticated, service_role;`;

// The live bodies the migrations wrote.
const between = (text, head, tail) => {
  const a = text.indexOf(head); assert.ok(a >= 0, head);
  const b = text.indexOf(tail, a); assert.ok(b >= 0, tail);
  return text.slice(a, b + tail.length);
};
const BY_CITY = between(read('supabase/migrations/20260913091000_phase1d_databank_city_rollup.sql'),
  'create or replace view public.v_archive_by_city', 'order by c.city_key;');
const DAILY = between(read('supabase/migrations/20260912213000_phase1_data_foundation.sql'),
  'create or replace view public.v_archive_daily', 'group by r.dataset, r.day, r.rows;');
// The same bodies as queries over a copy of the presence table.
const asQuery = (body, view) => body.slice(body.indexOf('\nas\n', body.indexOf(view)) + 4).replace(/;\s*$/, '')
  .replaceAll('public.archive_daily_city_presence', 'ref_presence');
const REF_BY_CITY = asQuery(BY_CITY, 'v_archive_by_city');
const REF_DAILY = asQuery(DAILY, 'v_archive_daily');

(async () => {
  const sql = read('sql/ad4_forecast_history_3.sql');
  assert.equal(read('supabase/migrations/20261226120000_forecast_history_3.sql'), sql);

  // Without the table (a fresh install from sql/ alone) the file installs and
  // the prune refuses rather than fails.
  {
    const db = new PGlite();
    await db.exec(BASE);
    await db.exec(sql); await db.exec(sql);
    const r = (await db.query(`select public.prune_city_presence(91,true) r`)).rows[0].r;
    assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    assert.equal((await db.query(`select to_regclass('public.v_prunable_city_presence') x`)).rows[0].x, null);
    // The days must equal the removed days; no null day.
    await assert.rejects(db.query(`insert into archive_city_presence_pruned(dataset,city_key,pruned_days,days)
      values('Station observations','nyc',array[current_date],2)`), /archive_city_presence_pruned_days_counted/);
    await assert.rejects(db.query(`insert into archive_city_presence_pruned(dataset,city_key,pruned_days,days)
      values('Station observations','nyc',array[null::date],1)`), /archive_city_presence_pruned_no_null_day/);
    await db.close();
  }

  // A table left by the earlier count-and-boundary draft is refused, not kept.
  {
    const db = new PGlite();
    await db.exec(BASE + `create table public.archive_city_presence_pruned(dataset text, city_key text,
      days bigint not null, before_day date not null, updated_at timestamptz, primary key(dataset, city_key));`);
    await assert.rejects(db.exec(sql), /earlier count-and-boundary shape/);
    await db.close();
  }

  // sql/ad4_35's body of v_archive_by_city counts days from the readings
  // themselves: it is left exactly as it is.
  {
    const db = new PGlite();
    await db.exec(BASE + TABLES + `create table public.weather_observations(city_key text, valid_at timestamptz);
      create view public.v_archive_by_city as
        select c.city_key, count(distinct (o.valid_at at time zone 'UTC')::date)::int as obs_days
          from public.cities c left join public.weather_observations o using (city_key) group by c.city_key;`);
    const def = async () => (await db.query(`select pg_get_viewdef('public.v_archive_by_city'::regclass) d`)).rows[0].d;
    const before = await def();
    await db.exec(sql);
    assert.equal(await def(), before);
    await db.close();
  }

  const db = new PGlite();
  await db.exec(BASE + TABLES);
  await db.exec(BY_CITY + DAILY);
  const one = async (q, p) => (await db.query(q, p)).rows[0];
  const rows = async (q, p) => (await db.query(q, p)).rows;
  const total = async t => Number((await one(`select count(*) n from ${t}`)).n);
  const opts = async () => (await one(`select coalesce(reloptions::text,'') o from pg_class
    where oid='public.v_archive_by_city'::regclass`)).o;
  const optsBefore = await opts();
  assert.match(optsBefore, /security_invoker=true/);

  // Four cities (one retired, one never observed); every dataset; days from
  // 200 to 0 days old, with gaps, so each city's count differs.
  await db.exec(`insert into cities values ('nyc','New York','active'),('chi','Chicago','active'),
      ('lagos','Lagos','retired'),('oslo','Oslo','active');
    insert into weather_forecasts select c, current_date + 1 from unnest(array['nyc','chi']) c;
    insert into archive_city_rollup values
      ('Station observations','nyc',4800,now()-interval '200 days',now()-interval '1 hour'),
      ('Station observations','chi',2000,now()-interval '150 days',now()-interval '2 hours'),
      ('Station observations','lagos',300,now()-interval '200 days',now()-interval '120 days'),
      ('Forecasts','nyc',900,null,now()),('Order books','nyc',50,null,now());`);
  const ages = { nyc: [200, 150, 120, 100, 92, 91, 90, 60, 5, 0], chi: [150, 140, 95, 89, 3], lagos: [200, 180, 130] };
  for (const [city, list] of Object.entries(ages))
    for (const age of list)
      for (const ds of ['Station observations', 'Forecasts', 'Order books', 'Trades seen'])
        await db.query(`insert into archive_daily_city_presence values($1,current_date-$2::int,$3)`, [ds, age, city]);
  await db.exec(`insert into archive_daily_rollup
    select dataset, day, 10 from archive_daily_city_presence group by dataset, day`);
  await db.exec(`create table ref_presence as select * from archive_daily_city_presence`);
  const same = async (a, b) => {
    for (const [x, y] of [[a, b], [b, a]])
      assert.equal(Number((await one(`select count(*) n from ((${x}) except all (${y})) d`)).n), 0, `${x}\n-- vs --\n${y}`);
  };
  await same('select * from v_archive_by_city', REF_BY_CITY);
  const daysBefore = (await rows(`select city_key, obs_days from v_archive_by_city order by city_key`))
    .map(r => `${r.city_key}:${r.obs_days}`);
  assert.deepEqual(daysBefore, ['chi:5', 'lagos:3', 'nyc:10', 'oslo:0']);

  await db.exec(sql); await db.exec(sql);
  assert.match((await one(`select pg_get_viewdef('public.v_archive_by_city'::regclass) d`)).d, /archive_city_presence_pruned/);
  assert.equal(await opts(), optsBefore);
  await same('select * from v_archive_by_city', REF_BY_CITY);

  // Every column of the table is in the view, plus the joined key.
  const cols = async rel => (await rows(`select column_name from information_schema.columns
    where table_schema='public' and table_name=$1 order by column_name`, [rel])).map(r => r.column_name);
  assert.deepEqual(await cols('v_prunable_city_presence'),
    [...await cols('archive_daily_city_presence'), 'presence_key'].sort());
  assert.equal(Number((await one(`select count(distinct presence_key) n from v_prunable_city_presence`)).n),
    await total('archive_daily_city_presence'));

  // ---- prune_city_presence --------------------------------------------------
  const pp = async args => (await one(`select public.prune_city_presence(${args}) r`)).r;
  const before = await total('archive_daily_city_presence');
  assert.equal((await pp('90,true')).ok, false);
  assert.equal((await pp('null,true')).ok, false);
  assert.equal((await pp('91,null')).ok, false);
  assert.match((await pp('91,false')).error, /p_expected_rows is required/);
  await db.exec(`insert into proprietary_data_manifests values('city_presence')`);
  assert.match((await pp('91,true')).error, /signed/);
  await db.exec(`delete from proprietary_data_manifests`);

  // Older than 91 days: nyc 200,150,120,100,92; chi 150,140,95; lagos all 3;
  // four datasets each.
  const doomed = Number((await one(`select count(*) n from archive_daily_city_presence where day<current_date-91`)).n);
  assert.equal(doomed, 44);
  const dry = await pp('91,true');
  assert.equal(dry.ok, true); assert.equal(dry.dry_run, true); assert.equal(dry.would_delete, doomed);
  // A later p_before is clamped to the floor; an earlier one is taken.
  assert.equal((await pp('91,true,current_date')).would_delete, doomed);
  assert.equal((await pp('91,true,current_date-125')).would_delete, 28);

  // A trade dated before the cutoff still needs its presence row (prune_trades).
  await db.exec(`insert into trades_observed values('nyc', now()-interval '120 days')`);
  const traded = await pp(`91,false,null,${doomed}`);
  assert.equal(traded.ok, false); assert.match(traded.error, /prune_trades/);
  assert.match((await pp('91,true')).error, /prune_trades/);
  await db.exec(`delete from trades_observed; insert into trades_observed values('nyc', now()), (null, now()-interval '300 days')`);

  // The archive's count must be the prune's own.
  const off = await pp(`91,false,null,${doomed - 1}`);
  assert.equal(off.ok, false); assert.match(off.error, /count mismatch/);
  assert.equal(await total('archive_daily_city_presence'), before);
  assert.equal(await total('archive_city_presence_pruned'), 0);

  // First an earlier cut (125 days), then the full one: the counts add up.
  const first = await pp(`91,false,current_date-125,28`);
  assert.equal(first.ok, true); assert.equal(first.deleted, 28);
  await same('select * from v_archive_by_city', REF_BY_CITY);
  const done = await pp(`91,false,null,${doomed - 28}`);
  assert.equal(done.ok, true); assert.equal(done.deleted, doomed - 28);
  assert.equal(await total('archive_daily_city_presence'), before - doomed);
  assert.equal(Number((await one(`select count(*) n from archive_daily_city_presence where day<current_date-91`)).n), 0);
  // The removed days are exactly the removed rows' days, per dataset and
  // city, sorted, and days is their number.
  await same(`select dataset, city_key, pruned_days, days from archive_city_presence_pruned`,
    `select dataset, city_key, array_agg(day order by day), count(*)::int
       from ref_presence where day<current_date-91 group by 1,2`);
  // The page answers as if nothing had been pruned; the 90-day series too.
  await same('select * from v_archive_by_city', REF_BY_CITY);
  await same('select * from v_archive_daily', REF_DAILY);
  assert.equal((await pp('91,true')).would_delete, 0);

  // A late reading writes a row again for a day already counted: it is not
  // counted twice, and the next prune takes it without counting it again.
  await db.exec(`insert into archive_daily_city_presence values('Station observations',current_date-150,'chi')`);
  await same('select * from v_archive_by_city', REF_BY_CITY);
  assert.equal((await pp('91,true')).would_delete, 1);
  assert.equal((await pp('91,false,null,1')).deleted, 1);
  await same('select * from v_archive_by_city', REF_BY_CITY);
  const chiDays = async () => (await one(`select days, pruned_days::text d from archive_city_presence_pruned
    where dataset='Station observations' and city_key='chi'`));
  assert.equal((await chiDays()).days, 3);
  const obsDays = async city => (await one(`select obs_days from v_archive_by_city where city_key=$1`, [city])).obs_days;
  assert.equal(await obsDays('chi'), 5);

  // A late or backfilled reading writes a row for an old day the city was
  // never seen on (below the cutoff, not in pruned_days): the view counts it
  // at once, and the next prune adds it to pruned_days as it removes it, so
  // the count stays.
  await db.exec(`insert into archive_daily_city_presence values('Station observations',current_date-170,'chi');
                 insert into ref_presence values('Station observations',current_date-170,'chi');`);
  assert.equal(await obsDays('chi'), 6);
  await same('select * from v_archive_by_city', REF_BY_CITY);
  assert.equal((await pp('91,true')).would_delete, 1);
  assert.equal((await pp('91,false,null,1')).deleted, 1);
  assert.equal(await obsDays('chi'), 6);
  await same('select * from v_archive_by_city', REF_BY_CITY);
  assert.equal((await chiDays()).days, 4);
  assert.equal((await one(`select (current_date-170) = (select pruned_days[1] from archive_city_presence_pruned
    where dataset='Station observations' and city_key='chi') x`)).x, true, 'pruned_days stays sorted');

  // A row written again for a day already removed does not raise the count,
  // and the next prune removes it without adding a day; in the same prune a
  // new old day for another city is added.
  await db.exec(`insert into archive_daily_city_presence values('Station observations',current_date-170,'chi'),
                   ('Station observations',current_date-140,'chi'),('Station observations',current_date-110,'nyc');
                 insert into ref_presence values('Station observations',current_date-110,'nyc');`);
  assert.equal(await obsDays('chi'), 6);
  assert.equal(await obsDays('nyc'), 11);
  await same('select * from v_archive_by_city', REF_BY_CITY);
  assert.equal((await pp('91,false,null,3')).deleted, 3);
  assert.equal(await obsDays('chi'), 6);
  assert.equal(await obsDays('nyc'), 11);
  await same('select * from v_archive_by_city', REF_BY_CITY);
  assert.equal((await chiDays()).days, 4);
  await same(`select dataset, city_key, pruned_days, days from archive_city_presence_pruned`,
    `select dataset, city_key, array_agg(day order by day), count(*)::int
       from ref_presence where day<current_date-91 group by 1,2`);
  // A city observed for the first time from now on counts its new days.
  await db.exec(`insert into archive_daily_city_presence values('Station observations',current_date,'oslo');
                 insert into ref_presence values('Station observations',current_date,'oslo');`);
  await same('select * from v_archive_by_city', REF_BY_CITY);

  // The page's role reads the view.
  await db.exec('set role anon');
  assert.equal(Number((await one(`select count(*) n from v_archive_by_city`)).n), 4);
  assert.deepEqual((await rows(`select city_key, obs_days from v_archive_by_city order by city_key`))
    .map(r => `${r.city_key}:${r.obs_days}`), ['chi:6', 'lagos:3', 'nyc:11', 'oslo:1']);
  await assert.rejects(db.query(`select * from v_prunable_city_presence`), /permission denied/);
  await db.exec('reset role');

  // Re-running the file leaves the counts and the answer as they are.
  const counts = await rows(`select * from archive_city_presence_pruned order by 1,2`);
  await db.exec(sql);
  assert.deepEqual(await rows(`select * from archive_city_presence_pruned order by 1,2`), counts);
  await same('select * from v_archive_by_city', REF_BY_CITY);

  // ---- reclaim, SLA, autovacuum, grants ----------------------------------
  for (const t of ['archive_daily_city_presence', 'checkpoint_call_record', 'derived_hit_forecasts'])
    assert.equal((await one(`select public.request_reclaim($1) r`, [t])).r.ok, true);
  await assert.rejects(db.query(`select public.request_reclaim('archive_city_presence_pruned')`), /not a table the archive prunes/);
  const list = text => { const b = text.slice(text.indexOf('v_allowed constant text[] := array[')); return b.slice(0, b.indexOf('];')).match(/'(\w+)'/g); };
  // ad4_66 is the newest list; this one is the call record's plus ours, at the end.
  const ours = list(sql), ad4_66 = list(read('sql/ad4_66_reclaim_archived_tables.sql'));
  const previous = list(read('sql/ad4_call_record_history.sql'));
  assert.deepEqual(ours, [...previous, "'archive_daily_city_presence'"]);
  assert.deepEqual(ad4_66.slice(0, ours.length), ours);
  assert.deepEqual((await rows(`select job from job_sla order by job`)).map(r => r.job), ['archive_city_presence']);
  assert.match((await one(`select reloptions::text o from pg_class where oid='public.archive_daily_city_presence'::regclass`)).o,
    /autovacuum_vacuum_scale_factor=0.05/);
  for (const role of ['anon', 'authenticated']) {
    assert.equal((await one(`select has_table_privilege($1,'v_prunable_city_presence','select') x`, [role])).x, false, role);
    assert.equal((await one(`select has_function_privilege($1,'prune_city_presence(integer,boolean,date,bigint)','execute') x`, [role])).x, false, role);
    assert.equal((await one(`select has_table_privilege($1,'archive_city_presence_pruned','select') x`, [role])).x, true, role);
    for (const p of ['insert', 'update', 'delete'])
      assert.equal((await one(`select has_table_privilege($1,'archive_city_presence_pruned',$2) x`, [role, p])).x, false, `${role} ${p}`);
  }
  assert.equal((await one(`select has_table_privilege('service_role','v_prunable_city_presence','select') x`)).x, true);
  assert.equal((await one(`select has_function_privilege('service_role','prune_city_presence(integer,boolean,date,bigint)','execute') x`)).x, true);

  await db.close();
  console.log('PASS: forecast-history-3: the Data Bank\'s city presence keeps 91 days; the prune refuses below its floor, without an explicit dry run, without the archive\'s count or with another, with a signed manifest, and while a trade before the cutoff still needs its presence row; it deletes exactly what it counted and keeps the removed days per dataset and city; v_archive_by_city (as the page reads it) and v_archive_daily answer as before, a late row for a removed day is not counted twice, a late row for an old day never seen before is counted and stays counted after the next prune, and sql/ad4_35\'s body is left alone; reclaim, SLA, autovacuum and grants; re-runnable');
})().catch(e => { console.error(e); process.exit(1); });
