// PolyTherm fitted weather (ad4-ptw-d1eve-v1): a forecast is written only inside the city's own
// 75-minute d1_eve window, never backdated, never edited, and never readable by the public key.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const migration=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261224100000_ptw_fitted_weather.sql'),'utf8');

// A fixed-offset zone whose local clock reads 18:mm now (inside the window) and one that reads 20:mm (past it).
const zoneAt=(localHour)=>{let o=localHour-new Date().getUTCHours();if(o>14)o-=24;if(o<-12)o+=24;
 return o===0?'UTC':`Etc/GMT${o>0?'-':'+'}${Math.abs(o)}`;};

(async()=>{
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
 create schema arbdesk_private;
 create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
  $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;
 create function public.ad4_probs_sum(p jsonb) returns numeric language sql immutable set search_path='' as
  $$select coalesce(sum((v)::numeric),0) from jsonb_each_text(p) as e(k,v)$$;
 create table public.cities(city_key text primary key,timezone text);grant select on public.cities to service_role;`);
 await q(`insert into cities values('ontime',$1),('late',$2)`,[zoneAt(18),zoneAt(20)]);
 const schemaSQL=`select c.relname,a.attname,a.atttypid,a.attnotnull from pg_class c join pg_attribute a on a.attrelid=c.oid
  where c.relnamespace='public'::regnamespace and c.relname like 'ptw_%' and a.attnum>0 order by 1,2`;
 await db.exec(migration);const once=await q(schemaSQL);await db.exec(migration);
 assert.deepEqual(await q(schemaSQL),once,'the migration is idempotent');
 assert.ok(once.length>0);

 const day=(await q(`select ((clock_timestamp() at time zone $1)::date+1)::text d`,[zoneAt(18)]))[0].d;
 const lateDay=(await q(`select ((clock_timestamp() at time zone $1)::date+1)::text d`,[zoneAt(20)]))[0].d;
 await db.exec('set role service_role');
 const input=(await q(`insert into ptw_inputs(city_key,target_date,policy_version,purpose,cycle_policy,complete,families,attempts,
  maxima_c,features,source_hashes,input_sha256,captured_at)
  values('ontime',$1,'ad4-ptw-d1eve-v1','forecast','available-at-freeze',true,'["a","b","c"]','[]','{"a":30,"b":31,"c":29}',
  (select jsonb_agg(0) from generate_series(1,11)),'["x","y","z"]',repeat('a',64),clock_timestamp()) returning input_id`,[day]))[0].input_id;
 await assert.rejects(q(`insert into ptw_inputs(city_key,target_date,policy_version,purpose,cycle_policy,complete,families,attempts,
  maxima_c,features,source_hashes,input_sha256,captured_at)
  values('ontime',$1,'v','forecast','p',true,'[]','[]','{}','[1,2]','["x","y","z"]','h',clock_timestamp())`,[day]),
  /ptw_inputs_complete_has_features/,'a complete input carries all 11 features');
 await assert.rejects(q(`insert into ptw_fits(policy_version,model_version,fit_for_target,fit_cutoff,status,roster,row_count,date_count,
  training_keys,state,state_sha256,latest_label_at,engine_manifest_sha256)
  values('v','m',$1,clock_timestamp()-interval '1 hour','fitted','{ontime}',60,7,'[]','{}','h',clock_timestamp(),'h')`,[day]),
  /ptw_fits_fitted_has_state/,'a fit may not use a label verified after its cutoff');
 const fit=(await q(`insert into ptw_fits(policy_version,model_version,fit_for_target,fit_cutoff,status,roster,row_count,date_count,
  training_keys,state,state_sha256,latest_label_at,engine_manifest_sha256)
  values('ad4-ptw-d1eve-v1','m',$1,clock_timestamp()-interval '1 hour','fitted','{ontime}',60,7,'[]','{}','h',
  clock_timestamp()-interval '2 hours','h') returning fit_id`,[day]))[0].fit_id;
 const fresh=(await q(`insert into ptw_fits(policy_version,model_version,fit_for_target,fit_cutoff,status,roster,row_count,date_count,
  training_keys,state,state_sha256,latest_label_at,engine_manifest_sha256)
  values('other','m',$1,clock_timestamp()+interval '1 minute','fitted','{ontime}',60,7,'[]','{}','h',
  clock_timestamp()-interval '2 hours','h') returning fit_id`,[day]))[0].fit_id;

 const insert=(o={})=>{const r={city:'ontime',day,local:`${day}`,sched:null,cutoff:'now',fit,input,model:'fitted-weather',
  probs:{b1:.25,b2:.75},pick:'b2',why:null,policy:'ad4-ptw-d1eve-v1',...o};
  return q(`insert into ptw_forecasts(city_key,target_date,policy_version,model_version,model,local_freeze_time,scheduled_at,cutoff_at,
   fit_id,input_id,probs,pick_band_id,pick_prob,ladder,engine_manifest_sha256,block_reason)
   select $1,$2::date,$12,'m',$7,coalesce($3::timestamp,$2::date-1+time '18:00'),
    coalesce($4::timestamptz,($2::date-1+time '18:00') at time zone c.timezone),
    case when $5='now' then clock_timestamp() else $5::timestamptz end,$6,$8,$9,$10,
    case when $10::text is null then null else 0.75 end,case when $9::jsonb is null then null else '[{"band_id":"b1"},{"band_id":"b2"}]'::jsonb end,'h',$11
   from cities c where c.city_key=$1 returning *`,
   [r.city,r.day,r.local==day?null:r.local,r.sched,r.cutoff,r.fit,r.model,r.input,r.probs&&JSON.stringify(r.probs),r.pick,r.why,r.policy]);};

 await assert.rejects(insert({local:`${day} 17:00`}),/not the city-local d1_eve freeze/);
 await assert.rejects(insert({sched:'2020-01-01T00:00:00Z'}),/not the city-local d1_eve freeze/);
 await assert.rejects(insert({city:'late',day:lateDay}),/outside the city-local d1_eve window/,'a late wake cannot write the evening row');
 await assert.rejects(insert({cutoff:'2020-01-01T00:00:00Z'}),/backdated or future cutoff/);
 await assert.rejects(insert({cutoff:new Date(Date.now()+60000).toISOString()}),/backdated or future cutoff/);
 await assert.rejects(insert({fit:fresh}),/fit is not older/);
 await assert.rejects(insert({probs:{b1:.2,b2:.7}}),/ptw_forecasts_made_has_ladder/,'a made forecast is a full ladder');
 await assert.rejects(insert({pick:'b9'}),/ptw_forecasts_made_has_ladder/,'the pick is on the ladder');
 await assert.rejects(insert({model:'missing',probs:null,pick:null,fit:null,input:null}),/ptw_forecasts_missing_says_why/);
 const made=(await insert())[0];
 assert.ok(made.frozen_at,'frozen_at is the database receipt');
 await assert.rejects(insert(),/duplicate key/,'one forecast per city-day and policy');
 const blocked=(await insert({policy:'blocked-row',model:'missing',probs:null,pick:null,fit:null,input:null,why:'no single market'}))[0];
 assert.equal(blocked.block_reason,'no single market');

 await assert.rejects(q(`update ptw_forecasts set pick_band_id='b1'`),/permission denied/);
 await db.exec('reset role');
 for(const t of ['ptw_forecasts','ptw_fits','ptw_inputs']){
  await assert.rejects(q(`update ${t} set policy_version='x'`),/Append-only/);
  await assert.rejects(q(`delete from ${t}`),/Append-only/);
  await assert.rejects(q(`truncate ${t} cascade`),/Append-only/);
 }
 for(const role of ['anon','authenticated']){
  await db.exec(`set role ${role}`);
  for(const t of ['ptw_forecasts','ptw_fits','ptw_inputs'])await assert.rejects(q(`select * from ${t}`),/permission denied/);
  await db.exec('reset role');
 }
 assert.equal((await q('select count(*)::int n from ptw_forecasts'))[0].n,2);
 console.log('ptw fitted weather contracts passed');
})().catch(e=>{console.error(e);process.exit(1);});
