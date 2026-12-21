const {test}=require('node:test'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto'),{gzipSync}=require('node:zlib');
const lib=require('../.route-test/lib/privateArchive.js');
const {archiveAssetQuery}=require('../.route-test/lib/privateMirror.js');
const auth=require('../.route-test/lib/operatorAuth.js');
const route=require('../.route-test/app/api/private-archive/route.js');
const archiveRoute=require('../.route-test/app/api/archive/route.js');
const commit='a'.repeat(40),token='fixture-private-credential',cookie='b'.repeat(64);
const query=()=>new URLSearchParams('dataset=forecasts&from=2026-10-01&to=2026-10-01');
function fixture(){
 const asset='data/archive/forecasts/forecasts-2026-10-01-to-2026-10-01.csv.gz';
 const csv=gzipSync('city_key,for_date,payload\namsterdam,2026-10-01,"{""label"":""retained""}"\n');
 const index=Buffer.from(JSON.stringify({datasets:{forecasts:{table:'weather_forecasts',assets:[{asset:asset.split('/').pop(),rows:1,from:'2026-10-01',to:'2026-10-01'}]}}}));
 const proof=(bytes,rows)=>({bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex'),rows});
 const receipt={destination:{repo:lib.PRIVATE_ARCHIVE_REPO,private:true},files:{[asset]:proof(csv,1),'web/public/archive/index.json':proof(index,null)}};
 const data=new Map([[asset,csv],['web/public/archive/index.json',index]]),calls=[];
 let visible=true;
 const fetcher=async(url,options)=>{
  calls.push([url,options]);assert.equal(options.headers.Authorization,'Bearer '+token);assert.equal(options.redirect,'error');
  const u=new URL(url),base='/repos/'+lib.PRIVATE_ARCHIVE_REPO;
  if(u.pathname===base)return Response.json({full_name:lib.PRIVATE_ARCHIVE_REPO,private:visible,visibility:visible?'private':'public',archived:false,disabled:false});
  if(u.pathname===base+'/git/ref/heads/main')return Response.json({object:{sha:commit}});
  assert.equal(u.searchParams.get('ref'),commit);
  const path=u.pathname.slice((base+'/contents/').length);
  if(path==='data/private_archive_snapshot.json')return Response.json(receipt);
  if(data.has(path))return new Response(data.get(path));
  throw new Error('Unexpected fixture request');
 };
 const put=(path,text,rows)=>{const bytes=path.endsWith('.gz')?gzipSync(text):Buffer.from(text);data.set(path,bytes);receipt.files[path]=proof(bytes,rows);};
 const files=(table,items)=>items.map(([name,text,extra])=>{
  const path='data/mirror/'+table+'/'+name;put(path,text,1);
  return{file:name,rows:1,sha256:receipt.files[path].sha256,...extra};
 });
 const mirrors={tables:{
  weather_observations:{kind:'append',through:'2026-11-01T00:00:00Z',files:files('weather_observations',[
   ['weather_observations-start-to-2026-11-01.csv.gz','obs_id,observed_at,value\n1,2026-10-01T10:00:00Z,20\n',{from:null,to:'2026-11-01T00:00:00Z'}]])},
  cities:{kind:'snapshot',files:files('cities',[
   ['cities-2026-10-01.csv.gz','city_key,name\namsterdam,Amsterdam\n',{exported_at:'2026-10-01T12:00:00Z'}],
   ['cities-2026-10-02.csv.gz','city_key,name\namsterdam,Amsterdam updated\n',{}]])},
  bands:{kind:'closed',files:files('bands',[
   ['bands-start-to-2026-11-01.csv.gz','band_id,market_id\n1,m1\n',{from:null,to:'2026-11-01'}]])},
  book_snapshots:{kind:'closed',files:files('book_snapshots',[
   ['book_snapshots-start-to-2026-11-01.csv.gz','snapshot_id,mirror_resolution_date\n1,2026-10-01\n',{from:null,to:'2026-11-01'}]])}
 }};
 const saveMirror=()=>put('data/mirror/manifest.json',JSON.stringify(mirrors),null);
 saveMirror();
 return{fetcher,calls,data,receipt,asset,mirrors,saveMirror,put,setPublic(){visible=false;}};
}
test('strict CSV retains quoted newlines and refuses truncated or short records',()=>{
 assert.deepEqual(lib.privateCsv('a,b\n1,"two\nlines"\n'),[{a:'1',b:'two\nlines'}]);
 for(const s of ['a,b\n1\n','a,b\n1,"unfinished','a,a\n1,2\n'])assert.throws(()=>lib.privateCsv(s));
});
test('all files are pinned to one private commit and returned only after digest and row checks',async()=>{
 const f=fixture(),result=await lib.readPrivateArchive(query(),token,f.fetcher);
 assert.equal(result.private_commit,commit);assert.equal(result.matched,1);assert.equal(result.rows[0].city_key,'amsterdam');
 assert.deepEqual(result.rows[0].payload,{label:'retained'});assert.equal(JSON.stringify(result).includes(token),false);
});
test('changed payloads, wrong row counts and public visibility refuse without fallback',async()=>{
 let f=fixture();f.data.set(f.asset,Buffer.from('changed'));await assert.rejects(lib.readPrivateArchive(query(),token,f.fetcher),/committed receipt/);
 f=fixture();f.receipt.files[f.asset].rows=2;await assert.rejects(lib.readPrivateArchive(query(),token,f.fetcher),/row count/);
 f=fixture();f.setPublic();await assert.rejects(lib.readPrivateArchive(query(),token,f.fetcher),/active private/);assert.equal(f.calls.length,1);
});
test('with sign-in required, anonymous and revoked sessions never reach GitHub',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch,calls=[];
 auth.serviceClient=()=>({rpc:async name=>{calls.push(name);return{data:null,error:null};}});
 global.fetch=async()=>{throw new Error('GitHub must not be called');};
 try{process.env.OPERATOR_SIGN_IN='required';
  let r=await route.GET(new Request('https://desk.example/api/private-archive'));assert.equal(r.status,401);assert.deepEqual(calls,[]);
  r=await route.GET(new Request('https://desk.example/api/private-archive',{headers:{cookie:'ad4-original-side-owner='+cookie}}));assert.equal(r.status,401);assert.deepEqual(calls,['verify_original_side_session']);
 }finally{auth.serviceClient=prior;global.fetch=fetchBefore;delete process.env.OPERATOR_SIGN_IN;}
});
// Hassan, 20 Dec: "Im the only one using ... So no gating accross the platform".
test('with sign-in off, archived evidence is read without a session, still digest-verified and no-store',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch,tokenBefore=process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN,f=fixture();
 auth.serviceClient=()=>null;global.fetch=f.fetcher;process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=token;
 try{delete process.env.OPERATOR_SIGN_IN;
  const r=await route.GET(new Request('https://desk.example/api/private-archive?'+query()));assert.equal(r.status,200);
  assert.match(r.headers.get('cache-control'),/private, no-store/);assert.equal((await r.json()).returned,1);
 }finally{auth.serviceClient=prior;global.fetch=fetchBefore;if(tokenBefore===undefined)delete process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;else process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=tokenBefore;}
});
test('verified owner session reads private evidence with no-store headers',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch,tokenBefore=process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN,f=fixture();
 auth.serviceClient=()=>({rpc:async()=>({data:'fixture-owner',error:null})});global.fetch=f.fetcher;process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=token;
 try{const r=await route.GET(new Request('https://desk.example/api/private-archive?'+query(),{headers:{cookie:'ad4-original-side-owner='+cookie}}));assert.equal(r.status,200);assert.match(r.headers.get('cache-control'),/private, no-store/);assert.match(r.headers.get('vary'),/Authorization/);assert.equal((await r.json()).returned,1);
 }finally{auth.serviceClient=prior;global.fetch=fetchBefore;if(tokenBefore===undefined)delete process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN;else process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN=tokenBefore;}
});

