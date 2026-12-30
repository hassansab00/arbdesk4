// The old unregistered first calls go to the private archive before the
// checkpoint prune (supabase/migrations/20261217100000_original_side_source_parts.sql
// = sql/ad4_original_side_source_parts.sql). Proves that the capacity formula
// and every existing original-side function and trigger are unchanged, that
// the plan names one ISO week's unregistered first calls with the exact row
// the projection builds from original_side_source (digest recomputed outside
// the database), that a call whose source raises is kept as unreadable with
// its error, that registration recomputes every row live and refuses a
// registered call, a later call of its slot, a call outside the part's week
// or too recent, and any part whose rows or errors differ, that an identical
// retry writes nothing, and that the registry is append-only and service-only.
//
// original_side_source itself needs the canonical bands, markets, cities and
// rule receipts; here it is a stand-in with the same packet keys and the same
// raise-or-return contract. tests/database/paper-contracts.cjs applies this
// migration over the real function with every other migration.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {PGlite}=require('@electric-sql/pglite');
const root=path.resolve(__dirname,'../..');
const read=f=>fs.readFileSync(path.join(root,f),'utf8');
const MIG=read('supabase/migrations/20261217100000_original_side_source_parts.sql');
assert.equal(read('sql/ad4_original_side_source_parts.sql'),MIG,'the sql/ file is the migration');
const TABLES=read('supabase/migrations/20261111214539_original_call_side_evidence.sql').split('-- Numeric finance is shared')[0];
const IMMUTABLE=read('sql/ad4_70_archive_exemption.sql').match(/create or replace function arbdesk_private\.immutable_record\(\)[\s\S]*?\$fn\$;/)[0];
const CAPACITY=read('sql/ad4_original_side_paid_recovery.sql');
const sha=s=>crypto.createHash('sha256').update(s).digest('hex');
const byBytes=(a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b));

