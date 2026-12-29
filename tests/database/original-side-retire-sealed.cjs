// Stage D of sealing old original-side calls
// (supabase/migrations/20261218120000_original_side_retire_sealed.sql), run on
// the real original-side fixture after the continuity v2 checks. Proves that a
// registered part's observation-only calls leave the live tables while a call
// the paper desk traded stays with every row; that a book or resolution
// receipt another live row reads stays; that the rolling membership and the
// history dependencies are the same after the removal as before it; that a
// retry, a part registered too recently, a part whose rows changed, a part with
// nothing to retire and a wrong identity are each handled without removing
// anything; that a retired call is not registered again and not offered for
// registration; that the live readers report themselves incomplete; and that
// only the service role may call it. Everything is rolled back.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const MIG=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261218120000_original_side_retire_sealed.sql'),'utf8');
const COPY=fs.readFileSync(path.join(__dirname,'../../sql/ad4_original_side_retire_sealed.sql'),'utf8');
// The later re-statement: a sealed call is not asked about again, and the
// attempts recorded after its registration move to a table that keeps them.
const LATE=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20270102090000_sealed_calls_are_not_asked_again.sql'),'utf8');
const LATE_COPY=fs.readFileSync(path.join(__dirname,'../../sql/ad4_original_side_late_events.sql'),'utf8');
const HASHES=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20270104090000_moved_events_prove_themselves.sql'),'utf8');
const HASHES_COPY=fs.readFileSync(path.join(__dirname,'../../sql/ad4_original_side_late_event_hashes.sql'),'utf8');
// The live append-only trigger, with its archive exemption (sql/ad4_70).
const IMMUTABLE=fs.readFileSync(path.join(__dirname,'../../sql/ad4_70_archive_exemption.sql'),'utf8')
 .match(/create or replace function arbdesk_private\.immutable_record\(\)[\s\S]*?\$fn\$;/)[0];
