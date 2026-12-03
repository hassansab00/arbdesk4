/** Canonical read-only call/history SQL over independently restored evidence.
 * Legacy packets contain only the declared read columns, not whole backups.
 */
const crypto=require('node:crypto'),{isDeepStrictEqual}=require('node:util');
const SCHEMAS={
 day_max_prediction_entries:'checkpoint_id uuid,account_id uuid,decision_id bigint,plan_id uuid,stake_ceiling numeric',
 paper_orders:'order_id uuid,plan_id uuid,account_id uuid,status text,reason text,requested_at timestamptz,side text,action text,band_id uuid,result jsonb',
 paper_accounts:'account_id uuid,access_mode text,owner_id uuid',
 paper_position_settlements:'account_id uuid,band_id uuid,side text,proof_id text,payout numeric,shares numeric',
 paper_trades:'trade_id uuid,order_id uuid,closed_at timestamptz,net_pnl numeric',
 v_venue_market_resolution:'market_id uuid,winning_band_id uuid,resolution_state text',
 bands:'band_id uuid,band_label text'
};
const FUNCTIONS=['arbdesk_private.original_side_calculate','arbdesk_private.original_side_quote_usable',
 'arbdesk_private.original_side_owner_valid','arbdesk_private.original_side_projection',
 'public.read_original_side_call','public.read_original_side_history'];
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
const FINGERPRINTS=`select n.nspname||'.'||p.proname name,encode(sha256(convert_to(jsonb_build_object(
 'body',p.prosrc,'arguments',pg_get_function_arguments(p.oid),'result',pg_get_function_result(p.oid),
 'volatility',p.provolatile,'strict',p.proisstrict,'definer',p.prosecdef,'config',p.proconfig)::text,'UTF8')),'hex') fingerprint
 from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname||'.'||p.proname=any($1::text[])`;
