const {test}=require('node:test'),assert=require('node:assert/strict'),{createHash}=require('node:crypto'),{gzipSync}=require('node:zlib');
const lib=require('../.route-test/lib/privateHistory.js'),auth=require('../.route-test/lib/operatorAuth.js'),route=require('../.route-test/app/api/original-sides/route.js');
const contracts=require('../lib/server/originalSideSql.json'),engine=require('../lib/server/originalSideEngine.cjs');
const repo='hassansab00/Arbdesk4-archive-001',commit='a'.repeat(40),owner='abcdefab-1111-4111-8111-111111111111',call='abcdefab-2222-4222-8222-222222222222';
const stamp='2026-12-02T00:00:00+00:00',hash=b=>createHash('sha256').update(b).digest('hex');
const original={call_id:call,city_key:'fixture',target_date:'2026-12-02',checkpoint:'d1_eve',source_kind:'prediction_checkpoints',frozen_at:stamp,
 source:{decided_at:stamp,engine_version:'synthetic-fixture'},identity:{predicted_band_label:'20°C',market_id:'44444444-4444-4444-8444-444444444444'},eligibility:'eligible',cutoff_at:null,registered_at:stamp};
const names=['owners','rule_receipts','ladder_receipts','calls','books','quotes','evaluations','policies','policy_events','accounts','allocation_plans','allocations','decisions','orders','execution_events','resolution_receipts','settlements','ledger','stage_events'].map(x=>'original_side_'+x);
let fixtureNumber=0;
// Parts are cached by content hash across reads; empty the cache to see a read.
const forget=()=>{const {budget}=lib.privateHistoryCache();lib.privateHistoryCache(0);lib.privateHistoryCache(budget);};
// A sealed weekly part as stage C will write it; its manifest digests are
// computed exactly as original_side_seal_members() computes them.
function sealedDoc(rows,{period='2026-W49',calls=[call]}={}){
 const all=Object.fromEntries(Object.keys(engine.SEALED).map(t=>[t,rows[t]||[]]));
 return {schema:1,period,part:1,calls,rows:all,manifest:Object.fromEntries(Object.keys(all).map(t=>[t,engine.sealDigest(t,all[t])]))};
}
function fixture({rolling=[JSON.stringify(original)],parts=[],sources=[],emptyList=false}={}){
 const packets=names.map(table=>({table,rows:table==='original_side_calls'?rolling:[]})),envelope=p=>({payload:JSON.stringify(p),sha256:hash(JSON.stringify(p))});
 const capacity={bytes:0,limit_bytes:67108864,capture_allowed:true,cold_tier_ready:false,temporary_bridge:true};
 const dependencies=Object.fromEntries(Object.keys(engine.SCHEMAS).map(k=>[k,{count:0,rows:[]}]));
 const manifest=envelope({schema_version:'20261111214539',snapshot_at:stamp,entities:packets.map(p=>({table:p.table,rows:p.rows.length}))});
 const history=envelope({schema:2,snapshot_at:stamp,live_retirement_allowed:false,source_functions:contracts.fingerprints,coverage:'synthetic-fixture-'+fixtureNumber++});
 const payload=Buffer.from(JSON.stringify({manifest,history,packets})),blob=gzipSync(payload),file='data/original_sides/history/'+hash(blob)+'.json.gz';
 const pointer={file,sha256:hash(blob),bytes:blob.length,uncompressed_bytes:payload.length,payload_sha256:hash(payload),snapshot_at:stamp,live_retirement_allowed:false};
 // Each part's manifest entry states what the part's own manifest claims.
 const assets={},listed=(directory,list)=>list.map(({doc,raw,entry=x=>x,served,receipt=true,missing=false})=>{
  const body=raw??Buffer.from(JSON.stringify(doc)),gz=gzipSync(body),path=`data/original_sides/${directory}/`+hash(gz)+'.json.gz',claims=doc?.manifest??{};
  assets[path]={blob:served?served(gz):gz,receipt,missing};
  return entry({period:doc?.period??'2026-W49',part:doc?.part??1,file:path,sha256:hash(gz),bytes:gz.length,uncompressed_bytes:body.length,calls:doc?.calls??[call],
   rows:Object.fromEntries(Object.entries(claims).map(([t,m])=>[t,m.rows])),digests:Object.fromEntries(Object.entries(claims).map(([t,m])=>[t,m.digest]))});
 });
 const sealed=listed('sealed',parts),source_parts=listed('sources',sources);
 const mirror=Buffer.from(JSON.stringify({tables:{original_side_evidence:{through:stamp,history_bundle:pointer,...(parts.length||emptyList?{sealed}:{}),...(sources.length?{source_parts}:{})}}}));
 const receipt={destination:{repo,private:true},files:{'data/mirror/manifest.json':{sha256:hash(mirror),bytes:mirror.length},[file]:{sha256:hash(blob),bytes:blob.length}}};
 for(const e of [...sealed,...source_parts])if(assets[e.file]?.receipt)receipt.files[e.file]={sha256:e.sha256,bytes:e.bytes};
 const flags={deny:false,session:true,badRepo:false,badBytes:false,badContract:false,upstreamFailure:false,fallback:false};let pause=null;
 const calls=[],rpcs=[],served=[];
 const fetcher=async(url,options)=>{
  calls.push(url);assert.equal(options.redirect,'error');assert.equal(options.cache,'no-store');assert.equal(options.headers.Authorization,'Bearer fixture-private-read');const path=new URL(url).pathname;
  if(path.endsWith('/'+repo))return Response.json({full_name:repo,private:!flags.badRepo,visibility:flags.badRepo?'public':'private'});
  if(path.endsWith('/git/ref/heads/main'))return Response.json({object:{sha:commit}});
  assert.equal(new URL(url).searchParams.get('ref'),commit);
  if(path.endsWith('/data/private_archive_snapshot.json'))return Response.json(receipt);
  if(path.endsWith('/data/mirror/manifest.json'))return new Response(mirror);
  if(path.endsWith('/'+file))return new Response(flags.badBytes?Buffer.concat([blob,Buffer.from('tampered')]):blob);
  const asset=Object.keys(assets).find(a=>path.endsWith('/'+a));if(asset&&!assets[asset].missing){served.push(asset);return new Response(assets[asset].blob);}
  if(path.includes('/data/original_sides/sealed/')||path.includes('/data/original_sides/sources/'))return new Response('missing',{status:404});
  throw Error('Unexpected private request');
 };
 const client={rpc:async(name,args)=>{
  rpcs.push(name);
  if(name==='verify_original_side_session')return {data:flags.session?owner:null,error:null};
  if(name==='authorize_original_side_read')return flags.deny?{data:null,error:{code:'P0001',message:'account_owner_required'}}:{data:{owner_id:owner,account_id:args.p_account},error:null};
  if(name==='read_original_side_call')return {data:{call_id:args.p_call,fixture_unregistered:true},error:null};
  if(name==='resolve_original_side_history_rows')return {data:{rows:args.p_rows.map(r=>({row_key:r.row_key,call:null,reason:'no_proven_original_call_link'}))},error:null};
  assert.equal(name,'read_original_side_inputs');if(pause)await pause();if(flags.upstreamFailure)return {data:null,error:{message:'unavailable'}};
  return {data:{schema:1,owner_id:owner,account_id:args.p_scope.account,observed_at:stamp,live_retirement_allowed:false,source_functions:flags.badContract?{}:contracts.fingerprints,
   selected:flags.fallback?[]:args.p_cold_calls,mapping:args.p_scope.op==='resolve'?args.p_scope.rows.map((r,i)=>({index:i,row_key:r.row_key??null,call_id:flags.fallback?null:call})):[],
   page:{total_calls:flags.fallback?0:1,offset:args.p_scope.offset??0,limit:100,truncated:false},capacity,
   packets:Object.fromEntries(['calls','quotes','books','settlements','accounts','orders','allocations'].map(k=>['original_side_'+k,k==='calls'&&flags.hotCalls?flags.hotCalls:[]])),book_refs:[],
   row_refs:Object.fromEntries(['calls','quotes','settlements','allocations'].map(k=>['original_side_'+k,[]])),dependencies},error:null};
 }};
 return {client,fetcher,calls,rpcs,served,flags:o=>Object.assign(flags,o),pause:fn=>{pause=fn;}};
}
const scope={op:'call',call,account:null,stake:'12.5'};
// A source part as freeze_sources() writes it (20261217100000): the frozen
// projection of first calls that were never registered, or their error.
const unregistered={...original,registered_at:null};
function sourceDoc(rows,{period='2026-W49',calls=rows.map(r=>JSON.parse(r).call_id),unreadable=[]}={}){
 return {schema:1,kind:'original_side_sources',period,part:1,calls:[...calls,...unreadable.map(u=>u.call_id)],unreadable,rows:{original_side_calls:rows},manifest:{original_side_calls:{pk:'call_id',...engine.sealDigest('original_side_calls',rows)}}};
}
test('one committed input asset produces a stake-specific result and every read rechecks visibility and live access',async()=>{
 const f=fixture(),r=await lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher);
 assert.equal(r.call_id,call);assert.equal(r.sides.YES.comparison_stake,'12.5');assert.equal(r.sides.NO.paper_orders.length,0);assert.equal(r.archive.private_commit,commit);assert.equal(r.archive.live_retirement_allowed,false);
 assert.deepEqual(f.rpcs,['authorize_original_side_read','read_original_side_inputs']);assert.equal(f.calls.length,5);
 const upper=await lib.readPrivateHistory(f.client,owner.toUpperCase(),{...scope,call:call.toUpperCase()},'fixture-private-read',f.fetcher);
 assert.equal(upper.call_id,call);assert.equal(upper.archive.state,'verified');assert.ok(!f.rpcs.includes('read_original_side_call'),'UUID case keeps the same archived identity');
 f.flags({badRepo:true});await assert.rejects(()=>lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher),/active and private/);
 f.flags({badRepo:false,deny:true});f.calls.length=0;await assert.rejects(()=>lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher),lib.PrivateHistoryAccessError);assert.equal(f.calls.length,0);
});
test('current-input failures never return a stale result or silently use the original financial reader',async()=>{
 for(const flags of [{badContract:true},{upstreamFailure:true}]){const f=fixture();f.flags(flags);await assert.rejects(()=>lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher));assert.ok(!f.rpcs.includes('read_original_side_call'));}
});
test('changed committed bytes are refused before any current financial read',async()=>{
 const f=fixture();f.flags({badBytes:true});await assert.rejects(()=>lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher),/bytes differ/);assert.deepEqual(f.rpcs,['authorize_original_side_read']);
});
test('concurrent reads serialize within a bounded queue and keep their requested stakes',async()=>{
 const f=fixture();let entered,unblock;
 const ready=new Promise(resolve=>{entered=resolve;}),gate=new Promise(resolve=>{unblock=resolve;});let first=true;
 f.pause(async()=>{if(first){first=false;entered();await gate;}});
 const one=lib.readPrivateHistory(f.client,owner,{...scope,stake:'10'},'fixture-private-read',f.fetcher);await ready;
 const two=lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher);
 await Promise.resolve();assert.equal(f.rpcs.filter(n=>n==='read_original_side_inputs').length,1);
 unblock();const [a,b]=await Promise.all([one,two]);assert.equal(a.sides.YES.comparison_stake,'10');assert.equal(b.sides.YES.comparison_stake,'12.5');
});
test('unregistered exact calls and rows retain original-source fallback',async()=>{
 const f=fixture();f.flags({fallback:true});const fallback=await lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher);assert.equal(fallback.fixture_unregistered,true);assert.equal(fallback.archive.state,'verified_with_live_exact_source');assert.equal(fallback.archive.live_exact_source_calls,1);
 const r=await lib.readPrivateHistory(f.client,owner,{op:'resolve',account:null,stake:'12.5',rows:[{row_key:'unlinked',city_key:'missing',target_date:'2026-12-02',checkpoint:'d1_eve'}]},'fixture-private-read',f.fetcher);
 assert.deepEqual(r.rows,[{row_key:'unlinked',call:null,reason:'no_proven_original_call_link'}]);assert.ok(f.rpcs.includes('resolve_original_side_history_rows'));
});
test('route checks session and current account before GitHub and preserves private no-store headers',async()=>{
 const f=fixture(),previous=auth.serviceClient,previousFetch=global.fetch,previousToken=process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;
 auth.serviceClient=()=>f.client;global.fetch=f.fetcher;process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN='fixture-private-read';
 const request=authorized=>new Request('https://desk.example/api/original-sides?op=call&call='+call,{headers:authorized?{cookie:'ad4-original-side-owner='+'a'.repeat(64)}:{}});
 // An anonymous caller is refused when sign-in is required; with it off the server resolves the sole owner.
 try{process.env.OPERATOR_SIGN_IN='required';let r=await route.GET(request(false));assert.equal(r.status,401);assert.equal(f.calls.length,0);delete process.env.OPERATOR_SIGN_IN;
  r=await route.GET(request(true));assert.equal(r.status,200);assert.match(r.headers.get('cache-control'),/private, no-store/);assert.equal((await r.json()).data.call_id,call);
  f.flags({deny:true});f.calls.length=0;r=await route.GET(request(true));assert.equal(r.status,403);assert.equal(f.calls.length,0);
  f.flags({deny:false,upstreamFailure:true});r=await route.GET(request(true));assert.equal(r.status,503);assert.equal((await r.json()).data,null);
 }finally{auth.serviceClient=previous;global.fetch=previousFetch;delete process.env.OPERATOR_SIGN_IN;if(previousToken===undefined)delete process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;else process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=previousToken;}
});

