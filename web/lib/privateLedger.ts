import {createHash} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {isDeepStrictEqual} from 'node:util';
import {PRIVATE_ARCHIVE_REPO} from './privateArchive';

// Exact function installed by the offline PostgreSQL restore, not a JS
// reimplementation of financial calculations. A source contract checks it.
export const LEDGER_READER='4d6ef346f6d38fe84c1d22254a03eeaf48241131b38c17b1e8f95b83cc876e3d';
const MAX_ID=BigInt('9223372036854775807'),ROOT='data/original_sides/ledger/';
const hash=(b:Buffer)=>createHash('sha256').update(b).digest('hex');
const uuid=(s:unknown):s is string=>typeof s==='string'&&/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(s);
const digest=(s:unknown):s is string=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
export function validLedgerCursor(s:string|null):boolean{
 return s===null||(/^\d{1,19}$/.test(s)&&BigInt(s)<=MAX_ID);
}
type Entry={entry_id:string;cash_delta:string;reserved_delta:string;[key:string]:unknown};
type Read={entries:Entry[];allocation_plans:unknown[];stage_events:unknown[];next_before:string|null;truncated:boolean;[key:string]:unknown};
type Page={file:string;sha256:string;bytes:number;rows:number;min_id:string;max_id:string};
type Account={owner_id:string;account_id:string;entries:number;pages:Page[]};
function entries(raw:unknown,before:string|null):Entry[]{
 if(!Array.isArray(raw)||raw.length>100)throw Error('Invalid private ledger page.');
 let last=before===null?MAX_ID+BigInt(1):BigInt(before);
 for(const e of raw){
  if(!e||typeof e!=='object'||typeof e.entry_id!=='string'||!validLedgerCursor(e.entry_id)
   ||BigInt(e.entry_id)<=BigInt(0)||BigInt(e.entry_id)>=last
   ||typeof e.cash_delta!=='string'||! /^-?\d+(?:\.\d+)?$/.test(e.cash_delta)
   ||typeof e.reserved_delta!=='string'||! /^-?\d+(?:\.\d+)?$/.test(e.reserved_delta))throw Error('Private ledger receipt or numeric cursor changed.');
  last=BigInt(e.entry_id);
 }
 return raw;
}

/** The caller MUST first authorize this exact account through the live RPC.
 * Keep current plans/stages live; merge only immutable canonical entry receipts.
 * Missing pre-rollout indexes retain the live contract. A published index that
 * fails validation never falls back, and this reader never enables retirement.
 */
