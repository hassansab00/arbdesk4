import {createHash} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {isDeepStrictEqual} from 'node:util';
import {PRIVATE_ARCHIVE_REPO} from './privateArchive';
import contracts from './server/originalSideSql.json';
import {prepare,execute,sealedPart,sourcePart,periodRange,releaseMerges} from './server/originalSideEngine.cjs';

type Scope={op:'call'|'history'|'resolve';account:string|null;stake:string;call?:string;from?:string;to?:string;cities?:string[]|null;checkpoints?:string[]|null;offset?:number;rows?:Record<string,unknown>[]};
type Client={rpc:(name:string,args:Record<string,unknown>)=>PromiseLike<{data:any;error:any}>&{abortSignal?:(signal:AbortSignal)=>PromiseLike<{data:any;error:any}>}};
const hash=(b:Buffer|string)=>createHash('sha256').update(b).digest('hex');
const digest=(s:unknown):s is string=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const uuid=(s:unknown):s is string=>typeof s==='string'&&/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(s);
const MAX_COMPRESSED=32*1024*1024,MAX_DECODED=128*1024*1024;
// Sealed weekly parts (docs/private_original_side_sealed_parts.md). Design
// bounds, not measurements: one part, one request's decoded inputs, and the
// decoded bytes kept between requests.
const MAX_PART_COMPRESSED=8*1024*1024,MAX_PART_DECODED=32*1024*1024,MAX_PARTS_PER_REQUEST=64,MAX_SEALED_ENTRIES=5000;
const DEFAULT_CACHE_BUDGET=MAX_DECODED+64*1024*1024,MAX_REQUEST_DECODED=DEFAULT_CACHE_BUDGET;
const TABLES=['owners','rule_receipts','ladder_receipts','calls','books','quotes','evaluations','policies','policy_events','accounts','allocation_plans','allocations','decisions','orders','execution_events','resolution_receipts','settlements','ledger','stage_events'].map(t=>'original_side_'+t).sort();
type Sealed={period:string;part:number;file:string;sha256:string;bytes:number;uncompressed_bytes:number;calls:string[];rows:Record<string,number>;digests:Record<string,string>};
// Least recently used first. Keys are content hashes, so an entry never goes stale.
const cache=new Map<string,{bytes:number;identity:string;data:any}>();let budget=DEFAULT_CACHE_BUDGET,active=false;
function cacheGet(key:string){const hit=cache.get(key);if(hit){cache.delete(key);cache.set(key,hit);}return hit;}
function evict(){let total=0,dropped=false;for(const v of cache.values())total+=v.bytes;for(const [k,v]of cache){if(total<=budget)break;cache.delete(k);total-=v.bytes;dropped=true;}
 if(dropped)releaseMerges();}
function cachePut(key:string,value:{bytes:number;identity:string;data:any}){cache.delete(key);cache.set(key,value);evict();}
/** Decoded bytes kept between reads; a lower budget evicts at once. */
export function privateHistoryCache(limit?:number){
 if(limit!==undefined){if(!Number.isSafeInteger(limit)||limit<0||limit>DEFAULT_CACHE_BUDGET)throw Error('Bounded private history cache budget required.');budget=limit;evict();}
 return {budget,bytes:[...cache.values()].reduce((n,v)=>n+v.bytes,0),entries:[...cache.keys()]};
}
const sameSummary=(e:Sealed,s:any)=>s.period===e.period&&s.part===e.part&&isDeepStrictEqual(s.calls,e.calls)&&isDeepStrictEqual(s.rows,e.rows)&&isDeepStrictEqual(s.digests,e.digests);
/** The manifest's sealed parts (or, with directory 'sources', its source
 * parts of never-registered first calls), checked against the committed receipt. */
