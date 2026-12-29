const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// The job log keeps 9 days, but the page refreshes v_outcome_pipeline reads
// keep 16; the band index is smaller and refuses the same rows (29 Dec).
const SQL = read('sql/ad4_shorter_log_smaller_indexes.sql');
assert.equal(read('supabase/migrations/20270106090000_shorter_log_smaller_indexes.sql'), SQL);

(async () => {
  const db = new PGlite();
  const all = async q => (await db.query(q)).rows;
  const one = async q => (await all(q))[0];
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls; set timezone='UTC';
    create schema arbdesk_private;
    create table public.ingest_log(log_id bigserial primary key,job text,started_at timestamptz,finished_at timestamptz,
      status text,rows_written integer,detail jsonb,rows integer,logged_at timestamptz default now());
    create table public.bands(band_id text primary key,condition_id text);
    create unique index uq_bands_condition on public.bands(condition_id) where condition_id is not null;
    create table public.weather_forecasts(city_key text,for_date date,lead_days int,run_at timestamptz);
    create index phase1d_forecast_city_date on weather_forecasts(city_key,for_date,run_at desc);
    create index ad4_ix_fc_city_date_lead_run on weather_forecasts(city_key,for_date,lead_days,run_at desc);
    insert into bands select 'b'||g,case when g%50<>0 then '0x'||md5(g::text)||md5((g+1)::text) end from generate_series(1,5000) g;
    insert into ingest_log(job,status,detail,started_at,finished_at,logged_at)
      select j,'ok','{"a":1}',t,t,t from unnest(array['refresh_page_cache','edges','P6.1_clock']) j,
        lateral (select now()-make_interval(days=>g)-interval '1 hour' t from generate_series(0,30) g) x order by t;`);
  await db.exec(read('sql/ad4_job_log_stable_cutoff.sql').replace(/insert into public\.job_sla[\s\S]*?;/, ''));
  const before = (await one(`select pg_relation_size('uq_bands_condition') s`)).s;
  await db.exec(SQL); await db.exec(SQL);

  const prune = async a => (await one(`select public.prune_ingest_log(${a}) r`)).r;
  assert.equal((await prune('8,true')).ok, false);
  const dry = await prune('9,true');
  assert.equal((await prune(`9,false,null,${dry.would_delete}`)).deleted, dry.would_delete);
  // v_outcome_pipeline reads from the midnight 15 days back: nothing it reads left.
  const oldest = Object.fromEntries((await all(`select job,max(extract(day from now()-logged_at))::int d from ingest_log group by 1`)).map(r => [r.job, r.d]));
  // A row leaves when the run that superseded it is past the cutoff too.
  assert.deepEqual(oldest, { refresh_page_cache: 15, edges: 9, 'P6.1_clock': 9 });

  // One night's two job log datasets never offer the same row.
  await db.exec(`create view public.v_prunable_job_log_details as select 1::bigint log_id,null::text job,null::text status,null::timestamptz logged_at,
    null::timestamptz prunable_after,null::text detail_sha256,null::text detail_moved,null::text detail_moved_sha256`);
  await db.exec(SQL);
  await db.exec(`insert into ingest_log(job,status,detail,started_at,finished_at,logged_at)
      select 'edges','ok','{"a":1}',t,t,t from (select now()-make_interval(days=>g)-interval '2 hours' t from generate_series(5,20) g) x order by t`);
  assert.equal((await one(`select count(*)::int n from v_prunable_job_log_details d join v_prunable_ingest_log p using(log_id)
     where p.prunable_after<now()-interval '9 days'`)).n, 0);
  assert.ok((await one(`select count(*)::int n from v_prunable_job_log_details where logged_at<now()-interval '3 days'`)).n > 0);

  // ---- the band index
  assert.equal((await one(`select to_regclass('uq_bands_condition') r`)).r, null);
  assert.ok((await one(`select pg_relation_size('bands_condition_id_once') s`)).s < before * 0.75);
  const taken = (await one(`select condition_id c from bands where band_id='b1'`)).c;
  await assert.rejects(db.exec(`insert into bands values('dup','${taken}')`), /bands_condition_id_once/);
  await assert.rejects(db.exec(`update bands set condition_id='${taken}' where band_id='b2'`), /bands_condition_id_once/);
  await db.exec(`insert into bands values('n1',null),('n2',null)`);
  // the writer's own form: an upsert on band_id
  await db.exec(`insert into bands values('b1','${taken}') on conflict(band_id) do update set condition_id=excluded.condition_id`);
  await db.exec('analyze bands; set enable_seqscan=off');
  assert.match(JSON.stringify(await all(`explain select * from bands where condition_id='${taken}'`)), /bands_condition_id_once/);
  assert.match(JSON.stringify(await all(`explain select * from bands where condition_id=any(array['${taken}','x'])`)), /bands_condition_id_once/);
  assert.equal((await one(`select to_regclass('phase1d_forecast_city_date') r`)).r, null);
  await db.close(); console.log('shorter job log and smaller index contracts passed');
})().catch(e => { console.error(e); process.exit(1); });
