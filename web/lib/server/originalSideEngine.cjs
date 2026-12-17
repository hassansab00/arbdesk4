/** Node-only projected read inputs. No remote connection or finance writer. */
const {createHash}=require('node:crypto'),{isDeepStrictEqual}=require('node:util');
const sql=require('./originalSideSql.json'),hash=s=>createHash('sha256').update(s).digest('hex');
const PK={original_side_calls:'call_id',original_side_quotes:'attempt_id',original_side_books:'snapshot_id',original_side_settlements:'settlement_id',original_side_accounts:'account_id',original_side_orders:'order_id',original_side_allocations:'allocation_id'};
const REUSABLE=['original_side_calls','original_side_quotes','original_side_settlements','original_side_allocations'];
const SCHEMAS={day_max_prediction_entries:'checkpoint_id uuid,account_id uuid,decision_id bigint,plan_id uuid,stake_ceiling numeric',
 paper_orders:'order_id uuid,plan_id uuid,account_id uuid,status text,reason text,requested_at timestamptz,side text,action text,band_id uuid,result jsonb',
 paper_accounts:'account_id uuid,access_mode text,owner_id uuid',paper_position_settlements:'account_id uuid,band_id uuid,side text,proof_id text,payout numeric,shares numeric',
 paper_trades:'trade_id uuid,order_id uuid,closed_at timestamptz,net_pnl numeric',v_venue_market_resolution:'market_id uuid,winning_band_id uuid,resolution_state text',bands:'band_id uuid,band_label text'};
let shared=null,busy=false,engineStarts=0,indexBuilds=0;
async function discard(){if(shared){const db=shared.db;shared=null;await db.close();}}
async function dispose(){if(busy)throw Error('Private reader is active.');await discard();}
async function openEngine(Factory){
 if(shared&&shared.Factory!==Factory)await discard();
 if(shared)return shared.db;
 const db=new Factory();engineStarts++;
 try{
  await db.exec("set timezone='UTC';create schema arbdesk_private;"+sql.ddl);
  // Only the local reader omits writer foreign keys. It never connects to
  // or mutates the production schema, ledger or financial records.
  await db.exec(`do $$ declare r record;begin for r in select conrelid::regclass rel,conname from pg_constraint where contype='f' and connamespace='arbdesk_private'::regnamespace loop execute format('alter table %s drop constraint %I',r.rel,r.conname);end loop;end $$;
   create schema auth;create table auth.users(id uuid primary key);`);
  // A source part's row is the projection's own shape for a call that was
  // never registered (20261217100000): its registered_at is null, which only
  // this local reader accepts.
  await db.exec('alter table arbdesk_private.original_side_calls alter column registered_at drop not null;');
  for(const [table,ddl]of Object.entries(SCHEMAS))await db.exec(`create table public.${table}(${ddl});`);
  await db.exec(`create index on public.paper_orders(plan_id,account_id);create index on public.paper_trades(order_id);create index on public.day_max_prediction_entries(checkpoint_id);
   create index on public.paper_position_settlements(account_id,band_id,side);create index on public.v_venue_market_resolution(market_id);create index on public.bands(band_id);`);
  await db.exec("create function arbdesk_private.original_side_capacity() returns jsonb language sql stable set search_path='' as $$select current_setting('arbdesk.current_read_capacity')::jsonb$$;");
  for(const source of sql.functions)await db.exec(source);
  const fingerprints=Object.fromEntries((await db.query(`select n.nspname||'.'||p.proname name,encode(sha256(convert_to(jsonb_build_object('body',p.prosrc,'arguments',pg_get_function_arguments(p.oid),
   'result',pg_get_function_result(p.oid),'volatility',p.provolatile,'strict',p.proisstrict,'definer',p.prosecdef,'config',p.proconfig)::text,'UTF8')),'hex') fingerprint
   from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname||'.'||p.proname=any($1::text[])`,[Object.keys(sql.fingerprints)])).rows.map(r=>[r.name,r.fingerprint]));
  if(!isDeepStrictEqual(fingerprints,sql.fingerprints))throw Error('Installed canonical reader declaration differs.');
  shared={db,Factory};return db;
 }catch(error){await db.close();throw error;}
}
const documents=new WeakMap();
function record(table,raw){
 const p=JSON.parse(raw),r={id:p[PK[table]],call:p.call_id,account:p.account_id,allocation:p.allocation_id,snapshot:p.snapshot_id,owner:p.owner_id,raw,hash:hash(raw)};
 if(!r.id)throw Error('Retained packet key required.');
 if(table==='original_side_calls')r.meta={call_id:p.call_id,city_key:p.city_key,target_date:p.target_date,checkpoint:p.checkpoint,frozen_at:p.frozen_at,source_kind:p.source_kind,
  identity:{predicted_band_label:p.identity?.predicted_band_label??null,market_id:p.identity?.market_id??null},
  source:{engine_version:p.source?.engine_version??null,decided_at:p.source?.decided_at??null,predictive_context:{source_computed_at:p.source?.predictive_context?.source_computed_at??null}}};
 return r;
}
function indexDocument(data){
 if(documents.has(data))return documents.get(data);
 indexBuilds++;
 const packets=Object.fromEntries(data.packets.map(p=>[p.table,p.rows])),index={};
 for(const table of Object.keys(PK)){
  index[table]=(packets[table]||[]).map(raw=>record(table,raw));
  if(new Set(index[table].map(r=>r.id)).size!==index[table].length)throw Error('Retained packet identity is duplicated.');
 }
 index.books=new Map(index.original_side_books.map(r=>[r.id,r]));
 const value={index,packets};documents.set(data,value);return value;
}
// Sealed weekly parts (docs/private_original_side_sealed_parts.md). Member
// tables and keys are original_side_seal_members() in
// 20261213230000_original_side_sealed_registry.sql.
const SEALED={original_side_calls:'call_id',original_side_quotes:'attempt_id',original_side_evaluations:'evaluation_id',original_side_books:'snapshot_id',
 original_side_decisions:'decision_id',original_side_orders:'order_id',original_side_execution_events:'order_id',original_side_settlements:'settlement_id',
 original_side_resolution_receipts:'proof_hash',original_side_ledger:'entry_id',original_side_stage_events:'event_id'};