const mq=(dataset,asset)=>new URLSearchParams({source:'mirror',dataset,...(asset?{asset}:{})});
test('private mirror catalog is receipt-verified and separates snapshot occurrences from date windows',async()=>{
 const f=fixture(),r=await lib.readPrivateArchive(new URLSearchParams('source=mirror'),token,f.fetcher);
 assert.equal(r.source,'mirror');assert.equal(r.private_commit,commit);
 assert.equal(Object.keys(r.datasets).length,4);
 assert.equal(r.datasets['mirror.cities'].rows_archived,2);
 assert.equal(r.datasets['mirror.cities'].assets[1].snapshot_at,null);
 assert.equal(r.datasets['mirror.cities'].assets[1].from,'');
 assert.match(r.datasets['mirror.book_snapshots'].coverage,/does not cover every raw/);
 assert.equal(r.datasets['mirror.bands'].date_column,null);
 assert.equal(f.calls.some(([url])=>url.includes('/contents/web/public/archive/index.json')),false);
 assert.equal(f.calls.some(([url])=>url.includes('.csv.gz')),false);
});
test('legacy index remains the default and never requests a private mirror catalog',async()=>{
 const f=fixture(),r=await lib.readPrivateArchive(new URLSearchParams(),token,f.fetcher);
 assert.deepEqual(Object.keys(r.datasets),['forecasts']);
 assert.equal(f.calls.some(([url])=>url.includes('/contents/data/mirror/')),false);
});
test('exact-file previews need no date range, preserve snapshot identity and match the browser query',async()=>{
 let f=fixture();
 const file=f.mirrors.tables.weather_observations.files[0].file;
 let r=await lib.readPrivateArchive(archiveAssetQuery('mirror.weather_observations',file),token,f.fetcher);
 assert.equal(r.returned,1);assert.equal(r.rows[0].value,'20');assert.deepEqual(r.assets_read,[file]);
 assert.equal(f.calls.filter(([url])=>url.includes('.csv.gz')).length,1);
 for(const table of ['cities','bands']){
  f=fixture();const asset=f.mirrors.tables[table].files[0].file;
  r=await lib.readPrivateArchive(mq('mirror.'+table,asset),token,f.fetcher);
  assert.equal(r.returned,1);assert.deepEqual(r.assets_read,[asset]);
 }
 f=fixture();r=await lib.readPrivateArchive(archiveAssetQuery('forecasts',f.asset.split('/').pop()),token,f.fetcher);
 assert.equal(r.returned,1);
});
test('row-date filters are bounded and snapshots/join-only rows require a single file',async()=>{
 const f=fixture(),q=mq('mirror.weather_observations');q.set('from','2026-10-01');q.set('to','2026-10-01');
 assert.equal((await lib.readPrivateArchive(q,token,f.fetcher)).matched,1);
 q.set('from','2026-10-02');q.set('to','2026-10-02');
 assert.equal((await lib.readPrivateArchive(q,token,f.fetcher)).matched,0);
 for(const table of ['cities','bands']){
  const p=mq('mirror.'+table);p.set('from','2026-10-01');p.set('to','2026-10-02');
  await assert.rejects(lib.readPrivateArchive(p,token,f.fetcher),/Choose a private mirror file/);
 }
 for(const [from,to] of [['2026-01-01','2026-11-30'],['2026-02-30','2026-03-01'],['2026-10-02','2026-10-01']]){
  q.set('from',from);q.set('to',to);await assert.rejects(lib.readPrivateArchive(q,token,f.fetcher),/at most 32 dates/);
 }
});
test('mirror manifest, file registrations, payload bytes and row counts must agree',async()=>{
 const path='data/mirror/manifest.json',table='weather_observations';
 let f=fixture();f.data.set(path,Buffer.from('{}'));await assert.rejects(lib.readPrivateArchive(new URLSearchParams('source=mirror'),token,f.fetcher),/committed receipt/);
 f=fixture();let a=f.mirrors.tables[table].files[0];a.sha256='0'.repeat(64);f.saveMirror();
 await assert.rejects(lib.readPrivateArchive(mq('mirror.'+table,a.file),token,f.fetcher),/committed receipt/);
 f=fixture();a=f.mirrors.tables[table].files[0];f.data.set('data/mirror/'+table+'/'+a.file,Buffer.from('corrupt'));
 await assert.rejects(lib.readPrivateArchive(mq('mirror.'+table,a.file),token,f.fetcher),/committed receipt/);
 f=fixture();a=f.mirrors.tables[table].files[0];a.rows=2;f.receipt.files['data/mirror/'+table+'/'+a.file].rows=2;f.saveMirror();
 await assert.rejects(lib.readPrivateArchive(mq('mirror.'+table,a.file),token,f.fetcher),/row count/);
 f=fixture();a=f.mirrors.tables[table].files[0];f.mirrors.tables[table].files.push({...a});f.saveMirror();
 await assert.rejects(lib.readPrivateArchive(new URLSearchParams('source=mirror'),token,f.fetcher),/repeated/);
});
test('unknown tables, namespace traversal and mismatched source cannot expose files',async()=>{
 const f=fixture();
 f.mirrors.tables.original_side_sessions={kind:'snapshot',files:[{file:'private.csv.gz'}]};
 f.mirrors.tables.original_side_evidence={kind:'snapshot',files:[{file:'private.csv.gz'}]};f.saveMirror();
 const r=await lib.readPrivateArchive(new URLSearchParams('source=mirror'),token,f.fetcher);
 assert.equal(r.datasets['mirror.original_side_sessions'],undefined);
 assert.equal(r.datasets['mirror.original_side_evidence'],undefined);
 for(const dataset of ['mirror.original_side_evidence','mirror.original_side_sessions','mirror.__proto__','mirror.weather_observations/../../settings','forecasts']){
  await assert.rejects(lib.readPrivateArchive(mq(dataset,'unexpected.csv.gz'),token,f.fetcher),/Unknown private/);
 }
 await assert.rejects(lib.readPrivateArchive(mq('mirror.weather_observations','../unexpected.csv.gz'),token,f.fetcher),/not registered/);
});
test('registered download links include the dataset path and pinned commit, never the credential',async()=>{
 for(const dataset of ['forecasts','mirror.cities']){
  const f=fixture(),asset=dataset==='forecasts'?f.asset.split('/').pop():f.mirrors.tables.cities.files[0].file;
  const q=archiveAssetQuery(dataset,asset,true),r=await lib.readPrivateArchive(q,token,f.fetcher);
  assert.equal(r.download,'https://github.com/'+lib.PRIVATE_ARCHIVE_REPO+'/raw/'+commit+'/'+(dataset==='forecasts'?'data/archive/forecasts/':'data/mirror/cities/')+asset);
  assert.equal(r.private_commit,commit);assert.match(r.sha256,/^[a-f0-9]{64}$/);
  assert.equal(JSON.stringify(r).includes(token),false);
  assert.equal(f.calls.some(([url])=>url.includes('.csv.gz')),false);
 }
 const f=fixture();delete f.receipt.files[f.asset];
 await assert.rejects(lib.readPrivateArchive(archiveAssetQuery('forecasts',f.asset.split('/').pop(),true),token,f.fetcher),/committed receipt/);
});
test('preview size and paging limits refuse without fetching oversized file content',async()=>{
 const f=fixture(),a=f.mirrors.tables.weather_observations.files[0];
 f.receipt.files['data/mirror/weather_observations/'+a.file].bytes=17*1024*1024;
 await assert.rejects(lib.readPrivateArchive(mq('mirror.weather_observations',a.file),token,f.fetcher),/complete-file/);
 assert.equal(f.calls.some(([url])=>url.includes('.csv.gz')),false);
 const q=mq('mirror.cities',f.mirrors.tables.cities.files[0].file);q.set('limit','5001');
 await assert.rejects(lib.readPrivateArchive(q,token,f.fetcher),/Invalid private archive page/);
});
test('with sign-in required, mirror requests keep the owner gate before any repository access',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch;
 auth.serviceClient=()=>null;global.fetch=async()=>{throw new Error('GitHub must not be called');};
 process.env.OPERATOR_SIGN_IN='required';
 try{const r=await route.GET(new Request('https://desk.example/api/private-archive?source=mirror'));assert.equal(r.status,401);assert.match(r.headers.get('cache-control'),/private, no-store/);}
 finally{auth.serviceClient=prior;global.fetch=fetchBefore;delete process.env.OPERATOR_SIGN_IN;}
});

