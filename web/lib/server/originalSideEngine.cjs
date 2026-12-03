/** Node-only projected read inputs. No remote connection or finance writer. */
const {createHash}=require('node:crypto'),{isDeepStrictEqual}=require('node:util');
const sql=require('./originalSideSql.json'),hash=s=>createHash('sha256').update(s).digest('hex');
const PK={original_side_calls:'call_id',original_side_quotes:'attempt_id',original_side_books:'snapshot_id',original_side_settlements:'settlement_id',original_side_accounts:'account_id',original_side_orders:'order_id',original_side_allocations:'allocation_id'};
const REUSABLE=['original_side_calls','original_side_quotes','original_side_settlements','original_side_allocations'];
const SCHEMAS={day_max_prediction_entries:'checkpoint_id uuid,account_id uuid,decision_id bigint,plan_id uuid,stake_ceiling numeric',
 paper_orders:'order_id uuid,plan_id uuid,account_id uuid,status text,reason text,requested_at timestamptz,side text,action text,band_id uuid,result jsonb',
 paper_accounts:'account_id uuid,access_mode text,owner_id uuid',paper_position_settlements:'account_id uuid,band_id uuid,side text,proof_id text,payout numeric,shares numeric',
 paper_trades:'trade_id uuid,order_id uuid,closed_at timestamptz,net_pnl numeric',v_venue_market_resolution:'market_id uuid,winning_band_id uuid,resolution_state text',bands:'band_id uuid,band_label text'};