const CALL_TABLES=['original_side_calls','original_side_quotes','original_side_decisions','original_side_orders','original_side_settlements','original_side_stage_events'];
const byBytes=(a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b));// PostgreSQL collate "C"
const UUID=/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
/** First and last date of an ISO week 'IYYY-"W"IW', or null if no such week. */
function periodRange(period){
 const m=typeof period==='string'&&/^([0-9]{4})-W([0-9]{2})$/.exec(period);if(!m)return null;
 const jan4=Date.UTC(+m[1],0,4),monday=jan4-((new Date(jan4).getUTCDay()+6)%7)*86400000+(+m[2]-1)*7*86400000;
 const day=t=>new Date(t).toISOString().slice(0,10),thursday=new Date(monday+3*86400000);
 if(+m[2]<1||thursday.getUTCFullYear()!==+m[1])return null;
 return {from:day(monday),to:day(monday+6*86400000)};
}
/** sha256 over sorted `id:sha256(row text)` lines, as original_side_seal_members(). */
function sealDigest(table,rows){
 const lines=[],ids=[];
 for(const raw of rows){
  const value=JSON.parse(raw)?.[SEALED[table]],id=typeof value==='string'&&value?value:Number.isSafeInteger(value)?String(value):null;
  if(id===null)throw Error('Sealed part row identity required.');ids.push(id);lines.push(id+':'+hash(raw));
 }
 if(new Set(ids).size!==ids.length)throw Error('Sealed part row identity is duplicated.');
 return {ids:ids.sort(byBytes),rows:ids.length,digest:hash(lines.sort(byBytes).join('\n'))};
}
/** Verify one decoded sealed part against its own per-table digests and index
 * it once. Returns what the archive manifest entry must also state. */
