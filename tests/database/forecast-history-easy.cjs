const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// Four forecast-history tables keep a recent window and leave only through
// the archive (sql/ad4_forecast_history_easy.sql, 19 Dec): each prune keeps
// its floor, wants an explicit dry run and the archive's exact count, refuses
// a signed manifest and a row the mirror may not have yet, deletes exactly
// what its view offered, and is the service role's alone. Each table's own
// guard is proven: band-days a refresh could re-create short, attempts behind
// the append-only guard, frozen forecasts the forecast table still holds (and
// backtest_readiness's answer unchanged after the prune), and the newest
// skill row of every city, lead and scope kept whatever its age.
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
    create table public.ingest_log(job text,status text,detail jsonb);
    create function public.log_ingest(j text,s text,n int,d jsonb) returns void language sql
      as $$ insert into public.ingest_log values(j,s,d) $$;`);

  // Without the tables (a fresh install from sql/ alone) the file installs
  // and every prune refuses rather than fail.
  const sql = read('sql/ad4_forecast_history_easy.sql');
  assert.equal(read('supabase/migrations/20261219100000_forecast_history_easy.sql'), sql);
  await db.exec(sql);
  const one = async q => (await db.query(q)).rows[0];
  const call = async (fn, args) => (await one(`select public.${fn}(${args}) r`)).r;
  for (const fn of ['prune_band_day_volume', 'prune_resolution_attempts', 'prune_forecast_latest', 'prune_forecast_skill']) {
    const r = await call(fn, '50,true');
    assert.equal(r.ok, false); assert.match(r.error, /not installed/);
  }

  // The tables at their real columns.
  await db.exec(`
    create table public.derived_band_day_volume(band_id uuid not null, city_key text, trade_date date not null,
      volume_usd numeric, n_trades int, computed_at timestamptz default now(), primary key (band_id, trade_date));
    create table public.trades_observed(trade_id bigserial primary key, band_id uuid, traded_at timestamptz,
      price numeric, size numeric);
    create or replace function public.ad4_trades_ts_expr(p_alias text default 't') returns text
      language sql stable as $$ select p_alias||'.traded_at' $$;
    create table public.weather_resolution_attempts(attempt_id text primary key, market_id uuid, city_key text not null,
      for_date date not null, source_authority text not null, station_id text, source_url text not null,
      outcome_status text not null, observed_max_c numeric, payload_sha256 text, parser_version text not null,
      detail jsonb not null default '{}'::jsonb, captured_at timestamptz not null default clock_timestamp());
    create trigger weather_resolution_attempt_immutable before update or delete on public.weather_resolution_attempts
      for each row execute function arbdesk_private.immutable_record();
    create table public.derived_forecast_latest(city_key text not null, for_date date not null, model text not null,
      lead_days int not null, forecast_max_c numeric not null, run_at timestamptz,
      frozen_at timestamptz not null default now(), primary key (city_key, for_date, model, lead_days));
    create table public.weather_forecasts(forecast_id bigserial primary key, city_key text, for_date date, model text,
      lead_days int, forecast_max_c numeric, run_at timestamptz);
    create table public.derived_forecast_skill(city_key text not null, computed_at timestamptz not null default now(),
      lead_days int not null, n_days int, mae_c numeric, bias_c numeric, p90_abs_err_c numeric, mae_bands numeric,
      pct_within_one_band numeric, band_width_c numeric, evidence_scope text, primary key (city_key, computed_at, lead_days));
    create table public.markets(market_id uuid primary key, city_key text, resolution_date date);
    create table public.bands(band_id uuid primary key, market_id uuid);
    create table public.weather_observations(obs_id bigserial primary key, city_key text, valid_at timestamptz);
    create table public.derived_station_day_sources(city_key text, obs_date date);
    create table public.book_snapshots(snapshot_id bigserial primary key, band_id uuid, observed_at timestamptz);`);
  await db.exec(sql); await db.exec(sql);

  const cols = async rel => (await db.query(`select column_name from information_schema.columns
    where table_schema='public' and table_name=$1 order by column_name`, [rel])).rows.map(r => r.column_name);
  const without = (list, key) => list.filter(c => c !== key);
  // Every column of each table is in its view; the joined keys are extra.
  assert.deepEqual(without(await cols('v_prunable_band_day_volume'), 'band_day_key'), await cols('derived_band_day_volume'));
  assert.deepEqual(await cols('v_prunable_resolution_attempts'), await cols('weather_resolution_attempts'));
  assert.deepEqual(without(await cols('v_prunable_forecast_latest'), 'forecast_latest_key'), await cols('derived_forecast_latest'));
  assert.deepEqual(without(await cols('v_prunable_forecast_skill'), 'forecast_skill_key'), await cols('derived_forecast_skill'));

  const guards = async (fn, floor) => {
    assert.equal((await call(fn, `${floor - 1},true`)).ok, false, `${fn} under its floor`);
    assert.equal((await call(fn, `${floor},null`)).ok, false, `${fn} without an explicit dry run`);
    assert.equal((await call(fn, `${floor},false`)).ok, false, `${fn} without the archive's count`);
  };

  // ---- 1. band-day volume: 16 days ---------------------------------------
  const band = i => `00000000-0000-0000-0000-00000000000${i}`;
  await db.exec(`insert into derived_band_day_volume values
    ('${band(1)}','london',current_date-30,10,2,now()-interval '20 days'),
    ('${band(2)}','london',current_date-17,5,1,now()-interval '10 days'),
    ('${band(1)}','london',current_date-16,7,1,now()-interval '10 days'),
    ('${band(3)}','paris',current_date-2,1,1,now())`);
  await guards('prune_band_day_volume', 16);
  let r = await call('prune_band_day_volume', '16,true');
  assert.equal(r.ok, true); assert.equal(r.would_delete, 2);
  // A later cutoff cannot widen the delete: p_before is clamped to the floor.
  assert.equal((await call('prune_band_day_volume', '16,true,current_date')).would_delete, 2);
  // A trade older than the cutoff would let refresh_derived re-create a
  // pruned band-day from it alone: refused.
  await db.exec(`insert into trades_observed(band_id,traded_at,price,size) values('${band(1)}',now()-interval '20 days',0.5,1)`);
  r = await call('prune_band_day_volume', '16,true');
  assert.equal(r.ok, false); assert.match(r.error, /trades_observed/);
  await db.exec(`delete from trades_observed`);
  await db.exec(`insert into trades_observed(band_id,traded_at,price,size) values('${band(3)}',now(),0.5,1)`);
  // A doomed band-day recomputed since yesterday's UTC midnight: refused.
  await db.exec(`update derived_band_day_volume set computed_at=now() where trade_date=current_date-17`);
  r = await call('prune_band_day_volume', '16,true');
  assert.equal(r.ok, false); assert.match(r.error, /mirror/);
  await db.exec(`update derived_band_day_volume set computed_at=now()-interval '10 days' where trade_date=current_date-17`);
  assert.equal((await call('prune_band_day_volume', '16,false,null,3')).ok, false);
  await db.exec(`insert into proprietary_data_manifests values('band_day_volume')`);
  assert.equal((await call('prune_band_day_volume', '16,true')).ok, false);
  await db.exec(`delete from proprietary_data_manifests`);
  r = await call('prune_band_day_volume', '16,false,null,2');
  assert.equal(r.ok, true); assert.equal(r.deleted, 2);
  assert.deepEqual((await db.query(`select trade_date-current_date d from derived_band_day_volume order by 1`)).rows.map(x => x.d), [-16, -2]);

  // ---- 2. outcome-collection attempts: 15 days, append-only --------------
  const attempt = async (id, forAgo, capturedAgo) => db.query(`insert into weather_resolution_attempts
    (attempt_id,city_key,for_date,source_authority,source_url,outcome_status,parser_version,detail,captured_at)
    values($1,'london',current_date-$2::int,'wunderground','https://example.invalid/x','captured','v1','{"k":1}',
           now()-make_interval(days=>$3))`, [id, forAgo, capturedAgo]);
  await attempt('a40', 40, 39); await attempt('a16', 16, 15); await attempt('a15', 15, 14); await attempt('a1', 1, 0);
  await guards('prune_resolution_attempts', 15);
  assert.equal((await call('prune_resolution_attempts', '15,true')).would_delete, 2);
  // The append-only guard still refuses a plain delete.
  await assert.rejects(db.query(`delete from weather_resolution_attempts where attempt_id='a40'`));
  // An attempt for an old day captured since yesterday's UTC midnight may not
  // be in the mirror yet: refused, nothing deleted.
  await attempt('late', 20, 0);
  r = await call('prune_resolution_attempts', '15,true');
  assert.equal(r.ok, false); assert.match(r.error, /mirror/);
  assert.equal((await call('prune_resolution_attempts', '15,false,null,3')).ok, false);
  assert.equal((await one(`select count(*)::int n from weather_resolution_attempts`)).n, 5);
  await db.exec(`set arbdesk.archiving='weather_resolution_attempts'`);
  await db.exec(`delete from weather_resolution_attempts where attempt_id='late'`);
  await db.exec(`reset arbdesk.archiving`);
  r = await call('prune_resolution_attempts', '15,false,null,2');
  assert.equal(r.ok, true); assert.equal(r.deleted, 2);
  assert.deepEqual((await db.query(`select attempt_id from weather_resolution_attempts order by 1`)).rows.map(x => x.attempt_id), ['a1', 'a15']);
  // The exemption was transaction-local: the guard refuses again.
  await assert.rejects(db.query(`delete from weather_resolution_attempts where attempt_id='a1'`));

  // ---- 3. frozen forecasts: 46 days; backtest_readiness unchanged --------
  // Markets on four old days, each with bands, an observation day and a
  // book; forecasts frozen for three of them; the forecast table holds the
  // last three days.
  const mk = i => `10000000-0000-0000-0000-00000000000${i}`;
  for (const [i, ago] of [[1, 80], [2, 60], [3, 50], [4, 47]]) {
    await db.exec(`insert into markets values('${mk(i)}','london',current_date-${ago});
      insert into bands values('${band(i + 4)}','${mk(i)}');
      insert into derived_station_day_sources values('london',current_date-${ago});
      insert into book_snapshots(band_id,observed_at) values('${band(i + 4)}',(current_date-${ago})::timestamptz)`);
  }
  for (const ago of [80, 60, 47, 45, 10])
    for (const lead of [0, 1])
      await db.exec(`insert into derived_forecast_latest values('london',current_date-${ago},'gfs',${lead},20,now()-interval '${ago + 1} days',now()-interval '${ago - 1} days')`);
  await db.exec(`insert into weather_forecasts(city_key,for_date,model,lead_days,forecast_max_c,run_at)
    values('london',current_date-2,'gfs',0,20,now()),('london',current_date,'gfs',1,21,now())`);
  const ready = async () => (await one(`select public.backtest_readiness(current_date-90,current_date-40) r`)).r;
  const before = await ready();
  assert.equal(before.markets, 4); assert.equal(before.with_forecast, 3); assert.equal(before.simulatable, 3);

  await guards('prune_forecast_latest', 46);
  assert.equal((await call('prune_forecast_latest', '46,true')).would_delete, 6);
  // The forecast table holding a day before the cutoff would bring it back.
  await db.exec(`insert into weather_forecasts(city_key,for_date,model,lead_days,forecast_max_c,run_at)
    values('london',current_date-70,'gfs',0,20,now())`);
  r = await call('prune_forecast_latest', '46,true');
  assert.equal(r.ok, false); assert.match(r.error, /weather_forecasts/);
  await db.exec(`delete from weather_forecasts where for_date=current_date-70`);
  // A doomed row frozen since yesterday's UTC midnight: refused.
  await db.exec(`update derived_forecast_latest set frozen_at=now() where for_date=current_date-60 and lead_days=0`);
  assert.match((await call('prune_forecast_latest', '46,true')).error, /mirror/);
  await db.exec(`update derived_forecast_latest set frozen_at=now()-interval '50 days' where for_date=current_date-60`);
  await db.exec(`insert into proprietary_data_manifests values('derived_forecast_latest')`);
  assert.equal((await call('prune_forecast_latest', '46,true')).ok, false);
  await db.exec(`delete from proprietary_data_manifests`);
  assert.equal((await call('prune_forecast_latest', '46,false,null,7')).ok, false);
  r = await call('prune_forecast_latest', '46,false,null,6');
  assert.equal(r.ok, true); assert.equal(r.deleted, 6);
  assert.deepEqual((await db.query(`select distinct for_date-current_date d from derived_forecast_latest order by 1`)).rows.map(x => x.d), [-45, -10]);
  // Every day that left is still known (the file fills the days already
  // frozen when it runs; the prune adds each day before it deletes it).
  assert.deepEqual((await db.query(`select for_date-current_date d from derived_forecast_latest_days order by 1`)).rows.map(x => x.d), [-80, -60, -47]);
  // The readiness answer is the same, field for field.
  assert.deepEqual(await ready(), before);
  // Without the days kept it would not be: the presence table is what holds it.
  await db.exec(`create table keep_days as select * from derived_forecast_latest_days; delete from derived_forecast_latest_days`);
  assert.equal((await ready()).with_forecast, 0);
  await db.exec(`insert into derived_forecast_latest_days select * from keep_days; drop table keep_days`);
  assert.deepEqual(await ready(), before);
  // Re-running the file keeps those days and adds the ones still frozen.
  await db.exec(sql);
  assert.equal((await one(`select count(*)::int n from derived_forecast_latest_days`)).n, 5);
  // anon still reads readiness, and nothing else of this.
  await db.exec(`set role anon`);
  assert.equal((await ready()).with_forecast, 3);
  await assert.rejects(db.query('select * from derived_forecast_latest_days'));
  await db.exec('reset role');

  // ---- 4. forecast skill: 14 days, the newest per city/lead/scope stays ---
  const skill = async (city, lead, scope, agoDays) => db.query(`insert into derived_forecast_skill
    (city_key,computed_at,lead_days,n_days,mae_c,bias_c,evidence_scope)
    values($1,now()-make_interval(days=>$4),$2,30,1.1,0.2,$3)`, [city, lead, scope, agoDays]);
  await skill('london', 1, 'verified_outcomes_v1', 60);
  await skill('london', 1, 'verified_outcomes_v1', 30);
  await skill('london', 1, 'verified_outcomes_v1', 3);
  await skill('london', 1, null, 40);         // the newest of its scope: stays
  await skill('london', 2, 'verified_outcomes_v1', 90); // the only row of its lead: stays
  await skill('paris', 1, 'verified_outcomes_v1', 20);
  await skill('paris', 1, 'verified_outcomes_v1', 10);   // superseded but inside 14 days: stays
  await skill('paris', 1, 'verified_outcomes_v1', 2);
  await guards('prune_forecast_skill', 14);
  r = await call('prune_forecast_skill', '14,true');
  assert.equal(r.ok, true); assert.equal(r.would_delete, 3);
  assert.equal((await call('prune_forecast_skill', `14,true,now()`)).would_delete, 3);
  await db.exec(`insert into proprietary_data_manifests values('forecast_skill')`);
  assert.equal((await call('prune_forecast_skill', '14,true')).ok, false);
  await db.exec(`delete from proprietary_data_manifests`);
  const newest = async () => (await db.query(`select distinct on (city_key,lead_days,evidence_scope)
      city_key,lead_days,evidence_scope,computed_at from derived_forecast_skill
      order by city_key,lead_days,evidence_scope,computed_at desc`)).rows;
  const kept = await newest();
  r = await call('prune_forecast_skill', '14,false,null,3');
  assert.equal(r.ok, true); assert.equal(r.deleted, 3);
  assert.deepEqual(await newest(), kept);
  assert.equal((await one(`select count(*)::int n from derived_forecast_skill`)).n, 5);
  // Superseded but measured since yesterday's UTC midnight and before the
  // cutoff cannot happen with a 14-day cutoff; a measurement newer than its
  // key's newest makes the old newest prunable, and only past the floor.
  await skill('london', 2, 'verified_outcomes_v1', 1);
  assert.equal((await call('prune_forecast_skill', '14,true')).would_delete, 1);

  // ---- every table: the service role's alone, receipts and SLAs ----------
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    for (const v of ['v_prunable_band_day_volume', 'v_prunable_resolution_attempts', 'v_prunable_forecast_latest', 'v_prunable_forecast_skill'])
      await assert.rejects(db.query(`select * from ${v}`));
    for (const fn of ['prune_band_day_volume', 'prune_resolution_attempts', 'prune_forecast_latest', 'prune_forecast_skill'])
      await assert.rejects(db.query(`select ${fn}(50,true)`));
    await db.exec('reset role');
  }
  for (const t of ['derived_band_day_volume', 'weather_resolution_attempts', 'derived_forecast_latest',
                   'derived_forecast_skill', 's10_shadow_checkpoints', 'prediction_checkpoints'])
    assert.equal((await one(`select public.request_reclaim('${t}') r`)).r.ok, true);
  await assert.rejects(db.query(`select public.request_reclaim('derived_forecast_latest_days')`));
  for (const job of ['archive_band_day_volume', 'archive_resolution_attempts', 'archive_forecast_latest', 'archive_forecast_skill'])
    assert.equal((await one(`select cadence_minutes c from job_sla where job='${job}'`)).c, 1440);
  const opts = (await one(`select reloptions from pg_class where relname='derived_forecast_skill'`)).reloptions;
  assert.ok(opts.includes('autovacuum_vacuum_scale_factor=0.05'));
  console.log('forecast-history-easy: ok');
})().catch(e => { console.error(e); process.exit(1); });
