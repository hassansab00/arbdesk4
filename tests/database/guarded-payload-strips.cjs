const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The bulky jsonb of old rows in three append-only tables leaves through the
// verified archive (sql/ad4_guarded_payload_strips.sql, 26 Dec): paper
// activity's payload venue_metadata, the gamma and clob of resolution proofs a
// settlement cites, S10's day-before hourly and models. Every row stays; the
// archive's text of each part puts the column back exactly; the append-only
// guard lets an UPDATE through only while a prune names the table and only
// when it removes jsonb content.
const SQL = read('sql/ad4_guarded_payload_strips.sql');
assert.equal(read('supabase/migrations/20261227130000_guarded_payload_strips.sql'), SQL,
  'migration and reinstall are the same SQL');
const AD4_70 = read('sql/ad4_70_archive_exemption.sql');

const BASE = `create role anon; create role authenticated; create role service_role bypassrls;
  set timezone='UTC';
  create schema if not exists arbdesk_private;
  -- the guard as it was before this file: refuses every update
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$
  begin
    if tg_op='DELETE' and current_setting('arbdesk.archiving',true)=tg_table_name then return old; end if;
    raise exception 'Append-only record; write a linked correction instead';
  end $$;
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

// The live columns these functions touch (20260912083705, 20260912083740,
// 20260927090000), with their types and NOT NULLs.
const TABLES = `
  create table public.paper_accounts(account_id uuid primary key);
  create table public.bands(band_id uuid primary key default gen_random_uuid(),condition_id text,token_yes text,token_no text);
  create table public.paper_orders(order_id uuid primary key default gen_random_uuid(),
    account_id uuid not null references public.paper_accounts(account_id),band_id uuid not null,
    status text not null,expires_at timestamptz not null default now()+interval '5 minutes');
  create table public.paper_activity(
    event_id bigint generated always as identity primary key,
    account_id uuid not null references public.paper_accounts(account_id),
    order_id uuid references public.paper_orders(order_id),
    event_type text not null,
    occurred_at timestamptz not null default clock_timestamp(),
    payload jsonb not null,
    cash_delta numeric not null default 0,
    unique(order_id,event_type));
  ${guarded('paper_activity')}
  create table public.paper_resolution_evidence(
    proof_id text primary key,condition_id text not null,token_yes text not null,token_no text not null,
    winning_token text not null check(winning_token in (token_yes,token_no)),
    captured_at timestamptz not null default clock_timestamp(),
    gamma jsonb not null,clob jsonb not null,source_urls jsonb not null);
  ${guarded('paper_resolution_evidence')}
  create table public.paper_positions(account_id uuid not null,band_id uuid not null,side text not null,
    shares numeric not null default 0,cost_basis numeric not null default 0,realized_pnl numeric not null default 0,
    primary key(account_id,band_id,side));
  create table public.paper_position_settlements(account_id uuid not null,band_id uuid not null,side text not null,
    proof_id text not null references public.paper_resolution_evidence(proof_id),
    shares numeric not null,payout numeric not null,cost_basis numeric not null,settled_at timestamptz not null default now(),
    primary key(account_id,band_id,side));
  ${guarded('paper_position_settlements')}
  create table public.s10_day1_inputs(city_key text not null,local_date date not null,
    fetched_at timestamptz not null default now(),hourly jsonb not null,models jsonb,models_spread_c numeric,
    source text not null default 'open-meteo-previous-runs:previous_day1',
    primary key(city_key,local_date),
    constraint s10_day1_inputs_hourly_is_an_object check (jsonb_typeof(hourly)='object'));
  ${guarded('s10_day1_inputs')}
  grant select,insert on public.paper_activity,public.paper_resolution_evidence,public.s10_day1_inputs,
    public.paper_position_settlements to service_role;
  grant all on public.paper_orders,public.paper_positions to service_role;
  grant select on public.bands to service_role;`;

const fnDef = async (db, sig) => (await db.query(`select pg_get_functiondef($1::regprocedure) d`, [sig])).rows[0].d;

(async () => {
  // A fresh install without the three tables: it installs, twice, the prunes
  // refuse rather than fail, and ad4_70 installs the same guard.
  {
    const db = new PGlite();
    await db.exec(BASE);
    await db.exec(SQL); await db.exec(SQL);
    for (const [fn, args] of [['prune_paper_activity_payloads', '7,true'], ['prune_resolution_payloads', '1,true'],
                              ['prune_s10_inputs_payloads', '2,true']]) {
      const r = (await db.query(`select public.${fn}(${args}) r`)).rows[0].r;
      assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    }
    const mine = await fnDef(db, 'arbdesk_private.immutable_record()');
    await db.exec(AD4_70);
    assert.equal(await fnDef(db, 'arbdesk_private.immutable_record()'), mine, 'ad4_70 and this file install one guard');
    await db.close();
  }

  const db = new PGlite();
  const rows = async (q, p) => (await db.query(q, p)).rows;
  const one = async (q, p) => (await rows(q, p))[0];
  const n = async (q, p) => Number((await one(q, p)).n);
  await db.exec(BASE); await db.exec(TABLES);

  const A = 'aaaaaaaa-0000-0000-0000-000000000001', B = 'bbbbbbbb-0000-0000-0000-000000000002',
        C = 'cccccccc-0000-0000-0000-000000000003';
  await db.query(`insert into paper_accounts values($1),($2),($3)`, [A, B, C]);

  // --- paper activity -------------------------------------------------------
  // A number Python's float would not keep, and a key order jsonb rewrites.
  const venue = `{"question":"Highest temperature?","clobTokenIds":"[\\"1\\",\\"2\\"]","volume":0.12345678901234567890123,"z":null,"a":[1,2]}`;
  const fill = `{"status":"filled","shares":"11.14","notional":"4.99","fee":"0.01","snapshot_id":"s1","fills":[{"price":"0.45","shares":"11.14"}],"venue_metadata":${venue}}`;
  const event = async (acct, age, type, payload, cash = 0) => Number((await one(
    `insert into paper_activity(account_id,event_type,occurred_at,payload,cash_delta)
     values($1,$2,now()-make_interval(days=>$3::int),$4::jsonb,$5) returning event_id`,
    [acct, type, age, payload, cash])).event_id);
  const a1 = await event(A, 40, 'execution_completed', fill, -5);                  // offered
  const a2 = await event(A, 40, 'trades_archived', '{"realized_pnl":1.5,"trades":2}', 0);  // nothing to move
  const a3 = await event(A, 30, 'execution_completed', fill, -4.99);               // offered
  const a4 = await event(A, 3, 'execution_completed', fill, -3);                   // younger than the keep
  const b1 = await event(B, 40, 'execution_completed', fill, -5);                  // desk B's newest 100: kept
  // A hundred newer rows on desk A, made yesterday, so the rows above are out
  // of its newest 100; then a row made long ago but written after them (it is
  // in the newest 100 by event_id, which the page reads) and one made today.
  await db.exec(`insert into paper_activity(account_id,event_type,occurred_at,payload,cash_delta)
    select '${A}','position_settled',(date_trunc('day',now())-interval '2 hours')-make_interval(secs=>g),
           '{"payout":1}',1 from generate_series(1,100) g`);
  const a5 = await event(A, 45, 'execution_completed', fill, -1);                  // newest 100 by event_id: kept
  const a6 = await event(A, 0, 'execution_completed', fill, -1);                   // today: kept

  // --- resolution proofs -------------------------------------------------------
  const big = k => `{"conditionId":"${k}","closed":true,"umaResolutionStatus":"resolved","outcomePrices":"[\\"1\\",\\"0\\"]","x":0.10000000000000000000001,"d":"${'d'.repeat(300)}"}`;
  const clob = k => `{"condition_id":"${k}","closed":true,"accepting_orders":false,"tokens":[{"token_id":"y${k}","winner":true},{"token_id":"n${k}","winner":false}]}`;
  const band = async k => (await one(`insert into bands(condition_id,token_yes,token_no) values($1,'y'||$1,'n'||$1) returning band_id`, [k])).band_id;
  const proof = async (k, hours, g = big(k), c = clob(k)) => {
    await db.query(`insert into paper_resolution_evidence values('p'||$1,$1,'y'||$1,'n'||$1,'y'||$1,
      now()-make_interval(hours=>$2::int),$3::jsonb,$4::jsonb,jsonb_build_array('https://gamma/'||$1))`, [k, hours, g, c]);
    return 'p' + k;
  };
  const settle = (acct, b, p) => db.query(`insert into paper_position_settlements values($1,$2,'YES',$3,10,10,4)`, [acct, b, p]);
  const position = (acct, b, shares) => db.query(`insert into paper_positions values($1,$2,'YES',$3,0,0)`, [acct, b, shares]);
  const bR1 = await band('c1'), bR2 = await band('c2'), bR3 = await band('c3'), bR4 = await band('c4'),
        bR5 = await band('c5'), bR6 = await band('c6');
  const r1 = await proof('c1', 48); await settle(A, bR1, r1); await position(A, bR1, 0);         // offered
  const r2 = await proof('c2', 48);                                                              // uncited: the resolution dataset's
  const r3 = await proof('c3', 48); await settle(A, bR3, r3); await position(B, bR3, 5);         // another desk holds shares: kept
  const r4 = await proof('c4', 48); await settle(A, bR4, r4);
  await db.query(`insert into paper_orders(account_id,band_id,status) values($1,$2,'queued')`, [B, bR4]);  // a live order: kept
  const r5 = await proof('c5', 2); await settle(A, bR5, r5);                                     // younger than the keep
  const r6 = await proof('c6', 48, '{}'); await settle(A, bR6, r6);                              // gamma already empty: clob only

  // --- S10 inputs -------------------------------------------------------------
  const hourly = `{"9":[12.5,40,301.25],"10":[13.000000000000000000001,35,410]}`;
  const models = `{"ecmwf":14.2,"gfs":13.9,"icon":14.05}`;
  const input = (city, age, m, fetchedAge = age) => db.query(`insert into s10_day1_inputs(city_key,local_date,fetched_at,hourly,models,models_spread_c)
    values($1,(now() at time zone 'UTC')::date-$2::int,now()-make_interval(days=>$3::int),$4::jsonb,$5::jsonb,0.12)`,
    [city, age, fetchedAge, hourly, m]);
  await input('nyc', 10, models);    // offered: both columns
  await input('nyc', 5, null);       // offered: hourly only (models stays null)
  await input('nyc', 2, models);     // a city's local yesterday can be the UTC date two days ago: kept
  await input('nyc', 0, models);     // today: kept
  await input('lon', 9, models);     // offered

  const same = async (a, b) => {
    for (const [x, y] of [[a, b], [b, a]])
      assert.equal(Number((await one(`select count(*) n from ((${x}) except all (${y})) d`)).n), 0, `${x}\n-- vs --\n${y}`);
  };
  // What the desk page reads (route.ts:204; the edge function the same), and
  // what the integrity view sums (ad4_81:97-125).
  const pages = `select x.* from paper_accounts a cross join lateral
      (select * from paper_activity v where v.account_id=a.account_id order by v.event_id desc limit 100) x`;
  const integrity = `select account_id,sum(cash_delta) cash,sum((payload->>'realized_pnl')::numeric) filter(where event_type='trades_archived') pnl,
      count(*) n from paper_activity group by account_id`;
  await db.exec(`create table before_activity as select * from paper_activity;
    create table before_proofs as select * from paper_resolution_evidence;
    create table before_inputs as select * from s10_day1_inputs;
    create table before_pages as ${pages}; create table before_integrity as ${integrity};`);

  await db.exec(SQL); await db.exec(SQL);   // re-runnable
  const receipt = (await one(`select detail from ingest_log where job='guarded_payload_receipt'`)).detail;
  assert.ok(receipt.paper_activity && receipt.paper_resolution_evidence && receipt.s10_day1_inputs);
  assert.equal(receipt.archivable_activity_7_days.rows, 2);
  assert.equal(receipt.archivable_proofs_1_day.rows, 2);
  assert.equal(receipt.archivable_s10_inputs_2_days.rows, 3);

  // --- the guard ----------------------------------------------------------------
  // Inside a transaction claiming the strip for paper_activity, only a removal
  // of jsonb content passes.
  const strip = async (table, stmt, params) => {
    await db.exec('begin');
    try {
      await db.query(`select set_config('arbdesk.stripping',$1,true)`, [table]);
      await db.query(stmt, params);
    } finally { await db.exec('rollback'); }
  };
  const refused = (table, stmt, params) => assert.rejects(strip(table, stmt, params), /Append-only record/);
  const upd = (set, id = a1) => [`update paper_activity set ${set} where event_id=$1`, [id]];
  // passes: a top-level key removed, under the setting that names the table
  await strip('paper_activity', ...upd(`payload=payload-'venue_metadata'`));
  await strip('paper_activity', ...upd(`payload='{}'`));
  // refused: no setting, another table named, the archive's setting
  await assert.rejects(db.query(...upd(`payload=payload-'venue_metadata'`)), /Append-only record/);
  await refused('s10_day1_inputs', ...upd(`payload=payload-'venue_metadata'`));
  await refused('', ...upd(`payload=payload-'venue_metadata'`));
  await db.exec('begin');
  await db.exec(`select set_config('arbdesk.archiving','paper_activity',true)`);
  await assert.rejects(db.query(...upd(`payload=payload-'venue_metadata'`)), /Append-only record/);
  await db.exec('rollback');
  // refused: a key added, a value changed, a non-jsonb column changed (even its
  // scale), the type changed, an array element duplicated or reordered (each
  // contained in the old value, so containment alone would let it through)
  await refused('paper_activity', ...upd(`payload=payload||'{"extra":1}'`));
  await refused('paper_activity', ...upd(`payload=jsonb_set(payload,'{shares}','"12"')`));
  await refused('paper_activity', ...upd(`payload=(payload-'venue_metadata')||'{"fee":"0.010"}'`));
  await refused('paper_activity', ...upd(`cash_delta=cash_delta-1,payload=payload-'venue_metadata'`));
  await refused('paper_activity', ...upd(`cash_delta=-5.0`));
  await refused('paper_activity', ...upd(`event_type='x',payload=payload-'venue_metadata'`));
  await refused('paper_activity', ...upd(`occurred_at=occurred_at+interval '1 microsecond'`));
  await refused('paper_activity', ...upd(`payload='[]'`));
  await refused('paper_activity', ...upd(`payload=jsonb_set(payload,'{fills}',(payload->'fills')||(payload->'fills'))`));
  assert.equal((await one(`select (payload->'venue_metadata') @> jsonb_set(payload->'venue_metadata','{a}','[2,1]') c
    from paper_activity where event_id=$1`, [a1])).c, true);
  await refused('paper_activity', ...upd(`payload=jsonb_set(payload,'{venue_metadata,a}','[2,1]')`));
  await refused('paper_activity', ...upd(`payload=jsonb_set(payload,'{venue_metadata,a}','[1,1,2]')`));
  // a delete or a truncate under the strip's setting
  await refused('paper_activity', `delete from paper_activity where event_id=$1`, [a1]);
  await refused('paper_activity', `truncate paper_activity cascade`);
  // the other two tables: whole-column removals pass, a null or a new value not
  await strip('paper_resolution_evidence', `update paper_resolution_evidence set gamma='{}',clob='{}' where proof_id=$1`, [r1]);
  await refused('paper_resolution_evidence', `update paper_resolution_evidence set source_urls='[]' where proof_id=$1`, [r1]);
  await refused('paper_resolution_evidence', `update paper_resolution_evidence set winning_token=token_no where proof_id=$1`, [r1]);
  await refused('paper_resolution_evidence', `update paper_resolution_evidence set gamma='{"closed":false}' where proof_id=$1`, [r1]);
  await strip('s10_day1_inputs', `update s10_day1_inputs set hourly='{}',models='{}' where city_key='nyc' and local_date=(now() at time zone 'UTC')::date-10`);
  await refused('s10_day1_inputs', `update s10_day1_inputs set models=null where city_key='nyc' and local_date=(now() at time zone 'UTC')::date-10`);
  await refused('s10_day1_inputs', `update s10_day1_inputs set models='{}' where city_key='nyc' and local_date=(now() at time zone 'UTC')::date-5`);
  await refused('s10_day1_inputs', `update s10_day1_inputs set models_spread_c=0.13 where city_key='nyc' and local_date=(now() at time zone 'UTC')::date-10`);
  // the archive's delete exemption is as it was
  await db.exec('begin');
  await db.exec(`select set_config('arbdesk.archiving','paper_activity',true)`);
  await db.query(`delete from paper_activity where event_id=$1`, [a2]);
  await db.exec('rollback');
  await same('select * from paper_activity', 'select * from before_activity');
  await same('select * from paper_resolution_evidence', 'select * from before_proofs');
  await same('select * from s10_day1_inputs', 'select * from before_inputs');

  // --- the prunes -------------------------------------------------------------
  const prune = async (fn, args) => (await one(`select public.${fn}(${args}) r`)).r;
  const pa = args => prune('prune_paper_activity_payloads', args);
  const pr = args => prune('prune_resolution_payloads', args);
  const ps = args => prune('prune_s10_inputs_payloads', args);

  // Guards, each refusing without changing anything.
  for (const [p, floor] of [[pa, 7], [pr, 1], [ps, 2]]) {
    assert.match((await p(`${floor - 1},true`)).error, new RegExp(`at least ${floor}`));
    assert.match((await p('null,true')).error, /at least/);
    assert.match((await p(`${floor},null`)).error, /explicit/);
    assert.match((await p(`${floor},false`)).error, /p_expected_rows/);
  }
  // Offered: a1, a3 (old, out of desk A's newest 100 by event_id, holding the
  // key); r1, r6 (cited, nothing open on the band, a day old); the nyc rows
  // 10 and 5 days old and lon's 9. Not: a2 (nothing to move), a4 (young),
  // b1 (desk B's newest 100), a5 (written after the hundred), a6 (today); r2
  // (uncited), r3 (shares held), r4 (a live order), r5 (young); the inputs of
  // today and of two days ago.
  const dryA = await pa('7,true'), dryR = await pr('1,true'), dryS = await ps('2,true');
  assert.equal(dryA.ok, true); assert.equal(dryA.would_delete, 2);
  assert.equal(dryR.ok, true); assert.equal(dryR.would_delete, 2);
  assert.equal(dryS.ok, true); assert.equal(dryS.would_delete, 3);
  assert.deepEqual((await rows(`select event_id from v_prunable_paper_activity_payloads order by event_id`)).map(r => Number(r.event_id)),
    [a1, a3, a4]);
  assert.deepEqual((await rows(`select proof_id from v_prunable_resolution_payloads order by proof_id`)).map(r => r.proof_id),
    [r1, r5, r6]);
  assert.deepEqual((await rows(`select input_key from v_prunable_s10_inputs_payloads order by input_key`)).map(r => JSON.parse(r.input_key)[0]),
    ['lon', 'nyc', 'nyc']);
  // A cutoff can be older than the floor, never newer.
  assert.equal((await pa(`7,true,now()-interval '35 days'`)).would_delete, 1);
  assert.equal((await pa(`7,true,now()`)).would_delete, 2);
  assert.equal((await pr(`1,true,now()`)).would_delete, 2);
  assert.equal((await ps(`2,true,(now() at time zone 'UTC')::date-6`)).would_delete, 2);
  assert.equal((await ps(`2,true,(now() at time zone 'UTC')::date`)).would_delete, 3);
  assert.match((await pa('7,false,null,3')).error, /count mismatch/);
  assert.match((await pr('1,false,null,1')).error, /count mismatch/);
  assert.match((await ps('2,false,null,2')).error, /count mismatch/);
  for (const [p, a, ds] of [[pa, '7,false,null,2', ['paper_activity', 'paper_activity_payloads']],
                            [pr, '1,false,null,2', ['paper_resolution_evidence', 'resolution', 'resolution_payloads']],
                            [ps, '2,false,null,3', ['s10_day1_inputs', 's10_inputs_payloads']]])
    for (const d of ds) {
      await db.query(`insert into proprietary_data_manifests values($1)`, [d]);
      assert.match((await p(a)).error, /signed/, d);
      await db.exec(`delete from proprietary_data_manifests`);
    }
  // A row made or fetched after last night's mirror.
  await db.exec('begin');
  await input('par', 8, models, 0);
  assert.match((await ps('2,false,null,4')).error, /mirror/);
  await db.exec('rollback');
  await db.exec('begin');
  await db.exec(`insert into paper_activity(account_id,event_type,occurred_at,payload)
    select '${C}','execution_completed',now()-interval '20 hours','${fill}'::jsonb from generate_series(1,101)`);
  assert.equal((await pa('7,true,now()')).would_delete, 2);   // made since yesterday: never offered at 7 days
  await db.exec('rollback');
  await same('select * from paper_activity', 'select * from before_activity');
  await same('select * from paper_resolution_evidence', 'select * from before_proofs');
  await same('select * from s10_day1_inputs', 'select * from before_inputs');
  assert.equal(await n('select count(*) n from archived_guarded_payload_parts'), 0);

  // The archive's files hold exactly what the views offer at the cutoff.
  await db.exec(`create table exported_activity as select * from v_prunable_paper_activity_payloads where occurred_at<now()-interval '7 days';
    create table exported_proofs as select * from v_prunable_resolution_payloads where captured_at<now()-interval '1 day';
    create table exported_inputs as select * from v_prunable_s10_inputs_payloads where local_date<(now() at time zone 'UTC')::date-2;`);
  const doneA = await pa('7,false,null,2');
  assert.equal(doneA.ok, true); assert.equal(doneA.deleted, 2); assert.equal(doneA.parts, 2);
  const doneR = await pr('1,false,null,2');
  assert.equal(doneR.ok, true); assert.equal(doneR.deleted, 2); assert.equal(doneR.parts, 3);
  const doneS = await ps('2,false,null,3');
  assert.equal(doneS.ok, true); assert.equal(doneS.deleted, 3); assert.equal(doneS.parts, 5);
  // The setting is given back inside the transaction.
  assert.equal((await one(`select coalesce(current_setting('arbdesk.stripping',true),'') s`)).s, '');

  // No row left any table; only the named keys and columns changed.
  for (const t of ['paper_activity', 'paper_resolution_evidence', 's10_day1_inputs'])
    assert.equal(await n(`select count(*) n from ${t}`), await n(`select count(*) n from before_${t === 'paper_activity' ? 'activity' : t === 's10_day1_inputs' ? 'inputs' : 'proofs'}`));
  assert.deepEqual(Object.keys((await one(`select payload from paper_activity where event_id=$1`, [a1])).payload).sort(),
    ['fee', 'fills', 'notional', 'shares', 'snapshot_id', 'status']);
  await same(`select event_id,account_id,order_id,event_type,occurred_at,cash_delta from paper_activity`,
    `select event_id,account_id,order_id,event_type,occurred_at,cash_delta from before_activity`);
  const p1 = await one(`select gamma,clob,source_urls,winning_token from paper_resolution_evidence where proof_id=$1`, [r1]);
  assert.deepEqual([p1.gamma, p1.clob, p1.source_urls, p1.winning_token], [{}, {}, ['https://gamma/c1'], 'yc1']);
  await same(`select proof_id,condition_id,token_yes,token_no,winning_token,captured_at,source_urls from paper_resolution_evidence`,
    `select proof_id,condition_id,token_yes,token_no,winning_token,captured_at,source_urls from before_proofs`);
  const i5 = await one(`select hourly,models,models_spread_c from s10_day1_inputs where city_key='nyc' and local_date=(now() at time zone 'UTC')::date-5`);
  assert.deepEqual([i5.hourly, i5.models, Number(i5.models_spread_c)], [{}, null, 0.12]);
  await same(`select city_key,local_date,fetched_at,models_spread_c,source from s10_day1_inputs`,
    `select city_key,local_date,fetched_at,models_spread_c,source from before_inputs`);

  // Every column comes back exactly from the archive's text: each table with
  // each part put back is the table as it was, both ways.
  await same(`select a.event_id,a.account_id,a.order_id,a.event_type,a.occurred_at,
      case when e.payload_moved is null then a.payload else a.payload||e.payload_moved::jsonb end payload,a.cash_delta
    from paper_activity a left join exported_activity e using(event_id)`, 'select * from before_activity');
  await same(`select r.proof_id,r.condition_id,r.token_yes,r.token_no,r.winning_token,r.captured_at,
      case when e.gamma_moved is null then r.gamma else r.gamma||e.gamma_moved::jsonb end gamma,
      case when e.clob_moved is null then r.clob else r.clob||e.clob_moved::jsonb end clob,r.source_urls
    from paper_resolution_evidence r left join exported_proofs e using(proof_id)`, 'select * from before_proofs');
  await same(`select i.city_key,i.local_date,i.fetched_at,
      case when e.hourly_moved is null then i.hourly else i.hourly||e.hourly_moved::jsonb end hourly,
      case when e.models_moved is null then i.models else i.models||e.models_moved::jsonb end models,
      i.models_spread_c,i.source
    from s10_day1_inputs i left join exported_inputs e using(city_key,local_date)`, 'select * from before_inputs');
  // ... and the exported text is Postgres's own: the numbers keep every digit.
  assert.match((await one(`select payload_moved t from exported_activity where event_id=$1`, [a1])).t, /0\.12345678901234567890123/);
  assert.match((await one(`select gamma_moved t from exported_proofs where proof_id=$1`, [r1])).t, /0\.10000000000000000000001/);
  assert.match((await one(`select hourly_moved t from exported_inputs where city_key='nyc' and models_moved is not null`)).t,
    /13\.000000000000000000001/);

  // The record: what moved and the hashes, which the archive's text matches.
  assert.deepEqual((await rows(`select dataset,count(*)::int n from archived_guarded_payload_parts group by dataset order by dataset`)),
    [{ dataset: 'paper_activity_payloads', n: 2 }, { dataset: 'resolution_payloads', n: 3 }, { dataset: 's10_inputs_payloads', n: 5 }]);
  assert.deepEqual((await one(`select moved_keys from archived_guarded_payload_parts where row_key=$1`, [String(a1)])).moved_keys,
    ['venue_metadata']);
  assert.equal(await n(`select count(*) n from archived_guarded_payload_parts where dataset<>'paper_activity_payloads'
      and (moved_keys is not null or moved_sha256<>full_sha256)`), 0);
  assert.deepEqual((await rows(`select column_name from archived_guarded_payload_parts where row_key=$1`, [r6])).map(r => r.column_name),
    ['clob']);
  assert.equal(await n(`select count(*) n from archived_guarded_payload_parts a join exported_activity e on a.row_key=e.event_id::text
     where a.moved_sha256<>encode(sha256(convert_to(e.payload_moved,'UTF8')),'hex')
        or a.moved_bytes<>octet_length(convert_to(e.payload_moved,'UTF8'))`), 0);
  assert.equal(await n(`select count(*) n from archived_guarded_payload_parts a join before_activity b on a.row_key=b.event_id::text
     where a.full_sha256<>encode(sha256(convert_to(b.payload::text,'UTF8')),'hex')`), 0);
  assert.equal(await n(`select count(*) n from archived_guarded_payload_parts a join before_proofs b on a.row_key=b.proof_id
     where a.full_sha256<>encode(sha256(convert_to((case a.column_name when 'gamma' then b.gamma else b.clob end)::text,'UTF8')),'hex')`), 0);
  assert.equal(await n(`select count(*) n from archived_guarded_payload_parts a join before_inputs b on a.row_key=jsonb_build_array(b.city_key,b.local_date)::text
     where a.full_sha256<>encode(sha256(convert_to((case a.column_name when 'hourly' then b.hourly else b.models end)::text,'UTF8')),'hex')`), 0);

  // Nothing the desk page, the integrity view or a protected row reads changed.
  await same(pages, 'select * from before_pages');
  await same(integrity, 'select * from before_integrity');
  for (const id of [a2, a4, a5, a6, b1])
    assert.equal(await n(`select count(*) n from paper_activity v join before_activity b using(event_id)
       where v.event_id=$1 and v.payload=b.payload`, [id]), 1);
  for (const id of [r2, r3, r4, r5])
    assert.equal(await n(`select count(*) n from paper_resolution_evidence v join before_proofs b using(proof_id)
       where v.proof_id=$1 and v.gamma=b.gamma and v.clob=b.clob`, [id]), 1);
  for (const age of [0, 2])
    assert.equal(await n(`select count(*) n from s10_day1_inputs v join before_inputs b using(city_key,local_date)
       where v.local_date=(now() at time zone 'UTC')::date-$1::int and v.hourly=b.hourly and v.models=b.models`, [age]), 1);
  // Nothing more to offer at the keep; a second run changes nothing.
  assert.equal((await pa('7,true')).would_delete, 0);
  assert.equal((await pr('1,true')).would_delete, 0);
  assert.equal((await ps('2,true')).would_delete, 0);
  assert.equal((await pa('7,false,null,0')).deleted, 0);
  assert.equal(await n('select count(*) n from archived_guarded_payload_parts'), 10);

  // The record is append-only.
  await assert.rejects(db.query(`delete from archived_guarded_payload_parts`), /Append-only/);
  await assert.rejects(db.query(`update archived_guarded_payload_parts set moved_bytes=1`), /Append-only/);
  await assert.rejects(db.query(`truncate archived_guarded_payload_parts`), /Append-only|truncate/);
  await db.exec('begin');
  await db.exec(`select set_config('arbdesk.stripping','archived_guarded_payload_parts',true)`);
  await assert.rejects(db.query(`update archived_guarded_payload_parts set moved_bytes=1`), /Append-only/);
  await db.exec('rollback');

  // The watchdog knows the datasets.
  assert.equal(await n(`select count(*) n from job_sla where job in
    ('archive_paper_activity_payloads','archive_resolution_payloads','archive_s10_inputs_payloads')`), 3);

  // Access: the record, the export views, the prunes and the receipt are the
  // service role's alone; the service role still cannot update the tables.
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    for (const t of ['archived_guarded_payload_parts', 'v_prunable_paper_activity_payloads',
                     'v_prunable_resolution_payloads', 'v_prunable_s10_inputs_payloads'])
      await assert.rejects(db.query(`select * from ${t}`), /permission denied/);
    for (const f of ['prune_paper_activity_payloads(7,true)', 'prune_resolution_payloads(1,true)',
                     'prune_s10_inputs_payloads(2,true)', 'guarded_payload_receipt()'])
      await assert.rejects(db.query(`select public.${f}`), /permission denied/);
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  assert.equal((await rows('select * from v_prunable_paper_activity_payloads')).length, 1);   // a4, young
  assert.equal((await rows('select * from v_prunable_resolution_payloads')).length, 1);       // r5, young
  assert.equal((await rows('select * from v_prunable_s10_inputs_payloads')).length, 0);
  assert.equal((await rows('select * from archived_guarded_payload_parts')).length, 10);
  assert.equal((await one('select public.guarded_payload_receipt() r')).r.parts_archived, 10);
  await db.exec('begin');
  await db.exec(`select set_config('arbdesk.stripping','paper_activity',true)`);
  await assert.rejects(db.query(`update paper_activity set payload=payload-'venue_metadata' where event_id=$1`, [a4]),
    /permission denied/);
  await db.exec('rollback');
  await db.exec('reset role');
  await db.close();
  console.log('guarded-payload-strips: ok');
})().catch(e => { console.error(e); process.exit(1); });
