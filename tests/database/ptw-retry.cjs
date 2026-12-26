// PTW retries (20261225090000): a refused training input or a refused fit may be tried again as a
// new row with the next attempt, bounded, and never after a complete input or a fitted state.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const dir=path.join(__dirname,'../../supabase/migrations');
const base=fs.readFileSync(path.join(dir,'20261224100000_ptw_fitted_weather.sql'),'utf8');
const retry=fs.readFileSync(path.join(dir,'20261225090000_ptw_retry_after_refusal.sql'),'utf8');
const ahead=fs.readFileSync(path.join(dir,'20270101090000_ptw_cycles_before_the_freeze.sql'),'utf8');

(async()=>{
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
 create schema arbdesk_private;
 create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
  $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;
 create function public.ad4_probs_sum(p jsonb) returns numeric language sql immutable set search_path='' as
  $$select coalesce(sum((v)::numeric),0) from jsonb_each_text(p) as e(k,v)$$;
 create table public.cities(city_key text primary key,timezone text);grant select on public.cities to service_role;`);
 await db.exec(base);
 // A row saved before the retry migration keeps attempt 1.
 await q(`insert into ptw_inputs(city_key,target_date,policy_version,purpose,cycle_policy,complete,families,attempts,maxima_c,input_sha256,captured_at)
  values('a','2026-12-17','v','training_backfill','b',false,'{}','[{"refusal":"ReadTimeout"}]','{}','h',now())`);
 const schemaSQL=`select conname from pg_constraint where conrelid in ('public.ptw_inputs'::regclass,'public.ptw_fits'::regclass) order by 1`;
 await db.exec(retry);const once=await q(schemaSQL);await db.exec(retry);
 assert.deepEqual(await q(schemaSQL),once,'the retry migration is idempotent');
 assert.equal((await q(`select attempt from ptw_inputs`))[0].attempt,1,'an existing row is attempt 1');
 assert.ok(!once.some(c=>/_key$/.test(c.conname)),'the old one-row-per-key uniques are gone');
 await db.exec('set role service_role');

 const inp=(day,attempt,complete,purpose='training_backfill')=>q(`insert into ptw_inputs(city_key,target_date,policy_version,purpose,cycle_policy,complete,families,attempts,maxima_c,features,source_hashes,input_sha256,captured_at,attempt)
  values('a',$1,'v',$2,'b',$3,'{}','[]','{}',${complete?"(select jsonb_agg(0) from generate_series(1,11)),'[\"x\",\"y\",\"z\"]'":'null,null'},'h',now(),$4)`,[day,purpose,complete,attempt]);
 await inp('2026-12-17',2,false);
 await assert.rejects(inp('2026-12-17',2,false),/ptw_inputs_key_attempt/,'one row per attempt');
 await assert.rejects(inp('2026-12-17',4,true),/a retry follows an incomplete attempt/,'no skipping attempts');
 await inp('2026-12-17',3,true);
 await assert.rejects(inp('2026-12-17',4,false),/already has a complete input|a retry follows an incomplete attempt/,'never retried once complete');
 await inp('2026-12-16',1,false);await inp('2026-12-16',2,false);await inp('2026-12-16',3,false);await inp('2026-12-16',4,false);
 await assert.rejects(inp('2026-12-16',5,false),/ptw_inputs_attempt_bounds/,'at most 4 attempts');
 await inp('2026-12-15',1,false,'forecast');
 await assert.rejects(inp('2026-12-15',2,false,'forecast'),/only a training backfill is retried/,'a forecast is never retried');

 const fit=(attempt,status,cutoff)=>q(`insert into ptw_fits(policy_version,model_version,fit_for_target,fit_cutoff,status,refusal,roster,row_count,date_count,training_keys,state,state_sha256,latest_label_at,engine_manifest_sha256,attempt)
  values('v','m','2026-12-22',$1::timestamptz,$2,${status==='refused'?"'Insufficient'":'null'},'{a}',10,2,'[]',${status==='fitted'?"'{}','h',$1::timestamptz-interval '1 day'":'null,null,null'},'h',$3)`,[cutoff,status,attempt]);
 await fit(1,'refused','2026-12-21T00:36:00Z');
 await assert.rejects(fit(2,'refused','2026-12-21T00:30:00Z'),/a retry follows an earlier refused attempt/,'a retry has a later cutoff');
 await fit(2,'fitted','2026-12-21T01:36:00Z');
 await assert.rejects(fit(3,'refused','2026-12-21T02:36:00Z'),/a retry follows an earlier refused attempt|already has a fitted state/,'nothing after a fitted state');
 await assert.rejects(fit(1,'refused','2026-12-21T03:36:00Z'),/ptw_fits_target_attempt/,'one row per attempt');
 const fitOn=(target,attempt,hour)=>q(`insert into ptw_fits(policy_version,model_version,fit_for_target,fit_cutoff,status,refusal,roster,row_count,date_count,training_keys,engine_manifest_sha256,attempt)
  values('v','m',$1,'2026-12-21T00:00:00Z'::timestamptz+make_interval(hours=>$2),'refused','Insufficient','{a}',1,1,'[]','h',$2)`,[target,hour]);
 for(let n=1;n<=24;n++)await fitOn('2026-12-23',n,n);
 await assert.rejects(fitOn('2026-12-23',25,25),/ptw_fits_attempt_bounds/,'at most 24 attempts');

 // Cycles saved before the freeze (20270101090000).
 await assert.rejects(inp('2026-12-14',1,false,'forecast_ahead'),/check constraint/,'not a purpose before the migration');
 await db.exec('reset role');await db.exec(ahead);const after=await q(schemaSQL);await db.exec(ahead);
 assert.deepEqual(await q(schemaSQL),after,'the ahead migration is idempotent');
 await db.exec('set role service_role');
 await inp('2026-12-14',1,false,'forecast_ahead');await inp('2026-12-14',2,true,'forecast_ahead');
 await assert.rejects(inp('2026-12-14',3,true,'forecast_ahead'),/a retry follows an incomplete attempt/,'never retried once complete');
 await inp('2026-12-14',1,false,'forecast');
 await assert.rejects(inp('2026-12-14',2,true,'forecast'),/a forecast input is not retried/);
 await assert.rejects(inp('2026-12-14',1,true,'other'),/check constraint/);
 await inp('2026-12-13',1,false);await inp('2026-12-13',2,true);

 await db.exec('reset role');
 for(const t of ['ptw_fits','ptw_inputs'])await assert.rejects(q(`update ${t} set attempt=9`),/Append-only/);
 console.log('ptw retry contracts passed');
})().catch(e=>{console.error(e);process.exit(1);});
