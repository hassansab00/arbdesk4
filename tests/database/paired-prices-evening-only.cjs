// Paired YES/NO prices are registered and asked for at the evening call only
// (supabase/migrations/20270107090000_paired_prices_evening_only.sql).
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {PGlite}=require('@electric-sql/pglite');
const root=path.resolve(__dirname,'../..'),read=f=>fs.readFileSync(path.join(root,f),'utf8');
const MIG=read('supabase/migrations/20270107090000_paired_prices_evening_only.sql');
const RETIRE=read('supabase/migrations/20261218120000_original_side_retire_sealed.sql');
const EVIDENCE=read('supabase/migrations/20261111214539_original_call_side_evidence.sql');
assert.equal(read('sql/ad4_paired_prices_evening_only.sql'),MIG,'the sql/ file is the migration');
const runtime=s=>s.match(/create or replace function public\.original_side_runtime\([\s\S]*?\$\$;/)[0];
assert.equal(runtime(MIG).replace("   and arbdesk_private.original_side_recorded_call(p.city_key,p.checkpoint)\n",''),runtime(RETIRE),
 'the runtime read is the live one with one condition');
assert.ok(!/\b(delete\s+from|truncate|drop)\b/i.test(MIG.replace(/--[^\n]*/g,'')),'nothing recorded is removed');

(async()=>{
 const db=new PGlite(),q=async(s,p)=>(await db.query(s,p)).rows;
 try{
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls; create schema arbdesk_private;`);
  await db.exec(read('sql/ad4_70_archive_exemption.sql').match(/create or replace function arbdesk_private\.immutable_record\(\)[\s\S]*?\$fn\$;/)[0]);
  await db.exec(EVIDENCE.split('-- Numeric finance is shared')[0]);
  await db.exec(`create table public.prediction_checkpoints(checkpoint_id uuid primary key,city_key text,target_date date,checkpoint text,
    decided_at timestamptz default now(),frozen_at timestamptz default now(),predictive_context jsonb default '{}');
   create table public.day_max_day_ahead_calls(call_id uuid primary key,city_key text,target_date date,record jsonb);
   create view public.v_day_max_original_calls as select * from public.prediction_checkpoints;
   create table public.day_max_prediction_entries(checkpoint_id uuid,target_date date);
   create table arbdesk_private.private_original_side_sealed_calls(call_id uuid);
   create table public.registered(call_id uuid);
   create function arbdesk_private.original_side_capacity() returns jsonb language sql as $$select '{"capture_allowed":true}'::jsonb$$;
   create function arbdesk_private.original_side_observation_complete(uuid,text) returns boolean language sql as $$select false$$;
   create function public.register_original_side_call(p uuid) returns jsonb language sql as $$insert into public.registered values(p); select '{}'::jsonb$$;`);
  await db.exec(MIG);await db.exec(MIG);
  await db.exec(`create trigger t after insert on public.prediction_checkpoints for each row execute function arbdesk_private.original_side_freeze_receipt();
   create trigger t after insert on public.day_max_day_ahead_calls for each row execute function arbdesk_private.original_side_freeze_receipt();`);
  const id=n=>'f5555555-0000-4000-8000-0000000000'+n;
  const call=(n,c)=>q(`insert into public.prediction_checkpoints(checkpoint_id,city_key,target_date,checkpoint) values($1,'paris',current_date,$2)`,[id(n),c]);
  const registered=async()=>(await q('select call_id::text id from public.registered order by 1')).map(r=>r.id);
  const asked=async()=>(await q('select public.original_side_runtime(100) r'))[0].r.calls.map(c=>c.checkpoint).sort();
  await call('01','d1_eve');await call('02','noon');await call('03','morning');
  await q(`insert into public.day_max_day_ahead_calls values($1,'paris',current_date,'{"checkpoint":"day_ahead"}')`,[id('04')]);
  assert.deepEqual(await registered(),[id('01')],'only the evening call is registered at its freeze');
  assert.deepEqual(await asked(),['d1_eve'],'and only it is asked for prices');
  assert.equal((await q('select count(*)::int n from public.prediction_checkpoints'))[0].n,3,'the prediction itself is kept for every call');
  assert.equal((await q('select count(*)::int n from arbdesk_private.original_side_stage_events'))[0].n,0,'a call left out is not an error');

  // A running desk with a slot on noon keeps that city's noon, and only that.
  await db.exec(`set session_replication_role=replica;
   insert into arbdesk_private.original_side_policies(policy_id,owner_id,config) values('${id('10')}','${id('11')}','{"slots":[{"city_key":"paris","checkpoint":"noon"}]}');
   insert into arbdesk_private.original_side_accounts(account_id,owner_id,policy_id,starting_cash,cash,activated_at) values('${id('12')}','${id('11')}','${id('10')}',0,0,now()-interval '1 day');
   insert into arbdesk_private.original_side_policy_events(policy_id,action) values('${id('10')}','activate');
   set session_replication_role=origin;`);
  assert.deepEqual(await asked(),['d1_eve','noon']);
  await db.exec(`insert into arbdesk_private.original_side_policy_events(policy_id,action) values('${id('10')}','pause')`);
  assert.deepEqual(await asked(),['d1_eve'],'a paused desk asks for nothing');
  await db.exec('set role anon');
  await assert.rejects(()=>q(`select arbdesk_private.original_side_recorded_call('paris','noon')`),/permission denied/);
  await db.exec('reset role');
  console.log('PASS: paired YES/NO prices are kept for the evening call and a running desk\'s own slots; every prediction stays');
 }finally{await db.close();}
})().catch(e=>{console.error(e.message.slice(0,600));process.exit(1);});
