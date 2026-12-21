const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');
const statement = (file, head) => {
  const text = read(`supabase/migrations/${file}`);
  const at = text.indexOf(head);
  assert.ok(at >= 0, `${head} is in ${file}`);
  return text.slice(at, text.indexOf(';\n', at) + 1);
};

// Shorter windows where no reader needs more (sql/ad4_short_windows.sql,
// 26 Dec). Books: prune_books takes two days, cut at an instant, and every
// book a 48-hour reader reads stays - the rows, and what each reader's query
// returns, are the same before and after the prune. Capacity: only a
// computation its city has superseded and that is older than the 500th-newest
// row leaves, through the standard guards; every city's newest computation and
// the 500 newest rows are exactly as they were.
(async () => {
  const db = new PGlite();
  await db.exec(`set timezone='UTC';
    create role anon; create role authenticated; create role service_role bypassrls;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
    begin
      if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
      raise exception 'Append-only record; write a linked correction instead';
    end $$;
    create table public.proprietary_data_manifests(dataset text);
    create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
    create table public.cities(city_key text primary key, timezone text);
    create table public.markets(market_id text primary key, city_key text, resolution_date date);
    create table public.bands(band_id uuid primary key, market_id text references public.markets);
    create table public.book_snapshots(snapshot_id bigserial primary key, band_id uuid references public.bands,
      observed_at timestamptz not null, market_state text, best_bid numeric, best_ask numeric, mid numeric,
      no_best_bid numeric, no_best_ask numeric, raw_book jsonb, no_book jsonb, ladder_archived_at timestamptz);
    create table public.edges(edge_id bigserial primary key, band_id uuid references public.bands, side text,
      computed_at timestamptz not null, market_price numeric,
      book_snapshot_id bigint references public.book_snapshots(snapshot_id));
    create table public.signals(signal_id bigserial primary key,
      book_snapshot_id bigint references public.book_snapshots(snapshot_id));
    create table public.fact_band_outcome(band_id uuid primary key);
    create trigger immutable before update or delete on public.book_snapshots
      for each row execute function arbdesk_private.immutable_record();`);

  const sql = read('sql/ad4_short_windows.sql');
  assert.equal(read('supabase/migrations/20261227140000_short_windows.sql'), sql);
  const one = async (q, p) => (await db.query(q, p)).rows[0];
  const call = async (fn, args) => (await one(`select public.${fn}(${args}) r`)).r;

  // Without the views and the table (a fresh install from sql/ alone) the file
  // installs and both prunes refuse rather than fail.
  await db.exec(sql);
  assert.match((await call('prune_books', '2,true')).error, /not installed/);
  assert.match((await call('prune_capacity', '2,true')).error, /not installed/);

  // The views prune_books reads, as the migrations build them, then the
  // books history (floor 3), then this file over it.
  await db.exec(read('supabase/migrations/20260929220000_the_edges_keep_the_prices_the_record_reads.sql')
    .match(/create table if not exists public\.derived_edge_marks \([\s\S]*?\);/)[0]);
  await db.exec(statement('20260929220000_the_edges_keep_the_prices_the_record_reads.sql',
    'create or replace view public.v_edge_marks_live as'));
  await db.exec(statement('20261007190000_a_decided_bands_last_ladder_goes_to_the_repo.sql',
    'create or replace view public.v_unarchived_ladders as'));
  await db.exec(read('supabase/migrations/20261221100000_books_prices_edges_history.sql'));
  assert.equal((await call('prune_books', '2,true')).ok, false, 'the 21 Dec floor was 3');
  await db.exec(sql); await db.exec(sql);

  // ---------------------------------------------------------------- books
  const B = n => `00000000-0000-0000-0000-00000000000${n}`;
  await db.exec(`insert into cities values ('london','UTC'),('paris','UTC'),('tokyo','UTC'),('oslo','UTC');
    insert into markets values ('old','london',current_date-10),('live','london',current_date+1);
    insert into bands values ('${B(1)}','old'),('${B(3)}','live');`);
  const book = async (band, minutes, mid) => (await one(`insert into book_snapshots (band_id, observed_at, mid)
      values ($1, now()-make_interval(mins=>$2), $3) returning snapshot_id`, [band, minutes, mid])).snapshot_id;
  const H = 60;
  const ids = {};
  ids.oldFirst = await book(B(1), 300 * H, 0.1);      // the old market's first book: stays
  ids.old80 = await book(B(1), 80 * H, 0.2);
  ids.old60 = await book(B(1), 60 * H, 0.3);
  ids.oldPast = await book(B(1), 48 * H + 5, 0.35);   // five minutes past 48 hours
  ids.oldInside = await book(B(1), 48 * H - 5, 0.4);  // five minutes inside: a 48-hour reader reads it
  ids.old30 = await book(B(1), 30 * H, 0.45);
  ids.oldNewest = await book(B(1), 10 * H, 0.5);
  ids.liveFirst = await book(B(3), 120 * H, 0.1);
  ids.live70 = await book(B(3), 70 * H, 0.2);
  ids.live47 = await book(B(3), 47 * H, 0.3);
  ids.live23 = await book(B(3), 23 * H, 0.4);
  ids.live6 = await book(B(3), 6 * H, 0.5);
  ids.live1 = await book(B(3), H, 0.55);
  ids.liveNewest = await book(B(3), 10, 0.6);

  // What the two 48-hour readers read (sql/ad4_26_temp_trend.sql:345 and the
  // four probes of sql/ad4_22_opportunity_context.sql:108-130), on the table.
  await db.exec(`create view reader_price_history as
      select s.snapshot_id, s.band_id, s.observed_at, s.mid from book_snapshots s
       where s.observed_at > now() - interval '48 hours';
    create view reader_opportunity_context as
      select b.band_id,
        (select s.mid from book_snapshots s where s.band_id=b.band_id and s.mid is not null
            and s.observed_at > now() - interval '48 hours' order by s.observed_at desc limit 1) mid_now,
        (select s.mid from book_snapshots s where s.band_id=b.band_id and s.mid is not null
            and s.observed_at > now() - interval '48 hours' and s.observed_at <= now() - interval '45 minutes'
          order by s.observed_at desc limit 1) mid_1h,
        (select s.mid from book_snapshots s where s.band_id=b.band_id and s.mid is not null
            and s.observed_at > now() - interval '48 hours' and s.observed_at <= now() - interval '5 hours'
          order by s.observed_at desc limit 1) mid_6h,
        (select s.mid from book_snapshots s where s.band_id=b.band_id and s.mid is not null
            and s.observed_at > now() - interval '48 hours' and s.observed_at <= now() - interval '22 hours'
          order by s.observed_at desc limit 1) mid_24h
      from bands b;
    create temp table price_before as select * from reader_price_history;
    create temp table context_before as select * from reader_opportunity_context;`);
  assert.equal(Number((await one('select count(*) n from price_before')).n), 8);
  assert.deepEqual((await one(`select * from context_before where band_id='${B(1)}'`)),
    { band_id: B(1), mid_now: '0.5', mid_1h: '0.5', mid_6h: '0.5', mid_24h: '0.45' });

  // The floor and the guards.
  const floor = await call('prune_books', '1,true');
  assert.equal(floor.ok, false); assert.match(floor.error, /at least 2: v_band_price_history and v_opportunity_context read 48 hours/);
  assert.match((await call('prune_books', '2,null')).error, /explicit/);
  assert.match((await call('prune_books', '2,false')).error, /p_expected_rows/);
  assert.match((await call('prune_books', '2,false,null,999')).error, /mismatch/);
  await db.query(`insert into proprietary_data_manifests values ('book_snapshots')`);
  assert.match((await call('prune_books', '2,true')).error, /signed/);
  await db.query(`delete from proprietary_data_manifests`);

  // An instant, not a date: the book five minutes past 48 hours is offered,
  // the one five minutes inside is not. At three days only the 80-hour book
  // goes; a later cutoff than the keep is clamped to it.
  const want = [ids.old80, ids.old60, ids.oldPast, ids.live70].map(Number).sort((a, b) => a - b);
  const offered = (await db.query(`select snapshot_id from v_prunable_books
    where observed_at < now() - interval '2 days' order by 1`)).rows.map(r => Number(r.snapshot_id));
  assert.deepEqual(offered, want);
  assert.equal((await call('prune_books', '3,true')).would_delete, 1);
  assert.equal((await call('prune_books', '2,true')).would_delete, 4);
  assert.equal((await call('prune_books', `2,true,now()+interval '1 day'`)).would_delete, 4);
  // An older cutoff (the archive's own, carried from the export) is kept.
  assert.equal((await call('prune_books', `2,true,now()-interval '62 hours'`)).would_delete, 2);

  const gone = await call('prune_books', '2,false,null,4');
  assert.equal(gone.ok, true, JSON.stringify(gone)); assert.equal(gone.deleted, 4);
  const left = (await db.query('select snapshot_id from book_snapshots order by 1')).rows.map(r => Number(r.snapshot_id));
  for (const k of ['old80', 'old60', 'oldPast', 'live70']) assert.ok(!left.includes(Number(ids[k])), k);
  for (const k of ['oldFirst', 'oldInside', 'old30', 'oldNewest', 'liveFirst', 'live47', 'live23', 'live6', 'live1', 'liveNewest'])
    assert.ok(left.includes(Number(ids[k])), k);

  // Both readers return exactly what they returned before: EXCEPT ALL, both ways.
  for (const [now, before] of [['reader_price_history', 'price_before'], ['reader_opportunity_context', 'context_before']]) {
    assert.equal(Number((await one(`select count(*) n from (select * from ${now} except all select * from ${before}) x`)).n), 0, now);
    assert.equal(Number((await one(`select count(*) n from (select * from ${before} except all select * from ${now}) x`)).n), 0, now);
  }
  // The append-only guard still refuses a plain delete.
  await assert.rejects(db.query(`delete from book_snapshots where snapshot_id=${ids.old30}`));

  // ------------------------------------------------------------- capacity
  // The table at its real columns (sql/ad4_phase2.sql), then this file again.
  await db.exec(`create table public.derived_capacity (
      city_key text not null references public.cities(city_key), computed_at timestamptz not null default now(),
      hour_utc int, usd_at_2c numeric, usd_at_5c numeric, usd_at_10c numeric, usd_full numeric, live_bands int,
      primary key (city_key, computed_at, hour_utc));`);
  await db.exec(sql);
  const cols = async rel => (await db.query(`select column_name from information_schema.columns
    where table_schema='public' and table_name=$1 order by column_name`, [rel])).rows.map(r => r.column_name);
  assert.deepEqual((await cols('v_prunable_capacity')).filter(c => c !== 'capacity_key'), await cols('derived_capacity'));

  const compute = async (city, minutes, hours) => db.query(`insert into derived_capacity
      (city_key, computed_at, hour_utc, usd_at_2c, usd_at_5c, usd_at_10c, usd_full, live_bands)
    select $1, date_trunc('second', now()) - make_interval(mins=>$2), h, h, h*2, h*3, h*4, 1
      from generate_series(0, $3 - 1) h`, [city, minutes, hours]);
  const D = 24 * 60;
  await compute('london', 5 * D, 3);      // superseded, old
  await compute('london', 3 * D, 3);      // superseded, old
  await compute('london', D, 3);          // london's newest
  await compute('paris', 6 * D, 2);       // paris's newest, six days old: stays
  await compute('tokyo', 4 * D, 3);       // superseded, old
  await compute('tokyo', 30 * 60, 3);     // tokyo's newest

  // Under 500 rows every row is among signal_engine's 500 newest: none offered.
  assert.equal(Number((await one('select count(*) n from v_prunable_capacity')).n), 0);
  assert.equal((await call('prune_capacity', '2,true')).would_delete, 0);

  // 25 newer computations of oslo, 24 hours each: 600 rows in the last half hour.
  for (let i = 25; i >= 1; i--) await compute('oslo', i, 24);
  assert.equal(Number((await one('select count(*) n from derived_capacity')).n), 617);

  // The view offers exactly: a computation its city superseded, older than the
  // table's 500th-newest row (independently computed here).
  const offeredCap = `select city_key, computed_at, hour_utc from v_prunable_capacity`;
  const rule = `select f.city_key, f.computed_at, f.hour_utc from derived_capacity f
     where f.computed_at < (select max(m.computed_at) from derived_capacity m where m.city_key=f.city_key)
       and f.computed_at < (select computed_at from (select computed_at from derived_capacity
                                                      order by computed_at desc limit 500) t
                             order by computed_at limit 1)`;
  for (const [a, b] of [[offeredCap, rule], [rule, offeredCap]])
    assert.equal(Number((await one(`select count(*) n from (${a} except all ${b}) x`)).n), 0);
  // oslo's four oldest computations (96 rows, young), london's two old ones
  // and tokyo's old one.
  assert.equal(Number((await one('select count(*) n from v_prunable_capacity')).n), 96 + 6 + 3);
  assert.equal(Number((await one(`select count(*) n from v_prunable_capacity where city_key in ('paris')
    or (city_key='london' and computed_at > now() - interval '2 days')
    or (city_key='tokyo' and computed_at > now() - interval '2 days')`)).n), 0);
  // The key is the table's three-column key joined, one per row.
  assert.equal(Number((await one('select count(distinct capacity_key) n from v_prunable_capacity')).n), 105);

  // The guards.
  assert.match((await call('prune_capacity', '1,true')).error, /at least 2/);
  assert.match((await call('prune_capacity', '2,null')).error, /explicit/);
  assert.match((await call('prune_capacity', '2,false')).error, /p_expected_rows/);
  assert.match((await call('prune_capacity', '2,false,null,999')).error, /mismatch/);
  await db.query(`insert into proprietary_data_manifests values ('derived_capacity')`);
  assert.match((await call('prune_capacity', '2,true')).error, /signed/);
  await db.query(`delete from proprietary_data_manifests`);
  assert.equal((await call('prune_capacity', `2,true,now()+interval '1 day'`)).would_delete, 9);
  assert.equal((await call('prune_capacity', `2,true,now()-interval '3 days 12 hours'`)).would_delete, 6);

  // What the readers read, before: v_city_stats' newest computation per city
  // (supabase/migrations/20261018171559:44-47), signal_engine's 500 newest
  // (scripts/signal_engine.py:388-390, first per city) and every row at or
  // after the 500th-newest computed_at.
  await db.exec(`create view reader_newest as
      select c.* from derived_capacity c
       where c.computed_at = (select max(m.computed_at) from derived_capacity m where m.city_key=c.city_key);
    create view reader_signal_engine as
      select distinct on (city_key) city_key, computed_at
        from (select * from derived_capacity order by computed_at desc limit 500) t
       order by city_key, computed_at desc;
    create view reader_top as
      select c.* from derived_capacity c
       where c.computed_at >= (select computed_at from derived_capacity order by computed_at desc offset 499 limit 1);
    create temp table newest_before as select * from reader_newest;
    create temp table signal_before as select * from reader_signal_engine;
    create temp table top_before as select * from reader_top;`);
  assert.deepEqual((await db.query('select city_key from signal_before order by 1')).rows.map(r => r.city_key), ['oslo']);

  const capGone = await call('prune_capacity', '2,false,null,9');
  assert.equal(capGone.ok, true, JSON.stringify(capGone)); assert.equal(capGone.deleted, 9);
  assert.equal(Number((await one('select count(*) n from derived_capacity')).n), 608);
  assert.equal(Number((await one(`select count(*) n from derived_capacity where city_key='paris'`)).n), 2);
  for (const [now, before] of [['reader_newest', 'newest_before'], ['reader_signal_engine', 'signal_before'],
                               ['reader_top', 'top_before']]) {
    assert.equal(Number((await one(`select count(*) n from (select * from ${now} except all select * from ${before}) x`)).n), 0, now);
    assert.equal(Number((await one(`select count(*) n from (select * from ${before} except all select * from ${now}) x`)).n), 0, now);
  }
  // Nothing older than the keep is left to offer; the young superseded rows wait.
  assert.equal((await call('prune_capacity', '2,true')).would_delete, 0);
  assert.equal(Number((await one('select count(*) n from v_prunable_capacity')).n), 96);

  // Service role only; the job is on the watchdog.
  const g = (await db.query(`select grantee from information_schema.role_table_grants
    where table_name='v_prunable_capacity' and privilege_type='SELECT'`)).rows.map(r => r.grantee);
  assert.ok(g.includes('service_role') && !g.includes('anon') && !g.includes('authenticated'));
  for (const fn of ['prune_books', 'prune_capacity']) {
    for (const role of ['anon', 'authenticated']) {
      assert.equal((await one(`select has_function_privilege('${role}', 'public.${fn}(integer,boolean,timestamptz,bigint)', 'execute') p`)).p, false, `${role} ${fn}`);
    }
    assert.equal((await one(`select has_function_privilege('service_role', 'public.${fn}(integer,boolean,timestamptz,bigint)', 'execute') p`)).p, true, fn);
  }
  assert.deepEqual(await one(`select job, cadence_minutes from job_sla where job='archive_capacity'`),
                   { job: 'archive_capacity', cadence_minutes: 1440 });
  console.log('short-windows: ok');
})().catch(e => { console.error(e); process.exit(1); });
