const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// Two more append-only tables' bulky jsonb of old rows leaves through the
// verified archive (sql/ad4_more_payload_strips.sql, 27 Dec): the station's
// saved reply of a finalized city-day's weather evidence, and three keys of a
// prediction checkpoint's predictive_context. Every row stays; the archive's
// text of each part puts the column back exactly; the append-only guard's
// strip exemption (26 Dec) lets the update through and nothing else. The file
// also restates prune_market_rules with its floor at 16.
const SQL = read('sql/ad4_more_payload_strips.sql');
assert.equal(read('supabase/migrations/20261227180000_more_payload_strips.sql'), SQL,
  'migration and reinstall are the same SQL');
// The guard as sql/ad4_guarded_payload_strips.sql (and ad4_70) installs it.
const GUARDED = read('sql/ad4_guarded_payload_strips.sql');
const guardStart = GUARDED.indexOf('create or replace function arbdesk_private.immutable_record()');
const GUARD = GUARDED.slice(guardStart, GUARDED.indexOf('$fn$;', guardStart) + 5);

const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  set timezone='UTC';
  create schema if not exists arbdesk_private;
  grant usage on schema arbdesk_private to service_role;
  ${GUARD}
  create table public.proprietary_data_manifests(dataset text);
  create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
  create table public.ingest_log(job text,status text,detail jsonb);
  create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
    as $$ insert into public.ingest_log values(j,s,d) $$;`;

const guarded = t => `
  create trigger ${t}_immutable before update or delete on public.${t}
    for each row execute function arbdesk_private.immutable_record();
  create trigger ${t}_no_truncate before truncate on public.${t}
    for each statement execute function arbdesk_private.immutable_record();`;

// The live columns these functions touch (20260913100000, 20260924000000 and
// the columns added to prediction_checkpoints since, 20261104171359,
// 20261111214539, 20261226140000), with their types and NOT NULLs.
const TABLES = `
  create table public.weather_resolution_evidence (
    evidence_id text primary key, city_key text not null, for_date date not null,
    observed_max_c numeric not null, unit text not null default 'C',
    source_authority text not null, station_id text not null, source_url text not null,
    record_status text not null check (record_status in ('verified','superseded','disputed')),
    observed_at timestamptz, captured_at timestamptz not null default clock_timestamp(),
    parser_version text not null, payload_sha256 text not null check (payload_sha256 ~ '^[0-9a-f]{64}$'),
    raw_payload jsonb not null,
    supersedes_evidence_id text references public.weather_resolution_evidence(evidence_id));
  ${guarded('weather_resolution_evidence')}
  create table public.temperature_calls (call_id uuid primary key default gen_random_uuid(),
    model_sha256 text not null default repeat('a',64), city_key text not null, target_date date not null,
    market_id uuid not null default gen_random_uuid(), checkpoint text not null default 'd1_eve');
  create table public.prediction_checkpoints (
    checkpoint_id uuid primary key default gen_random_uuid(), city_key text not null, target_date date not null,
    checkpoint text not null, decided_at timestamptz not null default now(), engine_version text not null default 'v1',
    probs jsonb not null, top_band_id text not null, top_prob numeric not null,
    inputs_ok boolean not null default true, predictive_context jsonb,
    unique (city_key, target_date, checkpoint, engine_version));
  ${guarded('prediction_checkpoints')}
  create table arbdesk_private.original_side_calls(call_id uuid primary key);
  create table public.markets(market_id uuid primary key default gen_random_uuid(), resolution_date date,
    rules_text text, rules_fetched_at timestamptz default now());
  create table public.market_rules_archived(market_id uuid primary key, rules_sha256 text not null,
    rules_bytes integer not null, rules_fetched_at timestamptz);
  -- the export view as ad4_bands_markets_history.sql shapes it, without its
  -- reader conditions (that file's harness proves those)
  create view public.v_prunable_market_rules as
    select m.market_id,m.resolution_date,m.rules_text,m.rules_fetched_at,
           encode(sha256(convert_to(m.rules_text,'UTF8')),'hex') as rules_sha256
      from public.markets m where m.rules_text is not null;
  grant select,insert on public.weather_resolution_evidence,public.prediction_checkpoints to service_role;
  grant select on public.temperature_calls,arbdesk_private.original_side_calls,public.markets to service_role;`;

const fnDef = async (db, sig) => (await db.query(`select pg_get_functiondef($1::regprocedure) d`, [sig])).rows[0].d;

(async () => {
  // A fresh install without the two tables: it installs, twice, and the
  // prunes refuse rather than fail; it leaves the guard as it found it.
  {
    const db = new PGlite();
    await db.exec(BASE);
    const guard = await fnDef(db, 'arbdesk_private.immutable_record()');
    await db.exec(SQL); await db.exec(SQL);
    for (const [fn, args] of [['prune_evidence_raw_payloads', '15,true'], ['prune_checkpoint_context_payloads', '1,true'],
                              ['prune_market_rules', '16,true']]) {
      const r = (await db.query(`select public.${fn}(${args}) r`)).rows[0].r;
      assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    }
    assert.equal(await fnDef(db, 'arbdesk_private.immutable_record()'), guard, 'the guard is not restated');
    await db.close();
  }

  const db = new PGlite();
  const rows = async (q, p) => (await db.query(q, p)).rows;
  const one = async (q, p) => (await rows(q, p))[0];
  const n = async (q, p) => Number((await one(q, p)).n);
  await db.exec(BASE); await db.exec(TABLES);

  // --- weather evidence ---------------------------------------------------------
  // A number Python's float would not keep, and a key order jsonb rewrites.
  const raw = k => `{"encoding":"gzip+base64","data":"${'QUJD'.repeat(200)}${k}","media_type":"application/json","z":null,"n":0.10000000000000000000001,"a":[2,1]}`;
  const ev = (id, city, age, status, captured, payload = raw(id)) => db.query(
    `insert into weather_resolution_evidence(evidence_id,city_key,for_date,observed_max_c,source_authority,station_id,
       source_url,record_status,captured_at,parser_version,payload_sha256,raw_payload)
     values($1,$2,(now() at time zone 'UTC')::date-$3::int,21.5,'NWS','K'||$2,'https://example/'||$1,$4,
       ${captured},'weather-outcomes-v6',repeat('b',64),$5::jsonb)`, [id, city, age, status, payload]);
  const daysAgo = d => `now()-interval '${d} days'`;
  await ev('e1', 'nyc', 20, 'verified', daysAgo(19));                       // offered
  await ev('e2a', 'lon', 20, 'disputed', daysAgo(19));                      // offered: the city-day's newest is verified
  await ev('e2b', 'lon', 20, 'verified', daysAgo(18));                      // offered
  await ev('e3a', 'par', 20, 'verified', daysAgo(19));                      // kept: the newest is disputed
  await ev('e3b', 'par', 20, 'disputed', daysAgo(18));                      // kept
  await ev('e4', 'sea', 20, 'verified', daysAgo(19));                       // kept: a temperature call on its city-day
  await db.exec(`insert into temperature_calls(city_key,target_date) values('sea',(now() at time zone 'UTC')::date-20)`);
  await ev('e5', 'nyc', 10, 'verified', daysAgo(9));                        // kept: inside 15 days
  await ev('e6', 'tok', 20, 'verified', daysAgo(19), '{}');                 // nothing to move
  await ev('e7', 'ber', 20, 'verified', 'clock_timestamp()');               // kept: newest captured today
  await ev('e9', 'rom', 20, 'verified', daysAgo(19), '["x"]');             // kept: not an object

  // --- prediction checkpoints -----------------------------------------------------
  const midnight = `date_trunc('day',now() at time zone 'UTC') at time zone 'UTC'`;
  const ctx = (k, keys = ['early_forecast_audit', 'ensemble_early', 'forecast_input']) => {
    const all = {
      raw_model_version: `rm-${k}`, band_ids: ['b1', 'b2', 'b3'], clim_peak_hour: 15.5,
      source_computed_at: '2026-12-01T00:00:00+00:00',
      early_forecast_audit: { policy: 'p', raw_centre_probs: { b1: 0.2, b2: 0.5, b3: 0.3 }, note: k.repeat(300) },
      ensemble_early: { model_version: 'ens', production_reference_probs: { b2: 1 }, w: [3, 1, 2] },
      forecast_input: { run_at: '2026-12-01T06:00:00+00:00', station_combination: { inputs_newest_run_at: '2026-12-01T06:00:00+00:00' } },
    };
    for (const key of ['early_forecast_audit', 'ensemble_early', 'forecast_input'])
      if (!keys.includes(key)) delete all[key];
    return JSON.stringify(all).replace('"clim_peak_hour":15.5', '"clim_peak_hour":15.50000000000000000000001');
  };
  const call = async (city, age, checkpoint, decided, context, registered = true, engine = 'v1') => {
    const id = (await one(`insert into prediction_checkpoints(city_key,target_date,checkpoint,decided_at,engine_version,
        probs,top_band_id,top_prob,predictive_context)
      values($1,(now() at time zone 'UTC')::date-$2::int,$3,${decided},$4,'{"b1":0.25,"b2":0.75}','b2',0.75,$5::jsonb)
      returning checkpoint_id`, [city, age, checkpoint, engine, context])).checkpoint_id;
    if (registered) await db.query(`insert into arbdesk_private.original_side_calls values($1)`, [id]);
    return id;
  };
  const hoursBefore = h => `(${midnight})-interval '${h} hours'`;
  const c1 = await call('nyc', 3, 'd1_eve', hoursBefore(78), ctx('c1'));                   // first, registered: offered
  const c2 = await call('nyc', 3, 'd1_eve', hoursBefore(77), ctx('c2'), false, 'v2');      // not first: offered
  const c3 = await call('lon', 3, 'd1_eve', hoursBefore(78), ctx('c3'), false);            // first, unregistered: kept
  const c4 = await call('par', 3, 'morning', hoursBefore(60), ctx('c4', ['forecast_input'])); // one key: offered
  const c5 = await call('sea', 3, 'noon', hoursBefore(57), ctx('c5', []));                 // no key: nothing to move
  const c6 = await call('tok', 3, 'noon', hoursBefore(57), null);                          // no context
  const c7 = await call('ber', 0, 'd1_eve', `(${midnight})-interval '1 day'+interval '1 second'`, ctx('c7'));  // since yesterday: kept
  const c9 = await call('mad', 1, 'd1_eve', hoursBefore(30), ctx('c9'));                   // two days ago: offered

  // --- markets (the restated floor) -----------------------------------------------
  const mOld = (await one(`insert into markets(resolution_date,rules_text) values(current_date-20,'Highest temperature in NYC') returning market_id`)).market_id;
  await db.query(`insert into markets(resolution_date,rules_text) values(current_date-12,'Highest temperature in London')`);

  const same = async (a, b) => {
    for (const [x, y] of [[a, b], [b, a]])
      assert.equal(Number((await one(`select count(*) n from ((${x}) except all (${y})) d`)).n), 0, `${x}\n-- vs --\n${y}`);
  };
  await db.exec(`create table before_evidence as select * from weather_resolution_evidence;
    create table before_calls as select * from prediction_checkpoints;`);

  await db.exec(SQL); await db.exec(SQL);   // re-runnable
  const receipt = (await one(`select detail from ingest_log where job='more_payload_receipt'`)).detail;
  assert.ok(receipt.weather_resolution_evidence && receipt.prediction_checkpoints);
  assert.equal(receipt.archivable_evidence_15_days.rows, 3);
  assert.equal(receipt.archivable_contexts_before_yesterday.rows, 4);
  assert.ok(receipt.archivable_contexts_before_yesterday.text_bytes > 0);

  // --- the guard, as the 26 Dec exemption leaves it --------------------------------
  const strip = async (table, stmt, params) => {
    await db.exec('begin');
    try {
      await db.query(`select set_config('arbdesk.stripping',$1,true)`, [table]);
      await db.query(stmt, params);
    } finally { await db.exec('rollback'); }
  };
  const refused = (table, stmt, params) => assert.rejects(strip(table, stmt, params), /Append-only record/);
  const updC = (set, id = c1) => [`update prediction_checkpoints set ${set} where checkpoint_id=$1`, [id]];
  const updE = (set, id = 'e1') => [`update weather_resolution_evidence set ${set} where evidence_id=$1`, [id]];
  await strip('prediction_checkpoints', ...updC(`predictive_context=predictive_context-'{early_forecast_audit,ensemble_early,forecast_input}'::text[]`));
  await strip('weather_resolution_evidence', ...updE(`raw_payload='{}'`));
  await assert.rejects(db.query(...updC(`predictive_context=predictive_context-'forecast_input'`)), /Append-only record/);
  await assert.rejects(db.query(...updE(`raw_payload='{}'`)), /Append-only record/);
  await refused('weather_resolution_evidence', ...updC(`predictive_context=predictive_context-'forecast_input'`));
  await refused('prediction_checkpoints', ...updE(`raw_payload='{}'`));
  await refused('prediction_checkpoints', ...updC(`predictive_context=predictive_context||'{"x":1}'`));
  await refused('prediction_checkpoints', ...updC(`predictive_context=jsonb_set(predictive_context,'{raw_model_version}','"other"')`));
  await refused('prediction_checkpoints', ...updC(`predictive_context=jsonb_set(predictive_context-'forecast_input','{ensemble_early,w}','[1,2,3]')`));
  await refused('prediction_checkpoints', ...updC(`probs='{"b1":0.75,"b2":0.25}'`));
  await refused('prediction_checkpoints', ...updC(`top_prob=0.750`));
  await refused('prediction_checkpoints', ...updC(`decided_at=decided_at+interval '1 microsecond',predictive_context=predictive_context-'forecast_input'`));
  await refused('prediction_checkpoints', ...updC(`predictive_context=null`));
  await refused('weather_resolution_evidence', ...updE(`raw_payload='{}',record_status='superseded'`));
  await refused('weather_resolution_evidence', ...updE(`raw_payload='[]'`));
  await refused('weather_resolution_evidence', ...updE(`payload_sha256=repeat('c',64)`));
  await refused('prediction_checkpoints', `delete from prediction_checkpoints where checkpoint_id=$1`, [c1]);
  await refused('weather_resolution_evidence', `truncate weather_resolution_evidence`);
  await same('select * from weather_resolution_evidence', 'select * from before_evidence');
  await same('select * from prediction_checkpoints', 'select * from before_calls');

  // --- the prunes -----------------------------------------------------------------
  const prune = async (fn, args) => (await one(`select public.${fn}(${args}) r`)).r;
  const pe = args => prune('prune_evidence_raw_payloads', args);
  const pc = args => prune('prune_checkpoint_context_payloads', args);
  const yesterday = `(${midnight})-interval '1 day'`;

  for (const [p, floor] of [[pe, 15], [pc, 1]]) {
    assert.match((await p(`${floor - 1},true`)).error, new RegExp(`at least ${floor}`));
    assert.match((await p('null,true')).error, /at least/);
    assert.match((await p(`${floor},null`)).error, /explicit/);
    assert.match((await p(`${floor},false`)).error, /p_expected_rows/);
  }
  // Offered: e1, e2a, e2b; c1, c2, c4, c9 (c7 too, but decided since
  // yesterday's UTC midnight). Never: e3a, e3b (newest disputed), e4
  // (a temperature call), e5 (inside 15 days), e6 (empty), e7 (newest
  // captured today), e9 (not an object); c3 (an unregistered first call),
  // c5 (no key), c6 (no context).
  assert.deepEqual((await rows(`select evidence_id from v_prunable_evidence_raw_payloads order by 1`)).map(r => r.evidence_id),
    ['e1', 'e2a', 'e2b']);
  assert.deepEqual((await rows(`select checkpoint_id from v_prunable_checkpoint_contexts order by decided_at`)).map(r => r.checkpoint_id),
    [c1, c2, c4, c9, c7]);
  const dryE = await pe('15,true'), dryC = await pc(`1,true,${yesterday}`);
  assert.equal(dryE.ok, true); assert.equal(dryE.would_delete, 3);
  assert.equal(dryC.ok, true); assert.equal(dryC.would_delete, 4);
  // A cutoff can be older than the floor, never newer.
  assert.equal((await pe(`15,true,(now() at time zone 'UTC')::date-21`)).would_delete, 0);
  assert.equal((await pe(`15,true,(now() at time zone 'UTC')::date`)).would_delete, 3);
  assert.equal((await pc(`1,true,(${midnight})-interval '2 days'`)).would_delete, 3);
  // Without the archive's cutoff the floor is a day before now, which reaches
  // c7, decided after last night's mirror: refused.
  assert.match((await pc('1,true')).error, /mirror/);
  assert.match((await pc(`1,true,now()`)).error, /mirror/);
  assert.match((await pe('15,false,null,2')).error, /count mismatch/);
  assert.match((await pc(`1,false,${yesterday},5`)).error, /count mismatch/);
  for (const [p, a, ds] of [[pe, '15,false,null,3', ['evidence_raw_payloads', 'weather_resolution_evidence']],
                            [pc, `1,false,${yesterday},4`, ['checkpoint_context_payloads', 'checkpoint_rows', 'prediction_checkpoints']]])
    for (const d of ds) {
      await db.query(`insert into proprietary_data_manifests values($1)`, [d]);
      assert.match((await p(a)).error, /signed/, d);
      await db.exec(`delete from proprietary_data_manifests`);
    }
  // A row captured after last night's mirror, on an old finalized city-day.
  await db.exec('begin');
  await ev('e8', 'mad', 20, 'verified', `(${midnight})-interval '12 hours'`);
  assert.match((await pe('15,false,null,4')).error, /mirror/);
  await db.exec('rollback');
  await same('select * from weather_resolution_evidence', 'select * from before_evidence');
  await same('select * from prediction_checkpoints', 'select * from before_calls');
  assert.equal(await n('select count(*) n from archived_more_payload_parts'), 0);

  // The archive's files hold exactly what the views offer at the cutoff.
  await db.exec(`create table exported_evidence as select * from v_prunable_evidence_raw_payloads where for_date<(now() at time zone 'UTC')::date-16;
    create table exported_contexts as select * from v_prunable_checkpoint_contexts where decided_at<${yesterday};`);
  const doneE = await pe('16,false,null,3');
  assert.equal(doneE.ok, true); assert.equal(doneE.deleted, 3); assert.equal(doneE.parts, 3);
  const doneC = await pc(`1,false,${yesterday},4`);
  assert.equal(doneC.ok, true); assert.equal(doneC.deleted, 4); assert.equal(doneC.parts, 4);
  assert.equal((await one(`select coalesce(current_setting('arbdesk.stripping',true),'') s`)).s, '');

  // No row left either table; only the named keys and column changed.
  assert.equal(await n('select count(*) n from weather_resolution_evidence'), await n('select count(*) n from before_evidence'));
  assert.equal(await n('select count(*) n from prediction_checkpoints'), await n('select count(*) n from before_calls'));
  const cols = `evidence_id,city_key,for_date,observed_max_c,unit,source_authority,station_id,source_url,record_status,
    observed_at,captured_at,parser_version,payload_sha256,supersedes_evidence_id`;
  await same(`select ${cols} from weather_resolution_evidence`, `select ${cols} from before_evidence`);
  assert.deepEqual((await one(`select raw_payload from weather_resolution_evidence where evidence_id='e1'`)).raw_payload, {});
  const ccols = `checkpoint_id,city_key,target_date,checkpoint,decided_at,engine_version,probs,top_band_id,top_prob,inputs_ok`;
  await same(`select ${ccols} from prediction_checkpoints`, `select ${ccols} from before_calls`);
  assert.deepEqual(Object.keys((await one(`select predictive_context c from prediction_checkpoints where checkpoint_id=$1`, [c1])).c).sort(),
    ['band_ids', 'clim_peak_hour', 'raw_model_version', 'source_computed_at']);
  // every key but the three is exactly as it was
  assert.equal(await n(`select count(*) n from prediction_checkpoints p join before_calls b using(checkpoint_id)
     where p.checkpoint_id not in ($1,$2)
       and p.predictive_context is distinct from b.predictive_context-'{early_forecast_audit,ensemble_early,forecast_input}'::text[]`,
    [c3, c7]), 0);

  // Every column comes back exactly from the archive's text: each table with
  // each part put back is the table as it was, both ways.
  await same(`select e.evidence_id,e.city_key,e.for_date,e.observed_max_c,e.unit,e.source_authority,e.station_id,e.source_url,
      e.record_status,e.observed_at,e.captured_at,e.parser_version,e.payload_sha256,
      case when x.raw_moved is null then e.raw_payload else e.raw_payload||x.raw_moved::jsonb end raw_payload,
      e.supersedes_evidence_id
    from weather_resolution_evidence e left join exported_evidence x using(evidence_id)`, 'select * from before_evidence');
  await same(`select p.checkpoint_id,p.city_key,p.target_date,p.checkpoint,p.decided_at,p.engine_version,p.probs,p.top_band_id,
      p.top_prob,p.inputs_ok,
      case when x.context_moved is null then p.predictive_context else p.predictive_context||x.context_moved::jsonb end predictive_context
    from prediction_checkpoints p left join exported_contexts x using(checkpoint_id)`, 'select * from before_calls');
  // ... as text, byte for byte, and the exported text keeps every digit.
  assert.equal(await n(`select count(*) n from prediction_checkpoints p join exported_contexts x using(checkpoint_id)
     join before_calls b using(checkpoint_id)
     where (p.predictive_context||x.context_moved::jsonb)::text <> b.predictive_context::text`), 0);
  assert.match((await one(`select raw_moved t from exported_evidence where evidence_id='e1'`)).t, /0\.10000000000000000000001/);
  assert.match((await one(`select context_moved t from exported_contexts where checkpoint_id=$1`, [c1])).t, /"early_forecast_audit"/);

  // The record: what moved, the date and the hashes, which the archive's text matches.
  assert.deepEqual(await rows(`select dataset,count(*)::int n from archived_more_payload_parts group by dataset order by dataset`),
    [{ dataset: 'checkpoint_context_payloads', n: 4 }, { dataset: 'evidence_raw_payloads', n: 3 }]);
  assert.deepEqual((await one(`select moved_keys from archived_more_payload_parts where row_key=$1`, [c1])).moved_keys,
    ['early_forecast_audit', 'ensemble_early', 'forecast_input']);
  assert.deepEqual((await one(`select moved_keys from archived_more_payload_parts where row_key=$1`, [c4])).moved_keys,
    ['forecast_input']);
  assert.equal(await n(`select count(*) n from archived_more_payload_parts a join before_calls b on a.row_key=b.checkpoint_id::text
     where a.row_date<>b.target_date or a.column_name<>'predictive_context'
        or a.full_sha256<>encode(sha256(convert_to(b.predictive_context::text,'UTF8')),'hex')`), 0);
  assert.equal(await n(`select count(*) n from archived_more_payload_parts a join exported_contexts x on a.row_key=x.checkpoint_id::text
     where a.moved_sha256<>encode(sha256(convert_to(x.context_moved,'UTF8')),'hex')
        or a.moved_bytes<>octet_length(convert_to(x.context_moved,'UTF8'))`), 0);
  assert.equal(await n(`select count(*) n from archived_more_payload_parts a join before_evidence b on a.row_key=b.evidence_id
     where a.row_date<>b.for_date or a.moved_keys is not null or a.moved_sha256<>a.full_sha256
        or a.full_sha256<>encode(sha256(convert_to(b.raw_payload::text,'UTF8')),'hex')`), 0);

  // Protected rows are as they were.
  for (const id of ['e3a', 'e3b', 'e4', 'e5', 'e6', 'e7', 'e9'])
    assert.equal(await n(`select count(*) n from weather_resolution_evidence v join before_evidence b using(evidence_id)
       where v.evidence_id=$1 and v.raw_payload=b.raw_payload`, [id]), 1, id);
  for (const id of [c3, c5, c6, c7])
    assert.equal(await n(`select count(*) n from prediction_checkpoints v join before_calls b using(checkpoint_id)
       where v.checkpoint_id=$1 and v.predictive_context is not distinct from b.predictive_context`, [id]), 1);
  // Nothing more to offer at the keep; a second run changes nothing.
  assert.equal((await pe('15,true')).would_delete, 0);
  assert.equal((await pc(`1,true,${yesterday}`)).would_delete, 0);
  assert.equal((await pc(`1,false,${yesterday},0`)).deleted, 0);
  assert.equal(await n('select count(*) n from archived_more_payload_parts'), 7);
  // A first call registered later is offered then.
  await db.query(`insert into arbdesk_private.original_side_calls values($1)`, [c3]);
  assert.equal((await pc(`1,true,${yesterday}`)).would_delete, 1);

  // A first call the private record never held (29 Dec: only the evening call
  // is registered) is offered once a registered source part holds it whole
  // (sql/ad4_call_contexts_leave_in_two_days.sql), and not before.
  const TWO = read('sql/ad4_call_contexts_leave_in_two_days.sql');
  assert.equal(read('supabase/migrations/20270108110000_call_contexts_leave_in_two_days.sql'), TWO);
  const VIEW = TWO.slice(TWO.indexOf('do $migration$'));
  await db.exec(VIEW);                      // no source registry here yet: the installed rule stays
  assert.equal((await pc(`1,true,${yesterday}`)).would_delete, 1);
  await db.exec(`create table arbdesk_private.private_original_side_source_calls(call_id uuid primary key);
    grant select on arbdesk_private.private_original_side_source_calls to service_role;`);
  await db.exec('begin');
  await db.exec(VIEW); await db.exec(VIEW);
  const c10 = await call('mia', 3, 'noon', hoursBefore(57), ctx('c10'), false);
  assert.equal((await pc(`1,true,${yesterday}`)).would_delete, 1, 'not in a source part: kept');
  await db.query(`insert into arbdesk_private.private_original_side_source_calls values($1)`, [c10]);
  assert.equal((await pc(`1,true,${yesterday}`)).would_delete, 2, 'in a registered source part: offered');
  assert.equal((await pc(`1,false,${yesterday},2`)).deleted, 2);
  assert.equal(await n(`select count(*) n from prediction_checkpoints where checkpoint_id=$1
     and not predictive_context ?| array['early_forecast_audit','ensemble_early','forecast_input']
     and predictive_context ? 'band_ids'`, [c10]), 1, 'the row and its other keys stay');
  await db.exec('rollback');
  await db.exec(VIEW);

  // The record is append-only.
  await assert.rejects(db.query(`delete from archived_more_payload_parts`), /Append-only/);
  await assert.rejects(db.query(`update archived_more_payload_parts set moved_bytes=1`), /Append-only/);
  await assert.rejects(db.query(`truncate archived_more_payload_parts`), /Append-only|truncate/);
  await db.exec('begin');
  await db.exec(`select set_config('arbdesk.stripping','archived_more_payload_parts',true)`);
  await assert.rejects(db.query(`update archived_more_payload_parts set moved_bytes=1`), /Append-only/);
  await db.exec('rollback');

  // --- the market rules floor -----------------------------------------------------
  const pm = args => prune('prune_market_rules', args);
  assert.match((await pm('15,true')).error, /at least 16/);
  assert.match((await pm('16,null')).error, /explicit/);
  assert.equal((await pm('16,true')).would_delete, 1);
  assert.equal((await pm('16,true,current_date-25')).would_delete, 0);
  const doneM = await pm('16,false,null,1');
  assert.equal(doneM.ok, true); assert.equal(doneM.deleted, 1);
  assert.equal((await one(`select rules_text from markets where market_id=$1`, [mOld])).rules_text, null);
  assert.equal(await n(`select count(*) n from market_rules_archived where market_id=$1`, [mOld]), 1);
  assert.match((await one(`select obj_description('public.prune_market_rules(integer,boolean,date,bigint)'::regprocedure,'pg_proc') d`)).d,
    /16-day floor/);

  // The watchdog knows the datasets.
  assert.equal(await n(`select count(*) n from job_sla where job in
    ('archive_evidence_raw_payloads','archive_checkpoint_context_payloads')`), 2);

  // Access: the record, the export views, the prunes and the receipt are the
  // service role's alone; the service role still cannot update the tables.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    for (const t of ['archived_more_payload_parts', 'v_prunable_evidence_raw_payloads', 'v_prunable_checkpoint_contexts'])
      await assert.rejects(db.query(`select * from ${t}`), /permission denied/);
    for (const f of ['prune_evidence_raw_payloads(15,true)', 'prune_checkpoint_context_payloads(1,true)',
                     'more_payload_receipt()'])
      await assert.rejects(db.query(`select public.${f}`), /permission denied/);
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  assert.equal((await rows('select * from v_prunable_evidence_raw_payloads')).length, 0);
  assert.equal((await rows('select * from v_prunable_checkpoint_contexts')).length, 2);   // c7, young; c3, registered now
  assert.equal((await rows('select * from archived_more_payload_parts')).length, 7);
  assert.deepEqual((await one('select public.more_payload_receipt() r')).r.parts_archived,
    { checkpoint_context_payloads: 4, evidence_raw_payloads: 3 });
  await db.exec('begin');
  await db.exec(`select set_config('arbdesk.stripping','prediction_checkpoints',true)`);
  await assert.rejects(db.query(`update prediction_checkpoints set predictive_context=predictive_context-'forecast_input' where checkpoint_id=$1`, [c7]),
    /permission denied/);
  await db.exec('rollback');
  await db.exec('reset role');
  await db.close();
  console.log('more-payload-strips: ok');
})().catch(e => { console.error(e); process.exit(1); });
