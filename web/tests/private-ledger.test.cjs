const {test}=require('node:test'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto'),{gzipSync}=require('node:zlib');
const lib=require('../.route-test/lib/privateLedger.js');
const {PRIVATE_ARCHIVE_REPO}=require('../.route-test/lib/privateArchive.js');
const auth=require('../.route-test/lib/operatorAuth.js'),route=require('../.route-test/app/api/original-sides/route.js');
const owner='11111111-1111-4111-8111-111111111111',account='33333333-3333-4333-8333-333333333333';
const stranger='22222222-2222-4222-8222-222222222222',commit='a'.repeat(40),credential='fixture-private-token';
const stamp='2026-12-02T10:00:00Z',root='data/original_sides/ledger/';
const hash=b=>createHash('sha256').update(b).digest('hex');
const entry=id=>({entry_id:String(id),cash_delta:'-0.000001',reserved_delta:'0.000000',event_type:'synthetic',call_id:null,order_id:null,settlement_id:null,recorded_at:stamp,detail:{fixture:true}});
const all=Array.from({length:250},(_,i)=>entry(9007199254740993n+BigInt(250-i)));
const metadata={allocation_plans:[{status:'current-live-plan'}],stage_events:[{reason:'current-live-stage'}]};
function hot(rows,before=null){const candidates=rows.filter(x=>before===null||BigInt(x.entry_id)<BigInt(before));const entries=candidates.slice(0,100);return {...metadata,entries,next_before:entries.at(-1)?.entry_id??null,truncated:candidates.length>100};}
function fixture(rows=all){
 const files={},data=new Map(),calls=[];
 const put=(path,value)=>{const raw=Buffer.isBuffer(value)?value:Buffer.from(JSON.stringify(value));data.set(path,raw);files[path]={bytes:raw.length,sha256:hash(raw),rows:null};return {file:path,...files[path]};};
 const pages=[];
 for(let i=0;i<rows.length;i+=100){const group=rows.slice(i,i+100),payload={schema:1,reader_sha256:lib.LEDGER_READER,owner_id:owner,account_id:account,entries:group};const bytes=gzipSync(JSON.stringify(payload));
  const proof=put(root+hash(bytes)+'.json.gz',bytes);pages.push({...proof,rows:group.length,min_id:group.at(-1).entry_id,max_id:group[0].entry_id});}
 const index={schema:1,reader_sha256:lib.LEDGER_READER,membership_sha256:'b'.repeat(64),snapshot_at:stamp,live_retirement_allowed:false,accounts:[{owner_id:owner,account_id:account,entries:rows.length,pages}]};
 const indexBytes=Buffer.from(JSON.stringify(index)),pointer=put(root+'index-'+hash(indexBytes)+'.json',indexBytes);
 const mirror={tables:{original_side_evidence:{through:stamp,ledger:{file:pointer.file,sha256:pointer.sha256}}}};
 put('data/mirror/manifest.json',mirror);
 const receipt={destination:{repo:PRIVATE_ARCHIVE_REPO,private:true},files};
 let privateRepo=true;
 const fetcher=async(url,options)=>{
  calls.push([url,options]);assert.equal(options.headers.Authorization,'Bearer '+credential);assert.equal(options.cache,'no-store');assert.equal(options.redirect,'error');
  const u=new URL(url),base='/repos/'+PRIVATE_ARCHIVE_REPO;
  if(u.pathname===base)return Response.json({full_name:PRIVATE_ARCHIVE_REPO,private:privateRepo,visibility:privateRepo?'private':'public',archived:false,disabled:false});
  if(u.pathname===base+'/git/ref/heads/main')return Response.json({object:{sha:commit}});
  assert.equal(u.searchParams.get('ref'),commit);
  const path=u.pathname.slice((base+'/contents/').length);
  if(path==='data/private_archive_snapshot.json')return Response.json(receipt);
  if(data.has(path))return new Response(data.get(path));
  throw Error('Unexpected fixture private asset');
 };
 const reindex=()=>{const b=Buffer.from(JSON.stringify(index));const p=put(root+'index-'+hash(b)+'.json',b);mirror.tables.original_side_evidence.ledger={file:p.file,sha256:p.sha256};put('data/mirror/manifest.json',mirror);};
 return {data,calls,index,mirror,files,fetcher,put,reindex,setPublic(){privateRepo=false;}};
}
const read=(f,live,before=null,id=owner,acct=account)=>lib.readPrivateLedger(hot(live,before),id,acct,before,credential,f.fetcher);
test('every hot/cold cursor page equals the original immutable ledger without losing current metadata',async()=>{
 for(const live of [all,[],all.filter((_,i)=>i%3===0),all.slice(0,70),all.slice(190)]){
  const f=fixture();let cursor=null,seen=[];
  for(let p=0;p<4;p++){
   const result=await read(f,live,cursor),expected=hot(all,cursor);
   assert.deepEqual(result.entries,expected.entries);assert.deepEqual(result.allocation_plans,metadata.allocation_plans);assert.deepEqual(result.stage_events,metadata.stage_events);
   assert.equal(result.next_before,expected.next_before);assert.equal(result.truncated,expected.truncated);assert.equal(result.archive.state,'verified');
   seen.push(...result.entries);if(!result.truncated)break;cursor=result.next_before;
  }
  assert.deepEqual(seen,all);assert.equal(JSON.stringify(seen).includes(credential),false);
 }
});
test('late hot entries, empty archive, arbitrary numeric cutoffs and maximum bigint preserve exact receipts',async()=>{
 const extra=entry('9223372036854775807'),merged=[extra,...all],f=fixture();
 for(const before of [null,'9223372036854775807',all[93].entry_id,all[199].entry_id,'1','0']){
  const result=await read(f,merged.filter((_,i)=>i%2===0),before),expected=hot(merged,before);
  assert.deepEqual(result.entries,expected.entries);assert.equal(result.truncated,expected.truncated);assert.equal(result.next_before,expected.next_before);
 }
 const empty=fixture([]),r=await read(empty,[extra]);assert.deepEqual(r.entries,[extra]);assert.equal(r.truncated,false);
 for(const cursor of ['9223372036854775808','1.5','-1','1e4','a','9'.repeat(20)])assert.equal(lib.validLedgerCursor(cursor),false);
 assert.equal(lib.validLedgerCursor('9223372036854775807'),true);
});
test('conflicting overlapping immutable money receipts and another owner refuse',async()=>{
 const f=fixture(),changed=structuredClone(all.slice(0,40));changed[0].cash_delta='1.000000';
 await assert.rejects(read(f,changed),/disagree/);
 await assert.rejects(read(f,[],null,stranger),/owner differs/);
 const g=fixture();g.index.accounts[0].owner_id=stranger;g.reindex();await assert.rejects(read(g,[]),/owner differs/);
});
test('tampered gzip, index receipt, page binding, incomplete membership and public destination refuse',async()=>{
 let f=fixture();f.data.set(f.index.accounts[0].pages[0].file,Buffer.from('tampered'));await assert.rejects(read(f,[]),/committed receipt/);
 f=fixture();f.index.accounts[0].pages[0].min_id=f.index.accounts[0].pages[0].max_id;f.reindex();await assert.rejects(read(f,[]),/indexed membership/);
 f=fixture();f.index.accounts[0].entries++;f.reindex();await assert.rejects(read(f,[]),/incomplete|membership/);
 f=fixture();f.index.accounts[0].pages[1].max_id=f.index.accounts[0].pages[0].max_id;f.reindex();await assert.rejects(read(f,[]),/overlaps/);
 f=fixture();f.index.reader_sha256='0'.repeat(64);f.reindex();await assert.rejects(read(f,[]),/contract differs/);
 f=fixture();f.setPublic();await assert.rejects(read(f,[]),/active and private/);assert.equal(f.calls.length,1);
 f=fixture();delete f.files[f.mirror.tables.original_side_evidence.ledger.file];await assert.rejects(read(f,[]),/committed receipt/);
 f=fixture();f.mirror.tables.original_side_evidence.ledger=null;f.put('data/mirror/manifest.json',f.mirror);await assert.rejects(read(f,[]),/pointer is invalid/);
 f=fixture();const p=f.index.accounts[0].pages[0],packet={schema:1,reader_sha256:lib.LEDGER_READER,owner_id:stranger,account_id:account,entries:all.slice(0,100)},b=gzipSync(JSON.stringify(packet));const proof=f.put(root+hash(b)+'.json.gz',b);Object.assign(p,proof,{rows:100});f.reindex();await assert.rejects(read(f,[]),/another account/);
});
test('unconfigured deployments keep the live ledger and invalid cursor input never reaches SQL',async()=>{
 const previous=auth.serviceClient,previousToken=process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;const calls=[];delete process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;
 auth.serviceClient=()=>({rpc:async(name,args)=>{calls.push([name,args]);return {data:name==='verify_original_side_session'?owner:hot(all),error:null};}});
 const request=cursor=>new Request('https://desk.example/api/original-sides?op=ledger&account='+account+(cursor?'&before='+cursor:''),{headers:{cookie:'ad4-original-side-owner='+'c'.repeat(64)}});
 try{let r=await route.GET(request());assert.equal(r.status,200);assert.deepEqual((await r.json()).data,hot(all));
  calls.length=0;r=await route.GET(request('9223372036854775808'));assert.equal(r.status,400);assert.deepEqual(calls.map(x=>x[0]),['verify_original_side_session']);
 }finally{auth.serviceClient=previous;if(previousToken!==undefined)process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=previousToken;}
});
test('before first verified publication and for a newly created account keep live data explicitly labelled',async()=>{
 let f=fixture();delete f.mirror.tables.original_side_evidence.ledger;f.put('data/mirror/manifest.json',f.mirror);let r=await read(f,all);assert.deepEqual(r.entries,hot(all).entries);assert.equal(r.archive.state,'not_published');
 f=fixture();r=await read(f,[],null,owner,stranger);assert.equal(r.archive.state,'account_not_yet_archived');
});
test('route authorizes exact live owner/account before GitHub and refuses private failure without fallback',async()=>{
 const previous=auth.serviceClient,previousFetch=global.fetch,previousToken=process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;
 const req=()=>new Request('https://desk.example/api/original-sides?op=ledger&account='+account,{headers:{cookie:'ad4-original-side-owner='+'c'.repeat(64)}});
 const f=fixture();let denied=false,session=true,calls=[];
 process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=credential;global.fetch=f.fetcher;
 auth.serviceClient=()=>({rpc:async(name,args)=>{calls.push([name,args]);return name==='verify_original_side_session'?{data:session?owner:null,error:null}:denied?{data:null,error:{message:'private_account_owner_required'}}:{data:hot(all.slice(0,70)),error:null};}});
 try{
  let r=await route.GET(req());assert.equal(r.status,200);assert.deepEqual((await r.json()).data.entries,all.slice(0,100));assert.match(r.headers.get('cache-control'),/private.*no-store/);assert.match(r.headers.get('vary'),/Cookie, Authorization/);
  assert.deepEqual(calls[1],['read_original_side_ledger',{p_owner:owner,p_account:account,p_before:null}]);
  f.calls.length=0;denied=true;r=await route.GET(req());assert.equal(r.status,403);assert.equal(f.calls.length,0);
  denied=false;session=false;r=await route.GET(req());assert.equal(r.status,401);assert.equal(f.calls.length,0);
  session=true;global.fetch=async()=>{throw Error('fixture unavailable');};r=await route.GET(req());assert.equal(r.status,503);assert.equal((await r.json()).data,null);
 }finally{auth.serviceClient=previous;global.fetch=previousFetch;if(previousToken===undefined)delete process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;else process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=previousToken;}
});
