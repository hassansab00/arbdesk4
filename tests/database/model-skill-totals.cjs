// The skill view keeps totals (20261229000000): folding old scored rows leaves v_model_forecast_skill exactly
// as it was, keeps days without an outcome and recent days as rows, and adds up across two folds.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const read=f=>fs.readFileSync(path.join(__dirname,'../..',f),'utf8');
(async()=>{
 const db=new PGlite();const q=async s=>(await db.query(s)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
  create table public.derived_city_day_features(city_key text,obs_date date,max_c numeric,n_obs int);
  create table public.derived_model_forecast(city_key text,for_date date,run_at timestamptz,lead_days int,predicted_max_c numeric,nws_max_c numeric,prev_max_c numeric);
  create table public.derived_model_forecast_scored(like public.derived_model_forecast);
  create view public.v_model_forecast_skill as select null::text city_key,null::int lead_days,null::int n_days,null::numeric model_mae_c,
   null::numeric model_bias_c,null::numeric nws_mae_c,null::numeric persistence_mae_c,null::boolean beat_nws,null::boolean beat_persistence;`);
 const sql=read('supabase/migrations/20261229000000_model_skill_totals.sql');
 await db.exec(sql);await db.exec(sql);
 // two cities, leads 1 and null, 60 days back to today; missing nws/prev values and one day with no outcome
 await db.exec(`insert into derived_city_day_features
   select c,current_date-d,10+(d%7)+length(c)*0.3,24 from generate_series(0,60) d, unnest(array['a','bb']) c where d<>40;
  insert into derived_model_forecast_scored
   select c,current_date-d,now(),l,10+((d*3+r)%11)*0.7,case when (d+r)%5=0 then null else 9+((d+r)%9)*0.5 end,
          case when c='bb' then null else 11+(d%3) end
     from generate_series(1,60) d, generate_series(1,2) r, unnest(array['a','bb']) c, unnest(array[1,null]::int[]) l;
  insert into derived_model_forecast select 'a',current_date,now(),1,12,11,10;`);
 const view=()=>q('select * from v_model_forecast_skill order by city_key,lead_days');
 const before=await view();assert.equal(before.length,4);
 const count=async()=>(await q('select count(*)::int n from derived_model_forecast_scored'))[0].n;
 const all=await count();
 const call=async s=>(await q(`select public.${s} r`))[0].r;
 assert.equal((await call('fold_model_skill_scored(13,false)')).ok,false,'14 days at least');
 const dry=await call('fold_model_skill_scored()');
 assert.equal(dry.dry_run,true);assert.equal(await count(),all);
 const first=await call('fold_model_skill_scored(30,false)');
 assert.ok(first.folded>0);assert.equal(await count(),all-first.folded);
 assert.deepEqual(await view(),before,'folding changes no figure');
 const second=await call('fold_model_skill()');
 assert.ok(second.folded>0);assert.deepEqual(await view(),before,'a second fold adds to the same totals');
 assert.equal((await call('fold_model_skill()')).folded,0);
 assert.equal((await q(`select count(*)::int n from derived_model_forecast_scored where for_date=current_date-40`))[0].n,8,'a day with no outcome stays');
 assert.equal((await q(`select count(*)::int n from derived_model_forecast_scored where for_date<current_date-14 and for_date<>current_date-40`))[0].n,0);
 assert.equal((await q('select count(*)::int n from derived_model_skill_totals'))[0].n,4);
 await db.exec('set role anon');
 await assert.rejects(q('select * from derived_model_skill_totals'),/permission denied/);
 await assert.rejects(call('fold_model_skill()'),/permission denied/);
 console.log('model skill totals contracts passed');
})().catch(e=>{console.error(e);process.exit(1);});
