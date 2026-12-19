const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');
// One statement of a migration, as it stands there: the views these rules read.
const statement = (file, head) => {
  const text = read(`supabase/migrations/${file}`);
  const at = text.indexOf(head);
  assert.ok(at >= 0, `${head} is in ${file}`);
  return text.slice(at, text.indexOf(';\n', at) + 1);
};

// Order books and edges leave through the archive once older than the keep,
// unless a reader still needs them: a cited book, a market's first book, a
// live band's newest book, a ladder not archived yet; an unfrozen mark, a
// newer pricing's absence on a live or unbanked band. Every row is either
// offered to the archive or copied by the mirror, never both, never neither
// (sql/ad4_books_prices_edges_history.sql, 21 Dec).
(async () => {
  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema arbdesk_private;
    create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
    begin
      if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
      raise exception 'Append-only record; write a linked correction instead';
    end $$;
    create table public.proprietary_data_manifests(dataset text);
    create table public.cities(city_key text primary key, timezone text);
    create table public.markets(market_id text primary key, city_key text, resolution_date date);
    create table public.bands(band_id uuid primary key, market_id text references public.markets);
    create table public.book_snapshots(snapshot_id bigserial primary key, band_id uuid references public.bands,
      observed_at timestamptz not null, market_state text, best_bid numeric, best_ask numeric,
      no_best_bid numeric, no_best_ask numeric, raw_book jsonb, no_book jsonb, ladder_archived_at timestamptz);
    create table public.edges(edge_id bigserial primary key, band_id uuid references public.bands, side text,
      computed_at timestamptz not null, market_price numeric,
      book_snapshot_id bigint references public.book_snapshots(snapshot_id));
    create table public.signals(signal_id bigserial primary key,
      book_snapshot_id bigint references public.book_snapshots(snapshot_id));
    create table public.fact_band_outcome(band_id uuid primary key);
    create trigger immutable before update or delete on public.book_snapshots
      for each row execute function arbdesk_private.immutable_record();
    create trigger immutable before update or delete on public.edges
      for each row execute function arbdesk_private.immutable_record();`);

  // Without the views it reads (a fresh install from sql/ alone) the file
  // installs and both prunes refuse rather than fail.
  const sql = read('sql/ad4_books_prices_edges_history.sql');
  assert.equal(read('supabase/migrations/20261221100000_books_prices_edges_history.sql'), sql);
  await db.exec(sql);
  const one = async q => (await db.query(q)).rows[0];
  const call = async (fn, args) => (await one(`select public.${fn}(${args}) r`)).r;
  for (const fn of ['prune_edges', 'prune_books']) {
    const missing = await call(fn, '3,true');
    assert.equal(missing.ok, false); assert.match(missing.error, /not installed/);
  }

  await db.exec(read('supabase/migrations/20260929220000_the_edges_keep_the_prices_the_record_reads.sql')
    .match(/create table if not exists public\.derived_edge_marks \([\s\S]*?\);/)[0]);
  await db.exec(statement('20260929220000_the_edges_keep_the_prices_the_record_reads.sql',
    'create or replace view public.v_edge_marks_live as'));
  await db.exec(statement('20261007190000_a_decided_bands_last_ladder_goes_to_the_repo.sql',
    'create or replace view public.v_unarchived_ladders as'));
  await db.exec(sql); await db.exec(sql);

  const B = n => `00000000-0000-0000-0000-00000000000${n}`;
  await db.exec(`insert into cities values ('london','UTC');
    insert into markets values ('old','london',current_date-10),('live','london',current_date);
    insert into bands values ('${B(1)}','old'),('${B(2)}','old'),('${B(3)}','live'),('${B(4)}','old');`);
  const book = async (band, hours, extra = {}) => (await one(`insert into book_snapshots
      (band_id, observed_at, market_state, raw_book, ladder_archived_at)
      values ('${band}', now()-make_interval(hours=>${hours}), ${extra.state ? `'${extra.state}'` : 'null'},
              ${extra.raw ? `'{"bids":[]}'` : 'null'}, ${extra.stamped ? 'now()' : 'null'})
      returning snapshot_id`)).snapshot_id;
  const edge = async (band, side, hours, snap = null) => (await one(`insert into edges
      (band_id, side, computed_at, market_price, book_snapshot_id)
      values ('${band}', '${side}', now()-make_interval(hours=>${hours}), 0.4, ${snap})
      returning edge_id`)).edge_id;

  // --- books ------------------------------------------------------------
  const first = await book(B(1), 300);              // the old market's first book
  const plain = await book(B(1), 290);
  const cited = await book(B(1), 280);
  const signalled = await book(B(2), 270);
  const ladder = await book(B(2), 260, { state: 'DEAD_WINNER', raw: true });   // its band's last, not archived
  const lastOld = await book(B(1), 250);            // newest of a band whose market is ten days past
  const liveFirst = await book(B(3), 120);
  const livePlain = await book(B(3), 110);
  const liveNewest = await book(B(3), 100);         // capture stopped: still the live band's newest
  const fresh = await book(B(1), 10);                // inside the keep
  await db.query(`insert into signals(book_snapshot_id) values (${signalled})`);

  // --- edges ------------------------------------------------------------
  const superseded = await edge(B(1), 'YES', 280, cited);
  const bankedYes = await edge(B(1), 'YES', 260);   // banked band, newest YES
  const bankedNo = await edge(B(1), 'NO', 260);
  const unbanked = await edge(B(2), 'YES', 260);    // the databank has not banked it yet
  const unbankedOld = await edge(B(2), 'YES', 270);
  const liveOld = await edge(B(3), 'YES', 110);
  const liveNewestEdge = await edge(B(3), 'YES', 100);
  const markOnly = await edge(B(4), 'YES', 300);    // its marks are not frozen
  await db.query(`insert into fact_band_outcome values ('${B(1)}'),('${B(4)}'),('${B(3)}')`);
  // The old banked band's marks are frozen; band 4's are not.
  await db.query(`insert into derived_edge_marks(band_id, mark, cutoff_at, computed_at, market_price, edge_id)
    select band_id, mark, cutoff_at, computed_at, market_price, edge_id from v_edge_marks_live
     where band_id in ('${B(1)}','${B(2)}')`);

  const ids = async q => (await db.query(q)).rows.map(r => Number(Object.values(r)[0])).sort((a, b) => a - b);
  const sorted = a => a.map(Number).sort((x, y) => x - y);

  // Which edges the archive may take: older pricings, and the newest pricing
  // of a banked band two days past its date - never a band the databank has
  // not banked, never a live band's newest, never an unfrozen mark.
  assert.deepEqual(await ids(`select edge_id from v_prunable_edges`),
                   sorted([superseded, bankedYes, bankedNo, unbankedOld, liveOld]));
  // The mirror copies exactly the rest.
  assert.deepEqual(await ids(`select edge_id from v_mirror_edge_latest`),
                   sorted([unbanked, liveNewestEdge, markOnly]));

  // Books: the cited book, the signalled one, each market's first, the live
  // band's newest and a ladder not archived yet stay (the view takes no age:
  // the caller cuts, so the book inside the keep is offered here but not
  // tonight).
  assert.deepEqual(await ids(`select snapshot_id from v_prunable_books`),
                   sorted([plain, lastOld, livePlain, fresh]));
  assert.deepEqual(await ids(`select snapshot_id from v_mirror_book_kept`),
                   sorted([first, cited, signalled, ladder, liveFirst, liveNewest]));
  const total = Number((await one('select count(*) n from book_snapshots')).n);
  assert.equal(total, 10);

  // The guards.
  for (const [fn, floor] of [['prune_edges', 2], ['prune_books', 3]]) {
    assert.equal((await call(fn, `${floor - 1},true`)).ok, false, `${fn}: the floor`);
    assert.match((await call(fn, `${floor},null`)).error, /explicit/);
    assert.match((await call(fn, `${floor},false`)).error, /p_expected_rows/);
    assert.match((await call(fn, `${floor},false,null,999`)).error, /mismatch/);
  }
  await db.query(`insert into proprietary_data_manifests values ('edges'),('book_snapshots')`);
  assert.match((await call('prune_edges', '2,true')).error, /signed/);
  assert.match((await call('prune_books', '3,true')).error, /signed/);
  await db.query(`delete from proprietary_data_manifests`);
  // The append-only guard still refuses a plain delete.
  await assert.rejects(db.query(`delete from edges where edge_id=${superseded}`));
  await assert.rejects(db.query(`delete from book_snapshots where snapshot_id=${plain}`));

  // A cutoff later than the keep is clamped to it.
  const dry = await call('prune_edges', `2,true,now()+interval '1 day'`);
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, 5);

  // Edges first (a book an edge cites is held until the edge goes).
  const edgesGone = await call('prune_edges', '2,false,null,5');
  assert.equal(edgesGone.ok, true, JSON.stringify(edgesGone)); assert.equal(edgesGone.deleted, 5);
  assert.deepEqual(await ids('select edge_id from edges'), sorted([unbanked, liveNewestEdge, markOnly]));
  // The frozen marks the record reads are untouched.
  assert.equal(Number((await one(`select count(*) n from derived_edge_marks`)).n), 4);

  // Now the cited book is free; the ladder waits for its archive stamp.
  assert.deepEqual(await ids(`select snapshot_id from v_prunable_books where observed_at < now()-interval '3 days'`),
                   sorted([plain, cited, lastOld, livePlain]));
  const booksDry = await call('prune_books', '3,true');
  assert.equal(booksDry.would_delete, 4);
  const booksGone = await call('prune_books', '3,false,null,4');
  assert.equal(booksGone.ok, true, JSON.stringify(booksGone)); assert.equal(booksGone.deleted, 4);
  // Every market still has its first book: has_book and the backtest window's
  // first instant answer as before.
  assert.deepEqual(await ids('select snapshot_id from book_snapshots'),
                   sorted([first, signalled, ladder, liveFirst, liveNewest, fresh]));
  // Once the band's ladder is archived (stamped), it goes too.
  await db.exec(`alter table book_snapshots disable trigger immutable;
    update book_snapshots set ladder_archived_at=now(), raw_book=null where snapshot_id=${ladder};
    alter table book_snapshots enable trigger immutable;`);
  assert.deepEqual(await ids(`select snapshot_id from v_prunable_books where observed_at < now()-interval '3 days'`),
                   [Number(ladder)]);

  // Grants: service role only.
  for (const v of ['v_prunable_edges', 'v_prunable_books', 'v_mirror_edge_latest', 'v_mirror_book_kept']) {
    const g = (await db.query(`select grantee from information_schema.role_table_grants
      where table_name=$1 and privilege_type='SELECT'`, [v])).rows.map(r => r.grantee);
    assert.ok(g.includes('service_role') && !g.includes('anon') && !g.includes('authenticated'), v);
  }
  console.log('books-prices-edges-history: ok');
})().catch(e => { console.error(e); process.exit(1); });