const TEXTS=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20270108100000_retired_calls_texts_leave.sql'),'utf8');
const TEXTS_COPY=fs.readFileSync(path.join(__dirname,'../../sql/ad4_original_side_texts_archive.sql'),'utf8');
module.exports=async function(db){
 const q=async(s,p)=>(await db.query(s,p)).rows;
 const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
 assert.equal(COPY,MIG,'the sql/ copy is the migration');assert.equal(LATE_COPY,LATE,'the sql/ copy is the migration');assert.equal(HASHES_COPY,HASHES,'the sql/ copy is the migration');
 // Only the documented functions are created or replaced.
 const made=[...MIG.matchAll(/create or replace function\s+([a-z_]+\.[a-z0-9_]+)\s*\(/gi)].map(m=>m[1]).sort();
 assert.deepEqual(made,['arbdesk_private.original_side_observation_only','arbdesk_private.original_side_seal_digests',
  'arbdesk_private.original_side_unregistered_first_calls','public.begin_original_side_continuity_archive_v2',
  'public.begin_original_side_history_archive','public.original_side_live_reads_complete','public.original_side_runtime',
  'public.prune_prediction_checkpoints','public.register_original_side_call','public.retire_original_side_sealed_v1']);
 for(const f of ['read_original_side_call','read_original_side_history','resolve_original_side_history_rows','original_side_projection',
  'original_side_calculate','original_side_quote_usable','original_side_owner_valid','begin_original_side_continuity_archive_v1'])
  assert.ok(!new RegExp('function\\s+[a-z_]+\\.'+f+'\\s*\\(','i').test(MIG),'reader '+f+' is untouched');

 const v2=async()=>{const r=(await q('select public.begin_original_side_continuity_archive_v2() b'))[0].b;
  assert.equal(hash(r.original.payload),r.original.sha256);
  const h=JSON.parse(r.history.payload);delete h.snapshot_at;delete h.capacity;
  return {sealed:r.sealed,entities:JSON.parse(r.original.payload).entities,history:h};};
 const count=async(t,col,ids)=>Number((await q(`select count(*) n from arbdesk_private.${t} where ${col}::text=any($1)`,[ids]))[0].n);
 const digestOf=async calls=>(await q('select arbdesk_private.original_side_seal_digests(arbdesk_private.original_side_seal_members($1::uuid[])) d',[calls]))[0].d;
 let n=10;
 const register=async(sha,calls,tables,age)=>{
  await q(`insert into arbdesk_private.private_original_side_sealed_parts(part_sha256,period,part_number,sealed_before,file,bytes,call_count,tables,registered_at)
   values($1,'2026-W40',$2,'2026-10-05','data/original_sides/sealed/'||$1||'.json.gz',1000,$3,$4,clock_timestamp()-$5::interval)`,
   [sha,n++,calls.length,tables??await digestOf(calls),age]);
  for(const c of calls)await q('insert into arbdesk_private.private_original_side_sealed_calls(call_id,part_sha256) values($1,$2)',[c,sha]);
 };
 const retire=(sha,extra={})=>q('select public.retire_original_side_sealed_v1($1) r',
  [{part_sha256:sha,private_commit:'c'.repeat(40),file:'data/original_sides/sealed/'+sha+'.json.gz',bytes:1000,...extra}]).then(r=>r[0].r);

 await db.exec('begin');
 try{
  // The fixture reinstalls 20261111214539 after the migrations; install this
  // again so its re-stated functions are the ones tested.
  await db.exec(IMMUTABLE);await db.exec(MIG);await db.exec(LATE);await db.exec(LATE);
  const obsOnly=async ids=>(await q('select arbdesk_private.original_side_observation_only($1::uuid[]) a',[ids]))[0].a;
  // A traded call with a captured book and settlements, and an observation-only call with settlements.
  // The fixture's calls froze before 20270107090000 kept registration to the
  // evening call: register them as the freeze trigger did then.
  await db.exec(`do $$ declare id uuid; begin
   for id in select v.checkpoint_id from public.v_day_max_original_calls v where not exists(
    select 1 from arbdesk_private.original_side_calls c where c.call_id=v.checkpoint_id) loop
    begin perform public.register_original_side_call(id); exception when others then null; end;
   end loop; end $$`);
  const traded=(await q(`select c.call_id::text id,q.snapshot_id book from arbdesk_private.original_side_calls c
   join arbdesk_private.original_side_quotes q on q.call_id=c.call_id and q.snapshot_id is not null
   where exists(select 1 from arbdesk_private.original_side_orders o where o.call_id=c.call_id)
    and exists(select 1 from arbdesk_private.original_side_settlements s where s.call_id=c.call_id)
   order by c.call_id limit 1`))[0];
  assert.ok(traded,'fixture has a traded call with a book and settlements');
  const watched=(await q(`select c.call_id::text id from arbdesk_private.original_side_calls c
   where exists(select 1 from arbdesk_private.original_side_settlements s where s.call_id=c.call_id) and c.call_id::text<>$1
   order by c.call_id`,[traded.id])).map(r=>r.id).find(Boolean);
  assert.deepEqual(await obsOnly([watched]),[watched],'fixture has an observation-only call with settlements');
  // The observation-only call gains a quote on its own book, a quote on the
  // traded call's book, an evaluation registered as preserved, and a stage
  // event with no account.
  const ownBook='retire-own-book';
  await q(`insert into arbdesk_private.original_side_books(snapshot_id,depth_hash,token_id,observed_at,payload)
   select $1,depth_hash,token_id,observed_at,payload from arbdesk_private.original_side_books where snapshot_id=$2`,[ownBook,traded.book]);
  const [own,shared]=['f6666666-0000-4000-8000-0000000000a1','f6666666-0000-4000-8000-0000000000a2'];
  await q(`insert into arbdesk_private.original_side_quotes(attempt_id,call_id,side,quote_kind,status,requested_at,snapshot_id)
   values($1,$3,'YES','direct','captured',now(),$4),($2,$3,'NO','direct','captured',now(),$5)`,[own,shared,watched,ownBook,traded.book]);
  const evaluation=(await q(`insert into arbdesk_private.original_side_evaluations(quote_id,calculation_version,stake,result)
   values($1,'retire-test',10,'{}') returning evaluation_id::text id,to_jsonb(original_side_evaluations)::text raw`,[own]))[0];
  await q(`insert into arbdesk_private.private_evaluation_preservation(entity,record_id,source_sha256,private_commit,snapshot_sha256)
   values('original_side_evaluations',$1,$2,$3,$4)`,[evaluation.id,hash(evaluation.raw),'e'.repeat(40),'f'.repeat(64)]);
  await q(`insert into arbdesk_private.original_side_stage_events(call_id,stage,reason) values($1,'observe','retire-test')`,[watched]);
  // A second observation-only call on its own market, with a day-max entry:
  // its history dependencies must stay in the bundle after it leaves.
  const solo='f5555555-0000-0000-0000-000000000090';
  assert.equal(Number((await q('select count(*) n from public.day_max_prediction_entries where checkpoint_id=$1',[solo]))[0].n),1);
  assert.deepEqual(await obsOnly([traded.id,watched,solo]),[watched,solo].sort());
  // A stage event tied to an account keeps a call live.
  const accounted='f6666666-0000-4000-8000-0000000000b1';
  await q(`insert into arbdesk_private.original_side_stage_events(call_id,account_id,stage,reason) values($1,$1,'observe','retire-test')`,[accounted]);
  assert.deepEqual(await obsOnly([accounted]),[]);

  const P='1'.repeat(64);
  const members=(await q('select arbdesk_private.original_side_seal_members($1::uuid[]) m',[[traded.id,watched,solo]]))[0].m;
  await register(P,[traded.id,watched,solo],null,'1 day');
  assert.equal((await q('select public.original_side_live_reads_complete() c'))[0].c,true);
  const before=await v2();
  assert.deepEqual(before.sealed.applied.map(p=>p.part_sha256),[P]);
  const keptBefore=await digestOf([traded.id]);
  const membersOf=(await q('select arbdesk_private.original_side_seal_members($1::uuid[]) m',[[watched,solo]]))[0].m;
  const markets=(await q(`select call_id::text,identity->>'market_id' market_id from arbdesk_private.original_side_calls where call_id=any($1) order by call_id`,[[watched,solo]]));
  const ledger=(await q(`select coalesce(jsonb_agg(to_jsonb(l) order by entry_id),'[]') j from arbdesk_private.original_side_ledger l`))[0].j;

  // The venue is asked again after the registration: an attempt about a
  // retired call and one about the traded call.
  const attempt=c=>q(`insert into arbdesk_private.original_side_stage_events(call_id,stage,reason) values($1,'settlement_attempt','late-test') returning event_id::text id,to_jsonb(original_side_stage_events) j`,[c]).then(r=>r[0]);
  const late=[await attempt(watched),await attempt(traded.id)];
  assert.deepEqual((await v2()).sealed.changed,[P],'the late attempts make the part differ');
  // Any other late event, or one tied to an account, still refuses.
  for(const [stage,account] of [['observe',null],['settlement_attempt',watched]]){
   await db.exec('savepoint other');
   await q(`insert into arbdesk_private.original_side_stage_events(call_id,account_id,stage,reason) values($1,$2,$3,'late-test')`,[watched,account,stage]);
   await assert.rejects(()=>retire(P),/sealed_part_changed_since_registration/);
   await db.exec('rollback to savepoint other');
  }
  // The export archives a live row by continuity v1's hash of it.
  const live=JSON.parse((await q('select public.begin_original_side_continuity_archive_v1() a'))[0].a.original.payload)
   .entities.find(e=>e.table==='original_side_stage_events').immutable_sha256;
  const done=await retire(P);
  assert.equal(done.late_events,2);
  assert.deepEqual((await q('select event_id id,event j from arbdesk_private.private_original_side_late_events order by event_id::bigint')),late,'each late attempt is kept whole');
  assert.deepEqual((await q('select public.original_side_late_event_hashes($1::text[]) h',[[...late.map(e=>e.id),'0']]))[0].h,
   Object.fromEntries(late.map(e=>[e.id,live[e.id]])),'a moved attempt has the hash it had live');
  for(const role of ['anon','authenticated']){
   await db.exec('savepoint hashes');await db.exec('set role '+role);
   await assert.rejects(()=>q(`select public.original_side_late_event_hashes('{}')`),/permission denied/);
   await db.exec('rollback to savepoint hashes');
  }
  assert.equal(await count('original_side_stage_events','event_id',late.map(e=>e.id)),0);
  assert.equal(done.state,'retired');assert.equal(done.retired_calls,2);assert.equal(done.kept_calls,1);
  for(const t of ['original_side_calls','original_side_quotes','original_side_evaluations','original_side_settlements','original_side_stage_events'])
   assert.equal(done.deleted[t],membersOf[t].rows,t+': every member of the retired call leaves');
  const own_=(await q('select arbdesk_private.original_side_seal_members($1::uuid[]) m',[[watched,solo]]))[0].m;
  for(const t of Object.keys(own_))assert.equal(own_[t].rows,0,t+': the retired call has no live rows left');
  assert.equal(done.deleted.original_side_calls,2);assert.equal(done.deleted.original_side_quotes,2);
  assert.equal(done.deleted.original_side_evaluations,1);assert.equal(done.deleted.original_side_stage_events,1);
  assert.equal(done.deleted.original_side_books,1,'its own book leaves; the traded call\'s book stays');
  assert.equal(await count('original_side_books','snapshot_id',[traded.book]),1);
  assert.equal(await count('original_side_books','snapshot_id',[ownBook]),0);
  const receipts=members.original_side_resolution_receipts.ids;
  const stillRead=(await q('select distinct proof_hash v from arbdesk_private.original_side_settlements where proof_hash=any($1)',[receipts])).map(r=>r.v);
  assert.equal(done.deleted.original_side_resolution_receipts,receipts.length-stillRead.length,'a receipt another live settlement reads stays');
  assert.deepEqual(await digestOf([traded.id]),keptBefore,'the traded call keeps every row');
  assert.deepEqual((await q(`select coalesce(jsonb_agg(to_jsonb(l) order by entry_id),'[]') j from arbdesk_private.original_side_ledger l`))[0].j,ledger);
  const difference=(await q(`select count(*) n from arbdesk_private.original_side_accounts a where
   a.cash is distinct from (select coalesce(sum(cash_delta),0) from arbdesk_private.original_side_ledger l where l.account_id=a.account_id)
   or a.reserved_cash is distinct from (select coalesce(sum(reserved_delta),0) from arbdesk_private.original_side_ledger l where l.account_id=a.account_id)`))[0].n;
  assert.equal(Number(difference),0,'every account still reconciles with its ledger');
  const recorded=(await q('select * from arbdesk_private.private_original_side_retired_parts'))[0];
  assert.equal(recorded.part_sha256,P);assert.deepEqual(recorded.evaluations,[evaluation.id]);
  assert.deepEqual(recorded.kept,keptBefore);
  assert.deepEqual(await q('select call_id::text,market_id from arbdesk_private.private_original_side_retired_calls order by call_id'),markets,'the retired call keeps its market for the history dependencies');
  // The rolling membership and the history dependencies do not change.
  const after=await v2();
  assert.ok(before.history.dependencies.day_max_prediction_entries.rows.some(r=>JSON.parse(r).checkpoint_id===solo),'the retired call\'s entry is a history dependency');
  assert.deepEqual(after.entities,before.entities,'the rolling membership is the same after the removal');
  assert.deepEqual(after.history,before.history,'the history dependencies are the same after the removal');
  assert.deepEqual(after.sealed,before.sealed);
  assert.equal((await q('select public.original_side_live_reads_complete() c'))[0].c,false);
  // v1 still lists the preserved evaluation, which v2 leaves to the part.
  const v1=JSON.parse((await q('select public.begin_original_side_continuity_archive_v1() a'))[0].a.original.payload)
   .entities.find(e=>e.table==='original_side_evaluations');
  assert.ok(v1.preserved_ids.includes(evaluation.id));
  assert.ok(!after.entities.find(e=>e.table==='original_side_evaluations').preserved_ids.includes(evaluation.id));

  // A sealed call is no longer a settlement candidate; the same call unsealed is.
  const asked=async()=>(await q('select public.original_side_settlement_candidates(50) c'))[0].c.map(c=>c.call_id);
  await db.exec('savepoint candidates');
  await q(`insert into arbdesk_private.original_side_calls select (jsonb_populate_record(c,jsonb_build_object('call_id',v.id,'target_date',current_date-5))).*
   from arbdesk_private.original_side_calls c,(values('f7777777-0000-4000-8000-000000000001'),('f7777777-0000-4000-8000-000000000002')) v(id) where c.call_id=$1`,[traded.id]);
  await q('insert into arbdesk_private.private_original_side_sealed_calls(call_id,part_sha256) values($1,$2)',['f7777777-0000-4000-8000-000000000001',P]);
  const list=await asked();
  assert.ok(list.includes('f7777777-0000-4000-8000-000000000002')&&!list.includes('f7777777-0000-4000-8000-000000000001'));
  await db.exec('rollback to savepoint candidates');

  // A retry changes nothing.
  const again=await retire(P);
  assert.equal(again.state,'already_retired');assert.deepEqual(again.deleted,done.deleted);
  // Not before an earlier run registered it, not when its rows changed, and
  // nothing when every call was traded.
  const others=(await q(`select call_id::text id from arbdesk_private.original_side_calls where call_id::text<>all($1) order by call_id`,[[traded.id,watched,solo]])).map(r=>r.id);
  const lone=others.find(Boolean),tradedToo=(await q(`select c.call_id::text id from arbdesk_private.original_side_calls c
   where exists(select 1 from arbdesk_private.original_side_orders o where o.call_id=c.call_id) and c.call_id::text<>$1 order by 1 limit 1`,[traded.id]))[0];
  const freshCalls=others.filter(c=>c!==tradedToo?.id);
  const [Q,R,S]=['2'.repeat(64),'3'.repeat(64),'4'.repeat(64)];
  await register(Q,[freshCalls[0]],null,'1 hour');
  assert.equal((await retire(Q)).state,'registered_too_recently');
  const stale=await digestOf([freshCalls[1]]);stale.original_side_calls={...stale.original_side_calls,digest:'0'.repeat(64)};
  await register(R,[freshCalls[1]],stale,'1 day');
  await db.exec('savepoint changed');
  await assert.rejects(()=>retire(R),/sealed_part_changed_since_registration/);
  await db.exec('rollback to savepoint changed');
  if(tradedToo){
   await register(S,[tradedToo.id],null,'1 day');
   assert.equal((await retire(S)).state,'nothing_retirable');
  }
  for(const [bad,re] of [[{bytes:999},/sealed_part_identity_differs/],[{private_commit:'xyz'},/retire_part_identity_required/],
   [{file:'data/elsewhere.json.gz'},/retire_part_identity_required/]]){
   await db.exec('savepoint bad');await assert.rejects(()=>retire(Q,bad),re);await db.exec('rollback to savepoint bad');
  }
  await db.exec('savepoint missing');await assert.rejects(()=>retire('5'.repeat(64)),/sealed_part_not_registered/);await db.exec('rollback to savepoint missing');
  assert.equal(await count('original_side_calls','call_id',freshCalls.slice(0,2)),2,'a refused part keeps its calls');
  assert.equal(Number((await q('select count(*) n from arbdesk_private.private_original_side_retired_parts'))[0].n),1);

  // A retired call is not registered again, offered for registration, or counted unregistered.
  const marker=(await q('select public.register_original_side_call($1) r',[solo]))[0].r;
  assert.deepEqual(marker,{call_id:solo,retired:true,eligibility:'retired'});
  assert.equal(await count('original_side_calls','call_id',[solo]),0);
  const historical=(await q('select public.original_side_runtime(10) r'))[0].r.historical_calls.map(x=>x.checkpoint_id);
  assert.ok(!historical.includes(solo)&&!historical.includes(traded.id));
  const checkpoint=Number((await q('select count(*) n from public.prediction_checkpoints where checkpoint_id=$1',[watched]))[0].n);
  const unregistered=(await q(`select call_id::text id from arbdesk_private.original_side_unregistered_first_calls(current_date+400)`)).map(r=>r.id);
  assert.ok(!unregistered.includes(watched),'a sealed call is not an unregistered first call');
  if(checkpoint)console.log('original-side retire: the retired call is also a checkpoint the prune now passes');

  // Only the service role reads or calls it; nobody edits the registry.
  for(const role of ['anon','authenticated']){
   for(const call of [()=>retire(P),()=>q('select public.original_side_live_reads_complete()')]){
    await db.exec('savepoint denied');await db.exec('set role '+role);
    await assert.rejects(call,/permission denied/);
    await db.exec('rollback to savepoint denied');
   }
  }
  await db.exec('savepoint service');await db.exec('set role service_role');
  assert.equal(Number((await q('select count(*) n from arbdesk_private.private_original_side_retired_calls'))[0].n),2);
  await assert.rejects(()=>q(`insert into arbdesk_private.private_original_side_retired_parts(part_sha256,private_commit,retired_calls,kept_calls,kept,deleted,evaluations)
   values($1,$2,1,0,'{}','{}','[]')`,[Q,'c'.repeat(40)]),/permission denied/);
  await db.exec('rollback to savepoint service');
  await db.exec('savepoint immutable');
  await assert.rejects(()=>q('delete from arbdesk_private.private_original_side_retired_calls'),/immutable|append-only/i);
  await db.exec('rollback to savepoint immutable');
  await db.exec('savepoint direct');
  await assert.rejects(()=>q('delete from arbdesk_private.original_side_calls where call_id=$1',[traded.id]),/immutable|append-only/i,'no direct removal');
  await db.exec('rollback to savepoint direct');

  // The rule texts and ladders no live call names leave by the archive's hash;
  // the rolling membership lists them as before (20270108100000).
  assert.equal(TEXTS_COPY,TEXTS,'the sql/ copy is the migration');
  await db.exec(TEXTS);await db.exec(TEXTS);
  const RT='original_side_rule_receipts',LT='original_side_ladder_receipts',[orphanRule,orphanLadder]=['7'.repeat(64),'8'.repeat(64)];
  await q(`insert into arbdesk_private.${RT}(rules_sha256,rules_text,received_at,source_url) values($1,'old rule',now()-interval '40 days','u')`,[orphanRule]);
  await q(`insert into arbdesk_private.${LT}(ladder_sha256,ladder) values($1,'[{"band_label":"7"}]')`,[orphanLadder]);
  const named=(await q(`select identity->>'rules_sha256' r,identity->>'ladder_sha256' l from arbdesk_private.original_side_calls where call_id=$1`,[traded.id]))[0];
  const plan=async()=>(await q('select public.plan_original_side_texts_v1(100) p'))[0].p.texts,texts=await plan();
  assert.ok(texts.some(t=>t.record_id===orphanRule)&&texts.some(t=>t.record_id===orphanLadder));
  assert.ok(!texts.some(t=>t.record_id===named.r||t.record_id===named.l),'a text a live call names is not offered');
  const COMMIT='d'.repeat(40),leave=(rows,commit=COMMIT)=>q('select public.retire_original_side_texts_v1($1,$2) r',[commit,JSON.stringify(rows)]).then(r=>r[0].r);
  for(const [rows,commit,re] of [[[{...texts[0],source_sha256:'0'.repeat(64)}],COMMIT,/text_archive_hash_differs/],[texts,'x',/text_archive_proof_required/],
   [[texts[0],texts[0]],COMMIT,/text_distinct_bounded_rows_required/],[[{...texts[0],entity:'original_side_calls'}],COMMIT,/text_row_identity_required/],
   [[{entity:RT,record_id:'9'.repeat(64),source_sha256:'9'.repeat(64)}],COMMIT,/text_archive_hash_differs/]]){
   await db.exec('savepoint text');await assert.rejects(()=>leave(rows,commit),re);await db.exec('rollback to savepoint text');
  }
  const whole=await v2(),gone=await leave(texts);
  assert.deepEqual([gone.removed,gone.kept],[texts.length,0]);
  assert.deepEqual(await v2(),whole,'the archive membership and hashes are the same after they left');
  assert.deepEqual(await plan(),[]);
  assert.equal((await leave(texts)).removed,0,'a retry removes nothing');
  await q(`insert into arbdesk_private.${RT}(rules_sha256,rules_text,received_at,source_url) values($1,'old rule',now(),'u') on conflict do nothing`,[orphanRule]);
  assert.equal(await count(RT,'rules_sha256',[orphanRule]),0,'an archived text is not written again');
  assert.deepEqual(await v2(),whole);
  if(named.r){
   const live=(await q(`select encode(sha256(convert_to(to_jsonb(r)::text,'UTF8')),'hex') h from arbdesk_private.${RT} r where rules_sha256=$1`,[named.r]))[0];
   if(live){assert.equal((await leave([{entity:RT,record_id:named.r,source_sha256:live.h}])).kept,1);assert.equal(await count(RT,'rules_sha256',[named.r]),1,'a named text stays');}
  }
  for(const role of ['anon','authenticated'])for(const call of [()=>plan(),()=>leave(texts)]){
   await db.exec('savepoint denied');await db.exec('set role '+role);await assert.rejects(call,/permission denied/);await db.exec('rollback to savepoint denied');
  }
  await db.exec('savepoint text');await assert.rejects(()=>q(`delete from arbdesk_private.${RT}`),/immutable|append-only/i);await db.exec('rollback to savepoint text');
 }finally{await db.exec('rollback');}
 console.log('original-side retire sealed: observation-only calls leave, traded calls and shared books and receipts stay, rolling membership and history unchanged, retries, early, changed and fully traded parts handled, retired calls not registered again, service role only');
};
