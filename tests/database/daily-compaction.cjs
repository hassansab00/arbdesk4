const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');

// Every day the tables with empty space are rewritten, and what failed is
// named; receipts nothing reads and forecast days past 30 leave (29 Dec).
const SQL = read('sql/ad4_daily_compaction.sql');
assert.equal(read('supabase/migrations/20270105090000_daily_compaction.sql'), SQL);
const THRICE = read('sql/ad4_compaction_three_times_a_day.sql');
assert.equal(read('supabase/migrations/20270108120000_compaction_three_times_a_day.sql'), THRICE);
const SIX = read('sql/ad4_compaction_six_times_a_day.sql');
assert.equal(read('supabase/migrations/20270108150000_compaction_six_times_a_day.sql'), SIX);
const AFTER = read('sql/ad4_compaction_after_the_archive.sql');
assert.equal(read('supabase/migrations/20270108160000_compaction_after_the_archive.sql'), AFTER);
const GUARDED = read('sql/ad4_guarded_payload_strips.sql');
const at = GUARDED.indexOf('create or replace function arbdesk_private.immutable_record()');
const GUARD = GUARDED.slice(at, GUARDED.indexOf('$fn$;', at) + 5);
const MORE = read('sql/ad4_more_payload_strips.sql');
const from = MORE.indexOf('create table if not exists public.archived_more_payload_parts');
const PARTS = MORE.slice(from, MORE.indexOf('grant select on public.archived_more_payload_parts to service_role;'));

