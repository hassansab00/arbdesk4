/** Original PostgreSQL responses are the oracle, not repeated JS arithmetic. */
const assert=require('node:assert/strict');
module.exports=async function(db,data,checks){
 const q=async(s,p)=>(await db.query(s,p)).rows,engine=require('../../web/lib/server/originalSideEngine.cjs'),{PGlite:BasePGlite}=require('@electric-sql/pglite');
 let starts=0;function PGlite(){starts++;return new BasePGlite();}
 const permission=(await q(`select has_function_privilege('anon','public.read_original_side_inputs(uuid,jsonb,jsonb,jsonb,jsonb)','execute') a,
  has_function_privilege('authenticated','public.authorize_original_side_read(uuid,uuid)','execute') b,
  has_function_privilege('service_role','public.read_original_side_inputs(uuid,jsonb,jsonb,jsonb,jsonb)','execute') c`))[0];
 assert.deepEqual(permission,{a:false,b:false,c:true});
 const specs=await q(`select provolatile,prosecdef,proconfig from pg_proc where oid in('public.authorize_original_side_read(uuid,uuid)'::regprocedure,'public.read_original_side_inputs(uuid,jsonb,jsonb,jsonb,jsonb)'::regprocedure)`);
 assert.equal(specs.length,2);for(const r of specs){assert.equal(r.provolatile,'s');assert.equal(r.prosecdef,true);assert.ok(r.proconfig.includes('search_path=""'));}
 const current=async(owner,scope,p)=>(await q('select public.read_original_side_inputs($1,$2,$3,$4,$5) value',[owner,scope,p.metadata,p.known,p.knownRows]))[0].value;
 let reads=0;
 for(const check of checks){
  const scope=check.kind==='history'?{op:'history',from:check.from,to:check.to,stake:check.stake,account:null,offset:0}:{op:'call',call:check.call,stake:check.stake,account:null};
  const p=engine.prepare(data,scope),hot=await current(check.owner,scope,p);
  assert.equal(hot.packets.original_side_books.length,0,'unchanged retained books do not leave Supabase again');
  for(const name of ['original_side_calls','original_side_quotes','original_side_settlements','original_side_allocations'])assert.equal(hot.packets[name].length,0,'unchanged immutable payload is represented by a checked current hash');
  assert.deepEqual(await engine.execute(p,hot,check.owner,scope,PGlite),check.expected,'entire original response, arbitrary stake and legacy arithmetic agree');reads++;
 }
 assert.equal(starts,1,'one initialized engine serves different owners/stakes without retaining their input rows');
 assert.equal(engine.diagnostics().index_builds,1,'unchanged snapshot identities/hashes are indexed once, without reparsing full books on each read');
 let splitReads=0,sealedCalls=[];
 {
  // Stage B: the same evidence split into a rolling bundle and one sealed weekly
  // part (docs/private_original_side_sealed_parts.md) reads exactly as before.
  const KEY=engine.SEALED,keyOf=(table,raw)=>String(JSON.parse(raw)[KEY[table]]);
  // The fixture dates its calls from today and the day before, so on some days
  // they fall in two ISO weeks. Seal the week whose calls carry priced, ordered
  // and settled evidence, whichever day the suite runs on.
  const callChecks=checks.filter(c=>c.kind!=='history'),callIds=[...new Set(callChecks.map(c=>c.call))];
  const weeks=(await q(`select to_char(target_date,'IYYY-"W"IW') period,array_agg(call_id::text order by call_id) ids
   from arbdesk_private.original_side_calls where call_id=any($1::uuid[]) group by 1 order by min(target_date)`,[callIds]));
  let firstWeek=weeks[0].period;sealedCalls=weeks[0].ids;
  for(const w of weeks){
   const m=(await q('select arbdesk_private.original_side_seal_members($1::uuid[]) m',[w.ids]))[0].m;
   if(m.original_side_quotes.rows&&m.original_side_orders.rows&&m.original_side_settlements.rows){firstWeek=w.period;sealedCalls=w.ids;break;}
  }
  const members=(await q('select arbdesk_private.original_side_seal_members($1::uuid[]) m',[sealedCalls]))[0].m,packetsOf=d=>Object.fromEntries(d.packets.map(x=>[x.table,x.rows]));
  const part={schema:1,period:firstWeek,part:1,calls:sealedCalls,rows:{},manifest:{}},rolling=structuredClone(data),all=packetsOf(data);
  for(const table of Object.keys(KEY)){
   const ids=new Set(members[table].ids);part.rows[table]=all[table].filter(raw=>ids.has(keyOf(table,raw)));
   assert.equal(part.rows[table].length,members[table].rows,table+': every sealed member is in the frozen bundle');
   part.manifest[table]={ids:members[table].ids,rows:members[table].rows,digest:members[table].digest};
   assert.deepEqual(engine.sealDigest(table,part.rows[table]),part.manifest[table],table+': the reader digest is original_side_seal_members() digest');
   const packet=rolling.packets.find(x=>x.table===table);packet.rows=packet.rows.filter(raw=>!ids.has(keyOf(table,raw)));
  }
  assert.ok(part.rows.original_side_quotes.length&&part.rows.original_side_orders.length&&part.rows.original_side_settlements.length,'the sealed part carries priced, ordered and settled evidence');
  assert.equal(engine.sealedPart(part).digests.original_side_calls,members.original_side_calls.digest);
  for(const check of checks){
   const scope=check.kind==='history'?{op:'history',from:check.from,to:check.to,stake:check.stake,account:null,offset:0}:{op:'call',call:check.call,stake:check.stake,account:null};
   const whole=engine.prepare(data,scope),p=engine.prepare(rolling,scope,[part]),byCall=a=>[...a].sort((x,y)=>x.call_id.localeCompare(y.call_id));
   assert.deepEqual(byCall(p.metadata),byCall(whole.metadata));assert.deepEqual(p.knownRows,whole.knownRows);
   assert.deepEqual(await engine.execute(p,await current(check.owner,scope,p),check.owner,scope,PGlite),check.expected,'rolling bundle plus sealed part reads exactly as the unsplit bundle');splitReads++;
  }
  const owner=checks[0].owner,sealedCheck=callChecks.find(c=>sealedCalls.includes(c.call)&&c.owner===owner),ss={op:'call',call:sealedCheck.call,stake:sealedCheck.stake,account:null};
  const sp=engine.prepare(rolling,ss,[part]),sh=structuredClone(await current(owner,ss,sp));
  for(const name of ['original_side_calls','original_side_quotes','original_side_books','original_side_settlements'])sh.packets[name]=[];
  assert.deepEqual(await engine.execute(sp,sh,owner,ss,PGlite),sealedCheck.expected,'the sealed part alone supplies absent live immutable rows');
  assert.equal(engine.prepare(rolling,ss).metadata.length,0,'without its part the rolling bundle no longer holds the sealed call');
  const changed=structuredClone(part),quote=JSON.parse(changed.rows.original_side_quotes[0]);quote.status=quote.status+'_changed';
  changed.rows.original_side_quotes[0]=JSON.stringify(quote);changed.manifest.original_side_quotes=engine.sealDigest('original_side_quotes',changed.rows.original_side_quotes);
  assert.throws(()=>engine.prepare(data,ss,[changed]),/Sealed and retained evidence disagree/,'one key with two different rows is refused');
  const forged=structuredClone(part);forged.rows.original_side_quotes[0]=JSON.stringify(quote);
  assert.throws(()=>engine.prepare(rolling,ss,[forged]),/digest differs/,'a row that differs from its sealed digest is refused');
 }
 const owner=checks[0].owner,check=checks.find(c=>c.kind!=='history'&&c.owner===owner&&c.stake==='10'),scope={op:'call',call:check.call,stake:'10',account:null};
 const p=engine.prepare(data,scope),hot=await current(owner,scope,p),coldOnly=structuredClone(hot);
 for(const name of ['original_side_calls','original_side_quotes','original_side_books','original_side_settlements'])coldOnly.packets[name]=[];
 assert.deepEqual(await engine.execute(p,coldOnly,owner,scope,PGlite),check.expected,'retained evidence fills simulated absent live subsets');
 const bad=structuredClone(hot);bad.source_functions[Object.keys(bad.source_functions)[0]]='0'.repeat(64);
 await assert.rejects(()=>engine.execute(p,bad,owner,scope,PGlite),/contract differs/);
 const badReceipt=structuredClone(hot);badReceipt.row_refs.original_side_calls[0].sha256='0'.repeat(64);
 await assert.rejects(()=>engine.execute(p,badReceipt,owner,scope,PGlite),/immutable receipts disagree/);
 const malformed=structuredClone(hot);malformed.dependencies.bands={count:1,rows:[JSON.stringify({band_id:'00000000-0000-0000-0000-000000000001',band_label:'synthetic failure',unexpected:'must be refused'})]};
 await assert.rejects(()=>engine.execute(p,malformed,owner,scope,PGlite),/typed restoration/);
 assert.deepEqual(await engine.execute(p,hot,owner,scope,PGlite),check.expected,'failed typed load discards its engine and leaves no stale rows/owner for the next read');
 assert.equal(starts,2,'only a failed engine is replaced');
 const account=(await q('select account_id from arbdesk_private.original_side_accounts where owner_id=$1 limit 1',[owner]))[0].account_id;
 await assert.rejects(()=>q('select public.authorize_original_side_read($1,$2)',['00000000-0000-0000-0000-000000000001',account]),/owner_required|account_owner_required/);
 await assert.rejects(()=>q('select public.read_original_side_inputs($1,$2,$3,$4)',[owner,{op:'history',from:'2026-01-01',to:'2026-03-01'},[],{}]),/bounded_history/);
 await db.exec('begin');
 try{
  const settled=(await q('select * from arbdesk_private.original_side_settlements where call_id=any($1::uuid[]) order by received_at desc limit 1',[checks.filter(c=>c.kind!=='history').map(c=>c.call)]))[0];assert.ok(settled);
  const lateScope={...scope,call:settled.call_id},lp=engine.prepare(data,lateScope);
  await q(`insert into arbdesk_private.original_side_settlements(call_id,proof_hash,state,evidence,received_at)
   values($1,$2,'disputed','{"reason":"synthetic late correction"}',greatest(clock_timestamp(),$3::timestamptz+interval '1 second'))`,[settled.call_id,settled.proof_hash,settled.received_at]);
  const h=await current(owner,lateScope,lp),expected=(await q('select public.read_original_side_call($1,$2,null,10) value',[owner,settled.call_id]))[0].value;
  assert.equal(expected.settlement_state,'disputed');assert.deepEqual(await engine.execute(lp,h,owner,lateScope,PGlite),expected,'later disputed revisions override retained settled reads');
 }finally{await db.exec('rollback');}
 await db.exec('begin');
 try{
  await q(`insert into arbdesk_private.original_side_calls(call_id,city_key,target_date,checkpoint,source_kind,frozen_at,source,identity,eligibility,cutoff_at,registered_at)
   select gen_random_uuid(),c.city_key,c.target_date,c.checkpoint,c.source_kind,c.frozen_at+g*interval '1 microsecond',c.source,c.identity,c.eligibility,c.cutoff_at,c.registered_at
   from arbdesk_private.original_side_calls c cross join generate_series(1,105) g where c.call_id=$1`,[scope.call]);
  const date=(await q('select target_date::text date from arbdesk_private.original_side_calls where call_id=$1',[scope.call]))[0].date;
  for(const offset of [0,100,200]){
   const s={op:'history',from:date,to:date,offset,account:null,stake:'12.5'},prepared=engine.prepare(data,s),h=await current(owner,s,prepared);
   const expected=(await q('select public.read_original_side_history($1,$2,$2,null,null,null,12.5,$3,100) value',[owner,date,offset]))[0].value;
   assert.deepEqual(await engine.execute(prepared,h,owner,s,PGlite),expected,'first/later/empty page counts, sort and financial summaries agree');
  }
 }finally{await db.exec('rollback');}
 const c=JSON.parse(p.packets.original_side_calls.find(raw=>JSON.parse(raw).call_id===scope.call));
 const rows=[{row_key:'exact',city_key:c.city_key,target_date:c.target_date,checkpoint:c.checkpoint,predicted_band_label:c.identity.predicted_band_label,called_at:c.source.decided_at,engine_version:c.source.engine_version}];
 const s={op:'resolve',rows,stake:'12.5',account:null},prepared=engine.prepare(data,s),h=await current(owner,s,prepared);
 const expected=(await q('select public.resolve_original_side_history_rows($1,$2,null,12.5) value',[owner,rows]))[0].value;
 assert.deepEqual(await engine.execute(prepared,h,owner,s,PGlite),expected,'registered exact-source identity is unchanged');
 const canonicalStake={...s,stake:'0000010.000000'},cp=engine.prepare(data,canonicalStake),ch=await current(owner,canonicalStake,cp);
 const canonicalExpected=(await q('select public.resolve_original_side_history_rows($1,$2,null,$3::numeric) value',[owner,rows,canonicalStake.stake]))[0].value;
 assert.deepEqual(await engine.execute(cp,ch,owner,canonicalStake,PGlite),canonicalExpected,'PostgreSQL canonicalizes a valid decimal stake, including leading zeros');
 console.log(`original-side runtime: ${reads} complete golden responses, late correction, cold-only subset, first/later/empty pages and exact identity passed; ${splitReads} identical reads from rolling bundle + sealed part (${sealedCalls.length} calls)`);
 await engine.dispose();
};