function sealedPart(part){
 if(documents.has(part))return documents.get(part).summary;
 const range=periodRange(part?.period),tables=Object.keys(SEALED).sort().join();
 if(part?.schema!==1||!range||!Number.isSafeInteger(part.part)||part.part<1||!Array.isArray(part.calls)||part.calls.length<1||part.calls.length>500
  ||!part.calls.every(c=>typeof c==='string'&&UUID.test(c))||new Set(part.calls).size!==part.calls.length
  ||!part.rows||Object.keys(part.rows).sort().join()!==tables||!part.manifest||Object.keys(part.manifest).sort().join()!==tables)throw Error('Sealed part contract differs.');
 const calls=new Set(part.calls),rows={},digests={};
 for(const table of Object.keys(SEALED)){
  const packet=part.rows[table],claimed=part.manifest[table];
  if(!Array.isArray(packet)||packet.length>50000||!packet.every(x=>typeof x==='string'))throw Error('Bounded sealed part rows required.');
  const actual=sealDigest(table,packet);
  if(!claimed||Object.keys(claimed).some(k=>!['pk','ids','rows','digest'].includes(k))||('pk' in claimed&&claimed.pk!==SEALED[table])
   ||claimed.rows!==actual.rows||claimed.digest!==actual.digest||!isDeepStrictEqual(claimed.ids,actual.ids))throw Error('Sealed part digest differs.');
  if(CALL_TABLES.includes(table)&&!packet.every(raw=>calls.has(JSON.parse(raw).call_id)))throw Error('Sealed part row belongs to another call.');
  rows[table]=actual.rows;digests[table]=actual.digest;
 }
 const sealedCalls=part.rows.original_side_calls.map(raw=>JSON.parse(raw));
 if(sealedCalls.length!==calls.size||sealedCalls.some(c=>!(c.target_date>=range.from&&c.target_date<=range.to)))throw Error('Sealed part calls differ from its period.');
 indexBuilds++;
 const index={};
 for(const table of Object.keys(PK))index[table]=(part.rows[table]||[]).map(raw=>record(table,raw));
 index.books=new Map(index.original_side_books.map(r=>[r.id,r]));
 const summary={period:part.period,part:part.part,calls:[...part.calls],rows,digests};
 documents.set(part,{index,packets:part.rows,summary});return summary;
}
/** Verify one decoded source part (20261217100000_original_side_source_parts.sql):
 * the unregistered first calls the checkpoint prune took, each either one
 * frozen original_side_calls row in the part's ISO week, never registered, or
 * an unreadable call with its error. Returns what the manifest entry states. */