function functionSource(sql,name){
 const marker='create or replace function '+name+'(',start=sql.indexOf(marker),body=sql.indexOf('as $$',start)+5,end=sql.indexOf('$$;',body);
 if(start<0||body<5||end<0||sql.indexOf(marker,start+1)>=0)throw Error('canonical history SQL source required');
 return {source:sql.slice(start,end+3),body:sql.slice(body,end)};
}
async function verifyHistoryReads(db,envelope,manifest,sql,checks=[]){
 if(!envelope||typeof envelope.payload!=='string'||Buffer.byteLength(envelope.payload)>8388608||hash(envelope.payload)!==envelope.sha256)throw Error('private history dependency hash mismatch');
 const frozen=JSON.parse(envelope.payload),tables=frozen.dependencies;
 if(Object.keys(frozen).sort().join()!==['schema','snapshot_at','source_functions','dependencies','owners','capacity','live_retirement_allowed','coverage'].sort().join()
  ||frozen.schema!==2||frozen.snapshot_at!==manifest.snapshot_at||frozen.live_retirement_allowed!==false
  ||!tables||Object.keys(tables).sort().join()!==Object.keys(SCHEMAS).sort().join()
  ||!frozen.source_functions||Object.keys(frozen.source_functions).sort().join()!==[...FUNCTIONS].sort().join()
  ||!Array.isArray(frozen.owners)||frozen.owners.length>2000||new Set(frozen.owners).size!==frozen.owners.length
  ||!frozen.owners.every(x=>typeof x==='string'&&/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(x)))throw Error('complete frozen private history dependency contract required');
 const owners=(await db.query(`select owner_id::text from (
  select owner_id from arbdesk_private.original_side_owners union select owner_id from arbdesk_private.original_side_accounts
 ) s order by owner_id`)).rows.map(r=>r.owner_id);
 if(!isDeepStrictEqual(frozen.owners,owners))throw Error('frozen history owner membership differs');
 const sources=FUNCTIONS.map(name=>functionSource(sql,name).source);
 let dependencyRows=0;
 for(const [table,ddl]of Object.entries(SCHEMAS)){
  const packet=tables[table];
  if(!packet||!Number.isInteger(packet.count)||packet.count<0||packet.count>50000||!Array.isArray(packet.rows)
   ||packet.rows.length!==packet.count||!packet.rows.every(x=>typeof x==='string'))throw Error('bounded history dependency membership required');
  await db.exec(`create table public.${table}(${ddl});`);
  if(packet.rows.length)await db.query(`insert into public.${table} select * from jsonb_populate_recordset(null::public.${table},$1::jsonb)`,['['+packet.rows.join(',')+']']);
  const differences=(await db.query(`select count(*) n from(
   (select to_jsonb(t) from public.${table} t except all select value::jsonb from jsonb_array_elements_text($1::jsonb))
   union all (select value::jsonb from jsonb_array_elements_text($1::jsonb) except all select to_jsonb(t) from public.${table} t)
  ) d`,[JSON.stringify(packet.rows)])).rows[0].n;
  if(Number(differences)!==0)throw Error('restored history dependency projection differs');
  dependencyRows+=packet.count;
 }
 await db.exec(`create index on public.day_max_prediction_entries(checkpoint_id);
  create index on public.paper_orders(plan_id,account_id);create index on public.paper_accounts(account_id);
  create index on public.paper_position_settlements(account_id,band_id,side);create index on public.paper_trades(order_id);
  create index on public.v_venue_market_resolution(market_id);create index on public.bands(band_id);
  create schema auth;create table auth.users(id uuid primary key);`);
 for(const owner of owners)await db.query('insert into auth.users values($1)',[owner]);
 // Capacity is observed metadata, not financial SQL or physical-size parity
 // with a new embedded database. Preserve the producer's frozen measurement.
 if(!frozen.capacity||typeof frozen.capacity!=='object'||Array.isArray(frozen.capacity)
  ||!Number.isSafeInteger(frozen.capacity.bytes)||frozen.capacity.bytes<0
  ||!Number.isSafeInteger(frozen.capacity.limit_bytes)||frozen.capacity.limit_bytes<=0
  ||typeof frozen.capacity.capture_allowed!=='boolean')throw Error('frozen capacity observation required');
 await db.query("select set_config('arbdesk.frozen_history_capacity',$1,false)",[JSON.stringify(frozen.capacity)]);
 await db.exec("create function arbdesk_private.original_side_capacity() returns jsonb language sql stable set search_path='' as $$ select current_setting('arbdesk.frozen_history_capacity')::jsonb $$;");
 for(const source of sources)await db.exec(source);
 const fingerprints=Object.fromEntries((await db.query(FINGERPRINTS,[FUNCTIONS])).rows.map(r=>[r.name,r.fingerprint]));
 if(!isDeepStrictEqual(fingerprints,frozen.source_functions))throw Error('live and restored canonical history SQL differ');
 const calls=(await db.query('select call_id::text from arbdesk_private.original_side_calls order by call_id')).rows;
 const digest=crypto.createHash('sha256');let callReads=0,alternate=0;
 const call=async(owner,id,account,stake)=>{
  const r=(await db.query(`with r as materialized(select public.read_original_side_call($1,$2,$3,$4::numeric) value)
   select value,value::text canonical from r`,[owner,id,account,stake])).rows[0];
  if(!r.value||r.value.call_id!==id||r.value.sides.YES.comparison_stake!==stake||r.value.sides.NO.comparison_stake!==stake)throw Error('restored original call identity or stake differs');
  return r;
 };
 await db.exec('begin read only');
 try{
  if(owners.length){
   for(const c of calls){const r=await call(owners[0],c.call_id,null,'10');digest.update(r.canonical+'\n');callReads++;}
   const samples=(await db.query(`select call_id::text from (
    (select c.call_id from arbdesk_private.original_side_calls c where exists(select 1 from arbdesk_private.original_side_quotes q where q.call_id=c.call_id and q.status='captured') order by c.call_id limit 2)
    union (select c.call_id from arbdesk_private.original_side_calls c join public.day_max_prediction_entries e on e.checkpoint_id=c.call_id order by c.call_id limit 1)
    union (select c.call_id from arbdesk_private.original_side_calls c where exists(select 1 from arbdesk_private.original_side_settlements s where s.call_id=c.call_id) order by c.call_id limit 1)
   ) t order by call_id`)).rows;
   for(const owner of owners.slice(0,2))for(const c of samples)for(const stake of ['0.01','12.5','1000000']){await call(owner,c.call_id,null,stake);alternate++;}
  }
  for(const check of checks){
   const value=check.kind==='history'
    ?(await db.query('select public.read_original_side_history($1,$2,$3,$4,$5,$6,$7::numeric,$8,$9) value',
      [check.owner,check.from,check.to,check.cities??null,check.checkpoints??null,check.account??null,check.stake??'10',check.offset??0,check.limit??100])).rows[0].value
    :(await call(check.owner,check.call,check.account??null,check.stake??'10')).value;
   if(!isDeepStrictEqual(value,check.expected))throw Error('restored call/history response differs from its original response');
  }
 }finally{await db.exec('rollback');}
 return {verified:true,dependency_tables:Object.keys(SCHEMAS).length,dependency_rows:dependencyRows,
  calls:callReads,alternate_stake_reads:alternate,response_checks:checks.length,
  scope:'all frozen registered calls for first recorded owner; bounded alternate owners/stakes',
  canonical_call_sha256:digest.digest('hex'),source_functions:frozen.source_functions};
}
module.exports={verifyHistoryReads,functionSource,SCHEMAS,FUNCTIONS,FINGERPRINTS};