async function archiveEnvironment(values,run){
 const previous=Object.fromEntries(Object.keys(values).map(key=>[key,process.env[key]]));
 try{
  for(const [key,value] of Object.entries(values)){
   if(value===undefined)delete process.env[key];else process.env[key]=value;
  }
  return await run();
 }finally{
  for(const [key,value] of Object.entries(previous)){
   if(value===undefined)delete process.env[key];else process.env[key]=value;
  }
 }
}

test('the default archive uses configured private storage and keeps the owner gate when sign-in is required',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch,f=fixture();
 auth.serviceClient=()=>null;global.fetch=f.fetcher;
 try{await archiveEnvironment({AD4_PRIVATE_ARCHIVE_READ_TOKEN:token,AD4_PRIVATE_ARCHIVE_WEB:undefined,OPERATOR_SIGN_IN:'required'},async()=>{
  const r=await archiveRoute.GET(new Request('https://desk.example/api/archive'));
  assert.equal(r.status,401);assert.match(r.headers.get('cache-control'),/private, no-store/);
  assert.equal(f.calls.length,0);
 });}finally{auth.serviceClient=prior;global.fetch=fetchBefore;}
});

test('the ordinary archive tab reads pinned private files without a second activation flag',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch,f=fixture();
 auth.serviceClient=()=>({rpc:async()=>({data:'fixture-owner',error:null})});global.fetch=f.fetcher;
 try{await archiveEnvironment({AD4_PRIVATE_ARCHIVE_READ_TOKEN:token,AD4_PRIVATE_ARCHIVE_WEB:undefined},async()=>{
  const r=await archiveRoute.GET(new Request('https://desk.example/api/archive?'+query(),
   {headers:{cookie:'ad4-original-side-owner='+cookie}}));
  assert.equal(r.status,200);assert.match(r.headers.get('cache-control'),/private, no-store/);
  const body=await r.json();assert.equal(body.private_commit,commit);assert.equal(body.returned,1);
  assert.equal(JSON.stringify(body).includes(token),false);
  assert.ok(f.calls.every(([url])=>url.startsWith('https://api.github.com/repos/'+lib.PRIVATE_ARCHIVE_REPO)));
 });}finally{auth.serviceClient=prior;global.fetch=fetchBefore;}
});