(async () => {
  const db = new PGlite();
  const one = async q => (await db.query(q)).rows[0];
  const all = async q => (await db.query(q)).rows;
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls; set timezone='UTC';
    create schema arbdesk_private; create schema extensions; create schema cron; ${GUARD}
    create table public.proprietary_data_manifests(dataset text);
    create table public.job_sla(job text primary key,cadence_minutes int,cadence text,scheduled_by text);
    create table cron.job(jobid bigserial primary key,jobname text unique,schedule text,command text);
    create table cron.job_run_details(jobid bigint,command text,status text,return_message text,start_time timestamptz);
    create function cron.schedule(n text,s text,c text) returns bigint language sql as
      $$insert into cron.job(jobname,schedule,command) values(n,s,c) on conflict(jobname) do update set schedule=s,command=c returning jobid$$;
    create function cron.unschedule(i bigint) returns boolean language sql as $$delete from cron.job where jobid=i returning true$$;
    -- what pgstattuple_approx would say, by name
    create table public.fake_free(rel text primary key,free bigint);
    create function extensions.pgstattuple_approx(r regclass) returns table(approx_free_space bigint,dead_tuple_len bigint)
      language sql as $$select coalesce((select free from public.fake_free where rel=(select relname from pg_class where oid=r)),0),0::bigint$$;
    create table public.full_one(x text); create table public.holey(x text); create table public.holier(x text); create table public.tiny(x text);
    insert into full_one select repeat(md5(g::text),20) from generate_series(1,6000) g;
    insert into holey select * from full_one; insert into holier select * from full_one; insert into tiny values('a');
    insert into fake_free values('full_one',300000),('holey',1500000),('holier',2500000),('tiny',9000000);
    create table public.prediction_checkpoints(checkpoint_id uuid primary key);
    ${PARTS}
    create table public.cities(city_key text);
    create table public.derived_forecast_latest(city_key text,for_date date,model text,lead_days int,forecast_max_c numeric,run_at timestamptz,frozen_at timestamptz default now());
    create table public.derived_forecast_latest_days(city_key text,for_date date,primary key(city_key,for_date));
    create view public.v_prunable_forecast_latest as select jsonb_build_array(city_key,for_date,model,lead_days)::text forecast_latest_key,* from derived_forecast_latest;
    create view public.v_forecast_convergence_all_live with (security_invoker=true) as
      select city_key,for_date,model,lead_days from derived_forecast_latest where for_date>=current_date-45 and for_date<=current_date+16;
    insert into derived_forecast_latest select 'x',current_date-g,'gfs',1,20,now(),now()-interval '3 days' from generate_series(1,50) g;`);
  await db.exec(SQL); await db.exec(SQL);
  await db.exec(THRICE); await db.exec(THRICE); await db.exec(SIX); await db.exec(SIX); await db.exec(AFTER); await db.exec(AFTER);

  // ---- the plan ---------------------------------------------------------
  assert.equal((await one(`select schedule from cron.job where jobname='ad4_compaction_plan'`)).schedule, '20 5 * * *');
  const plans = await all(`select jobname,schedule,command from cron.job where jobname like 'ad4_compaction_plan%' and jobname<>'ad4_compaction_plan_first' order by jobname`);
  assert.deepEqual(plans.map(p => [p.jobname, p.schedule]), [['ad4_compaction_plan', '20 5 * * *'],
    ['ad4_compaction_plan_after_archive', '14 3 * * *'], ['ad4_compaction_plan_afternoon', '50 15 * * *'],
    ['ad4_compaction_plan_before_archive', '50 0 * * *'], ['ad4_compaction_plan_evening', '50 21 * * *'], ['ad4_compaction_plan_morning', '50 9 * * *']]);
  assert.equal(new Set(plans.map(p => p.command)).size, 1, 'one plan, six times');
  await db.exec(`insert into cron.job_run_details values
      (1,'VACUUM (FULL, ANALYZE) public.holier','failed','deadlock detected',now()-interval '3 hours'),
      (2,'VACUUM (FULL, ANALYZE) public.holey','succeeded','VACUUM',now()-interval '3 hours'),
      (3,'VACUUM (FULL, ANALYZE) public.old','failed','old',now()-interval '3 days');
    select cron.schedule('ad4_compact_9','1 1 1 1 *','VACUUM (FULL, ANALYZE) public.gone');
    select cron.schedule('ad4_rewrite_fin_e_1','1 1 31 12 *','VACUUM (FULL, ANALYZE) public.holey')`);
  const plan = (await one(`select arbdesk_private.plan_daily_compaction('2027-01-02 05:28:00+00') d`)).d;
  assert.equal(plan.planned, 2);
  assert.deepEqual(plan.tables.map(t => t.table), ['public.holier', 'public.holey'], 'most empty first; full and small tables are left');
  assert.deepEqual(plan.failed_since.map(f => f.message), ['deadlock detected']);
  const jobs = await all(`select jobname,schedule,command from cron.job where jobname ~ 'compact_|fin_' order by 1`);
  assert.deepEqual(jobs.map(j => [j.jobname, j.schedule]),
    [['ad4_compact_1', '28 5 2 1 *'], ['ad4_compact_2', '50 5 2 1 *'], ['ad4_rewrite_fin_e_1', '1 1 31 12 *']],
    'never in minutes 30-49; its own old jobs go, others stay');
  assert.equal(jobs[0].command, 'VACUUM (FULL, ANALYZE) public.holier');

  // ---- the receipts -----------------------------------------------------
  const kept = '00000000-0000-0000-0000-000000000001', left = '00000000-0000-0000-0000-000000000002';
  await db.exec(`insert into prediction_checkpoints values('${kept}')`);
  const part = (ds, key, col, days, ago, keys) => db.query(`insert into archived_more_payload_parts values
    ($1,$2,$3,current_date-$4::int,$5,repeat('a',64),repeat('a',64),5,now()-make_interval(days=>$6))`, [ds, key, col, days, keys, ago]);
  await part('evidence_raw_payloads', 'e1', 'raw_payload', 20, 3, null);
  await part('evidence_raw_payloads', 'e2', 'raw_payload', 20, 0, null);
  await part('checkpoint_context_payloads', kept, 'predictive_context', 12, 11, ['forecast_input']);
  await part('checkpoint_context_payloads', left, 'predictive_context', 12, 11, ['forecast_input']);
  await part('checkpoint_context_payloads', left.replace(/2$/, '3'), 'predictive_context', 8, 7, ['forecast_input']);
  const prune = async a => (await one(`select public.prune_more_payload_receipts(${a}) r`)).r;
  assert.equal((await prune('0,true')).ok, false); assert.equal((await prune('1,false')).ok, false);
  assert.equal((await prune('1,true')).would_delete, 2);
  assert.equal((await prune('1,false,null,3')).ok, false);
  assert.equal((await prune('1,false,null,2')).deleted, 2);
  assert.deepEqual((await all(`select row_key from archived_more_payload_parts order by 1`)).map(r => r.row_key), [kept, left.replace(/2$/, '3'), 'e2']);
  await assert.rejects(db.exec(`delete from archived_more_payload_parts`), 'still append-only to everyone else');

  // ---- the forecast page ------------------------------------------------
  assert.equal((await one(`select count(*)::int n from v_forecast_convergence_all_live`)).n, 30);
  assert.deepEqual((await one(`select reloptions o from pg_class where relname='v_forecast_convergence_all_live'`)).o, ['security_invoker=true']);
  const latest = async a => (await one(`select public.prune_forecast_latest(${a}) r`)).r;
  assert.equal((await latest('30,true')).ok, false);
  assert.equal((await latest('31,true')).would_delete, 19);
  assert.equal((await latest('31,false,null,19')).deleted, 19);
  assert.equal((await one(`select count(*)::int n from v_forecast_convergence_all_live`)).n, 30, 'the page loses nothing');
  assert.equal((await one(`select count(*)::int n from derived_forecast_latest_days`)).n, 19);
  await db.close(); console.log('daily compaction contracts passed');
})().catch(e => { console.error(e); process.exit(1); });