function sealedEntries(list:unknown,files:Record<string,any>,directory:'sealed'|'sources'='sealed'):Sealed[]{
 if(list===undefined)return [];
 if(!Array.isArray(list)||list.length>MAX_SEALED_ENTRIES)throw Error('Bounded sealed history part list required.');
 const shas=new Set<string>(),labels=new Set<string>(),calls=new Set<string>();
 for(const e of list as Sealed[]){
  if(!e||!periodRange(e.period)||!Number.isSafeInteger(e.part)||e.part<1||!digest(e.sha256)||e.file!==`data/original_sides/${directory}/${e.sha256}.json.gz`
   ||!Number.isSafeInteger(e.bytes)||e.bytes<1||e.bytes>MAX_PART_COMPRESSED||!Number.isSafeInteger(e.uncompressed_bytes)||e.uncompressed_bytes<1||e.uncompressed_bytes>MAX_PART_DECODED
   ||files[e.file]?.sha256!==e.sha256||files[e.file]?.bytes!==e.bytes||!Array.isArray(e.calls)||e.calls.length<1||e.calls.length>500||!e.calls.every(c=>uuid(c)&&c===c.toLowerCase())
   ||!e.rows||typeof e.rows!=='object'||!e.digests||typeof e.digests!=='object')throw Error('Sealed history part has no bounded committed receipt.');
  const label=e.period+'/'+e.part;if(shas.has(e.sha256)||labels.has(label))throw Error('Sealed history part is listed twice.');shas.add(e.sha256);labels.add(label);
  for(const c of e.calls){if(calls.has(c))throw Error('Sealed history call is listed in two parts.');calls.add(c);}
 }
 return list as Sealed[];
}
/** A call held by a sealed part and a source part has two claimed sources; read neither. */
function disjoint(sealed:Sealed[],sources:Sealed[]){
 const calls=new Set(sealed.flatMap(e=>e.calls));
 if(sources.some(e=>e.calls.some(c=>calls.has(c))))throw Error('History call is listed in a sealed part and a source part.');
 return sources;
}
/** Only the parts this request can need: the call's part, or the ISO weeks its dates touch.
 * Source parts hold calls that were never registered, which history pages never list,
 * so they are read only for one call or for exact rows. */
function neededSources(entries:Sealed[],scope:Scope){return scope.op==='history'?[]:neededParts(entries,scope);}
function neededParts(entries:Sealed[],scope:Scope){
 return entries.filter(e=>{const r=periodRange(e.period)!;
  if(scope.op==='call')return e.calls.includes(scope.call!);
  if(scope.op==='history')return r.from<=scope.to!&&r.to>=scope.from!;
  if(scope.op==='resolve')return (scope.rows??[]).some(x=>typeof x.target_date==='string'&&x.target_date>=r.from&&x.target_date<=r.to);
  return true;});
}
const waiting:{start:()=>void}[]=[];
function acquire(deadline:number):Promise<void>{
 if(!active){active=true;return Promise.resolve();}
 if(waiting.length>=3)return Promise.reject(Error('Private history reader is busy; retry this bounded page.'));
 return new Promise((resolve,reject)=>{
  const waiter={start:()=>{clearTimeout(timer);resolve();}};
  const timer=setTimeout(()=>{const at=waiting.indexOf(waiter);if(at>=0)waiting.splice(at,1);reject(Error('Private history reader wait expired.'));},Math.max(1,Math.min(10000,deadline-Date.now()-10000)));
  waiting.push(waiter);
 });
}
function release(){const next=waiting.shift();if(next)next.start();else active=false;}
export class PrivateHistoryAccessError extends Error{}

/** Server-process inputs only. Recheck private visibility and live owner/account
 * every time; no result/authorization cache, one engine, at most three waiters. */