let shared=null,busy=false;
async function discard(){if(shared){const db=shared.db;shared=null;await db.close();}}
async function dispose(){if(busy)throw Error('Private reader is active.');await discard();}
async function openEngine(Factory){
 if(shared&&shared.Factory!==Factory)await discard();
 if(shared)return shared.db;
 const db=new Factory();
 try{
  await db.exec("set timezone='UTC';create schema arbdesk_private;"+sql.ddl);
  // Only the local reader omits writer foreign keys. It never connects to
  // or mutates the production schema, ledger or financial records.
  await db.exec(`do $$ declare r record;begin for r in select conrelid::regclass rel,conname from pg_constraint where contype='f' and connamespace='arbdesk_private'::regnamespace loop execute format('alter table %s drop constraint %I',r.rel,r.conname);end loop;end $$;
   create schema auth;create table auth.users(id uuid primary key);`);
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
function prepare(data,scope){
 const packets=Object.fromEntries(data.packets.map(p=>[p.table,p.rows]));
 const calls=(packets.original_side_calls||[]).map(raw=>JSON.parse(raw)).filter(c=>scope.op==='call'?c.call_id===scope.call:
  scope.op==='history'?c.target_date>=scope.from&&c.target_date<=scope.to&&(!scope.cities||scope.cities.includes(c.city_key))&&(!scope.checkpoints||scope.checkpoints.includes(c.checkpoint)):
  scope.rows.some(r=>r.city_key===c.city_key&&r.target_date===c.target_date&&r.checkpoint===c.checkpoint));
 const ids=new Set(calls.map(c=>c.call_id)),books=new Map((packets.original_side_books||[]).map(raw=>[JSON.parse(raw).snapshot_id,raw])),known={};
 for(const raw of packets.original_side_quotes||[]){const q=JSON.parse(raw);if(ids.has(q.call_id)&&books.has(q.snapshot_id)){
  if(!known[q.snapshot_id])known[q.snapshot_id]={sha256:hash(books.get(q.snapshot_id)),calls:[]};
  if(!known[q.snapshot_id].calls.includes(q.call_id))known[q.snapshot_id].calls.push(q.call_id);
 }}
 const metadata=calls.map(c=>({call_id:c.call_id,city_key:c.city_key,target_date:c.target_date,checkpoint:c.checkpoint,frozen_at:c.frozen_at,source_kind:c.source_kind,
  identity:{predicted_band_label:c.identity.predicted_band_label,market_id:c.identity.market_id},source:{engine_version:c.source.engine_version??null,decided_at:c.source.decided_at??null,
   predictive_context:{source_computed_at:c.source.predictive_context?.source_computed_at??null}}}));
 const allocations=new Set((packets.original_side_orders||[]).map(raw=>JSON.parse(raw)).filter(o=>ids.has(o.call_id)).map(o=>o.allocation_id));
 const knownRows=Object.fromEntries(REUSABLE.map(table=>[table,Object.fromEntries((packets[table]||[]).filter(raw=>{
  const p=JSON.parse(raw);return table==='original_side_allocations'?allocations.has(p.allocation_id):ids.has(p.call_id);
 }).map(raw=>[JSON.parse(raw)[PK[table]],hash(raw)]))]));
 return {metadata,known,knownRows,packets};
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
  for(const raw of prepared.packets[table]||[]){const p=JSON.parse(raw);
   if((['original_side_calls','original_side_quotes','original_side_settlements','original_side_orders'].includes(table)&&selected.has(p.call_id))||table==='original_side_books'||table==='original_side_allocations')rows.set(p[pk],raw);
  }
  if(!Array.isArray(hot.packets[table])||hot.packets[table].length>50000)throw Error('Bounded current private packets required.');
  const fresh=new Set();for(const raw of hot.packets[table]){if(typeof raw!=='string')throw Error('Exact current packet text required.');const p=JSON.parse(raw),key=p[pk];
   if(!key||fresh.has(key))throw Error('Unique current packet key required.');fresh.add(key);
   if(rows.has(key)&&!['original_side_orders','original_side_accounts'].includes(table)&&hash(rows.get(key))!==hash(raw))throw Error('Live and retained immutable evidence disagree.');rows.set(key,raw);
  }merged[table]=rows;
 }
 for(const table of REUSABLE){const refs=hot.row_refs[table];if(!Array.isArray(refs)||refs.length>50000)throw Error('Bounded current immutable receipts required.');
  const seen=new Set();for(const ref of refs){const raw=merged[table].get(ref.id);if(seen.has(ref.id)||!raw||hash(raw)!==ref.sha256)throw Error('Current and retained immutable receipts disagree.');seen.add(ref.id);}
 }
 // Current authorization replaces archived accounts, never the converse.
 const accounts=merged.original_side_accounts;
 for(const raw of accounts.values())if(JSON.parse(raw).owner_id!==owner)throw Error('Current private account belongs to another owner.');
 merged.original_side_orders=new Map([...merged.original_side_orders].filter(([,raw])=>{const p=JSON.parse(raw);return accounts.has(p.account_id)&&(!scope.account||p.account_id===scope.account);}));
 const allocationIDs=new Set([...merged.original_side_orders.values()].map(raw=>JSON.parse(raw).allocation_id));
 merged.original_side_allocations=new Map([...merged.original_side_allocations].filter(([id])=>allocationIDs.has(id)));
 const bookIDs=new Set([...merged.original_side_quotes.values()].map(raw=>JSON.parse(raw).snapshot_id).filter(Boolean));
 merged.original_side_books=new Map([...merged.original_side_books].filter(([id])=>bookIDs.has(id)));
 for(const ref of hot.book_refs){const raw=merged.original_side_books.get(ref.snapshot_id);if(bookIDs.has(ref.snapshot_id)&&(!raw||hash(raw)!==ref.sha256))throw Error('Current direct-book receipt differs.');}
 for(const id of bookIDs)if(!merged.original_side_books.has(id))throw Error('Selected direct-book evidence missing.');
 if(merged.original_side_calls.size!==selected.size||[...selected].some(id=>!merged.original_side_calls.has(id)))throw Error('Selected original call is unavailable.');
 if(busy)throw Error('Private engine requires serialized reads.');busy=true;
 let db=null,transaction=false,complete=false;
 try{
  db=await openEngine(PGliteClass||require('@electric-sql/pglite').PGlite);
  await db.exec('begin');transaction=true;
  await db.query('insert into auth.users values($1)',[owner]);
  for(const [table,rows]of Object.entries(merged))if(rows.size)await db.query(`insert into arbdesk_private.${table} overriding system value select * from jsonb_populate_recordset(null::arbdesk_private.${table},$1::jsonb)`,['['+[...rows.values()].join(',')+']']);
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
    value={rows:hot.mapping.map((m,i)=>{if(m.index!==i||m.row_key!==(scope.rows[i].row_key??null)||(m.call_id!==null&&!results.has(m.call_id)))throw Error('Original-row identity mapping differs.');
     return {row_key:m.row_key,call:m.call_id===null?null:results.get(m.call_id),reason:m.call_id===null?'no_proven_original_call_link':null};}),truncated:false,comparison_stake:scope.stake};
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
module.exports={prepare,execute,SCHEMAS,dispose};
