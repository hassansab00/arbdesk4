const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const read = f => fs.readFileSync(path.resolve(__dirname, '../..', f), 'utf8');

// YESTERDAY'S REPLACED INPUTS LEAVE THE SAME NIGHT (sql/ad4_superseded_live_capture.sql).
// Against a copy of the table nothing prunes: after the prune, live_capture_asof
// gives the same newest values at every instant a run can ask for, and the
// next capture of every key is stored, or not, exactly as it would have been.
(async () => {
  const sql = read('sql/ad4_superseded_live_capture.sql');
  assert.equal(read('supabase/migrations/20270108180000_superseded_live_capture.sql'), sql);
  {
    const db = new PGlite();
    await db.exec('create role anon; create role authenticated; create role service_role bypassrls;');
    await db.exec(sql); await db.exec(sql);
    const r = (await db.query(`select prune_superseded_live_capture(0,true) r`)).rows[0].r;
    assert.equal(r.ok, false); assert.match(r.error, /not installed/);
    await db.close();
  }
  const live = read('sql/ad4_prune_live_capture.sql'), asof = read('sql/ad4_live_capture_asof.sql');
  const db = new PGlite();
  const one = async q => (await db.query(q)).rows[0];
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    set timezone='UTC';
    create table public.settings(key text primary key,value jsonb);
    create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);`);
  await db.exec(live);
  await db.exec(read('supabase/migrations/20261023171236_awc_contract_observation_receipts.sql').match(/alter table public\.live_capture[\s\S]*?;/g).join('\n'));
  await db.exec(asof); await db.exec(sql); await db.exec(sql);
  // the night job's hour: 03:05 UTC today, whatever the clock says
  await db.exec(`create table clock(at timestamptz); insert into clock values (date_trunc('day',now())+interval '3 hours 5 minutes');`);
  const H = `date_trunc('day',now())`;
  // Every 20 minutes for the last 27 hours and 3 into today: values that
  // change, hold and change back; current forecasts whose receipt is written
  // minutes after the capture; books and packets.
  await db.exec(`insert into live_capture(kind,key,captured_at,payload,written_at)
    select k.kind, k.key||case when k.kind='wx_features' then i::text else '' end, ${H}-interval '27 hours'+i*interval '20 minutes',
           jsonb_build_object('v',(i*i+length(k.key)*3+ascii(k.kind))%7,'i',case when k.kind in ('hourly0','models0','books','wx_features') then i end),
           ${H}-interval '27 hours'+i*interval '20 minutes'+case when k.kind in ('hourly0','models0') then (i%4)*interval '9 minutes' else interval '2 seconds' end
      from generate_series(0,89) i cross join (values ('hourly','oslo|a'),('hourly','rome|b'),('hourly2','oslo|a'),('models1','rome|b'),
        ('models2','rome|c'),('hourly0','oslo|snapshot'),('hourly0','rome|snapshot'),('models0','oslo|snapshot'),('awc_metar','oslo|d'),
        ('report','EGLC|x'),('books','all'),('wx_features','oslo|p')) k(kind,key)
     where k.kind<>'report' or i=5;
    insert into live_capture(kind,key,captured_at,payload,written_at) values ('hourly','lone|z',${H}-interval '20 hours','[1]',${H}-interval '20 hours')`);
  await db.exec(`create table whole as table live_capture`);
  // v_superseded and the prune use now(): run only where the real clock puts
  // the line at 18:00 yesterday (02:00 UTC on); before that, shift the rows.
  const shifted = (await one(`select extract(hour from now())<2 s`)).s;
  const shift = shifted ? `-interval '1 day'` : '';
  if (shifted) for (const t of ['live_capture', 'whole'])
    await db.exec(`update ${t} set captured_at=captured_at-interval '1 day',written_at=written_at-interval '1 day'`);
  const M = `(${H}${shift})`;

  const prune = async a => (await one(`select public.prune_superseded_live_capture(${a}) r`)).r;
  for (const [a, m] of [['null,true', /keep_days/], ['-1,true', /keep_days/], ['0,null', /explicit/], ['0,false', /p_expected_rows/]]) {
    const r = await prune(a); assert.equal(r.ok, false); assert.match(r.error, m);
  }
  const offered = Number((await one(`select count(*) n from v_superseded_live_capture`)).n);
  assert.ok(offered > 400, String(offered));
  assert.equal((await prune('0,true')).would_delete, offered);
  assert.match((await prune(`0,false,null,${offered - 1}`)).error, /count mismatch/);
  assert.equal(Number((await one(`select count(*) n from live_capture`)).n), Number((await one(`select count(*) n from whole`)).n));
  // never today's rows, never one after 18:00, never the day before, which
  // leaves through prune_live_capture
  assert.equal(Number((await one(`select count(*) n from v_superseded_live_capture where captured_at>=${M}-interval '6 hours' or captured_at<${M}-interval '1 day'`)).n), 0);
  // never the only row of a key that runs read
  assert.equal(Number((await one(`select count(*) n from v_superseded_live_capture where key in ('lone|z','EGLC|x')`)).n), 0);

  const done = await prune(`0,false,null,${offered}`);
  assert.equal(done.ok, true); assert.equal(done.deleted, offered);
  assert.equal((await prune('0,true')).would_delete, 0);

  // THE SAME ANSWERS. The whole copy under the function's name in a schema of
  // its own, asked at every 20 minutes from 20:00 yesterday (6 hours before
  // the earliest run after the prune) on, both receipt readings.
  await db.exec(`create schema ref; create table ref.live_capture as table public.whole;`);
  await db.exec(asof.replaceAll('public.live_capture', 'ref.live_capture'));
  for (const current of ['true', 'false']) {
    for (let m = -240; m <= 180; m += 20) {
      const at = `(${M}+interval '${m} minutes')`;
      const ask = s => `select coalesce((select jsonb_agg(r - 'first_capture_id' order by (r->>'capture_id')::bigint)
        from jsonb_array_elements(${s}.live_capture_asof(${at}-interval '40 hours',${at},array[${at}],array['oslo|','rome|','lone|','EGLC|'],${current})->'rows') r),'[]') r`;
      assert.deepEqual((await one(ask('public'))).r, (await one(ask('ref'))).r, `${current} ${m}`);
      assert.ok((await one(ask('public'))).r.length >= 9);
    }
  }
  // the newest row of every kind and key a run reads is still there
  const newest = t => `select distinct on (kind,key) * from ${t} where kind not in ('books','wx_features') order by kind,key,captured_at desc,capture_id desc`;
  assert.equal(Number((await one(`select count(*) n from ((${newest('whole')}) except all (${newest('live_capture')})) d`)).n), 0);
  // and so an unchanged value is still not stored twice, a changed one is
  for (const [v, n] of [['[1]', 0], ['[2]', 1]])
    assert.equal((await one(`select live_capture_put('hourly',now(),'[{"key":"lone|z","payload":${v}}]') r`)).r.new, n);

  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query('select * from v_superseded_live_capture'), /permission denied/);
    await assert.rejects(db.query('select prune_superseded_live_capture(0,true)'), /permission denied/);
    await db.exec('reset role');
  }
  await db.close();
  console.log(`superseded live capture: ${offered} replaced rows leave; the same newest values at every instant a run asks, the same stored changes, guards and roles passed`);
})().catch(e => { console.error(e.message || e); process.exit(1); });