test('an empty sealed list reads exactly as a manifest that lists none',async()=>{
 const none=fixture(),empty=fixture({emptyList:true});
 assert.deepEqual(await lib.readPrivateHistory(empty.client,owner,scope,'fixture-private-read',empty.fetcher),await lib.readPrivateHistory(none.client,owner,scope,'fixture-private-read',none.fetcher));
 assert.equal(empty.calls.length,5);assert.deepEqual(empty.served,[]);
});
test('a call moved from the rolling bundle into a sealed part reads exactly as before, and other calls never fetch it',async()=>{
 const whole=fixture(),expected=await lib.readPrivateHistory(whole.client,owner,scope,'fixture-private-read',whole.fetcher);
 forget();const doc=sealedDoc({original_side_calls:[JSON.stringify(original)]}),split=fixture({rolling:[],parts:[{doc}]});
 const r=await lib.readPrivateHistory(split.client,owner,scope,'fixture-private-read',split.fetcher);
 assert.deepEqual(r,expected);assert.equal(split.served.length,1);
 for(const s of [{...scope,call:'abcdefab-3333-4333-8333-333333333333'},{op:'history',account:null,stake:'12.5',from:'2026-12-14',to:'2026-12-20',offset:0}]){
  forget();const other=fixture({rolling:[],parts:[{doc}]});await lib.readPrivateHistory(other.client,owner,s,'fixture-private-read',other.fetcher).catch(()=>null);assert.deepEqual(other.served,[],'a part outside the scope is not read');
 }
 forget();const history=fixture({rolling:[],parts:[{doc}]}),hs={op:'history',account:null,stake:'12.5',from:'2026-12-01',to:'2026-12-03',offset:0};
 const page=await lib.readPrivateHistory(history.client,owner,hs,'fixture-private-read',history.fetcher),wholePage=fixture();
 assert.deepEqual(page,await lib.readPrivateHistory(wholePage.client,owner,hs,'fixture-private-read',wholePage.fetcher));assert.equal(history.served.length,1);
 const same=fixture({parts:[{doc}]});assert.deepEqual(await lib.readPrivateHistory(same.client,owner,scope,'fixture-private-read',same.fetcher),expected,'identical rows in both documents are one row');
});
test('a missing, tampered, conflicting, misdescribed or oversized sealed part is refused, never read in part',async()=>{
 const doc=sealedDoc({original_side_calls:[JSON.stringify(original)]}),changed=sealedDoc({original_side_calls:[JSON.stringify({...original,city_key:'changed'})]});
 const wrongDigest=structuredClone(doc);wrongDigest.manifest.original_side_calls.digest='0'.repeat(64);
 const otherWeek=sealedDoc({original_side_calls:[JSON.stringify(original)]},{period:'2026-W50'});
 const cases=[
  [{rolling:[],parts:[{doc,missing:true}]},/Sealed history part 2026-W49\/1 is unavailable.*404/],
  [{rolling:[],parts:[{doc,receipt:false}]},/no bounded committed receipt/],
  [{rolling:[],parts:[{doc,served:gz=>Buffer.concat([gz,Buffer.from('tampered')])}]},/bytes differ from committed receipt/],
  [{parts:[{doc:changed}]},/Sealed and retained evidence disagree/],
  [{rolling:[],parts:[{doc},{doc:{...changed,part:2,calls:[call]}}]},/listed in two parts/],
  [{rolling:[],parts:[{doc:wrongDigest}]},/Sealed part digest differs/],
  [{rolling:[],parts:[{doc,entry:e=>({...e,digests:{...e.digests,original_side_calls:'0'.repeat(64)}})}]},/differs from its manifest entry/],
  [{rolling:[],parts:[{doc:otherWeek}]},/differ from its period/],
  [{rolling:[],parts:[{doc,entry:e=>({...e,uncompressed_bytes:32*1024*1024+1})}]},/no bounded committed receipt/],
  [{rolling:[],parts:[{raw:Buffer.alloc(32*1024*1024+1,32),entry:e=>({...e,uncompressed_bytes:1000})}]},/over its bound/],
 ];
 for(const [options,error]of cases){
  forget();const f=fixture(options);await assert.rejects(()=>lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher),error,String(error));
  assert.ok(!f.rpcs.includes('read_original_side_inputs')&&!f.rpcs.includes('read_original_side_call'),'no current financial read and no fallback after a refused part');
 }
 // Two parts with the same key and different rows are refused by the engine itself.
 const a=sealedDoc({original_side_calls:[JSON.stringify(original)]}),b=sealedDoc({original_side_books:[]},{calls:[call]});
 b.rows.original_side_calls=[JSON.stringify({...original,city_key:'changed'})];b.manifest.original_side_calls=engine.sealDigest('original_side_calls',b.rows.original_side_calls);b.part=2;
 const rolling={manifest:null,history:null,packets:names.map(table=>({table,rows:[]}))};
 assert.throws(()=>engine.prepare(rolling,scope,[a,b]),/Sealed and retained evidence disagree/);
 assert.throws(()=>engine.sealDigest('original_side_calls',[JSON.stringify(original),JSON.stringify(original)]),/duplicated/);
 // A read with no parts, or any cache eviction, lets go of the last merge and so of its parts' rows.
 const solo=sealedDoc({original_side_calls:[JSON.stringify(original)]}),built=()=>engine.diagnostics().merges_built,n0=built();
 engine.prepare(rolling,scope,[solo]);engine.prepare(rolling,scope,[solo]);assert.equal(built(),n0+1,'the same parts reuse their merge');
 engine.prepare(rolling,scope,[]);engine.prepare(rolling,scope,[solo]);assert.equal(built(),n0+2,'a read without parts drops the merge');
 engine.releaseMerges();engine.prepare(rolling,scope,[solo]);assert.equal(built(),n0+3,'an eviction drops every merge');
});
test('decoded bytes kept between reads stay within the cache budget, least recently used out first',async()=>{
 const initial=lib.privateHistoryCache().budget;
 try{forget();
  const doc=sealedDoc({original_side_calls:[JSON.stringify(original)]}),f=fixture({rolling:[],parts:[{doc}]});
  await lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher);
  const full=lib.privateHistoryCache();assert.ok(full.bytes<=full.budget);
  const partKey=full.entries.find(k=>k.startsWith('part:')),bundleKey=full.entries.at(-2);assert.ok(partKey&&bundleKey.startsWith('bundle:'));
  const smaller=lib.privateHistoryCache(1);assert.equal(smaller.bytes,0);assert.deepEqual(smaller.entries,[]);
  lib.privateHistoryCache(initial);await lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher);
  assert.equal(f.served.length,2,'an evicted part is read and verified again');
  const both=lib.privateHistoryCache(),partBytes=Buffer.byteLength(JSON.stringify(doc));
  const kept=lib.privateHistoryCache(both.bytes-1);assert.ok(kept.bytes<=both.bytes-1);assert.deepEqual(kept.entries,[partKey],'the older bundle leaves first');assert.equal(kept.bytes,partBytes);
  assert.throws(()=>lib.privateHistoryCache(initial+1),/Bounded/);
 }finally{lib.privateHistoryCache(initial);}
});
test('a first call the checkpoint prune took reads from its source part, a registered row wins, and history pages never fetch one',async()=>{
 forget();const doc=sourceDoc([JSON.stringify(unregistered)]),f=fixture({rolling:[],sources:[{doc}]});
 const r=await lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher);
 assert.equal(r.call_id,call);assert.equal(r.archive.state,'verified');assert.ok(!f.rpcs.includes('read_original_side_call'),'no live fallback for a frozen source');
 assert.equal(f.served.length,1);assert.ok(lib.privateHistoryCache().entries.some(k=>k.startsWith('source:')));
 const live=fixture({rolling:[]});live.flags({fallback:true});assert.equal((await lib.readPrivateHistory(live.client,owner,scope,'fixture-private-read',live.fetcher)).archive.state,'verified_with_live_exact_source','without the part the call falls back as before');
 forget();const both=fixture({sources:[{doc:sourceDoc([JSON.stringify({...unregistered,city_key:'source-copy'})])}]}),whole=fixture();
 const registered=await lib.readPrivateHistory(both.client,owner,scope,'fixture-private-read',both.fetcher);
 assert.deepEqual(registered,await lib.readPrivateHistory(whole.client,owner,scope,'fixture-private-read',whole.fetcher),'the rolling row wins over a source row');
 for(const s of [{op:'history',account:null,stake:'12.5',from:'2026-12-01',to:'2026-12-03',offset:0},{...scope,call:'abcdefab-3333-4333-8333-333333333333'}]){
  forget();const other=fixture({rolling:[],sources:[{doc}]});await lib.readPrivateHistory(other.client,owner,s,'fixture-private-read',other.fetcher).catch(()=>null);assert.deepEqual(other.served,[],'a source part outside the scope is not read');
 }
 forget();const rows=fixture({rolling:[],sources:[{doc}]});
 await lib.readPrivateHistory(rows.client,owner,{op:'resolve',account:null,stake:'12.5',rows:[{row_key:'r',city_key:'fixture',target_date:'2026-12-02',checkpoint:'d1_eve'}]},'fixture-private-read',rows.fetcher);
 assert.equal(rows.served.length,1,'exact rows read the source part of their week');
});
test('a frozen source row gives way to the same call registered since, and to nothing else',async()=>{
 const doc=sourceDoc([JSON.stringify(unregistered)]);
 forget();const f=fixture({rolling:[],sources:[{doc}]});f.flags({hotCalls:[JSON.stringify(original)]});
 assert.equal((await lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher)).call_id,call,'the live registered row replaces its frozen copy');
 forget();const g=fixture({rolling:[],sources:[{doc}]});g.flags({hotCalls:[JSON.stringify({...original,city_key:'changed'})]});
 await assert.rejects(()=>lib.readPrivateHistory(g.client,owner,scope,'fixture-private-read',g.fetcher),/disagree/,'any other difference still refuses');
 forget();const h=fixture();h.flags({hotCalls:[JSON.stringify({...original,registered_at:'2026-12-03T00:00:00+00:00'})]});
 await assert.rejects(()=>lib.readPrivateHistory(h.client,owner,scope,'fixture-private-read',h.fetcher),/disagree/,'a registered archive row is never replaced');
});
test('a tampered, misdescribed or doubly claimed source part is refused, never read in part',async()=>{
 const doc=sourceDoc([JSON.stringify(unregistered)]),wrongDigest=structuredClone(doc);wrongDigest.manifest.original_side_calls.digest='0'.repeat(64);
 const cases=[
  [{rolling:[],sources:[{doc:wrongDigest}]},/Source part digest differs/],
  [{rolling:[],sources:[{doc:sourceDoc([JSON.stringify(original)])}]},/differ from its period/],
  [{rolling:[],sources:[{doc:sourceDoc([JSON.stringify(unregistered)],{period:'2026-W50'})}]},/differ from its period/],
  [{rolling:[],sources:[{doc:{...doc,kind:'original_side_sealed'}}]},/Source part contract differs/],
  [{rolling:[],sources:[{doc:sourceDoc([JSON.stringify(unregistered)],{unreadable:[{call_id:call,error:'x'}]})}]},/(listed in two parts|contract differs|calls differ)/],
  [{rolling:[],parts:[{doc:sealedDoc({original_side_calls:[JSON.stringify(original)]})}],sources:[{doc}]},/sealed part and a source part/],
  [{rolling:[],sources:[{doc,entry:e=>({...e,file:e.file.replace('/sources/','/sealed/')})}]},/no bounded committed receipt/],
  [{rolling:[],sources:[{doc,served:gz=>Buffer.concat([gz,Buffer.from('tampered')])}]},/bytes differ from committed receipt/],
 ];
 for(const [options,error]of cases){
  forget();const f=fixture(options);await assert.rejects(()=>lib.readPrivateHistory(f.client,owner,scope,'fixture-private-read',f.fetcher),error,String(error));
  assert.ok(!f.rpcs.includes('read_original_side_inputs')&&!f.rpcs.includes('read_original_side_call'),'no current financial read and no fallback after a refused source part');
 }
 const unreadable=sourceDoc([],{unreadable:[{call_id:call,error:'original_band_unavailable'}]});assert.deepEqual(engine.sourcePart(unreadable).calls,[call]);
 const rolling={manifest:null,history:null,packets:names.map(table=>({table,rows:[]}))};
 assert.equal(engine.prepare(rolling,scope,[],[unreadable]).metadata.length,0,'an unreadable call adds no row');
 const twice=sourceDoc([JSON.stringify({...unregistered,city_key:'other'})]);twice.part=2;
 assert.throws(()=>engine.prepare(rolling,scope,[],[doc,twice]),/Source parts disagree/);
});
