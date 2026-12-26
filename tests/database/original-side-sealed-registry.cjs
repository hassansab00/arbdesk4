// Stage A of sealing old original-side calls: an additive registry only
// (supabase/migrations/20261213230000_original_side_sealed_registry.sql).
// Proves that the capacity formula and every existing function and trigger are
// unchanged, that only fully settled calls in a week at least 8 days old are
// sealable, that registration recomputes every digest from live rows and
// refuses anything else, that an identical retry writes nothing, and that the
// registry is append-only and service-only. No row of any table is removed.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {PGlite}=require('@electric-sql/pglite');
const root=path.resolve(__dirname,'../..');
const read=f=>fs.readFileSync(path.join(root,f),'utf8');
const MIG=read('supabase/migrations/20261213230000_original_side_sealed_registry.sql');
const BY_DAY=read('supabase/migrations/20261231050000_original_sides_seal_by_day.sql');
const FOUR=read('supabase/migrations/20261231110000_original_sides_seal_from_four_days.sql');
// The real table shapes and their RLS/immutability loop, as the feature's own
// migration creates them (everything before its functions).
const TABLES=read('supabase/migrations/20261111214539_original_call_side_evidence.sql').split('-- Numeric finance is shared')[0];
const IMMUTABLE=read('sql/ad4_70_archive_exemption.sql').match(/create or replace function arbdesk_private\.immutable_record\(\)[\s\S]*?\$fn\$;/)[0];
const CAPACITY=read('sql/ad4_original_side_paid_recovery.sql');
const sha=s=>crypto.createHash('sha256').update(s).digest('hex');

