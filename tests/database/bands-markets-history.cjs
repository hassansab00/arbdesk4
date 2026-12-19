const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// Old markets' rules text leaves through the verified archive
// (sql/ad4_bands_markets_history.sql, 25 Dec): only a closed market whose
// city-day's newest weather evidence is verified, whose temperature calls are
// all scored and whose original-side calls each have a rule receipt by their
// freeze, all as of today's UTC midnight; the row stays and
// market_rules_archived keeps the text's sha256 and length. The prune has the
// 30-day floor, an explicit dry run, the archive's exact count, no signed
// manifest, and a count check. record_missing_market_rules refuses a market
// whose text is in the archive and is otherwise unchanged. Exact duplicate
// indexes on the three tables go; nothing else does.
const SQL = read('sql/ad4_bands_markets_history.sql');
assert.equal(read('supabase/migrations/20261225100000_bands_markets_history.sql'), SQL,
  'migration and reinstall are the same SQL');
const RECEIPTS = read('supabase/migrations/20261030170827_initial_market_rule_receipts.sql');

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
  create table public.ingest_log(job text,status text,n int,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,n,d) $$;
  ${GUARD}
  create table public.markets(market_id uuid primary key,city_key text,resolution_date date,closed boolean,
    event_slug text,rules_text text,rules_fetched_at timestamptz,rules_changed_at timestamptz,
    winning_band_id uuid);
  create table public.bands(band_id uuid primary key,market_id uuid,band_label text,
    token_yes text,token_no text unique,condition_id text);
  create table public.fact_band_outcome(band_id uuid primary key,for_date date,city_key text,model_prob numeric);`;

const uuid = n => `00000000-0000-0000-0000-${String(n).padStart(12, '0')}`;
const band = n => `10000000-0000-0000-0000-${String(n).padStart(12, '0')}`;

(async () => {
  // A fresh install from sql/ alone: no weather_resolution_evidence, so no
  // view. It installs, twice, and the prune refuses rather than fail.
  {
    const db = new PGlite();
    await db.exec(BASE);
    await db.exec(SQL); await db.exec(SQL);
    assert.equal((await db.query(`select to_regclass('public.v_prunable_market_rules') v`)).rows[0].v, null);
    const r = (await db.query(`select public.prune_market_rules(30,true) r`)).rows[0].r;
    assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    await db.close();
  }

  const db = new PGlite();
  const rows = async (q, p) => (await db.query(q, p)).rows;
  const one = async (q, p) => (await rows(q, p))[0];
  const prune = async args => (await one(`select public.prune_market_rules(${args}) r`)).r;
  await db.exec(BASE);
  await db.exec(`create table public.data_freshness_spec(table_name text primary key,ts_column text,
      fresh_hours numeric,layer text,plain_english text);`);
  await db.exec(RECEIPTS);
  await db.exec(`create table public.weather_resolution_evidence(evidence_id text primary key,city_key text,
      for_date date,record_status text,captured_at timestamptz);
    create table public.temperature_calls(call_id uuid primary key,market_id uuid,frozen_at timestamptz);
    create table public.temperature_scores(call_id uuid primary key,scored_at timestamptz);
    create table public.day_max_day_ahead_calls(call_id uuid primary key,frozen_at timestamptz,record jsonb);
    create table public.prediction_checkpoints(checkpoint_id uuid primary key,top_band_id text,frozen_at timestamptz);`);

  // Indexes as production might hold them, made before the install reads the
  // catalog: two identical, one identical to a constraint's, one with another
  // predicate, one on another column order.
  await db.exec(`create index bands_market on public.bands(market_id);
    create index bands_market_again on public.bands(market_id);
    create index bands_market_partial on public.bands(market_id) where token_yes is not null;
    create unique index bands_token_no_again on public.bands(token_no);
    create index bands_two on public.bands(market_id,band_label);
    create index bands_two_swapped on public.bands(band_label,market_id);
    create index fact_band_city on public.fact_band_outcome(city_key,for_date desc);
    create index fact_band_city_copy on public.fact_band_outcome(city_key,for_date desc);
    create index fact_band_city_asc on public.fact_band_outcome(city_key,for_date);`);

  // Markets, each named for what it tests. old = 40 days ago, recent = 20.
  const M = {
    ok: 1, superseded: 2, unscored: 3, scored: 4, dayMaxNoReceipt: 5, dayMaxReceipt: 6,
    checkpointNoReceipt: 7, recent: 8, verifiedToday: 9, open: 10, noEvidence: 11, dayMaxLateReceipt: 12,
    scoredToday: 13, noText: 14,
  };
  const old = 'current_date-40', recent = 'current_date-20';
  const yesterday = `date_trunc('day',now())-interval '12 hours'`;
  for (const [name, n] of Object.entries(M)) {
    const date = name === 'recent' ? recent : old;
    const closed = name === 'open' ? 'false' : 'true';
    const text = name === 'noText' ? 'null' : `'Rules of market ${n}: the highest temperature at the station, résumé ${'x'.repeat(n)}'`;
    await db.exec(`insert into public.markets values('${uuid(n)}','city${n}',${date},${closed},'slug-${n}',
      ${text},now()-interval '50 days',null,null);
      insert into public.bands values('${band(n)}','${uuid(n)}','20C','yes${n}','no${n}','c${n}');`);
    if (name !== 'noEvidence') {
      await db.exec(`insert into public.weather_resolution_evidence values('e${n}','city${n}',${date},'verified',
        ${name === 'verifiedToday' ? 'now()' : yesterday});`);
    }
  }
  await db.exec(`
    insert into public.weather_resolution_evidence values('e2b','city2',${old},'superseded',${yesterday}+interval '1 hour');
    insert into public.temperature_calls values('${uuid(103)}','${uuid(M.unscored)}',now()-interval '41 days'),
      ('${uuid(104)}','${uuid(M.scored)}',now()-interval '41 days'),('${uuid(113)}','${uuid(M.scoredToday)}',now()-interval '41 days');
    insert into public.temperature_scores values('${uuid(104)}',${yesterday}),('${uuid(113)}',now());
    insert into public.day_max_day_ahead_calls values
      ('${uuid(105)}',now()-interval '41 days',jsonb_build_object('top_band_id','${band(M.dayMaxNoReceipt)}')),
      ('${uuid(106)}',now()-interval '41 days',jsonb_build_object('top_band_id','${band(M.dayMaxReceipt)}',
        'frozen_at',now()-interval '41 days')),
      ('${uuid(112)}',now()-interval '41 days',jsonb_build_object('top_band_id','${band(M.dayMaxLateReceipt)}'));
    insert into public.prediction_checkpoints values('${uuid(107)}','${band(M.checkpointNoReceipt)}',now()-interval '41 days');
  `);
  // Receipts are append-only; inserted directly as the recovery would.
  await db.exec(`insert into public.market_rule_receipts(market_id,event_slug,received_at,rules_text,source_url) values
    ('${uuid(M.dayMaxReceipt)}','slug-6',now()-interval '42 days','r','u'),
    ('${uuid(M.dayMaxLateReceipt)}','slug-12',now()-interval '40 days','r','u');`);

  const before = await rows(`select market_id,rules_text from public.markets order by market_id`);
  await db.exec(SQL);
  await db.exec(SQL);

  // The duplicates went, the first of each identical group stayed.
  const idx = (await rows(`select indexname from pg_indexes where tablename in ('bands','markets','fact_band_outcome')
                            order by indexname`)).map(r => r.indexname);
  assert.deepEqual(idx, ['bands_market', 'bands_market_partial', 'bands_pkey', 'bands_token_no_key', 'bands_two',
    'bands_two_swapped', 'fact_band_city', 'fact_band_city_asc', 'fact_band_outcome_pkey', 'markets_pkey'].sort());
  const logged = await rows(`select n,detail from public.ingest_log where job='identity_indexes' order by n desc`);
  assert.equal(logged.length, 2, 'logged once per install');
  assert.equal(logged[0].n, 3);
  assert.deepEqual(logged[0].detail.dropped.map(d => [d.dropped, d.identical_to]).sort(),
    [['bands_market_again', 'bands_market'], ['bands_token_no_again', 'bands_token_no_key'],
     ['fact_band_city_copy', 'fact_band_city']]);
  assert.equal(logged[1].n, 0, 'the second install finds nothing to drop');

  // What the view offers: the closed market whose readers are all done.
  const offered = (await rows(`select market_id from public.v_prunable_market_rules order by market_id`))
    .map(r => r.market_id);
  assert.deepEqual(offered, [M.ok, M.scored, M.dayMaxReceipt, M.recent].map(uuid).sort());
  const sha = await one(`select rules_sha256=encode(sha256(convert_to(rules_text,'UTF8')),'hex') same
                           from public.v_prunable_market_rules where market_id=$1`, [uuid(M.ok)]);
  assert.equal(sha.same, true);

  // The receipt reads the tables.
  const receipt = (await one(`select public.identity_tables_receipt() r`)).r;
  for (const t of ['bands', 'markets', 'fact_band_outcome']) {
    assert.ok(receipt[t].total_bytes > 0, t);
    assert.ok(Array.isArray(receipt[t].indexes), t);
  }
  assert.equal(receipt.markets_rules_text.markets, 14);
  assert.equal(receipt.markets_rules_text.with_text, 13);
  assert.equal(receipt.archivable_rules_text_30_days.markets, 3);
  assert.equal(receipt.rules_text_archived, 0);
  assert.ok((await rows(`select 1 from public.ingest_log where job='identity_tables_receipt'`)).length === 2);

  // The guards.
  for (const [args, err] of [['29,true', /at least 30/], ['30,null', /explicit/], ['30,false', /p_expected_rows/],
                             ['30,false,null,2', /count mismatch/]]) {
    const r = await prune(args);
    assert.equal(r.ok, false, args); assert.match(r.error, err, args);
  }
  await db.exec(`insert into public.proprietary_data_manifests values('market_rules')`);
  assert.match((await prune('30,true')).error, /signed/);
  await db.exec(`delete from public.proprietary_data_manifests`);
  assert.deepEqual(await rows(`select market_id,rules_text from public.markets order by market_id`), before,
    'nothing changed by a refusal');

  const dry = await prune('30,true');
  assert.equal(dry.ok, true); assert.equal(dry.would_delete, 3);
  // A cutoff later than the floor allows is held to the floor.
  assert.equal((await prune(`30,true,current_date`)).would_delete, 3);
  const done = await prune('30,false,null,3');
  assert.equal(done.ok, true, JSON.stringify(done)); assert.equal(done.deleted, 3);

  const after = await rows(`select market_id,rules_text from public.markets order by market_id`);
  const cleared = new Set([M.ok, M.scored, M.dayMaxReceipt].map(uuid));
  for (let i = 0; i < after.length; i++) {
    assert.equal(after[i].market_id, before[i].market_id);
    if (cleared.has(after[i].market_id)) assert.equal(after[i].rules_text, null, after[i].market_id);
    else assert.equal(after[i].rules_text, before[i].rules_text, after[i].market_id);
  }
  const archived = await rows(`select market_id,rules_sha256,rules_bytes from public.market_rules_archived order by market_id`);
  assert.deepEqual(archived.map(r => r.market_id), [...cleared].sort());
  for (const a of archived) {
    const was = before.find(b => b.market_id === a.market_id).rules_text;
    const h = await one(`select encode(sha256(convert_to($1::text,'UTF8')),'hex') h,
                                octet_length(convert_to($1::text,'UTF8')) n`, [was]);
    assert.equal(a.rules_sha256, h.h); assert.equal(a.rules_bytes, h.n);
  }
  // A second night: nothing left to take; the recent market waits for its keep.
  assert.equal((await prune('30,true')).would_delete, 0);
  assert.deepEqual((await rows(`select market_id from public.v_prunable_market_rules`)).map(r => r.market_id),
    [uuid(M.recent)]);

  // The record is append-only.
  await assert.rejects(db.exec(`update public.market_rules_archived set rules_bytes=1`), /Append-only/);
  await assert.rejects(db.exec(`delete from public.market_rules_archived`), /Append-only/);

  // record_missing_market_rules: an archived text is not missing rules; every
  // other case answers as 20261030170827 did.
  await assert.rejects(db.query(`select public.record_missing_market_rules($1,'slug-1','new rules')`, [uuid(M.ok)]),
    /in the archive/);
  await assert.rejects(db.query(`select public.record_missing_market_rules($1,'other','x')`, [uuid(M.noText)]), /identity/);
  await assert.rejects(db.query(`select public.record_missing_market_rules($1,'slug-14',' ')`, [uuid(M.noText)]), /absent/);
  const first = (await one(`select public.record_missing_market_rules($1,'slug-14','initial rules') x`, [uuid(M.noText)])).x;
  assert.equal(first.stored, true);
  const next = (await one(`select public.record_missing_market_rules($1,'slug-14','replacement') x`, [uuid(M.noText)])).x;
  assert.equal(next.stored, false); assert.equal(next.rules_text, 'initial rules');
  const kept = (await one(`select public.record_missing_market_rules($1,'slug-2','x') x`, [uuid(M.superseded)])).x;
  assert.equal(kept.stored, false); assert.equal(kept.rules_text, before.find(b => b.market_id === uuid(M.superseded)).rules_text);

  // A count check that rolls back: a market whose text changed between the
  // record and the update is not cleared, and nothing is.
  await db.exec(`update public.markets set resolution_date=current_date-40 where market_id='${uuid(M.recent)}';
    create function public.change_text() returns trigger language plpgsql as $$
      begin update public.markets set rules_text=rules_text||'!' where market_id=new.market_id; return new; end $$;
    create trigger change_text after insert on public.market_rules_archived for each row execute function public.change_text();`);
  await assert.rejects(db.query(`select public.prune_market_rules(30,false,null,1)`), /rollback/);
  assert.equal((await one(`select count(*)::int n from public.market_rules_archived`)).n, 3);
  assert.notEqual((await one(`select rules_text from public.markets where market_id=$1`, [uuid(M.recent)])).rules_text, null);
  await db.exec(`drop trigger change_text on public.market_rules_archived`);

  // The browser's roles reach none of it.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query(`select * from public.v_prunable_market_rules`), /permission denied/);
    await assert.rejects(db.query(`select * from public.market_rules_archived`), /permission denied/);
    await assert.rejects(db.query(`select public.prune_market_rules(30,true)`), /permission denied/);
    await assert.rejects(db.query(`select public.identity_tables_receipt()`), /permission denied/);
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  assert.equal((await prune('30,true')).would_delete, 1);
  await db.exec('reset role');

  // request_reclaim takes markets; job_sla knows the dataset.
  assert.equal((await one(`select public.request_reclaim('markets') r`)).r.ok, true);
  await assert.rejects(db.query(`select public.request_reclaim('bands')`), /not a table the archive prunes/);
  assert.equal((await one(`select cadence_minutes from public.job_sla where job='archive_market_rules'`)).cadence_minutes, 1440);

  await db.close();
  console.log('bands-markets-history: readers done before a text leaves, floor, dry run, exact count, '
    + 'manifest, sha256 record, rollback, fill-only recovery, exact duplicate indexes and repeat install passed');
})().catch(e => { console.error(e); process.exit(1); });