export async function readPrivateHistory(client:Client,owner:string,scope:Scope,token:string,fetcher:typeof fetch=fetch){
 if(!uuid(owner)||(scope.account!==null&&!uuid(scope.account))||!token)throw Error('Verified private reader identity required.');
 owner=owner.toLowerCase();scope={...scope,account:scope.account?.toLowerCase()??null,...(scope.call?{call:scope.call.toLowerCase()}:{})};
 const deadline=Date.now()+45000;
 const rpc=(name:string,args:Record<string,unknown>)=>{const remaining=deadline-Date.now();if(remaining<=0)throw Error('Private history deadline exceeded.');const query=client.rpc(name,args);return query.abortSignal?query.abortSignal(AbortSignal.timeout(Math.min(10000,remaining))):query;};
 const allowed=await rpc('authorize_original_side_read',{p_owner:owner,p_account:scope.account});
 if(allowed.error){
  if(allowed.error.code==='P0001'&&['owner_required','account_owner_required'].includes(allowed.error.message))throw new PrivateHistoryAccessError('Current private owner/account authorization required.');
  throw Error('Current private authorization could not be verified.');
 }
 if(allowed.data?.owner_id!==owner||allowed.data?.account_id!==scope.account)throw Error('Current private authorization response differs.');
 await acquire(deadline);
 try{
  const api=`https://api.github.com/repos/${PRIVATE_ARCHIVE_REPO}`;
  const request=async(path:string,raw=false,limit=16*1024*1024)=>{
   const remaining=deadline-Date.now();if(remaining<=0)throw Error('Private history deadline exceeded.');
   const response=await fetcher(api+path,{headers:{Authorization:`Bearer ${token}`,Accept:raw?'application/vnd.github.raw+json':'application/vnd.github+json'},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(Math.min(10000,remaining))});
   if(!response.ok)throw Error(`Private history request failed (${response.status}).`);
   const reader=response.body?.getReader();if(!reader)throw Error('Private history response has no body.');
   const chunks:Uint8Array[]=[];let size=0;
   try{for(;;){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>limit)throw Error('Private history asset exceeds its bound.');chunks.push(value);}}
   catch(error){await reader.cancel();throw error;}return Buffer.concat(chunks,size);
  };
  const meta=JSON.parse((await request('')).toString());
  if(meta.full_name!==PRIVATE_ARCHIVE_REPO||meta.private!==true||meta.visibility!=='private'||meta.archived||meta.disabled)throw Error('History destination is not active and private.');
  const commit=JSON.parse((await request('/git/ref/heads/main')).toString()).object?.sha;
  if(typeof commit!=='string'||!/^[a-f0-9]{40}$/.test(commit))throw Error('Private history commit is unavailable.');
  const raw=(path:string,limit?:number)=>request(`/contents/${path}?ref=${commit}`,true,limit);
  const receipt=JSON.parse((await raw('data/private_archive_snapshot.json')).toString());
  if(receipt.destination?.repo!==PRIVATE_ARCHIVE_REPO||receipt.destination?.private!==true||!receipt.files)throw Error('History receipt identifies another repository.');
  const checked=async(path:string,expected?:string,limit=16*1024*1024)=>{
   const proof=receipt.files[path];if(!proof||!digest(proof.sha256)||(expected!==undefined&&proof.sha256!==expected)||!Number.isSafeInteger(proof.bytes)||proof.bytes<1||proof.bytes>limit)throw Error('History file has no bounded committed receipt.');
   const bytes=await raw(path,limit);if(bytes.length!==proof.bytes||hash(bytes)!==proof.sha256)throw Error('History bytes differ from committed receipt.');return bytes;
  };
  const mirror=JSON.parse((await checked('data/mirror/manifest.json')).toString()),state=mirror.tables?.original_side_evidence,p=state?.history_bundle;
  // A published invalid archive never silently switches back to live history.
  if(!p||p.file!==`data/original_sides/history/${p.sha256}.json.gz`||!digest(p.sha256)||!digest(p.payload_sha256)||p.live_retirement_allowed!==false
   ||p.snapshot_at!==state.through||!Number.isFinite(Date.parse(p.snapshot_at))||!Number.isSafeInteger(p.bytes)||p.bytes<1||p.bytes>MAX_COMPRESSED
   ||!Number.isSafeInteger(p.uncompressed_bytes)||p.uncompressed_bytes<1||p.uncompressed_bytes>MAX_DECODED
   ||receipt.files[p.file]?.sha256!==p.sha256||receipt.files[p.file]?.bytes!==p.bytes)throw Error('Complete bounded private history bundle required.');
  const sealed=sealedEntries(state.sealed,receipt.files),needed=neededParts(sealed,scope);
  const neededSource=neededSources(disjoint(sealed,sealedEntries(state.source_parts,receipt.files,'sources')),scope);
  if(needed.length+neededSource.length>MAX_PARTS_PER_REQUEST||[...needed,...neededSource].reduce((n,e)=>n+e.uncompressed_bytes,p.uncompressed_bytes)>MAX_REQUEST_DECODED)throw Error('Sealed history parts for this scope exceed the read bound; request a narrower page.');
  let data:any;const cached=cacheGet('bundle:'+p.payload_sha256);
  if(cached){
   if(cached.bytes!==p.uncompressed_bytes||cached.identity!==p.snapshot_at)throw Error('Cached history identity differs from current descriptor.');data=cached.data;
  }else{
   const bytes=gunzipSync(await checked(p.file,p.sha256,MAX_COMPRESSED),{maxOutputLength:MAX_DECODED});
   if(bytes.length!==p.uncompressed_bytes||hash(bytes)!==p.payload_sha256)throw Error('History decoded identity differs.');data=JSON.parse(bytes.toString());
   if(typeof data.manifest?.payload!=='string'||hash(data.manifest.payload)!==data.manifest.sha256||typeof data.history?.payload!=='string'||Buffer.byteLength(data.history.payload)>8*1024*1024||hash(data.history.payload)!==data.history.sha256)throw Error('History frozen membership hash differs.');
   const manifest=JSON.parse(data.manifest.payload),history=JSON.parse(data.history.payload);
   if(manifest.schema_version!=='20261111214539'||manifest.snapshot_at!==p.snapshot_at||history.schema!==2||history.snapshot_at!==p.snapshot_at||history.live_retirement_allowed!==false
    ||!isDeepStrictEqual(history.source_functions,contracts.fingerprints)||!Array.isArray(manifest.entities)||!isDeepStrictEqual(manifest.entities.map((e:any)=>e.table).sort(),TABLES)
    ||!Array.isArray(data.packets)||!isDeepStrictEqual(data.packets.map((e:any)=>e.table).sort(),TABLES))throw Error('Frozen canonical history contract differs.');
   for(const e of manifest.entities){const packet=data.packets.find((v:any)=>v.table===e.table);if(!packet||!Array.isArray(packet.rows)||packet.rows.length!==e.rows||e.rows>50000||!packet.rows.every((s:unknown)=>typeof s==='string'))throw Error('Complete frozen packet membership required.');}
   cachePut('bundle:'+p.payload_sha256,{bytes:p.uncompressed_bytes,identity:p.snapshot_at,data});
  }
  const parts:any[]=[],sources:any[]=[];
  for(const [e,source] of [...needed.map(e=>[e,false] as const),...neededSource.map(e=>[e,true] as const)]){
   const label=`${source?'Source':'Sealed'} history part ${e.period}/${e.part}`,key=(source?'source:':'part:')+e.sha256,verify=source?sourcePart:sealedPart,hit=cacheGet(key);let part:any;
   if(hit){if(hit.bytes!==e.uncompressed_bytes||!sameSummary(e,verify(hit.data)))throw Error(label+' differs from its manifest entry.');part=hit.data;}
   else{
    let bytes:Buffer;
    try{bytes=gunzipSync(await checked(e.file,e.sha256,MAX_PART_COMPRESSED),{maxOutputLength:MAX_PART_DECODED});}catch(error){throw Error(`${label} is unavailable or over its bound: ${(error as Error).message}`);}
    if(bytes.length!==e.uncompressed_bytes)throw Error(label+' decoded size differs.');
    part=JSON.parse(bytes.toString());
    if(!sameSummary(e,verify(part)))throw Error(label+' differs from its manifest entry.');
    cachePut(key,{bytes:e.uncompressed_bytes,identity:e.sha256,data:part});
   }
   (source?sources:parts).push(part);
  }
  const prepared=prepare(data,scope,parts,sources);
  const hot=await rpc('read_original_side_inputs',{p_owner:owner,p_scope:scope,p_cold_calls:prepared.metadata,p_known_books:prepared.known,p_known_rows:prepared.knownRows});
  if(hot.error||!hot.data)throw Error('Current scoped private inputs are unavailable.');
  if(deadline-Date.now()<10000)throw Error('Insufficient private read time remains for canonical calculation.');
  let result:any=await execute(prepared,hot.data,owner,scope),liveFallbacks=0;
  // Preserve the existing unregistered native/day-ahead exact-source fallback.
  if(scope.op==='call'&&result===null){const fallback=await rpc('read_original_side_call',{p_owner:owner,p_call:scope.call,p_account:scope.account,p_stake:scope.stake});if(fallback.error)throw Error('Original source fallback failed.');result=fallback.data;liveFallbacks=1;}
  if(scope.op==='resolve'){
   const missing=result.rows.map((r:any,i:number)=>r.call===null?i:-1).filter((i:number)=>i>=0);
   if(missing.length){const fallback=await rpc('resolve_original_side_history_rows',{p_owner:owner,p_rows:missing.map((i:number)=>scope.rows![i]),p_account:scope.account,p_stake:scope.stake});
    if(fallback.error||!Array.isArray(fallback.data?.rows)||fallback.data.rows.length!==missing.length)throw Error('Exact original-row fallback failed.');
    missing.forEach((at:number,i:number)=>{result.rows[at]=fallback.data.rows[i];});}
   liveFallbacks=missing.length;
  }
  return result===null?null:{...result,archive:{state:liveFallbacks?'verified_with_live_exact_source':'verified',live_exact_source_calls:liveFallbacks,private_commit:commit,snapshot_at:p.snapshot_at,live_observed_at:hot.data.observed_at,live_retirement_allowed:false}};
 }finally{release();}
}