export async function readPrivateLedger(hot:Read,owner:string,account:string,before:string|null,token:string,fetcher:typeof fetch=fetch):Promise<Read>{
 if(!uuid(owner)||!uuid(account)||!validLedgerCursor(before)||!token)throw Error('Verified private ledger owner and account required.');
 const live=entries(hot?.entries,before);
 if(typeof hot.truncated!=='boolean'||hot.next_before!==(live.at(-1)?.entry_id??null)
  ||(hot.truncated&&live.length!==100))throw Error('Live private ledger pagination is incomplete.');
 const api=`https://api.github.com/repos/${PRIVATE_ARCHIVE_REPO}`,deadline=Date.now()+25000;
 const request=async(path:string,raw=false,limit=16*1024*1024)=>{
  const remaining=deadline-Date.now();if(remaining<=0)throw Error('Private ledger read deadline exceeded.');
  const response=await fetcher(api+path,{headers:{Authorization:`Bearer ${token}`,Accept:raw?'application/vnd.github.raw+json':'application/vnd.github+json'},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(Math.min(8000,remaining))});
  if(!response.ok)throw Error(`Private ledger request failed (${response.status}).`);
  const body=Buffer.from(await response.arrayBuffer());
  if(body.length>limit)throw Error('Private ledger asset exceeds its read bound.');
  return body;
 };
 const meta=JSON.parse((await request('')).toString());
 if(meta.full_name!==PRIVATE_ARCHIVE_REPO||meta.private!==true||meta.visibility!=='private'||meta.archived||meta.disabled)throw Error('Private ledger destination is not active and private.');
 const ref=JSON.parse((await request('/git/ref/heads/main')).toString()),commit=ref.object?.sha;
 if(typeof commit!=='string'||!/^[a-f0-9]{40}$/.test(commit))throw Error('Private ledger commit is unavailable.');
 const raw=(path:string,limit?:number)=>request(`/contents/${path}?ref=${commit}`,true,limit);
 const receipt=JSON.parse((await raw('data/private_archive_snapshot.json')).toString());
 if(receipt.destination?.repo!==PRIVATE_ARCHIVE_REPO||receipt.destination?.private!==true||!receipt.files)throw Error('Private ledger receipt identifies another destination.');
 const checked=async(path:string,sha?:string,limit?:number)=>{
  const proof=receipt.files[path];
  if(!proof||!digest(proof.sha256)||(sha!==undefined&&proof.sha256!==sha)
    ||!Number.isSafeInteger(proof.bytes)||proof.bytes<0||proof.bytes>(limit??16*1024*1024))throw Error('Private ledger file has no matching committed receipt.');
  const bytes=await raw(path,limit);
  if(bytes.length!==proof.bytes||hash(bytes)!==proof.sha256)throw Error('Private ledger bytes differ from their committed receipt.');
  return bytes;
 };
 const mirror=JSON.parse((await checked('data/mirror/manifest.json')).toString());
 const state=mirror.tables?.original_side_evidence;
 if(!state||!Object.prototype.hasOwnProperty.call(state,'ledger'))return {...hot,archive:{state:'not_published',private_commit:commit}};
 const pointer=state.ledger;
 if(!pointer||typeof pointer!=='object')throw Error('Private ledger index pointer is invalid.');
 if(typeof pointer.file!=='string'||!new RegExp('^'+ROOT+'index-[a-f0-9]{64}\\.json$').test(pointer.file)
  ||!digest(pointer.sha256)||pointer.file!==ROOT+'index-'+pointer.sha256+'.json')throw Error('Private ledger index identity is invalid.');
 const index=JSON.parse((await checked(pointer.file,pointer.sha256,2*1024*1024)).toString());
 if(index.schema!==1||index.reader_sha256!==LEDGER_READER||index.live_retirement_allowed!==false
  ||!digest(index.membership_sha256)||typeof index.snapshot_at!=='string'||index.snapshot_at!==state.through||!Number.isFinite(Date.parse(index.snapshot_at))
  ||!Array.isArray(index.accounts)||index.accounts.length>2000)throw Error('Private ledger index contract differs.');
 let total=0;const seen=new Set<string>();
 for(const a of index.accounts as Account[]){
  if(!uuid(a.owner_id)||!uuid(a.account_id)||seen.has(a.account_id)||!Number.isSafeInteger(a.entries)||a.entries<0
   ||!Array.isArray(a.pages)||a.pages.length!==Math.ceil(a.entries/100))throw Error('Private ledger account membership is invalid.');
  seen.add(a.account_id);total+=a.entries;
  let count=0,last=MAX_ID+BigInt(1);
  for(const [i,p] of a.pages.entries()){
   const proof=receipt.files[p.file];
   if(typeof p.file!=='string'||p.file!==ROOT+p.sha256+'.json.gz'||!digest(p.sha256)
    ||!proof||proof.sha256!==p.sha256||proof.bytes!==p.bytes||!Number.isSafeInteger(p.bytes)||p.bytes<1||p.bytes>8*1024*1024
    ||p.rows!==Math.min(100,a.entries-i*100)||typeof p.min_id!=='string'||typeof p.max_id!=='string'||!validLedgerCursor(p.min_id)||!validLedgerCursor(p.max_id)
    ||BigInt(p.min_id)<=BigInt(0)||BigInt(p.min_id)>BigInt(p.max_id)||BigInt(p.max_id)>=last)throw Error('Private ledger page index is incomplete or overlaps.');
   count+=p.rows;last=BigInt(p.min_id);
  }
  if(count!==a.entries)throw Error('Private ledger page membership differs.');
 }
 if(total>50000)throw Error('Private ledger index exceeds frozen membership bounds.');
 const selected=(index.accounts as Account[]).find(a=>a.account_id===account);
 if(!selected)return {...hot,archive:{state:'account_not_yet_archived',private_commit:commit,snapshot_at:index.snapshot_at}};
 if(selected.owner_id!==owner)throw Error('Private ledger account owner differs.');
 const cold:Entry[]=[];
 for(const p of selected.pages){
  if(before!==null&&BigInt(p.min_id)>=BigInt(before))continue;
  const packet=JSON.parse(gunzipSync(await checked(p.file,p.sha256,8*1024*1024),{maxOutputLength:16*1024*1024}).toString());
  if(packet.schema!==1||packet.reader_sha256!==LEDGER_READER||packet.owner_id!==owner||packet.account_id!==account)throw Error('Private ledger asset belongs to another account or reader.');
  const rows=entries(packet.entries,null);
  if(rows.length!==p.rows||rows[0]?.entry_id!==p.max_id||rows.at(-1)?.entry_id!==p.min_id)throw Error('Private ledger payload differs from its indexed membership.');
  cold.push(...rows.filter(e=>before===null||BigInt(e.entry_id)<BigInt(before)));
  if(cold.length>=100)break;
 }
 const combined=new Map<string,Entry>();
 for(const e of [...cold,...live]){
  if(combined.has(e.entry_id)&&!isDeepStrictEqual(combined.get(e.entry_id),e))throw Error('Live and archived private ledger receipts disagree.');
  combined.set(e.entry_id,e);
 }
 const all=[...combined.values()].sort((a,b)=>BigInt(a.entry_id)>BigInt(b.entry_id)?-1:1),page=all.slice(0,100);
 const next=page.at(-1)?.entry_id??null,min=selected.pages.at(-1)?.min_id;
 const truncated=hot.truncated||all.length>100||(next!==null&&min!==undefined&&BigInt(min)<BigInt(next));
 return {...hot,entries:page,next_before:next,truncated,archive:{state:'verified',private_commit:commit,snapshot_at:index.snapshot_at,reader_sha256:LEDGER_READER}};
}
