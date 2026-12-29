// "Was it right?" stores 30 days; the live view still answers for every day
// (supabase/migrations/20270108090000_prediction_history_30_days.sql).
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {PGlite}=require('@electric-sql/pglite');
const root=path.resolve(__dirname,'../..'),read=f=>fs.readFileSync(path.join(root,f),'utf8');
const MIG=read('supabase/migrations/20270108090000_prediction_history_30_days.sql');
assert.equal(read('sql/ad4_prediction_history_30_days.sql'),MIG,'the sql/ file is the migration');
assert.ok(!/\b(delete\s+from|truncate|drop\s+table)\b/i.test(MIG.replace(/--[^\n]*/g,'')),'no recorded row is removed');
(async()=>{
 const bare=new PGlite();await bare.exec('create role anon;create role authenticated;create role service_role;create schema arbdesk_private');
 await bare.exec(MIG);await bare.close();
 const db=new PGlite(),q=async s=>(await db.query(s)).rows,one=async s=>(await q(s))[0];
 try{
  await db.exec(`create role anon;create role authenticated;create role service_role;create schema arbdesk_private;
   create table calls(city_key text,for_date date,called_when text,call_order int,hit boolean,predicted_pct numeric);
   insert into calls select c,current_date-g,'d1_eve',1,g%2=0,40 from generate_series(1,80) g,(values('paris'),('tokyo')) v(c);
   create view v_prediction_hindsight_live as select * from calls;
   create materialized view mv_prediction_hindsight as select * from v_prediction_hindsight_live;
   create unique index mv_prediction_hindsight_key on mv_prediction_hindsight(city_key,for_date,called_when,call_order);
   grant select on mv_prediction_hindsight to service_role; revoke all on mv_prediction_hindsight from anon;
   create table truth(city_key text,for_date date,observed_max_c numeric);
   create view v_prediction_hindsight as select h.city_key,h.for_date,h.called_when,h.call_order,h.hit,h.predicted_pct,t.observed_max_c
    from mv_prediction_hindsight h left join truth t using(city_key,for_date);
   create view v_prediction_hindsight_summary as select called_when,count(*)::int days,count(*) filter(where hit)::int hits from v_prediction_hindsight group by 1;
   grant select on v_prediction_hindsight,v_prediction_hindsight_summary to anon;`);
  const before=await q('select * from v_prediction_hindsight where for_date>=current_date-30 order by 1,2');
  const old=await one(`select 'mv_prediction_hindsight'::regclass::oid::int o,'v_prediction_hindsight'::regclass::oid::int v`);
  await db.exec(MIG);
  assert.deepEqual(await q('select * from v_prediction_hindsight order by 1,2'),before,'the same 30 days, row for row');
  assert.equal((await one('select count(*)::int n from v_prediction_hindsight_live')).n,160,'every call is still answered by the live view');
  assert.deepEqual(await one('select days,hits from v_prediction_hindsight_summary'),{days:60,hits:30},'the reference total covers the same days');
  const now=await one(`select 'mv_prediction_hindsight'::regclass::oid::int o,'v_prediction_hindsight'::regclass::oid::int v`);
  assert.equal(now.v,old.v,'the page view is the same view');assert.notEqual(now.o,old.o);
  await db.exec(MIG);
  assert.equal((await one(`select 'mv_prediction_hindsight'::regclass::oid::int o`)).o,now.o,'a second run changes nothing');
  await db.exec(`insert into calls values('paris',current_date,'d1_eve',1,null,50);refresh materialized view concurrently mv_prediction_hindsight`);
  assert.equal((await one('select count(*)::int n from v_prediction_hindsight')).n,61,'the usual refresh still works');
  await db.exec('set role anon');
  assert.equal((await one('select count(*)::int n from v_prediction_hindsight')).n,61,'the page role reads it');
  await assert.rejects(q('select 1 from mv_prediction_hindsight'),/permission denied/);
  await assert.rejects(q('select 1 from v_prediction_hindsight_recent'),/permission denied/);
  await db.exec('reset role');
  console.log('PASS: the prediction history page stores 30 days, the same rows as before for them; every call stays on record');
 }finally{await db.close();}
})().catch(e=>{console.error(e.message.slice(0,600));process.exit(1);});
