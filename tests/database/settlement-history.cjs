// SETTLEMENT HISTORY TO THE ARCHIVE (sql/ad4_settlement_history.sql, 20 Dec).
//
// Old venue verdicts leave resolution_verdicts only through the archive, only
// after their capture time is counted in resolution_verdict_tallies, and the
// two resolution views and v_proven_conditions give exactly the answers the
// whole ledger gives: checked against the views as 20260924030000 and
// 20261025195719 wrote them, over a shadow copy of every verdict ever
// inserted, EXCEPT ALL both ways, before the prune, after it, after a
// restore offers the pruned verdicts back, and after a new verdict arrives
// for a tallied triple. The stored copy mv_venue_band_resolution keeps the
// bands its reader reads, and its dependent views are re-pointed whole.
const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');
const id = n => `00000000-0000-0000-0000-${String(n).padStart(12, '0')}`;

(async () => {
  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
    begin
      if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
      raise exception 'Append-only record; write a linked correction instead';
    end $$;
    create table public.markets(market_id uuid primary key, city_key text, resolution_date date);
    create table public.bands(band_id uuid primary key, market_id uuid, condition_id text,
      token_yes text, token_no text);
    create table public.paper_resolution_evidence (proof_id text primary key, condition_id text not null,
      token_yes text not null, token_no text not null,
      winning_token text not null check (winning_token in (token_yes, token_no)),
      captured_at timestamptz not null default clock_timestamp(),
      gamma jsonb not null, clob jsonb not null, source_urls jsonb not null);
    create table public.proprietary_data_manifests(dataset text);
    create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
    create table public.ingest_log(job text,status text,detail jsonb);
    create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
      as $$ insert into public.ingest_log values(j,s,d) $$;
    grant select on public.markets, public.bands to anon, authenticated, service_role;`);

  // Without the ledger (a fresh install from sql/ alone) the file installs
  // and the prune refuses rather than fail.
  const sql = read('sql/ad4_settlement_history.sql');
  assert.equal(read('supabase/migrations/20261220100000_settlement_history.sql'), sql);
  await db.exec(sql);
  const one = async (q, p) => (await db.query(q, p)).rows[0];
  const prune = async args => (await one(`select public.prune_resolution_verdicts(${args}) r`)).r;
  const missing = await prune('7,true');
  assert.equal(missing.ok, false); assert.match(missing.error, /not installed/);

  const kept = read('supabase/migrations/20260924030000_the_verdicts_are_kept.sql');
  const scoped = read('supabase/migrations/20261025195719_scoped_market_resolution.sql');
  await db.exec(kept);
  await db.exec(scoped);

  // THE ANSWERS AS THEY WERE: the two views as their migrations wrote them,
  // over full_ledger, a copy of every verdict ever inserted that nothing
  // prunes.
  await db.exec(`create table public.full_ledger (like public.resolution_verdicts);`);
  const bandOld = kept.slice(kept.indexOf('create or replace view public.v_venue_band_resolution'))
    .replace('v_venue_band_resolution', 'old_band_resolution')
    .replaceAll('public.resolution_verdicts', 'public.full_ledger');
  const marketOld = scoped.slice(scoped.indexOf('create or replace view public.v_venue_market_resolution'))
    .replace('v_venue_market_resolution', 'old_market_resolution')
    .replaceAll('public.resolution_verdicts', 'public.full_ledger');
  await db.exec(bandOld); await db.exec(marketOld);
  // The browser's grant on the two views (20260913100000), which create or
  // replace keeps.
  await db.exec(`grant select on public.v_venue_band_resolution, public.v_venue_market_resolution
    to anon, authenticated, service_role`);

  // THE STORED COPY, as sql/ad4_68 made it, with a reader that runs as its
  // caller and a view over that reader.
  await db.exec(`create materialized view mv_venue_band_resolution as select * from v_venue_band_resolution;
    create unique index mv_vbr_band on mv_venue_band_resolution (band_id);
    grant select on mv_venue_band_resolution to anon, authenticated, service_role;
    create view public.ladder_reader with (security_invoker=true) as
      select m.market_id, m.resolution_date, b.band_id, vb.settled_yes, vb.resolution_state
        from public.markets m join public.bands b on b.market_id=m.market_id
        left join mv_venue_band_resolution vb on vb.band_id=b.band_id
       where m.resolution_date >= current_date-45;
    comment on view public.ladder_reader is 'the reader';
    grant select on public.ladder_reader to anon;
    create view public.ladder_wrapper as select market_id, count(*) n from public.ladder_reader group by market_id;`);

  await db.exec(sql); await db.exec(sql);   // every migration runs, every time

  // Markets: 1-4 are old (90 days), 5 is inside the ladder's window (10 days).
  for (const [n, age] of [[1, 90], [2, 90], [3, 90], [4, 90], [5, 10], [6, 90]])
    await db.query(`insert into markets values($1,'city-'||$2::text,current_date-$2::int)`, [id(n), age]);
  for (let n = 1; n <= 6; n++)
    for (const side of [0, 1])
      await db.query('insert into bands values($1,$2,$3,$4,$5)',
        [id(n * 10 + side), id(n), `c${n}${side}`, `y${n}${side}`, `n${n}${side}`]);
  // Market 6's YES band shares its triple with a second band (a duplicate
  // listing): the ledger's rows match both, and so must a tally's.
  await db.query('insert into bands values($1,$2,$3,$4,$5)', [id(99), id(6), 'c60', 'y60', 'n60']);

  const verdict = async (c, y, no, winner, ageDays, recordedDaysAgo = ageDays, src = 'evidence') => {
    const t = await one(`select now()-make_interval(days=>$1::int) c, now()-make_interval(days=>$2::int) r`,
                        [ageDays, recordedDaysAgo]);
    const row = [c, y, no, winner, t.c, t.r, src];
    const q = `values($1,$2,$3,$4,$5,$7,$6)`;
    await db.query(`insert into public.resolution_verdicts(condition_id,token_yes,token_no,winning_token,captured_at,source,recorded_at) ${q}`, row);
    await db.query(`insert into public.full_ledger(condition_id,token_yes,token_no,winning_token,captured_at,source,recorded_at) ${q}`, row);
  };
  const ofBand = async (n, side, winner, ageDays, recorded) =>
    verdict(`c${n}${side}`, `y${n}${side}`, `n${n}${side}`, winner, ageDays, recorded);
  // 1: confirmed, NO side wins; YES band captured twice (repeats are not disputes)
  await ofBand(1, 0, 'n10', 80); await ofBand(1, 0, 'n10', 70); await ofBand(1, 1, 'y11', 80);
  // 2: one band disputed across two capture times
  await ofBand(2, 0, 'y20', 80); await ofBand(2, 0, 'n20', 60); await ofBand(2, 1, 'n21', 80);
  // 3: partial; only one band has a verdict
  await ofBand(3, 0, 'y30', 80);
  // 4: a verdict whose proof is still held (a settlement cites it)
  await ofBand(4, 0, 'n40', 80); await ofBand(4, 1, 'y41', 80);
  await db.query(`insert into public.paper_resolution_evidence values('held','c41','y41','n41','y41',
    (select captured_at from resolution_verdicts where condition_id='c41'),'{}','{}','[]')`);
  // 5: recent, inside the keep
  await ofBand(5, 0, 'n50', 3); await ofBand(5, 1, 'y51', 3);
  // 6: the shared triple
  await ofBand(6, 0, 'y60', 80); await ofBand(6, 1, 'n61', 80);
  // a verdict no band carries (another venue market)
  await verdict('cx', 'yx', 'nx', 'yx', 80);
  // the newest verdict overall
  await ofBand(5, 0, 'n50', 0, 0);
  // the evidence trigger's copy of p_held is in the ledger already; the
  // shadow ledger needs nothing more.
  const ledger = async () => Number((await one('select count(*) n from resolution_verdicts')).n);

  const same = async label => {
    for (const [now, was] of [['v_venue_band_resolution', 'old_band_resolution'],
                              ['v_venue_market_resolution', 'old_market_resolution']]) {
      for (const [a, b] of [[now, was], [was, now]]) {
        const d = await one(`select count(*) n from (select * from ${a} except all select * from ${b}) x`);
        assert.equal(Number(d.n), 0, `${label}: ${a} has rows ${b} has not`);
      }
    }
    const p = await one(`select count(*) n from (
      (select condition_id from v_proven_conditions except select distinct condition_id from full_ledger)
      union all
      (select distinct condition_id from full_ledger except select condition_id from v_proven_conditions)) x`);
    assert.equal(Number(p.n), 0, `${label}: v_proven_conditions differs`);
  };
  await same('before any prune');
  const bands0 = (await db.query('select * from v_venue_band_resolution order by band_id')).rows;
  assert.ok(bands0.length >= 11);

  // The floor, an explicit dry run and the archive's count are required.
  assert.equal((await prune('6,true')).ok, false);
  assert.equal((await prune('7,null')).ok, false);
  assert.equal((await prune('7,false')).ok, false);
  // The append-only guard still refuses a plain delete.
  await assert.rejects(db.query(`delete from resolution_verdicts where condition_id='c10'`));

  // At 14 days: markets 1, 2, 3, 6 and c40 are offered; c41 (its proof is
  // held), cx (no band), market 5 (recent) and the newest are not.
  const offered = async days => (await db.query(`select condition_id c from v_prunable_resolution_verdicts
    where captured_at < now()-make_interval(days=>$1::int) order by 1`, [days])).rows.map(r => r.c);
  assert.deepEqual(await offered(14), ['c10', 'c10', 'c11', 'c20', 'c20', 'c21', 'c30', 'c40', 'c60', 'c61']);
  const cols = async rel => (await db.query(`select column_name from information_schema.columns
    where table_schema='public' and table_name=$1 order by column_name`, [rel])).rows.map(r => r.column_name);
  assert.deepEqual((await cols('v_prunable_resolution_verdicts')).filter(c => c !== 'verdict_key'),
                   await cols('resolution_verdicts'));
  const dry = await prune('14,true');
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, 10); assert.equal(dry.triples, 8);
  // A later cutoff cannot widen the delete: p_before is clamped to the floor.
  assert.equal((await prune(`14,true,now()`)).would_delete, 10);
  assert.equal((await prune('14,false,null,9')).ok, false);
  assert.equal(await ledger(), 15);
  // A manifest that hashed this dataset stops the prune.
  await db.exec(`insert into proprietary_data_manifests values('verdicts')`);
  assert.equal((await prune('14,true')).ok, false);
  await db.exec(`delete from proprietary_data_manifests`);

  const done = await prune('14,false,null,10');
  assert.equal(done.ok, true, JSON.stringify(done)); assert.equal(done.deleted, 10);
  assert.equal(await ledger(), 5);
  assert.equal(Number((await one('select sum(cardinality(captured_ats)) n from resolution_verdict_tallies')).n), 10);
  // The shared triple has one tally row, on the lower band, and both bands
  // keep their verdict.
  assert.equal((await one(`select band_id from resolution_verdict_tallies where condition_id='c60'`)).band_id, id(60));
  await same('after the prune');
  const s99 = await one(`select settled_yes, resolution_state, evidence_count from v_venue_band_resolution where band_id=$1`, [id(99)]);
  assert.deepEqual([s99.settled_yes, s99.resolution_state, s99.evidence_count], [true, 'confirmed', 1]);
  const d2 = await one(`select resolution_state, evidence_count from v_venue_band_resolution where band_id=$1`, [id(20)]);
  assert.deepEqual([d2.resolution_state, d2.evidence_count], ['disputed', 2]);
  // The exemption was transaction-local: the guard refuses again.
  await assert.rejects(db.query(`delete from resolution_verdicts where condition_id='c50'`));

  // THE NIGHTLY RESTORE offers every archived verdict back: the ones a tally
  // counts are dropped, so nothing is counted twice.
  await db.exec(`insert into public.resolution_verdicts(condition_id,token_yes,token_no,winning_token,captured_at,source)
    select condition_id,token_yes,token_no,winning_token,captured_at,'archive:x' from full_ledger
    on conflict do nothing`);
  assert.equal(await ledger(), 5);
  await same('after a restore offers them back');

  // A NEW verdict for a tallied triple (the venue re-captured it): kept in the
  // ledger, and the band's answer counts both.
  await ofBand(2, 1, 'y21', 20, 20);
  await same('after a new verdict on a tallied band');
  assert.equal((await one(`select resolution_state from v_venue_band_resolution where band_id=$1`, [id(21)])).resolution_state, 'disputed');
  // And a second prune merges it into the same tally row.
  const again = await prune('14,false,null,1');
  assert.equal(again.ok, true, JSON.stringify(again));
  assert.equal(Number((await one(`select cardinality(captured_ats) n from resolution_verdict_tallies where condition_id='c21' and settled_yes`)).n), 1);
  assert.equal(Number((await one(`select count(*) n from resolution_verdict_tallies where condition_id='c21'`)).n), 2);
  await same('after a second prune');

  // A row captured long ago but recorded since yesterday's UTC midnight may
  // not be in the mirror yet: the prune refuses and deletes nothing.
  await verdict('c30', 'y30', 'n30', 'y30', 40, 0);
  const unmirrored = await prune('14,true');
  assert.equal(unmirrored.ok, false); assert.match(unmirrored.error, /mirror/);
  assert.equal((await prune('14,false,null,1')).ok, false);
  await same('with an unmirrored verdict held');

  // The browser reads the tallies' verdict columns through the views.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    assert.ok((await db.query('select * from v_venue_band_resolution')).rows.length >= 11);
    assert.ok((await db.query('select * from v_venue_market_resolution')).rows.length === 6);
    await assert.rejects(db.query('select tallied_at from resolution_verdict_tallies'));
    await assert.rejects(db.query('select * from v_prunable_resolution_verdicts'));
    await assert.rejects(db.query('select * from v_proven_conditions'));
    await assert.rejects(db.query('select prune_resolution_verdicts(14,true)'));
    await assert.rejects(db.query(`insert into resolution_verdict_tallies values('c','${id(10)}',true,'{2026-01-01}')`));
    await db.exec('reset role');
  }

  // THE STORED COPY: rebuilt bounded at the next refresh-equivalent, its
  // reader re-pointed with its options, comment and grants, and the old copy
  // gone.
  assert.equal((await one(`select count(*) n from pg_matviews where matviewname like 'mv_venue_band_resolution%'`)).n, 1);
  const mvdef = (await one(`select definition d from pg_matviews where matviewname='mv_venue_band_resolution'`)).d;
  assert.match(mvdef, /resolution_date >= \(CURRENT_DATE - 50\)/);
  assert.ok((await one(`select 1 x from pg_indexes where indexname='mv_vbr_band'`)));
  await db.exec('refresh materialized view concurrently mv_venue_band_resolution');
  const inCopy = (await db.query('select band_id from mv_venue_band_resolution order by band_id')).rows.map(r => r.band_id);
  assert.deepEqual(inCopy, [id(50), id(51)]);
  const opts = (await one(`select reloptions o from pg_class where relname='ladder_reader'`)).o;
  assert.deepEqual(opts, ['security_invoker=true']);
  assert.equal((await one(`select obj_description('public.ladder_reader'::regclass) c`)).c, 'the reader');
  assert.match((await one(`select pg_get_viewdef('public.ladder_reader'::regclass) d`)).d, /mv_venue_band_resolution vb/);
  // The reader reads the same rows from the bounded copy as from the live view.
  const viaCopy = (await db.query('select band_id, settled_yes, resolution_state from ladder_reader order by band_id')).rows;
  const viaLive = (await db.query(`select b.band_id, vb.settled_yes, vb.resolution_state
    from markets m join bands b on b.market_id=m.market_id left join v_venue_band_resolution vb on vb.band_id=b.band_id
    where m.resolution_date >= current_date-45 order by b.band_id`)).rows;
  assert.deepEqual(viaCopy, viaLive);
  assert.equal((await db.query('select * from ladder_wrapper')).rows.length, 1);
  await db.exec('set role anon');
  assert.equal((await db.query('select * from ladder_reader')).rows.length, 2);
  assert.equal((await db.query('select * from mv_venue_band_resolution')).rows.length, 2);
  await db.exec('reset role');
  // A re-run leaves the bounded copy as it is.
  await db.exec(sql);
  assert.match((await one(`select definition d from pg_matviews where matviewname='mv_venue_band_resolution'`)).d,
               /CURRENT_DATE - 50/);

  assert.equal((await one(`select public.request_reclaim('resolution_verdicts') r`)).r.ok, true);
  assert.equal((await one(`select public.request_reclaim('s10_shadow_checkpoints') r`)).r.ok, true);
  await assert.rejects(db.query(`select public.request_reclaim('resolution_verdict_tallies')`));
  assert.equal((await one(`select cadence_minutes c from job_sla where job='archive_verdicts'`)).c, 1440);

  // THE TALLIES WITHOUT THEIR SECOND COPY OF THE CONDITION
  // (sql/ad4_shrink_without_removing.sql, 25 Dec): the same answers, the same
  // prune, the same refusals and the same reads for the browser.
  const shrink = read('sql/ad4_shrink_without_removing.sql');
  assert.equal(read('supabase/migrations/20261231080000_shrink_without_removing.sql'), shrink);
  const tallies = 'select band_id, settled_yes, captured_ats from resolution_verdict_tallies order by 1,2';
  const kept0 = (await db.query(tallies)).rows;
  // a tally whose condition is not its band's stops it whole
  await db.exec(`update resolution_verdict_tallies set condition_id='wrong' where band_id='${id(60)}'`);
  await assert.rejects(db.exec(shrink), /not its band/);
  await db.exec('rollback').catch(() => {});
  await db.exec(`update resolution_verdict_tallies set condition_id='c60' where band_id='${id(60)}'`);
  await db.exec(`create index idx_bands_token on public.bands using btree (token_yes)`);
  await same('before the column goes');
  await db.exec(shrink); await db.exec(shrink);
  assert.deepEqual((await db.query(tallies)).rows, kept0);
  assert.equal(Number((await one(`select count(*) n from information_schema.columns
    where table_name='resolution_verdict_tallies' and column_name='condition_id'`)).n), 0);
  assert.match((await one(`select indexdef d from pg_indexes where indexname='idx_bands_token'`)).d, /USING hash \(token_yes\)/);
  assert.equal((await db.query(`select 1 from bands where token_yes in ('y10','y20')`)).rows.length, 2);
  await same('without the column');
  await db.exec(`insert into resolution_verdicts select * from full_ledger on conflict do nothing`);
  await same('a restore offers them back without the column');
  await ofBand(3, 0, 'y30', 25, 25); await ofBand(1, 1, 'n11', 26, 26); await ofBand(6, 0, 'y60', 27, 27);
  await same('new verdicts without the column');
  assert.match((await prune('14,true')).error, /mirror/);   // the verdict held above
  await db.exec(`set session_replication_role=replica;
    update resolution_verdicts set recorded_at=captured_at where condition_id='c30';
    set session_replication_role=origin`);
  const due = Number((await prune('14,true')).would_delete);
  assert.ok(due >= 4);
  const last = await prune(`14,false,null,${due}`);
  assert.equal(last.ok, true, JSON.stringify(last)); assert.equal(Number(last.deleted), due);
  await same('a prune without the column');
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    assert.ok((await db.query('select * from v_venue_band_resolution')).rows.length >= 11);
    assert.equal((await db.query('select * from v_venue_market_resolution')).rows.length, 6);
    await assert.rejects(db.query('select tallied_at from resolution_verdict_tallies'));
    await assert.rejects(db.query('select * from v_proven_conditions'));
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  assert.ok((await db.query('select * from v_proven_conditions')).rows.length > 0);
  await db.exec('reset role');
  console.log('settlement-history: ok');
})().catch(e => { console.error(e); process.exit(1); });
