const {test}=require('node:test'),assert=require('node:assert/strict'),{createHash}=require('node:crypto'),{gzipSync}=require('node:zlib');
const lib=require('../.route-test/lib/privateHistory.js'),auth=require('../.route-test/lib/operatorAuth.js'),route=require('../.route-test/app/api/original-sides/route.js');
const contracts=require('../lib/server/originalSideSql.json'),engine=require('../lib/server/originalSideEngine.cjs');
const repo='hassansab00/Arbdesk4-archive-001',commit='a'.repeat(40),owner='abcdefab-1111-4111-8111-111111111111',call='abcdefab-2222-4222-8222-222222222222';
const stamp='2026-12-02T00:00:00+00:00',hash=b=>createHash('sha256').update(b).digest('hex');
const original={call_id:call,city_key:'fixture',target_date:'2026-12-02',checkpoint:'d1_eve',source_kind:'prediction_checkpoints',frozen_at:stamp,
 source:{decided_at:stamp,engine_version:'synthetic-fixture'},identity:{predicted_band_label:'20°C',market_id:'44444444-4444-4444-8444-444444444444'},eligibility:'eligible',cutoff_at:null,registered_at:stamp};
const names=['owners','rule_receipts','ladder_receipts','calls','books','quotes','evaluations','policies','policy_events','accounts','allocation_plans','allocations','decisions','orders','execution_events','resolution_receipts','settlements','ledger','stage_events'].map(x=>'original_side_'+x);
let fixtureNumber=0;
function fixture(){
 const packets=names.map(table=>({table,rows:table==='original_side_calls'?[JSON.stringify(original)]:[]})),envelope=p=>({payload:JSON.stringify(p),sha256:hash(JSON.stringify(p))});
 const capacity={bytes:0,limit_bytes:67108864,capture_allowed:true,cold_tier_ready:false,temporary_bridge:true};
 const dependencies=Object.fromEntries(Object.keys(engine.SCHEMAS).map(k=>[k,{count:0,rows:[]}]));
 const manifest=envelope({schema_version:'20261111214539',snapshot_at:stamp,entities:packets.map(p=>({table:p.table,rows:p.rows.length}))});
 const history=envelope({schema:2,snapshot_at:stamp,live_retirement_allowed:false,source_functions:contracts.fingerprints,coverage:'synthetic-fixture-'+fixtureNumber++});
 const payload=Buffer.from(JSON.stringify({manifest,history,packets})),blob=gzipSync(payload),file='data/original_sides/history/'+hash(blob)+'.json.gz';
 const pointer={file,sha256:hash(blob),bytes:blob.length,uncompressed_bytes:payload.length,payload_sha256:hash(payload),snapshot_at:stamp,live_retirement_allowed:false};
 const mirror=Buffer.from(JSON.stringify({tables:{original_side_evidence:{through:stamp,history_bundle:pointer}}}));
 const receipt={destination:{repo,private:true},files:{'data/mirror/manifest.json':{sha256:hash(mirror),bytes:mirror.length},[file]:{sha256:hash(blob),bytes:blob.length}}};
 const flags={deny:false,session:true,badRepo:false,badBytes:false,badContract:false,upstreamFailure:false,fallback:false};let pause=null;
 const calls=[],rpcs=[];
 const fetcher=async(url,options)=>{
  calls.push(url);assert.equal(options.redirect,'error');assert.equal(options.cache,'no-store');assert.equal(options.headers.Authorization,'Bearer fixture-private-read');const path=new URL(url).pathname;
  if(path.endsWith('/'+repo))return Response.json({full_name:repo,private:!flags.badRepo,visibility:flags.badRepo?'public':'private'});
  if(path.endsWith('/git/ref/heads/main'))return Response.json({object:{sha:commit}});
  assert.equal(new URL(url).searchParams.get('ref'),commit);
  if(path.endsWith('/data/private_archive_snapshot.json'))return Response.json(receipt);
  if(path.endsWith('/data/mirror/manifest.json'))return new Response(mirror);
  if(path.endsWith('/'+file))return new Response(flags.badBytes?Buffer.concat([blob,Buffer.from('tampered')]):blob);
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
   packets:Object.fromEntries(['calls','quotes','books','settlements','accounts','orders','allocations'].map(k=>['original_side_'+k,[]])),book_refs:[],
   row_refs:Object.fromEntries(['calls','quotes','settlements','allocations'].map(k=>['original_side_'+k,[]])),dependencies},error:null};
 }};
 return {client,fetcher,calls,rpcs,flags:o=>Object.assign(flags,o),pause:fn=>{pause=fn;}};
}
const scope={op:'call',call,account:null,stake:'12.5'};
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
 try{let r=await route.GET(request(false));assert.equal(r.status,401);assert.equal(f.calls.length,0);
  r=await route.GET(request(true));assert.equal(r.status,200);assert.match(r.headers.get('cache-control'),/private, no-store/);assert.equal((await r.json()).data.call_id,call);
  f.flags({deny:true});f.calls.length=0;r=await route.GET(request(true));assert.equal(r.status,403);assert.equal(f.calls.length,0);
  f.flags({deny:false,upstreamFailure:true});r=await route.GET(request(true));assert.equal(r.status,503);assert.equal((await r.json()).data,null);
 }finally{auth.serviceClient=previous;global.fetch=previousFetch;if(previousToken===undefined)delete process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;else process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=previousToken;}
});