function sourcePart(part){
 if(documents.has(part))return documents.get(part).summary;
 const range=periodRange(part?.period),unreadable=part?.unreadable;
 if(part?.schema!==1||part.kind!=='original_side_sources'||!range||!Number.isSafeInteger(part.part)||part.part<1||!Array.isArray(part.calls)||part.calls.length<1||part.calls.length>500
  ||!part.calls.every(c=>typeof c==='string'&&UUID.test(c))||new Set(part.calls).size!==part.calls.length
  ||!part.rows||Object.keys(part.rows).join()!=='original_side_calls'||!part.manifest||Object.keys(part.manifest).join()!=='original_side_calls'
  ||!Array.isArray(unreadable)||!unreadable.every(u=>u&&Object.keys(u).sort().join()==='call_id,error'&&UUID.test(u.call_id)&&typeof u.error==='string'&&u.error))throw Error('Source part contract differs.');
 const packet=part.rows.original_side_calls,claimed=part.manifest.original_side_calls;
 if(!Array.isArray(packet)||packet.length>500||!packet.every(x=>typeof x==='string'))throw Error('Bounded source part rows required.');
 const actual=sealDigest('original_side_calls',packet);
 if(!claimed||Object.keys(claimed).some(k=>!['pk','ids','rows','digest'].includes(k))||('pk' in claimed&&claimed.pk!=='call_id')
  ||claimed.rows!==actual.rows||claimed.digest!==actual.digest||!isDeepStrictEqual(claimed.ids,actual.ids))throw Error('Source part digest differs.');
 const rows=packet.map(raw=>JSON.parse(raw)),readable=rows.map(r=>r.call_id),bad=unreadable.map(u=>u.call_id);
 if(readable.length+bad.length!==part.calls.length||new Set([...readable,...bad]).size!==part.calls.length||![...readable,...bad].every(c=>part.calls.includes(c))
  ||readable.some(c=>bad.includes(c)))throw Error('Source part calls differ from its rows.');
 if(rows.some(r=>r.registered_at!==null||!(r.target_date>=range.from&&r.target_date<=range.to)))throw Error('Source part calls differ from its period.');
 indexBuilds++;
 const summary={period:part.period,part:part.part,calls:[...part.calls],rows:{original_side_calls:actual.rows},digests:{original_side_calls:actual.digest}};
 documents.set(part,{index:{original_side_calls:packet.map(raw=>({...record('original_side_calls',raw),frozen:true}))},packets:part.rows,summary});return summary;
}
/** The rolling bundle plus sealed parts, as one document. A key held by two
 * documents must carry identical row text, in every table; otherwise nothing
 * is read. Without parts this is the rolling bundle alone, unchanged. Source
 * parts add a call's frozen row only where neither the rolling bundle nor a
 * sealed part holds that call: a registered row wins. */
const KEYS={...SEALED,original_side_owners:'owner_id',original_side_rule_receipts:'rules_sha256',original_side_ladder_receipts:'ladder_sha256',
 original_side_policies:'policy_id',original_side_policy_events:'event_id',original_side_accounts:'account_id',original_side_allocation_plans:'plan_id',original_side_allocations:'allocation_id'};
function keyed(entry){
 if(entry.keys)return entry.keys;
 const keys={};
 for(const [table,rows]of Object.entries(entry.packets)){
  if(!KEYS[table]||!Array.isArray(rows))throw Error('Unexpected retained packet table.');
  const map=new Map();
  for(const raw of rows){const value=JSON.parse(raw)?.[KEYS[table]],id=typeof value==='string'&&value?value:Number.isSafeInteger(value)?String(value):null;
   if(id===null||map.has(id))throw Error('Retained packet identity is duplicated or missing.');map.set(id,raw);}
  keys[table]=map;
 }
 entry.keys=keys;return keys;
}
/* The last merge per rolling bundle. It holds its parts' rows, so a read with
 * no parts drops it, and the reader drops every merge whenever its cache evicts. */
