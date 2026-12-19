// PolyTherm fitted weather against settlement: ptw_score() scores only confirmed venue winners,
// the way fact_checkpoint_outcome scores ArbDesk4, keeps ArbDesk4's d1_eve call and market favourite
// beside it, never rescores, and v_ptw_accuracy / _reliability / _coverage say what was measured.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const mig=f=>fs.readFileSync(path.join(__dirname,'../../supabase/migrations',f),'utf8');
const zoneAt=(h)=>{let o=h-new Date().getUTCHours();if(o>14)o-=24;if(o<-12)o+=24;return o===0?'UTC':`Etc/GMT${o>0?'-':'+'}${Math.abs(o)}`;};
const close=(a,b,msg)=>assert.ok(Math.abs(Number(a)-b)<1e-6,`${msg}: ${a} vs ${b}`);

(async()=>{
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 const zone=zoneAt(18);
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
 create schema arbdesk_private;
 create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
  $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;
 create function public.ad4_probs_sum(p jsonb) returns numeric language sql immutable set search_path='' as
  $$select coalesce(sum((v)::numeric),0) from jsonb_each_text(p) as e(k,v)$$;
 create table public.cities(city_key text primary key,timezone text,status text);
 create table public.canonical(market_id text,city_key text,resolution_date date,unit text);
 create view public.v_canonical_markets as select * from public.canonical;
 create table public.resolution(market_id text,city_key text,resolution_date date,resolution_state text,winning_band_id text,confirmed_at timestamptz);
 create view public.v_venue_market_resolution as select * from public.resolution;
 create table public.fact_checkpoint_outcome(checkpoint_id uuid primary key,city_key text,target_date date,checkpoint text,
  decided_at timestamptz,hit boolean,model_prob_on_winner numeric,brier_model numeric,log_loss_model numeric,market_top_band_id text,
  market_hit boolean,market_complete boolean,market_prob_on_winner numeric,brier_market numeric,log_loss_market numeric);
 grant select on public.cities,public.canonical,public.v_canonical_markets,public.resolution,public.v_venue_market_resolution,
  public.fact_checkpoint_outcome to service_role;`);
 const cities=['a','b','c','d','e','f'];
 for(const c of cities)await q(`insert into cities values($1,$2,$3)`,[c,zone,c==='f'?'retired':'active']);
 await db.exec(mig('20261224100000_ptw_fitted_weather.sql'));
 const before=await q(`select count(*) n from pg_attribute where attrelid='public.ptw_forecasts'::regclass`);
 await db.exec(mig('20261224110000_ptw_accuracy.sql'));await db.exec(mig('20261224110000_ptw_accuracy.sql'));
 assert.deepEqual(await q(`select count(*) n from pg_attribute where attrelid='public.ptw_forecasts'::regclass`),before,'forecasts untouched');
 const day=(await q(`select ((clock_timestamp() at time zone $1)::date+1)::text d`,[zone]))[0].d;
 for(const c of ['a','b','c','d','e','g'])await q(`insert into canonical values($1,$2,$3::date,'C')`,['m'+c,c,day]);
 await q(`insert into canonical values('mf','f',$1::date,'F')`,[day]);

 await db.exec('set role service_role');
 const input=(await q(`insert into ptw_inputs(city_key,target_date,policy_version,purpose,cycle_policy,complete,families,attempts,
  maxima_c,input_sha256,captured_at) values('a',$1,'v','forecast','p',false,'[]','[]','{"a":30}','h',clock_timestamp())
  returning input_id`,[day]))[0].input_id;
 const fit=(await q(`insert into ptw_fits(policy_version,model_version,fit_for_target,fit_cutoff,status,roster,row_count,date_count,
  training_keys,state,state_sha256,latest_label_at,engine_manifest_sha256) values('v','m',$1,clock_timestamp()-interval '1 hour',
  'fitted','{a}',60,7,'[]','{}','h',clock_timestamp()-interval '2 hours','h') returning fit_id`,[day]))[0].fit_id;
 const ladder=JSON.stringify([{band_id:'w'},{band_id:'x'},{band_id:'y'}]);
 const forecast=(city,o={})=>q(`insert into ptw_forecasts(city_key,target_date,policy_version,model_version,model,market_id,
   local_freeze_time,scheduled_at,cutoff_at,fit_id,input_id,probs,pick_band_id,pick_prob,raw08_band_id,ladder,engine_manifest_sha256,block_reason)
   select $1,$2::date,'ad4-ptw-d1eve-v1','m',$3,$4,$2::date-1+time '18:00',($2::date-1+time '18:00') at time zone c.timezone,
   clock_timestamp(),$5,$6,$7,$8,case when $8::text is null then null else 0.6 end,$9,$10,'h',$11 from cities c where c.city_key=$1 returning forecast_id`,
   [city,day,o.model||'fitted-weather','m'+city,o.model==='missing'?null:fit,o.model==='missing'?null:input,
    o.model==='missing'?null:JSON.stringify({w:.6,x:.3,y:.1}),o.model==='missing'?null:'w',o.raw08||null,
    o.model==='missing'?null:ladder,o.why||null]);
 for(const c of ['a','b','c','d'])await forecast(c,{raw08:c==='a'?'x':'y'});
 await forecast('e',{model:'missing',why:'ladder refused: gap'});
 await forecast('f');
 await db.exec('reset role');
 const now=`clock_timestamp()`;
 await q(`insert into resolution values('ma','a',$1,'confirmed','w',${now}),('mb','b',$1,'confirmed','y',${now}),
   ('mc','c',$1,'confirmed','z',${now}-interval '4 days'),('md','d',$1,'disputed',null,${now}-interval '9 days'),
   ('mf','f',$1,'confirmed','x',${now}-interval '9 days')`,[day]);
 await q(`insert into fact_checkpoint_outcome values
   ('00000000-0000-0000-0000-00000000000a','a',$1,'d1_eve',${now}-interval '1 day',false,.2,.9,1.6,'x',false,true,.25,.8,1.4),
   ('00000000-0000-0000-0000-0000000000a2','a',$1,'d1_eve',${now},true,.9,.1,.1,'w',true,true,.9,.1,.1),
   ('00000000-0000-0000-0000-00000000000b','b',$1,'morning',${now},true,.9,.1,.1,'y',true,true,.9,.1,.1)`,[day]);

 await db.exec('set role anon');
 await assert.rejects(q('select public.ptw_score()'),/permission denied/);
 for(const v of ['v_ptw_accuracy','v_ptw_reliability','v_ptw_coverage','ptw_scores'])await assert.rejects(q(`select * from ${v}`),/permission denied/);
 await db.exec('reset role;set role service_role');
 assert.equal((await q('select public.ptw_score() n'))[0].n,3,'a (with comparator), c (off the ladder, past the wait), f; b waits; d disputed; e blocked');
 assert.equal((await q('select public.ptw_score() n'))[0].n,0,'never rescored');
 const s=Object.fromEntries((await q('select * from ptw_scores')).map(r=>[r.city_key,r]));
 assert.deepEqual(Object.keys(s).sort(),['a','c','f']);
 assert.equal(s.a.hit,true);assert.equal(s.a.bucket_distance,0);assert.equal(s.a.within_one,true);
 close(s.a.brier,.16+.09+.01,'brier');close(s.a.log_loss,-Math.log(.6),'log loss');close(s.a.brier_uniform,1-1/3,'uniform');
 assert.equal(s.a.raw08_hit,false);assert.equal(s.a.unit,'C');
 assert.equal(s.a.ad4_checkpoint_id,'00000000-0000-0000-0000-00000000000a','the first d1_eve call of the city-day, not a later rerun or another checkpoint');
 assert.equal(s.a.ad4_hit,false);close(s.a.market_log_loss,1.4,'market log loss copied');assert.equal(s.a.market_top_band_id,'x');
 assert.equal(s.c.ladder_has_winner,false);assert.equal(s.c.bucket_distance,null);assert.equal(s.c.within_one,null);
 close(s.c.brier,.36+.09+.01+1,'off-ladder brier');close(s.c.log_loss,-Math.log(1e-6),'floored');assert.equal(s.c.ad4_hit,null);
 assert.equal(s.f.unit,'F');assert.equal(s.f.bucket_distance,1);assert.equal(s.f.within_one,true);assert.equal(s.f.hit,false);

 await db.exec('reset role');
 await q(`update resolution set confirmed_at=confirmed_at-interval '4 days' where market_id='mb'`);
 await db.exec('set role service_role');
 assert.equal((await q('select public.ptw_score() n'))[0].n,1,'b is scored without a comparator after three days');
 const b=(await q(`select * from ptw_scores where city_key='b'`))[0];
 assert.equal(b.bucket_distance,2);assert.equal(b.within_one,false);assert.equal(b.ad4_hit,null,'a morning call is not the d1_eve comparator');

 const acc=Object.fromEntries((await q(`select * from v_ptw_accuracy where win='all'`)).map(r=>[r.split,r]));
 const all=acc.all;assert.equal(all.n,4);assert.equal(all.hits,1);close(all.hit_rate,.25,'hit rate');
 const z=1.96,n=4,p=.25,c0=p+z*z/(2*n),r=z*Math.sqrt(p*(1-p)/n+z*z/(4*n*n)),d=1+z*z/n;
 close(all.hit_rate_wilson_low,(c0-r)/d,'wilson low');close(all.hit_rate_wilson_high,(c0+r)/d,'wilson high');
 close(all.within_one_rate,2/3,'within one, on-ladder winners only');close(all.mean_bucket_distance,1,'mean distance (0,1,2)');
 assert.equal(all.ad4_matched,1);assert.equal(all.ptw_hits_on_ad4_days,1);assert.equal(all.ad4_hits,0);
 assert.equal(all.raw08_n,3,'f has no raw 0.8 pick');assert.equal(all.raw08_hits,1,'only b: raw 0.8 y, winner y');
 assert.equal(acc['unit:F'].n,1);assert.equal(acc['city:a'].n,1);assert.equal(acc['model:fitted-weather'].n,4);
 const rel=await q(`select * from v_ptw_reliability order by decile`);
 assert.deepEqual(rel.map(x=>[x.decile,x.n]),[[1,4],[3,4],[6,4]]);
 close(rel[2].observed_rate,1/4,'0.6 bucket won once in four');
 const cov=Object.fromEntries((await q(`select * from v_ptw_coverage`)).map(r=>[r.win,r]));
 assert.equal(cov.all.made,5);assert.equal(cov.all.blocked,1);assert.equal(cov.all.scored,4);assert.equal(cov.all.awaiting_settlement,1);
 assert.equal(cov.all.never_written,0,'g has a market but is not a city in the roster');
 assert.deepEqual(cov.all.blocked_reasons,{'ladder refused':1});

 await db.exec('reset role');
 await assert.rejects(q(`update ptw_scores set hit=true`),/Append-only/);
 await assert.rejects(q(`delete from ptw_scores`),/Append-only/);
 await assert.rejects(q(`truncate ptw_scores`),/Append-only/);
 console.log('ptw accuracy contracts passed');
})().catch(e=>{console.error(String(e.message||e).slice(0,600),String(e.stack).split('\n').find(l=>l.includes('ptw-accuracy')));process.exit(1);});
