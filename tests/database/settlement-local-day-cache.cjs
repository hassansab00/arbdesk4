const {PGlite}=require('@electric-sql/pglite');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.join(__dirname,'../..');
(async()=>{
 const db=new PGlite();const q=async(sql,args=[])=>(await db.query(sql,args)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role;
 create schema arbdesk_private;create schema cron;
 create table ingest_log(log_id bigserial primary key,job text,status text,detail jsonb,logged_at timestamptz default clock_timestamp());
 create function log_ingest(text,text,int,jsonb) returns void language sql as $$insert into public.ingest_log(job,status,detail) values($1,$2,$4)$$;
 create table cron.job(jobid bigserial primary key,jobname text unique,schedule text,command text);
 create function cron.schedule(text,text,text) returns bigint language plpgsql as $$declare n bigint;begin insert into cron.job(jobname,schedule,command) values($1,$2,$3) on conflict(jobname) do update set schedule=excluded.schedule,command=excluded.command returning jobid into n;return n;end$$;
 create function cron.unschedule(bigint) returns boolean language plpgsql as $$begin delete from cron.job where jobid=$1;return found;end$$;
 insert into cron.job(jobname,schedule,command) values('fast','42 * * * *','select 1'),('research','47 3,9,15,21 * * *','select 2');
 create table input_data(id int primary key,value int);insert into input_data values(1,10);
 create table refresh_counts(kind text primary key,n int);insert into refresh_counts values('fast',0),('status',0);
 create function public.refresh_page_cache() returns jsonb language plpgsql as $$begin update refresh_counts set n=n+1 where kind='fast';return '{"fast":true}'::jsonb;end$$;
 create function public.refresh_page_status() returns jsonb language plpgsql as $$begin update public.refresh_counts set n=n+1 where kind='status';return '{}'::jsonb;end$$;`);
 const targets=['mv_city_hit_history','mv_prediction_hindsight','mv_checkpoint_scoreboard'];
 for(const name of [...targets,'mv_calibration'])await db.exec(`create materialized view ${name} as select * from input_data;create unique index ${name}_key on ${name}(id)`);
 await db.exec(fs.readFileSync(root+'/sql/ad4_page_cache_requests.sql','utf8'));
 const file=fs.readdirSync(root+'/supabase/migrations').find(x=>x.endsWith('_settlement_local_day_cache.sql'));
 const migration=fs.readFileSync(root+'/supabase/migrations/'+file,'utf8');
 await db.exec(migration);await db.exec(migration);
 const receipt=async id=>(await q('select public.page_cache_refresh_status($1) r',[id]))[0].r;
 const run=async id=>q('select arbdesk_private.run_page_cache_request($1)',[id]);
 const fast='00000000-0000-0000-0000-000000000001',settlement='00000000-0000-0000-0000-000000000002';
 await q('select public.request_page_cache_refresh($1)',[fast]);await run(fast);
 assert.deepEqual((await receipt(fast)).detail.ms,{fast:true},'existing fast requests retain their original complete result');
 assert.equal((await q("select n from refresh_counts where kind='fast'"))[0].n,1);
 await assert.rejects(q('select public.request_settlement_cache_refresh($1)',[fast]),/scope differs/);
 await db.exec('update input_data set value=11');
 assert.equal((await q('select public.request_settlement_cache_refresh($1) r',[settlement]))[0].r.status,'queued');
 await q('select public.request_settlement_cache_refresh($1)',[settlement]);
 assert.equal((await q("select count(*)::int n from ingest_log where status='queued' and detail->>'scope'='settlement'"))[0].n,1);
 await run(settlement);
 const done=await receipt(settlement);assert.equal(done.status,'ok');
 assert.deepEqual(Object.keys(done.detail.ms).sort(),[...targets].sort());
 for(const name of targets)assert.equal((await q(`select value from ${name}`))[0].value,11);
 assert.equal((await q('select value from mv_calibration'))[0].value,10,'other research pages retain their scheduled cadence');
 assert.equal((await q("select n from refresh_counts where kind='fast'"))[0].n,1);
 assert.equal((await q("select n from refresh_counts where kind='status'"))[0].n,1);
 await run(settlement);assert.deepEqual(await receipt(settlement),done,'terminal replay cannot refresh again');
 for(const role of ['anon','authenticated'])assert.equal((await q("select has_function_privilege($1,'public.request_settlement_cache_refresh(uuid)','execute') allowed",[role]))[0].allowed,false);
 assert.equal((await q("select has_function_privilege('service_role','public.request_settlement_cache_refresh(uuid)','execute') allowed"))[0].allowed,true);
 // Contention keeps one bounded request, with no recurring schedule added.
 await db.exec(`create or replace function arbdesk_private.refresh_settlement_pages() returns jsonb language sql as $$select '{"skipped":"refresh already running"}'::jsonb$$`);
 const blocked='00000000-0000-0000-0000-000000000003';await q('select public.request_settlement_cache_refresh($1)',[blocked]);
 for(let i=0;i<3;i++){await run(blocked);assert.equal((await receipt(blocked)).status,'waiting');}
 await run(blocked);assert.equal((await receipt(blocked)).status,'error');
 assert.equal((await q("select count(*)::int n from cron.job where jobname like 'ad4_page_cache_%'"))[0].n,0);
 assert.deepEqual(await q('select jobname,schedule,command from cron.job order by jobname'),[
  {jobname:'fast',schedule:'42 * * * *',command:'select 1'},
  {jobname:'research',schedule:'47 3,9,15,21 * * *',command:'select 2'}]);
 await db.close();console.log('PASS settlement pages: targeted refresh, old fast parity, durable retry/replay, unchanged schedules and service-only request');
})().catch(e=>{console.error(e);process.exit(1)});