(async()=>{
 const db=new PGlite();
 const q=async(s,p)=>(await db.query(s,p)).rows;
 const one=async(s,p)=>(await q(s,p))[0];
 const as=async(role,fn)=>{await db.exec('set role '+role);try{return await fn();}finally{await db.exec('reset role');}};
 try{
  // The migration never deletes, never touches the capacity function and drops nothing.
  const body=MIG.replace(/--[^\n]*/g,'');
  for(const re of [/\bdelete\s+from\b/i,/\btruncate\s+(?!on\b)/i,/\bdrop\s/i,/original_side_capacity/i,/\balter\s+table\s+arbdesk_private\.original_side_/i,/create\s+or\s+replace\s+(view|trigger\s+original_side_)/i])
   assert.ok(!re.test(body),'migration must stay additive: '+re);

  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
   create schema arbdesk_private; grant usage on schema arbdesk_private to anon,authenticated,service_role;`);
  await db.exec(IMMUTABLE);await db.exec(TABLES);await db.exec(CAPACITY);
  await db.exec(`create schema fx;
   insert into arbdesk_private.original_side_owners(owner_id) values('00000000-0000-4000-8000-000000000001');
   insert into arbdesk_private.original_side_policies(policy_id,owner_id,config) values('00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000001','{}');
   insert into arbdesk_private.original_side_accounts(account_id,owner_id,policy_id,starting_cash,cash,reserved_cash)
    values('00000000-0000-4000-8000-000000000003','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002',100,100,0);
   -- mode: filled | filled_nopay | working | released | open_alloc | none
   create function fx.seed(p_city text,p_date date,p_mode text,p_states text[]) returns uuid language plpgsql as $$
   declare cid uuid:=gen_random_uuid(); acc uuid:='00000000-0000-4000-8000-000000000003'; pol uuid:='00000000-0000-4000-8000-000000000002';
    pl uuid; al uuid; qid uuid:=gen_random_uuid(); dec uuid; oid uuid; sid uuid; st text; i int:=0; snap text:='snap-'||p_city;
   begin
    insert into arbdesk_private.original_side_calls(call_id,city_key,target_date,checkpoint,source_kind,frozen_at,source,identity,eligibility)
     values(cid,p_city,p_date,'d1_eve','prediction_checkpoints',now(),'{}','{"timezone":"UTC"}','eligible');
    insert into arbdesk_private.original_side_books(snapshot_id,depth_hash,token_id,observed_at,payload) values(snap,'h','tok-'||p_city,now(),'{"asks":[]}');
    insert into arbdesk_private.original_side_quotes(attempt_id,call_id,side,quote_kind,status,requested_at,snapshot_id) values(qid,cid,'YES','direct','captured',now(),snap);
    insert into arbdesk_private.original_side_evaluations(quote_id,calculation_version,stake,result) values(qid,'original-bucket-sides-v2.1',10,'{"shares":"5"}');
    insert into arbdesk_private.original_side_stage_events(call_id,stage,reason,recorded_at) values(cid,'quote','captured',now()-interval '2 days');
    if p_mode<>'none' then
     insert into arbdesk_private.original_side_allocation_plans(account_id,policy_id,target_date,available_settled_cash,allocation_per_slot,rounding_remainder)
      values(acc,pol,p_date,100,10,0) on conflict(account_id,target_date) do nothing;
     select plan_id into pl from arbdesk_private.original_side_allocation_plans where account_id=acc and target_date=p_date;
     insert into arbdesk_private.original_side_allocations(plan_id,city_key,checkpoint,timezone,side,reserved_amount)
      values(pl,p_city,'d1_eve','UTC','YES',10) returning allocation_id into al;
    end if;
    if p_mode in ('filled','filled_nopay','working') then
     insert into arbdesk_private.original_side_decisions(allocation_id,account_id,policy_id,call_id,side,quote_id,model_prob_yes,selected_side_probability,snapshot)
      values(al,acc,pol,cid,'YES',qid,.5,.5,'{}') returning decision_id into dec;
     insert into arbdesk_private.original_side_orders(command_key,account_id,decision_id,allocation_id,call_id,band_id,token_id,side,shares,limit_price,cash_ceiling,share_step,expires_at,status,result)
      values(gen_random_uuid(),acc,dec,al,cid,gen_random_uuid(),'tok-'||p_city,'YES',5,.5,10,.01,now(),
       case when p_mode='working' then 'working' else 'filled' end,case when p_mode='working' then null else '{"shares":"5"}'::jsonb end) returning order_id into oid;
     if p_mode<>'working' then
      insert into arbdesk_private.original_side_execution_events(order_id,result) values(oid,'{"shares":"5"}');
      insert into arbdesk_private.original_side_ledger(account_id,event_key,event_type,call_id,order_id,cash_delta,reserved_delta)
       values(acc,'fill:'||oid,'fill',cid,oid,-2.5,-10);
     end if;
    elsif p_mode='released' then
     insert into arbdesk_private.original_side_ledger(account_id,event_key,event_type,cash_delta,reserved_delta,detail)
      values(acc,'release:'||al,'unused_slot_expired',0,-10,jsonb_build_object('allocation_id',al));
    end if;
    foreach st in array p_states loop
     i:=i+1;
     insert into arbdesk_private.original_side_resolution_receipts(proof_hash,condition_id,evidence) values(md5(cid::text||i),'cond-'||p_city,'{}');
     insert into arbdesk_private.original_side_settlements(call_id,proof_hash,state,payout_yes,payout_no,evidence,received_at)
      values(cid,md5(cid::text||i),st,case when st like 'verified_%' then 1 end,case when st like 'verified_%' then 0 end,'{}',now()-interval '2 days'+i*interval '1 second')
      returning settlement_id into sid;
     if p_mode='filled' then
      insert into arbdesk_private.original_side_ledger(account_id,event_key,event_type,call_id,order_id,settlement_id,cash_delta,reserved_delta)
       values(acc,'settle:'||oid||':'||sid,'settlement_payout',cid,oid,sid,case when st like 'verified_%' then 5 else 0 end,0);
     end if;
    end loop;
    return cid;
   end $$;`);
  // wk: a whole ISO week that ended at least 14 days ago; rwk: the week of 7 days ago.
  const {wk,rwk,wklabel,rwklabel}=await one(`select to_char(w,'YYYY-MM-DD') wk,to_char(r,'YYYY-MM-DD') rwk,to_char(w,'IYYY-"W"IW') wklabel,to_char(r,'IYYY-"W"IW') rwklabel
   from(select date_trunc('week',current_date-21)::date w,date_trunc('week',current_date-7)::date r) d`);
  const seed=async(city,base,offset,mode,states)=>(await one(`select fx.seed($1,$2::date+$3::int,$4,$5::text[])::text id`,[city,base,offset,mode,states])).id;
  const A=await seed('a',wk,1,'filled',['pending','verified_binary']);   // verified after a pending revision
  const B=await seed('b',wk,2,'released',['verified_void']);            // allocation released unused
  const C=await seed('c',wk,1,'working',['verified_binary']);           // order not terminal
  const D=await seed('d',wk,3,'filled',['verified_binary','pending']);  // latest settlement unverified
  const E=await seed('e',wk,2,'open_alloc',['verified_binary']);        // allocation with no order and no release
  const G=await seed('g',wk,4,'filled_nopay',['verified_binary']);      // filled order without its payout entry
  const H=await seed('h',wk,5,'none',['verified_binary']);              // never allocated
  const F=await seed('f',rwk,1,'filled',['verified_binary']);           // week too recent
  const I=await seed('i',wk,6,'none',['verified_binary']);              // settlement attempt logged just now
  await q(`insert into arbdesk_private.original_side_stage_events(call_id,stage,reason) values($1,'settlement_attempt','verified')`,[I]);
  const J=await seed('j',wk,6,'none',['pending']);                      // verified only just now
  await db.exec(`insert into arbdesk_private.original_side_resolution_receipts(proof_hash,condition_id,evidence) values(md5($1::text||'late'),'cond-j','{}');
   insert into arbdesk_private.original_side_settlements(call_id,proof_hash,state,payout_yes,payout_no,evidence,received_at)
    values($1,md5($1::text||'late'),'verified_binary',1,0,'{}',now())`.replace(/\$1/g,`'${J}'::uuid`));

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
  await db.exec(MIG);await db.exec(MIG);   // repeat install is a no-op
  assert.deepEqual(await capacity(),capBefore,'capacity output unchanged by the migration');
  const catAfter=await catalog();
  for(const p of catBefore.procs)assert.deepEqual(catAfter.procs.find(x=>x.sig===p.sig),p,'existing function unchanged: '+p.sig);
  for(const t of catBefore.triggers)assert.deepEqual(catAfter.triggers.find(x=>x.rel===t.rel&&x.tgname===t.tgname),t,'existing trigger unchanged');
  assert.deepEqual(catAfter.procs.map(p=>p.sig).filter(s=>!catBefore.procs.some(p=>p.sig===s)).sort(),
   ['arbdesk_private.original_side_seal_members(uuid[])','arbdesk_private.original_side_sealable(date)',
    'plan_original_side_seal_v1(date,integer)','register_original_side_sealed_v1(jsonb)']);
  assert.deepEqual((await q(`select relname from pg_class c join pg_namespace s on s.oid=c.relnamespace where s.nspname='arbdesk_private' and c.relkind='r' and relname like '%sealed%' order by 1`)).map(r=>r.relname),
   ['private_original_side_sealed_calls','private_original_side_sealed_parts'],'the registry is outside the capacity formula');

  // Eligibility.
  const sealable=async before=>(await q(`select call_id::text id from arbdesk_private.original_side_sealable(${before}) order by 1`)).map(r=>r.id);
  const weekEnd=`'${wk}'::date+7`;
  assert.deepEqual(await sealable(weekEnd),[A,B,H].sort(),'only fully settled, terminal, fully allocated calls');
  for(const [id,why] of [[C,'non-terminal order'],[D,'unverified latest settlement'],[E,'open allocation'],[G,'missing payout entry'],
   [I,'a stage event written in the last day'],[J,'a settlement written in the last day']])
   assert.ok(!(await sealable('current_date-8')).includes(id),why);
  assert.deepEqual(await sealable('current_date-7'),[],'a cutoff inside the last 8 days seals nothing');
  assert.deepEqual(await sealable(`'${rwk}'::date+7`),[],'the recent week is too recent');
  await assert.rejects(()=>q('select public.plan_original_side_seal_v1(current_date-7,10)'),/seal_window_too_recent/);
  for(const bad of ['0','501','null'])await assert.rejects(()=>q(`select public.plan_original_side_seal_v1(current_date-8,${bad})`),/bounded_seal_plan_required/);

  // The plan names one week's part and digests that an outside reader can recompute.
  const plan=(await one(`select public.plan_original_side_seal_v1(current_date-8,10) p`)).p;
  assert.equal(plan.period,wklabel);assert.equal(plan.part_number,1);assert.equal(plan.live_retirement_allowed,false);
  assert.deepEqual(plan.calls,[A,B,H],'ordered by target date');
  const expectRows={original_side_calls:3,original_side_quotes:3,original_side_evaluations:3,original_side_books:3,original_side_decisions:1,
   original_side_orders:1,original_side_execution_events:1,original_side_settlements:4,original_side_resolution_receipts:4,original_side_ledger:3,original_side_stage_events:3};
  assert.deepEqual(Object.fromEntries(Object.entries(plan.tables).map(([k,v])=>[k,v.rows])),expectRows);
  for(const [table,spec] of Object.entries(plan.tables)){
   const rows=await q(`select s.${spec.pk}::text id,to_jsonb(s)::text raw from arbdesk_private.${table} s where s.${spec.pk}::text=any($1)`,[spec.ids]);
   assert.equal(rows.length,spec.rows,table);
   const lines=rows.map(r=>r.id+':'+sha(r.raw)).sort((x,y)=>Buffer.compare(Buffer.from(x),Buffer.from(y)));
   assert.equal(sha(lines.join('\n')),spec.digest,'digest recomputed outside the database: '+table);
  }
  assert.deepEqual((await one(`select public.plan_original_side_seal_v1(current_date-8,1) p`)).p.calls,[A],'bounded by p_limit');

  const part={part_sha256:sha('part-1'),period:wklabel,part_number:1,file:`data/original_sides/sealed/${sha('part-1')}.json.gz`,bytes:4096,calls:plan.calls,tables:plan.tables};
  const register=(p,role='service_role')=>as(role,()=>one('select public.register_original_side_sealed_v1($1) r',[p]));
  const fresh=(over)=>{const s=sha(JSON.stringify(over));return {...part,part_sha256:s,file:`data/original_sides/sealed/${s}.json.gz`,...over};};

  // Refusals before anything is registered.
  for(const p of [{...part,file:'elsewhere.json.gz'},{...part,part_sha256:'x'},{...part,period:'2026-45'},{...part,part_number:0},{...part,bytes:'4096'},{...part,tables:[]}])
   await assert.rejects(()=>register(p),/sealed_part_identity_required/);
  for(const calls of [[],[A,A],['not-a-uuid']])await assert.rejects(()=>register({...part,calls}),/bounded_sealed_calls_required/);
  const wrongDigest=structuredClone(part.tables);wrongDigest.original_side_ledger.digest='0'.repeat(64);
  await assert.rejects(()=>register({...part,tables:wrongDigest}),/sealed_part_digest_differs/);
  const wrongRows=structuredClone(part.tables);wrongRows.original_side_orders.rows=2;
  await assert.rejects(()=>register({...part,tables:wrongRows}),/sealed_part_digest_differs/);
  const missing=structuredClone(part.tables);delete missing.original_side_books;
  await assert.rejects(()=>register({...part,tables:missing}),/sealed_part_digest_differs/);
  for(const id of [C,D,E,G,I,J])await assert.rejects(()=>register(fresh({calls:[id]})),/call_not_sealable/);
  await assert.rejects(()=>register(fresh({calls:[F],period:rwklabel})),/call_not_sealable/,'a too-recent week is refused');
  await assert.rejects(()=>register(fresh({calls:[A,F]})),/sealed_calls_outside_period/);
  await assert.rejects(()=>register(fresh({calls:[A],period:rwklabel})),/sealed_calls_outside_period/);
  for(const role of ['anon','authenticated']){
   await assert.rejects(()=>register(part,role),/permission denied/);
   await assert.rejects(()=>as(role,()=>q('select public.plan_original_side_seal_v1(current_date-8,10)')),/permission denied/);
   await assert.rejects(()=>as(role,()=>q('select * from arbdesk_private.original_side_sealable(current_date-8)')),/permission denied/);
   await assert.rejects(()=>as(role,()=>q(`select arbdesk_private.original_side_seal_members(array['${A}'::uuid])`)),/permission denied/);
   for(const t of ['private_original_side_sealed_parts','private_original_side_sealed_calls'])
    await assert.rejects(()=>as(role,()=>q(`select * from arbdesk_private.${t}`)),/permission denied/);
  }
  assert.equal((await one('select count(*)::int n from arbdesk_private.private_original_side_sealed_parts')).n,0,'every refusal wrote nothing');

  // Registration, then an identical retry.
  const first=(await register(part)).r;
  assert.equal(first.duplicate,false);assert.equal(first.calls,3);assert.equal(first.live_retirement_allowed,false);
  const again=(await register(part)).r;
  assert.equal(again.duplicate,true);assert.equal(again.registered_at,first.registered_at);
  assert.deepEqual(await one(`select (select count(*)::int from arbdesk_private.private_original_side_sealed_parts) parts,(select count(*)::int from arbdesk_private.private_original_side_sealed_calls) calls`),{parts:1,calls:3});
  const stored=await one(`select period,part_number,sealed_before::text,bytes::int,call_count,tables from arbdesk_private.private_original_side_sealed_parts`);
  assert.deepEqual(stored,{period:wklabel,part_number:1,sealed_before:(await one(`select (${weekEnd})::text d`)).d,bytes:4096,call_count:3,
   tables:Object.fromEntries(Object.entries(plan.tables).map(([k,v])=>[k,{rows:v.rows,digest:v.digest}]))});
  await assert.rejects(()=>register({...part,bytes:4097}),/sealed_part_identity_differs/);
  await assert.rejects(()=>register({...part,calls:[A,B]}),/sealed_part_identity_differs/);
  await assert.rejects(()=>register(fresh({calls:[A]})),/call_already_sealed/,'a call is in one part only');
  assert.equal((await one(`select public.plan_original_side_seal_v1(current_date-8,10) p`)).p.period,null,'nothing left to seal');

  // Append-only and service-only.
  assert.equal((await as('service_role',()=>one('select count(*)::int n from arbdesk_private.private_original_side_sealed_calls'))).n,3,'service_role reads');
  for(const t of ['private_original_side_sealed_parts','private_original_side_sealed_calls']){
   await assert.rejects(()=>as('service_role',()=>q(`insert into arbdesk_private.${t} select * from arbdesk_private.${t} limit 1`)),/permission denied/);
   await assert.rejects(()=>as('service_role',()=>q(`update arbdesk_private.${t} set part_sha256=part_sha256`)),/permission denied/);
   await assert.rejects(()=>as('service_role',()=>q(`delete from arbdesk_private.${t}`)),/permission denied/);
   await assert.rejects(()=>q(`update arbdesk_private.${t} set part_sha256=part_sha256`),/Append-only/,'even the owner cannot edit');
   await assert.rejects(()=>q(`delete from arbdesk_private.${t}`),/Append-only/);
   await assert.rejects(()=>q(`truncate arbdesk_private.${t} cascade`),/Append-only/);
   assert.equal((await one(`select relrowsecurity r from pg_class where oid='arbdesk_private.${t}'::regclass`)).r,true);
  }
  for(const f of ['arbdesk_private.original_side_sealable(date)','arbdesk_private.original_side_seal_members(uuid[])','public.plan_original_side_seal_v1(date,integer)','public.register_original_side_sealed_v1(jsonb)'])
   assert.deepEqual(await one(`select has_function_privilege('anon',$1,'execute') a,has_function_privilege('authenticated',$1,'execute') b,has_function_privilege('service_role',$1,'execute') c`,[f]),{a:false,b:false,c:true},f);

  assert.deepEqual(await capacity(),capBefore,'capacity output unchanged after registering a part');
  assert.deepEqual(await counts(),rowsBefore,'no row of any original_side table was added or removed');

  // By day (20261231050000): a day at least 9 days old leaves before its week is whole; a younger day of that week never does.
  await db.exec(BY_DAY);await db.exec(BY_DAY);
  const label=async id=>(await one(`select to_char(target_date,'IYYY-"W"IW') p from arbdesk_private.original_side_calls where call_id=$1`,[id])).p;
  const today=(await one('select current_date::text d')).d;
  const K=await seed('k',today,-9,'filled',['verified_binary']),L=await seed('l',today,-8,'filled',['verified_binary']);
  const M=await seed('m',today,-9,'working',['verified_binary']);
  await assert.rejects(()=>q('select public.plan_original_side_seal_v1(current_date-7,10)'),/seal_window_too_recent/);
  const day=(await one(`select public.plan_original_side_seal_v1(current_date-8,10) p`)).p;
  // F's week of 7 days ago may already hold a day old enough, depending on the weekday this runs
  const old=await q(`select call_id::text id from arbdesk_private.original_side_calls where call_id=any($1::uuid[]) and target_date<current_date-8
   and date_trunc('week',target_date)=(select min(date_trunc('week',target_date)) from arbdesk_private.original_side_calls where call_id=any($1::uuid[]) and target_date<current_date-8)
   order by target_date,call_id`,[[F,K]]);
  assert.deepEqual(day.calls,old.map(x=>x.id),'the settled day leaves; the younger day and the open order stay');
  assert.equal(day.period,await label(day.calls[0]));assert.ok(day.before<=(await one('select (current_date-8)::text d')).d);
  for(const id of [L,M,C,D,E,G])await assert.rejects(async()=>register(fresh({calls:[id],period:await label(id),part_number:9})),/call_not_sealable/);
  const kp=fresh({calls:day.calls,period:day.period,part_number:day.part_number,tables:day.tables});
  assert.equal((await register(kp)).r.duplicate,false);assert.equal((await register(kp)).r.duplicate,true);
  assert.equal((await register(part)).r.duplicate,true,'a part sealed by whole week still registers again unchanged');
  assert.ok((await one(`select max(sealed_before)<=current_date-8 ok from arbdesk_private.private_original_side_sealed_parts`)).ok);
  for(const role of ['anon','authenticated'])await assert.rejects(()=>as(role,()=>q('select public.plan_original_side_seal_v1(current_date-8,10)')),/permission denied/);
  // From four days old (20261231110000): the same calls, sooner; every other refusal stands.
  const beforeFour=await counts();
  await db.exec(FOUR);await db.exec(FOUR);
  assert.deepEqual(await counts(),beforeFour,'the migration touches no row');
  const N=await seed('n',today,-5,'filled',['verified_binary']),O=await seed('o',today,-4,'filled',['verified_binary']);
  const P=await seed('p',today,-5,'none',['verified_binary','disputed']),R=await seed('r',today,-5,'working',['verified_binary']);
  await assert.rejects(()=>q('select public.plan_original_side_seal_v1(current_date-3,10)'),/seal_window_too_recent/);
  assert.deepEqual(await sealable('current_date-3'),[],'a cutoff inside the last 4 days seals nothing');
  const now=await sealable('current_date-4');
  assert.ok(now.includes(N)&&now.includes(L),'a settled call five days old may be sealed');
  for(const [id,why] of [[O,'four days old'],[P,'its newest settlement is disputed'],[R,'an open order'],[C,'an open order'],[D,'unverified'],[E,'open allocation'],[G,'no payout entry']])
   assert.ok(!now.includes(id),why);
  for(const id of [O,P,R])await assert.rejects(async()=>register(fresh({calls:[id],period:await label(id),part_number:19})),/call_not_sealable/);
  const left=new Set();
  for(let i=0;i<4;i++){const d=(await one(`select public.plan_original_side_seal_v1(current_date-4,10) p`)).p;if(!d.period)break;
   assert.equal((await register(fresh({calls:d.calls,period:d.period,part_number:d.part_number,tables:d.tables}))).r.duplicate,false);d.calls.forEach(c=>left.add(c));}
  assert.ok(left.has(N)&&left.has(L));assert.equal((await register(part)).r.duplicate,true,'an older part still registers again unchanged');
  for(const f of ['arbdesk_private.original_side_sealable(date)','public.plan_original_side_seal_v1(date,integer)','public.register_original_side_sealed_v1(jsonb)'])
   assert.deepEqual(await one(`select has_function_privilege('anon',$1,'execute') a,has_function_privilege('authenticated',$1,'execute') b,has_function_privilege('service_role',$1,'execute') c`,[f]),{a:false,b:false,c:true},f);
  console.log('original-side sealed registry: capacity and existing definitions unchanged, eligibility, outside-recomputed digests, refusals, idempotent retry, append-only service grants passed');
 }finally{await db.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