let merges=new WeakMap(),mergesBuilt=0;
function releaseMerges(){merges=new WeakMap();}
function combine(data,parts,sources=[]){
 parts=parts||[];sources=sources||[];
 const base=indexDocument(data);if(!parts.length&&!sources.length){merges.delete(data);return base;}
 const same=(a,b)=>a.length===b.length&&a.every((p,i)=>p===b[i]);
 const prior=merges.get(data);if(prior&&same(prior.parts,parts)&&same(prior.sources,sources))return prior.value;
 for(const part of parts)sealedPart(part);
 for(const part of sources)sourcePart(part);
 const entries=[base,...parts.map(p=>documents.get(p))],packets={},index={};
 for(const table of new Set(entries.flatMap(e=>Object.keys(e.packets)))){
  const rows=new Map();
  for(const e of entries)for(const [id,raw]of keyed(e)[table]||[]){const seen=rows.get(id);if(seen!==undefined&&seen!==raw)throw Error('Sealed and retained evidence disagree.');if(seen===undefined)rows.set(id,raw);}
  packets[table]=[...rows.values()];
 }
 for(const table of Object.keys(PK)){
  const rows=new Map();for(const e of entries)for(const r of e.index[table])if(!rows.has(r.id))rows.set(r.id,r);
  index[table]=[...rows.values()];
 }
 const held=new Set(index.original_side_calls.map(r=>r.id)),frozen=new Map();
 for(const part of sources)for(const r of documents.get(part).index.original_side_calls){
  if(held.has(r.id))continue;
  const seen=frozen.get(r.id);if(seen&&seen.raw!==r.raw)throw Error('Source parts disagree.');frozen.set(r.id,r);
 }
 if(frozen.size){packets.original_side_calls=[...(packets.original_side_calls||[]),...[...frozen.values()].map(r=>r.raw)];index.original_side_calls=[...index.original_side_calls,...frozen.values()];}
 index.books=new Map(index.original_side_books.map(r=>[r.id,r]));
 const value={index,packets};mergesBuilt++;merges.set(data,{parts:[...parts],sources:[...sources],value});return value;
}
function prepare(data,scope,parts=[],sources=[]){
 const {index,packets}=combine(data,parts,sources),calls=index.original_side_calls.filter(r=>{const c=r.meta;return scope.op==='call'?c.call_id===scope.call:
  scope.op==='history'?c.target_date>=scope.from&&c.target_date<=scope.to&&(!scope.cities||scope.cities.includes(c.city_key))&&(!scope.checkpoints||scope.checkpoints.includes(c.checkpoint)):
  scope.rows.some(r=>r.city_key===c.city_key&&r.target_date===c.target_date&&r.checkpoint===c.checkpoint);});
 const ids=new Set(calls.map(c=>c.id)),known={};
 for(const q of index.original_side_quotes)if(ids.has(q.call)&&index.books.has(q.snapshot)){
  if(!known[q.snapshot])known[q.snapshot]={sha256:index.books.get(q.snapshot).hash,calls:[]};
  if(!known[q.snapshot].calls.includes(q.call))known[q.snapshot].calls.push(q.call);
 }
 const allocations=new Set(index.original_side_orders.filter(r=>ids.has(r.call)).map(r=>r.allocation));
 const knownRows=Object.fromEntries(REUSABLE.map(table=>[table,Object.fromEntries(index[table].filter(r=>table==='original_side_allocations'?allocations.has(r.id):ids.has(r.call)).map(r=>[r.id,r.hash]))]));
 return {metadata:calls.map(r=>r.meta),known,knownRows,packets,index};
}
/* A source part's frozen row was never registered. If the call has been
 * registered since (the 90-day replay can still do that before the archive's
 * next export), the live registered row replaces it, but only when the two are
 * the same row apart from registered_at; any other difference still refuses. */