test('a failed configured private source cannot fall back to public or bundled history',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch,f=fixture();f.setPublic();
 auth.serviceClient=()=>({rpc:async()=>({data:'fixture-owner',error:null})});global.fetch=f.fetcher;
 try{await archiveEnvironment({AD4_PRIVATE_ARCHIVE_READ_TOKEN:token,AD4_PRIVATE_ARCHIVE_WEB:undefined},async()=>{
  const r=await archiveRoute.GET(new Request('https://desk.example/api/archive',
   {headers:{cookie:'ad4-original-side-owner='+cookie}}));
  assert.equal(r.status,503);assert.equal(f.calls.length,1);
  assert.match(r.headers.get('cache-control'),/private, no-store/);
 });}finally{auth.serviceClient=prior;global.fetch=fetchBefore;}
});

test('an explicit private mode with no read token stays unavailable after authentication',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch;
 auth.serviceClient=()=>({rpc:async()=>({data:'fixture-owner',error:null})});
 global.fetch=async()=>{throw Error('No repository read without a configured token');};
 try{await archiveEnvironment({AD4_PRIVATE_ARCHIVE_READ_TOKEN:undefined,AD4_PRIVATE_ARCHIVE_WEB:'1'},async()=>{
  const r=await archiveRoute.GET(new Request('https://desk.example/api/archive',
   {headers:{cookie:'ad4-original-side-owner='+cookie}}));
  assert.equal(r.status,503);assert.match((await r.json()).error,/AD4_PRIVATE_ARCHIVE_READ_TOKEN/);
 });}finally{auth.serviceClient=prior;global.fetch=fetchBefore;}
});

test('unconfigured local builds and explicit legacy rollback retain their source',async()=>{
 const prior=auth.serviceClient,fetchBefore=global.fetch;
 auth.serviceClient=()=>{throw Error('Legacy source does not use private owner authentication');};
 global.fetch=async()=>{throw Error('No token means no repository request');};
 try{
  for(const values of [
   {AD4_PRIVATE_ARCHIVE_READ_TOKEN:undefined,AD4_PRIVATE_ARCHIVE_WEB:undefined},
   {AD4_PRIVATE_ARCHIVE_READ_TOKEN:token,AD4_PRIVATE_ARCHIVE_WEB:'0'},
  ])await archiveEnvironment({...values,GITHUB_ARCHIVE_TOKEN:undefined,GITHUB_DISPATCH_TOKEN:undefined,GITHUB_TOKEN:undefined},async()=>{
   const r=await archiveRoute.GET(new Request('https://desk.example/api/archive'));
   assert.equal(r.status,200);const body=await r.json();
   assert.notEqual(body.repo,lib.PRIVATE_ARCHIVE_REPO);assert.equal(body.private_commit,undefined);
  });
 }finally{auth.serviceClient=prior;global.fetch=fetchBefore;}
});