(async()=>{
 const db=new PGlite();
 const q=async(s,p)=>(await db.query(s,p)).rows;
 const one=async(s,p)=>(await q(s,p))[0];
 const as=async(role,fn)=>{await db.exec('set role '+role);try{return await fn();}finally{await db.exec('reset role');}};
 try{
  // Additive apart from the one re-stated prune: no reader function, view or
  // original-side trigger is replaced, and the capacity formula is untouched.
  const body=MIG.replace(/--[^\n]*/g,'');
  const restated=[...body.matchAll(/create\s+or\s+replace\s+function\s+([\w.]+)\s*\(/gi)].map(m=>m[1]);
  assert.deepEqual(restated.sort(),['arbdesk_private.original_side_source_digest','arbdesk_private.original_side_source_rows',
   'arbdesk_private.original_side_unregistered_first_calls','public.plan_original_side_source_v1','public.prune_prediction_checkpoints',
   'public.register_original_side_source_v1']);
  const outside=body.replace(/create or replace function public\.prune_prediction_checkpoints\([\s\S]*?end \$fn\$;/,'');
  for(const re of [/\bdelete\s+from\b/i,/\btruncate\s+(?!on\b)/i,/\bdrop\s/i,/original_side_capacity/i,/\balter\s+table\s+arbdesk_private\.original_side_/i,
   /create\s+or\s+replace\s+(view|trigger\s+original_side_)/i,/original_side_projection\s*\(/i,/read_original_side_(call|history)\s*\(/i])
   assert.ok(!re.test(outside),'migration must stay additive: '+re);

  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
   create schema arbdesk_private; grant usage on schema arbdesk_private to anon,authenticated,service_role;`);
  await db.exec(IMMUTABLE);await db.exec(TABLES);await db.exec(CAPACITY);
  await db.exec(`create table public.prediction_checkpoints(checkpoint_id uuid primary key default gen_random_uuid(),
    city_key text not null,target_date date not null,checkpoint text not null,decided_at timestamptz not null,
    top_band_id text not null,probs jsonb not null default '{}');
   -- Stand-in for arbdesk_private.original_side_source: the same packet keys,
   -- the same refusals for a missing or later call, and a band it cannot find.
   create function arbdesk_private.original_side_source(p_call uuid) returns jsonb language plpgsql set search_path='' as $$
   declare p public.prediction_checkpoints;
   begin
    select * into p from public.prediction_checkpoints where checkpoint_id=p_call;
    if not found then raise exception 'original_call_unavailable';end if;
    if exists(select 1 from public.prediction_checkpoints x where x.city_key=p.city_key and x.target_date=p.target_date
     and x.checkpoint=p.checkpoint and (x.decided_at,x.checkpoint_id)<(p.decided_at,p.checkpoint_id)) then raise exception 'not_first_original_call';end if;
    if p.top_band_id='missing' then raise exception 'original_band_unavailable';end if;
    return jsonb_build_object('call_id',p.checkpoint_id,'city_key',p.city_key,'target_date',p.target_date,'checkpoint',p.checkpoint,
     'source_kind','prediction_checkpoints','frozen_at',p.decided_at,'cutoff_at',null,'eligibility','entry_window_expired',
     'source',jsonb_build_object('checkpoint_id',p.checkpoint_id,'decided_at',p.decided_at,'probs',p.probs),
     'identity',jsonb_build_object('predicted_band_id',p.top_band_id,'predicted_band_label','20°C'));
   end $$;`);

  // wk: an ISO week that ended at least 14 days ago.
  const {wk,wklabel,nextlabel,recentlabel}=await one(`select to_char(w,'YYYY-MM-DD') wk,to_char(w,'IYYY-"W"IW') wklabel,
   to_char(w+7,'IYYY-"W"IW') nextlabel,to_char(current_date-7,'IYYY-"W"IW') recentlabel from(select date_trunc('week',current_date-21)::date w) d`);
  const call=async(city,date,{decided='12:00',band='b1'}={})=>(await one(`insert into public.prediction_checkpoints(city_key,target_date,checkpoint,decided_at,top_band_id,probs)
   values($1,$2::date,'d1_eve',$2::date-1+$3::time,$4,'{"b1":0.6,"b2":0.4}') returning checkpoint_id::text id`,[city,date,decided,band])).id;
  const day=async n=>(await one(`select ($1::date+$2::int)::text d`,[wk,n])).d;
  const ago=async n=>(await one(`select (current_date-$1::int)::text d`,[n])).d;
  const A=await call('a',await day(1));
  const A2=await call('a',await day(1),{decided:'13:00'});           // a later call of A's slot
  const B=await call('b',await day(2));
  const U=await call('u',await day(3),{band:'missing'});             // its source raises
  const R=await call('r',await day(1));                              // registered
  await q(`insert into arbdesk_private.original_side_calls(call_id,city_key,target_date,checkpoint,source_kind,frozen_at,source,identity,eligibility)
   values($1,'r',$2,'d1_eve','prediction_checkpoints',now(),'{}','{}','entry_window_expired')`,[R,await day(1)]);
  const N=await call('n',await day(8));                              // the next ISO week
  const T=await call('t',await ago(7));                              // the prune keeps current_date-7
  const O=await call('o',await ago(8));                              // the newest date the prune takes

  const counts=async()=>{
   const out=[];
   for(const r of await q(`select relname from pg_class c join pg_namespace s on s.oid=c.relnamespace where s.nspname='arbdesk_private' and c.relkind='r' and relname like 'original_side_%' order by relname`))
    out.push({relname:r.relname,n:(await one(`select count(*)::text n from arbdesk_private.${r.relname}`)).n});
   return out;
  };
  const catalog=async()=>({
   procs:await q(`select p.oid::regprocedure::text sig,md5(pg_get_functiondef(p.oid)) def from pg_proc p join pg_namespace n on n.oid=p.pronamespace
    where n.nspname in ('public','arbdesk_private') and p.prokind='f' order by 1`),
   triggers:await q(`select tgrelid::regclass::text rel,tgname,md5(pg_get_triggerdef(oid)) def from pg_trigger where not tgisinternal order by 1,2`)});
  const capacity=async()=>(await one('select arbdesk_private.original_side_capacity() c')).c;

  const capBefore=await capacity(),catBefore=await catalog(),rowsBefore=await counts();
  await db.exec(MIG);await db.exec(MIG);   // a repeat install is a no-op
  assert.deepEqual(await capacity(),capBefore,'capacity output unchanged by the migration');
  const catAfter=await catalog();
  for(const p of catBefore.procs)assert.deepEqual(catAfter.procs.find(x=>x.sig===p.sig),p,'existing function unchanged: '+p.sig);
  for(const t of catBefore.triggers)assert.deepEqual(catAfter.triggers.find(x=>x.rel===t.rel&&x.tgname===t.tgname),t,'existing trigger unchanged');
  assert.deepEqual((await q(`select relname from pg_class c join pg_namespace s on s.oid=c.relnamespace where s.nspname='arbdesk_private' and c.relkind='r' and relname like '%source%' order by 1`)).map(r=>r.relname),
   ['private_original_side_source_calls','private_original_side_source_parts'],'the registry is outside the capacity formula');
  assert.equal((await one(`select count(*)::int n from pg_constraint where contype='f' and conrelid='arbdesk_private.private_original_side_source_calls'::regclass
   and confrelid='arbdesk_private.original_side_calls'::regclass`)).n,0,'no foreign key to original_side_calls');

  // The guard's predicate.
  const unregistered=async before=>(await q(`select call_id::text id from arbdesk_private.original_side_unregistered_first_calls(${before}) order by 1`)).map(r=>r.id);
  assert.deepEqual(await unregistered('current_date-7'),[A,B,U,N,O].sort(),'first, unregistered and dated before the cutoff');
  assert.ok(!(await unregistered('current_date')).includes(A2),'a later call of a slot is never a first call');

  await assert.rejects(()=>q('select public.plan_original_side_source_v1(current_date-6,10)'),/source_window_too_recent/);
  for(const bad of ['0','501','null'])await assert.rejects(()=>q(`select public.plan_original_side_source_v1(current_date-7,${bad})`),/bounded_source_plan_required/);

  // The plan: the earliest week, ordered by date, every call's frozen row text
  // or its error, and a digest an outside reader recomputes.
  const plan=(await one('select public.plan_original_side_source_v1(current_date-7,10) p')).p;
  assert.equal(plan.period,wklabel);assert.equal(plan.part_number,1);
  assert.deepEqual(plan.calls,[A,B,U]);
  assert.deepEqual(plan.unreadable,[{call_id:U,error:'original_band_unavailable'}]);
  assert.equal(plan.rows.length,2);
  for(const [i,id]of [[0,A],[1,B]]){
   const expected=(await one(`select to_jsonb(jsonb_populate_record(null::arbdesk_private.original_side_calls,arbdesk_private.original_side_source($1)))::text t`,[id])).t;
   assert.equal(plan.rows[i],expected,'the projection shape of original_side_source');
   const row=JSON.parse(plan.rows[i]);assert.equal(row.call_id,id);assert.equal(row.registered_at,null,'never registered');
  }
  const lines=plan.rows.map(r=>JSON.parse(r).call_id+':'+sha(r)).sort(byBytes);
  assert.deepEqual(plan.tables,{original_side_calls:{pk:'call_id',ids:[A,B].sort(byBytes),rows:2,digest:sha(lines.join('\n'))}});
  assert.deepEqual((await one('select public.plan_original_side_source_v1(current_date-7,1) p')).p.calls,[A],'bounded by p_limit');

  const file=s=>`data/original_sides/sources/${s}.json.gz`;
  const part={part_sha256:sha('part-1'),period:wklabel,part_number:1,file:file(sha('part-1')),bytes:2048,calls:plan.calls,unreadable:plan.unreadable,
   tables:{original_side_calls:{rows:2,digest:plan.tables.original_side_calls.digest}}};
  const register=(p,role='service_role')=>as(role,()=>one('select public.register_original_side_source_v1($1) r',[p]));
  const fresh=over=>{const s=sha(JSON.stringify(over));return {...part,unreadable:[],part_sha256:s,file:file(s),...over};};
  const digestOf=async ids=>{const rows=[];for(const id of ids)rows.push((await one(`select to_jsonb(jsonb_populate_record(null::arbdesk_private.original_side_calls,arbdesk_private.original_side_source($1)))::text t`,[id])).t);
   return {rows:rows.length,digest:sha(rows.map(r=>JSON.parse(r).call_id+':'+sha(r)).sort(byBytes).join('\n'))};};

  // Refusals before anything is registered.
  for(const p of [{...part,file:'elsewhere.json.gz'},{...part,file:`data/original_sides/sealed/${part.part_sha256}.json.gz`},{...part,part_sha256:'x'},
   {...part,period:'2026-45'},{...part,part_number:0},{...part,bytes:'2048'},{...part,tables:[]},{...part,unreadable:null},
   {...part,tables:{...part.tables,original_side_quotes:{rows:0,digest:'0'.repeat(64)}}},{...part,unreadable:[{call_id:U}]},
   {...part,unreadable:[...part.unreadable,...part.unreadable]},{...part,unreadable:[{call_id:N,error:'x'}]}])
   await assert.rejects(()=>register(p),/source_part_identity_required/);
  for(const calls of [[],[A,A],['not-a-uuid']])await assert.rejects(()=>register({...part,calls}),/bounded_source_calls_required/);
  await assert.rejects(()=>register({...part,tables:{original_side_calls:{rows:2,digest:'0'.repeat(64)}}}),/source_part_digest_differs/);
  await assert.rejects(()=>register({...part,tables:{original_side_calls:{rows:3,digest:part.tables.original_side_calls.digest}}}),/source_part_digest_differs/);
  await assert.rejects(()=>register({...part,unreadable:[]}),/source_part_digest_differs/,'an unreadable call must be declared');
  await assert.rejects(()=>register({...part,unreadable:[{call_id:U,error:'something else'}]}),/source_part_digest_differs/,'with its own error');
  await assert.rejects(async()=>register(fresh({calls:[R],tables:{original_side_calls:await digestOf([])}})),/call_already_registered/);
  await assert.rejects(async()=>register(fresh({calls:[A2],tables:{original_side_calls:await digestOf([])}})),/call_not_first_unregistered/);
  await assert.rejects(async()=>register(fresh({calls:[A,N],tables:{original_side_calls:await digestOf([A,N])}})),/source_calls_outside_period/);
  await assert.rejects(async()=>register(fresh({calls:[A],period:nextlabel,tables:{original_side_calls:await digestOf([A])}})),/source_calls_outside_period/);
  await assert.rejects(async()=>register(fresh({calls:[T],period:recentlabel,tables:{original_side_calls:await digestOf([T])}})),/source_call_too_recent/);
  for(const role of ['anon','authenticated']){
   await assert.rejects(()=>register(part,role),/permission denied/);
   await assert.rejects(()=>as(role,()=>q('select public.plan_original_side_source_v1(current_date-7,10)')),/permission denied/);
   await assert.rejects(()=>as(role,()=>q('select * from arbdesk_private.original_side_unregistered_first_calls(current_date-7)')),/permission denied/);
   for(const t of ['private_original_side_source_parts','private_original_side_source_calls'])
    await assert.rejects(()=>as(role,()=>q(`select * from arbdesk_private.${t}`)),/permission denied/);
  }
  assert.equal((await one('select count(*)::int n from arbdesk_private.private_original_side_source_parts')).n,0,'every refusal wrote nothing');

  // The newest date the prune takes is accepted.
  const oldlabel=(await one(`select to_char($1::date,'IYYY-"W"IW') l`,[await ago(8)])).l;
  const oldest=fresh({period:oldlabel,calls:[O],tables:{original_side_calls:await digestOf([O])}});

  // Registration, then an identical retry.
  const first=(await register(part)).r;
  assert.equal(first.duplicate,false);assert.equal(first.calls,3);assert.equal(first.unreadable,1);
  const again=(await register(part)).r;
  assert.equal(again.duplicate,true);assert.equal(again.registered_at,first.registered_at);
  assert.deepEqual(await q(`select call_id::text id,readable,error from arbdesk_private.private_original_side_source_calls order by call_id`),
   [{id:A,readable:true,error:null},{id:B,readable:true,error:null},{id:U,readable:false,error:'original_band_unavailable'}].sort((x,y)=>x.id<y.id?-1:1));
  assert.deepEqual(await one(`select period,part_number,bytes::int,call_count,tables from arbdesk_private.private_original_side_source_parts`),
   {period:wklabel,part_number:1,bytes:2048,call_count:3,tables:part.tables});
  await assert.rejects(()=>register({...part,bytes:2049}),/source_part_identity_differs/);
  await assert.rejects(()=>register({...part,calls:[A,B],unreadable:[]}),/source_part_identity_differs/);
  await assert.rejects(()=>register({...part,unreadable:[{call_id:U,error:'other'}]}),/source_part_identity_differs/);
  await assert.rejects(async()=>register(fresh({calls:[A],tables:{original_side_calls:await digestOf([A])}})),/call_already_in_source_part/,'a call is in one part only');
  await assert.rejects(async()=>register(fresh({part_number:1,calls:[O],tables:{original_side_calls:await digestOf([O])}})),/source_part_number_taken|source_calls_outside_period/);
  assert.equal((await register(oldest)).r.duplicate,false);
  assert.deepEqual(await unregistered('current_date-7'),[N],'covered calls leave the predicate');

  // A call of the same week that appears later becomes that week's part 2;
  // then the next week.
  const C=await call('c',await day(4));
  const plan2=(await one('select public.plan_original_side_source_v1(current_date-7,10) p')).p;
  assert.deepEqual([plan2.period,plan2.part_number,plan2.calls],[wklabel,2,[C]]);
  await register({part_sha256:sha('part-2'),period:wklabel,part_number:2,file:file(sha('part-2')),bytes:100,calls:[C],unreadable:[],
   tables:{original_side_calls:{rows:1,digest:plan2.tables.original_side_calls.digest}}});
  const plan3=(await one('select public.plan_original_side_source_v1(current_date-7,10) p')).p;
  assert.deepEqual([plan3.period,plan3.part_number,plan3.calls],[nextlabel,oldlabel===nextlabel?2:1,[N]]);

  // From 29 Dec a call is frozen two days after its date, not eight
  // (sql/ad4_call_contexts_leave_in_two_days.sql); nothing else moves.
  await db.exec('begin');
  const TWO=read('sql/ad4_call_contexts_leave_in_two_days.sql');
  await db.exec(TWO.slice(0,TWO.indexOf('do $migration$')));
  await assert.rejects(async()=>{await db.exec('savepoint x');try{await q('select public.plan_original_side_source_v1(current_date,10)');}finally{await db.exec('rollback to x');}},/source_window_too_recent/);
  const Y=await call('y',await ago(1)),D2=await call('d2',await ago(2));
  let seen=[];
  for(let i=0;i<6;i++){
   const p=(await one('select public.plan_original_side_source_v1(current_date-1,10) p')).p;
   if(!p.period)break;
   seen.push(...p.calls);const h=sha('two-'+i);
   assert.equal((await register({part_sha256:h,period:p.period,part_number:p.part_number,file:file(h),bytes:100,calls:p.calls,unreadable:p.unreadable,
    tables:{original_side_calls:{rows:p.rows.length,digest:p.tables.original_side_calls.digest}}})).r.duplicate,false);
  }
  assert.ok(seen.includes(D2),'two days old: frozen');assert.ok(!seen.includes(Y),'yesterday: not yet');
  const ylabel=(await one(`select to_char($1::date,'IYYY-"W"IW') l`,[await ago(1)])).l;
  const young=fresh({calls:[Y],period:ylabel,part_number:9,tables:{original_side_calls:await digestOf([Y])}});
  // no role switch: as() resets the role, which an aborted transaction refuses
  await assert.rejects(()=>one('select public.register_original_side_source_v1($1) r',[young]),/source_call_too_recent/);
  await db.exec('rollback');

  // Append-only and service-only.
  assert.equal((await as('service_role',()=>one('select count(*)::int n from arbdesk_private.private_original_side_source_calls'))).n,5,'service_role reads');
  for(const t of ['private_original_side_source_parts','private_original_side_source_calls']){
   await assert.rejects(()=>as('service_role',()=>q(`insert into arbdesk_private.${t} select * from arbdesk_private.${t} limit 1`)),/permission denied/);
   await assert.rejects(()=>as('service_role',()=>q(`update arbdesk_private.${t} set part_sha256=part_sha256`)),/permission denied/);
   await assert.rejects(()=>as('service_role',()=>q(`delete from arbdesk_private.${t}`)),/permission denied/);
   await assert.rejects(()=>q(`update arbdesk_private.${t} set part_sha256=part_sha256`),/Append-only/,'even the owner cannot edit');
   await assert.rejects(()=>q(`delete from arbdesk_private.${t}`),/Append-only/);
   await assert.rejects(()=>q(`truncate arbdesk_private.${t} cascade`),/Append-only/);
   assert.equal((await one(`select relrowsecurity r from pg_class where oid='arbdesk_private.${t}'::regclass`)).r,true);
  }
  for(const f of ['arbdesk_private.original_side_unregistered_first_calls(date)','arbdesk_private.original_side_source_rows(uuid[])',
   'arbdesk_private.original_side_source_digest(jsonb)','public.plan_original_side_source_v1(date,integer)','public.register_original_side_source_v1(jsonb)'])
   assert.deepEqual(await one(`select has_function_privilege('anon',$1,'execute') a,has_function_privilege('authenticated',$1,'execute') b,has_function_privilege('service_role',$1,'execute') c`,[f]),{a:false,b:false,c:true},f);

  assert.deepEqual(await capacity(),capBefore,'capacity output unchanged after registering parts');
  assert.deepEqual(await counts(),rowsBefore,'no row of any original_side table was added or removed');
  assert.equal((await one('select count(*)::int n from public.prediction_checkpoints')).n,9,'no checkpoint row is removed');
  console.log('original-side source parts: additive, capacity and existing definitions unchanged, projection-shaped rows, unreadable kept, outside-recomputed digests, refusals, idempotent retry, append-only service grants passed');
 }finally{await db.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