function supersedes(table,old,r){
 if(table!=='original_side_calls'||!old.frozen)return false;
 const a=JSON.parse(old.raw),b=JSON.parse(r.raw);
 if(a.registered_at!==null||b.registered_at==null)return false;
 delete a.registered_at;delete b.registered_at;return isDeepStrictEqual(a,b);
}
async function execute(prepared,hot,owner,scope,PGliteClass=null){
 if(hot?.schema!==1||hot.owner_id!==owner||hot.account_id!==(scope.account??null)||hot.live_retirement_allowed!==false||!isDeepStrictEqual(hot.source_functions,sql.fingerprints)
  ||!Array.isArray(hot.selected)||hot.selected.length>300||!hot.dependencies||Object.keys(hot.dependencies).sort().join()!==Object.keys(SCHEMAS).sort().join()
  ||!hot.packets||Object.keys(hot.packets).sort().join()!==Object.keys(PK).sort().join()||!Array.isArray(hot.book_refs)||!hot.row_refs
  ||Object.keys(hot.row_refs).sort().join()!==[...REUSABLE].sort().join()||!hot.capacity||!Number.isFinite(Date.parse(hot.observed_at)))throw Error('Current private read input contract differs.');
 const selected=new Set(hot.selected.map(c=>c.call_id));if(selected.size!==hot.selected.length)throw Error('Duplicate private call identity.');
 const merged={};
 for(const [table,pk]of Object.entries(PK)){
  const rows=new Map();
  for(const r of prepared.index[table]){
   if((['original_side_calls','original_side_quotes','original_side_settlements','original_side_orders'].includes(table)&&selected.has(r.call))||table==='original_side_books'||table==='original_side_allocations')rows.set(r.id,r);
  }
  if(!Array.isArray(hot.packets[table])||hot.packets[table].length>50000)throw Error('Bounded current private packets required.');
  const fresh=new Set();for(const raw of hot.packets[table]){if(typeof raw!=='string')throw Error('Exact current packet text required.');const r=record(table,raw),key=r.id;
   if(!key||fresh.has(key))throw Error('Unique current packet key required.');fresh.add(key);
   if(rows.has(key)&&!['original_side_orders','original_side_accounts'].includes(table)&&rows.get(key).hash!==r.hash&&!supersedes(table,rows.get(key),r))throw Error('Live and retained immutable evidence disagree.');rows.set(key,r);
  }merged[table]=rows;
 }
 for(const table of REUSABLE){const refs=hot.row_refs[table];if(!Array.isArray(refs)||refs.length>50000)throw Error('Bounded current immutable receipts required.');
  const seen=new Set();for(const ref of refs){const r=merged[table].get(ref.id);if(seen.has(ref.id)||!r||r.hash!==ref.sha256)throw Error('Current and retained immutable receipts disagree.');seen.add(ref.id);}
 }
 // Current authorization replaces archived accounts, never the converse.
 const accounts=merged.original_side_accounts;
 for(const r of accounts.values())if(r.owner!==owner)throw Error('Current private account belongs to another owner.');
 merged.original_side_orders=new Map([...merged.original_side_orders].filter(([,r])=>accounts.has(r.account)&&(!scope.account||r.account===scope.account)));
 const allocationIDs=new Set([...merged.original_side_orders.values()].map(r=>r.allocation));
 merged.original_side_allocations=new Map([...merged.original_side_allocations].filter(([id])=>allocationIDs.has(id)));
 const bookIDs=new Set([...merged.original_side_quotes.values()].map(r=>r.snapshot).filter(Boolean));
 merged.original_side_books=new Map([...merged.original_side_books].filter(([id])=>bookIDs.has(id)));
 for(const ref of hot.book_refs){const r=merged.original_side_books.get(ref.snapshot_id);if(bookIDs.has(ref.snapshot_id)&&(!r||r.hash!==ref.sha256))throw Error('Current direct-book receipt differs.');}
 for(const id of bookIDs)if(!merged.original_side_books.has(id))throw Error('Selected direct-book evidence missing.');
 if(merged.original_side_calls.size!==selected.size||[...selected].some(id=>!merged.original_side_calls.has(id)))throw Error('Selected original call is unavailable.');
 if(busy)throw Error('Private engine requires serialized reads.');busy=true;
 let db=null,transaction=false,complete=false;
 try{
  db=await openEngine(PGliteClass||require('@electric-sql/pglite').PGlite);
  await db.exec('begin');transaction=true;
  await db.query('insert into auth.users values($1)',[owner]);
  for(const [table,rows]of Object.entries(merged))if(rows.size)await db.query(`insert into arbdesk_private.${table} overriding system value select * from jsonb_populate_recordset(null::arbdesk_private.${table},$1::jsonb)`,['['+[...rows.values()].map(r=>r.raw).join(',')+']']);
  for(const [table,ddl]of Object.entries(SCHEMAS)){
   const packet=hot.dependencies[table];if(!packet||!Array.isArray(packet.rows)||packet.count!==packet.rows.length||packet.count>50000||!packet.rows.every(x=>typeof x==='string'))throw Error('Complete current dependency projection required.');
   if(packet.rows.length)await db.query(`insert into public.${table} select * from jsonb_populate_recordset(null::public.${table},$1::jsonb)`,['['+packet.rows.join(',')+']']);
   const difference=(await db.query(`select count(*) n from((select to_jsonb(t) from public.${table} t except all select value::jsonb from jsonb_array_elements_text($1::jsonb))
    union all(select value::jsonb from jsonb_array_elements_text($1::jsonb) except all select to_jsonb(t) from public.${table} t)) d`,[JSON.stringify(packet.rows)])).rows[0].n;
   if(Number(difference)!==0)throw Error('Current dependency projection differs after typed restoration.');
  }
  await db.query("select set_config('arbdesk.current_read_capacity',$1,false)",[JSON.stringify(hot.capacity)]);
  const actualMetadata=(await db.query(`select jsonb_agg(jsonb_build_object('call_id',c.call_id,'city_key',c.city_key,'target_date',c.target_date,'checkpoint',c.checkpoint,
   'frozen_at',c.frozen_at,'source_kind',c.source_kind,'identity',jsonb_build_object('predicted_band_label',c.identity->'predicted_band_label','market_id',c.identity->'market_id'),
   'source',jsonb_build_object('engine_version',c.source->'engine_version','decided_at',c.source->'decided_at','predictive_context',jsonb_build_object('source_computed_at',c.source#>'{predictive_context,source_computed_at}')))) metadata
   from arbdesk_private.original_side_calls c`)).rows[0].metadata??[];
  const ordered=a=>[...a].sort((a,b)=>a.call_id.localeCompare(b.call_id));if(!isDeepStrictEqual(ordered(actualMetadata),ordered(hot.selected)))throw Error('Selected original call metadata differs from frozen identity.');
  await db.exec('commit;begin read only');let value;
  if(scope.op==='history'){
   value=(await db.query('select public.read_original_side_history($1,$2,$3,$4,$5,$6,$7::numeric,0,100) value',[owner,scope.from,scope.to,scope.cities??null,scope.checkpoints??null,scope.account??null,scope.stake])).rows[0].value;
   if(value.rows.length!==selected.size||!hot.page||hot.page.offset!==scope.offset||hot.page.limit!==100||!Number.isInteger(hot.page.total_calls)||hot.page.total_calls<value.rows.length||hot.page.truncated!==(hot.page.offset+100<hot.page.total_calls))throw Error('Canonical private page membership differs.');
   value={...value,...hot.page};
  }else{
   const results=new Map();for(const id of selected)results.set(id,(await db.query('select public.read_original_side_call($1,$2,$3,$4::numeric) value',[owner,id,scope.account??null,scope.stake])).rows[0].value);
   if(scope.op==='call')value=results.get(scope.call)??null;
   else{
    if(!Array.isArray(hot.mapping)||hot.mapping.length!==scope.rows.length)throw Error('Complete original-row mapping required.');
    const stake=(await db.query('select $1::numeric::text stake',[scope.stake])).rows[0].stake;
    value={rows:hot.mapping.map((m,i)=>{if(m.index!==i||m.row_key!==(scope.rows[i].row_key??null)||(m.call_id!==null&&!results.has(m.call_id)))throw Error('Original-row identity mapping differs.');
     return {row_key:m.row_key,call:m.call_id===null?null:results.get(m.call_id),reason:m.call_id===null?'no_proven_original_call_link':null};}),truncated:false,comparison_stake:stake};
   }
  }
  await db.exec('rollback');transaction=false;complete=true;return value;
 }finally{
  try{
   if(db&&transaction)await db.exec('rollback');
   if(!complete)await discard();
   else{
    // No owner, result, current capacity or input survives this request. Only
    // empty typed tables and verified SQL declarations are reused.
    const tables=['auth.users',...Object.keys(PK).map(t=>'arbdesk_private.'+t),...Object.keys(SCHEMAS).map(t=>'public.'+t)];
    await db.exec('truncate '+tables.join(',')+";select set_config('arbdesk.current_read_capacity','{}',false);");
   }
  }catch{await discard();throw Error('Private engine cleanup failed.');}
  finally{busy=false;}
 }
}
module.exports={prepare,execute,sealedPart,sourcePart,releaseMerges,sealDigest,periodRange,SEALED,SCHEMAS,dispose,diagnostics:()=>({engine_starts:engineStarts,index_builds:indexBuilds,merges_built:mergesBuilt})};
