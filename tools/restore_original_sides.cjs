/** Offline private restore and EXCEPT ALL in both directions. Never prunes. */
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {PGlite}=require('../tests/database/node_modules/@electric-sql/pglite');
// This schema's complete restore contract. An omitted empty table still means
// the exporter did not prove a complete snapshot; packet hashes alone cannot
// establish membership or the frozen mutable account/order projections.
const ENTITIES={original_side_owners:'owner_id',original_side_rule_receipts:'rules_sha256',
 original_side_ladder_receipts:'ladder_sha256',original_side_calls:'call_id',original_side_books:'snapshot_id',
 original_side_quotes:'attempt_id',original_side_evaluations:'evaluation_id',original_side_policies:'policy_id',
 original_side_policy_events:'event_id',original_side_accounts:'account_id',original_side_allocation_plans:'plan_id',
 original_side_allocations:'allocation_id',original_side_decisions:'decision_id',original_side_orders:'order_id',
 original_side_execution_events:'order_id',original_side_resolution_receipts:'proof_hash',
 original_side_settlements:'settlement_id',original_side_ledger:'entry_id',original_side_stage_events:'event_id'};
const MUTABLE=new Set(['original_side_accounts','original_side_orders']);
const {isDeepStrictEqual}=require('node:util');
// Sealed weekly parts (docs/private_original_side_sealed_parts.md): the member
// tables and keys of original_side_seal_members() in
// 20261213230000_original_side_sealed_registry.sql.
const SEALED={original_side_calls:'call_id',original_side_quotes:'attempt_id',original_side_evaluations:'evaluation_id',
 original_side_books:'snapshot_id',original_side_decisions:'decision_id',original_side_orders:'order_id',
 original_side_execution_events:'order_id',original_side_settlements:'settlement_id',original_side_resolution_receipts:'proof_hash',
 original_side_ledger:'entry_id',original_side_stage_events:'event_id'};
const CALL_TABLES=['original_side_calls','original_side_quotes','original_side_decisions','original_side_orders','original_side_settlements','original_side_stage_events'];
const byBytes=(a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b));// PostgreSQL collate "C"
/** First and last date of an ISO week 'IYYY-"W"IW', or null. */
function periodRange(period){
 const m=typeof period==='string'&&/^([0-9]{4})-W([0-9]{2})$/.exec(period);if(!m)return null;
 const jan4=Date.UTC(+m[1],0,4),monday=jan4-((new Date(jan4).getUTCDay()+6)%7)*86400000+(+m[2]-1)*7*86400000;
 const day=t=>new Date(t).toISOString().slice(0,10);
 if(+m[2]<1||new Date(monday+3*86400000).getUTCFullYear()!==+m[1])return null;
 return {from:day(monday),to:day(monday+6*86400000)};
}
/** The key text PostgreSQL gives `pk::text`; JSON.parse would round bigints. */
async function keyOf(db,raw,pk){
 const parsed=JSON.parse(raw);
 if(!parsed||typeof parsed!=='object'||Array.isArray(parsed)||parsed[pk]==null)throw Error('private archive packet key required');
 const value=parsed[pk];
 return typeof value==='number'&&!Number.isSafeInteger(value)?(await db.query('select $1::jsonb->>$2 key',[raw,pk])).rows[0].key:String(value);
}
/** Check one decoded sealed part against its own digests, as the web reader does. */
async function verifySealedPart(db,part,hash){
 const range=periodRange(part?.period),tables=Object.keys(SEALED).sort().join();
 if(part?.schema!==1||!range||!Number.isSafeInteger(part.part)||part.part<1||!Array.isArray(part.calls)||part.calls.length<1||part.calls.length>500
  ||!part.calls.every(c=>typeof c==='string'&&/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(c))||new Set(part.calls).size!==part.calls.length
  ||!part.rows||Object.keys(part.rows).sort().join()!==tables||!part.manifest||Object.keys(part.manifest).sort().join()!==tables)throw Error('sealed part contract differs');
 const calls=new Set(part.calls),keys={};
 for(const [table,pk]of Object.entries(SEALED)){
  const rows=part.rows[table],claimed=part.manifest[table];
  if(!Array.isArray(rows)||rows.length>50000||!rows.every(x=>typeof x==='string'))throw Error('bounded sealed part rows required');
  const map=new Map(),lines=[];
  for(const raw of rows){const id=await keyOf(db,raw,pk);if(map.has(id))throw Error('sealed part row identity is duplicated');map.set(id,raw);lines.push(id+':'+hash(raw));}
  const ids=[...map.keys()].sort(byBytes);
  if(!claimed||Object.keys(claimed).some(k=>!['pk','ids','rows','digest'].includes(k))||('pk' in claimed&&claimed.pk!==pk)
   ||claimed.rows!==rows.length||claimed.digest!==hash(lines.sort(byBytes).join('\n'))||!isDeepStrictEqual(claimed.ids,ids))throw Error('sealed part digest differs');
  if(CALL_TABLES.includes(table)&&!rows.every(raw=>calls.has(JSON.parse(raw).call_id)))throw Error('sealed part row belongs to another call');
  keys[table]=map;
 }
 const sealedCalls=part.rows.original_side_calls.map(raw=>JSON.parse(raw));
 if(sealedCalls.length!==calls.size||sealedCalls.some(c=>!(c.target_date>=range.from&&c.target_date<=range.to)))throw Error('sealed part calls differ from its period');
 return keys;
}

/** Execute the actual ledger reader over the restored tables, without a
 * database connection or a JavaScript reimplementation of financial SQL.
 * This is a cold-read proof, not an app switch or permission to retire rows.
 */
async function verifyLedgerReads(db,sql,checks,assets){
 const marker='create or replace function public.read_original_side_ledger(';
 const start=sql.indexOf(marker),end=sql.indexOf('\nend $$;',start);
 if(start<0||end<0||sql.indexOf(marker,start+1)>=0)throw Error('canonical private ledger reader required');
 const source=sql.slice(start,end+'\nend $$;'.length);
 await db.exec(source);
 const accounts=(await db.query('select owner_id::text,account_id::text from arbdesk_private.original_side_accounts order by account_id')).rows;
 let pages=0,entries=0;
 for(const account of accounts){
  const expected=(await db.query('select l.entry_id::text from arbdesk_private.original_side_ledger l where l.account_id=$1 order by l.entry_id desc',[account.account_id])).rows.map(r=>r.entry_id);
  const seen=[],retained=[];let before=null;
  await db.exec('begin read only');
  try{
   for(;;){
    const page=(await db.query('select public.read_original_side_ledger($1,$2,$3::bigint) value',[account.owner_id,account.account_id,before])).rows[0].value;
    if(!Array.isArray(page.entries)||page.entries.length>100)throw Error('restored private ledger page invalid');
    for(const entry of page.entries){
     if(typeof entry.entry_id!=='string'||! /^-?\d+$/.test(entry.entry_id)
      ||typeof entry.cash_delta!=='string'||typeof entry.reserved_delta!=='string'
      ||(before!==null&&BigInt(entry.entry_id)>=BigInt(before)))throw Error('restored private ledger cursor or numeric receipt changed');
     seen.push(entry.entry_id);
    }
    pages++;
    if(assets)retained.push(...page.entries);
    if(!page.truncated)break;
    if(!page.entries.length||page.next_before!==page.entries.at(-1).entry_id)throw Error('restored private ledger pagination did not advance');
    before=page.next_before;
    if(pages>50000)throw Error('restored private ledger page bound exceeded');
   }
  }finally{await db.exec('rollback');}
  if(!isDeepStrictEqual(seen,expected))throw Error('restored private ledger reads omit or duplicate frozen entries');
  entries+=seen.length;
  if(assets)assets.push({...account,entries:retained});
  const wrong=account.owner_id==='00000000-0000-0000-0000-000000000001'?'00000000-0000-0000-0000-000000000002':'00000000-0000-0000-0000-000000000001';
  let denied=false;
  try{await db.query('select public.read_original_side_ledger($1,$2)',[wrong,account.account_id]);}
  catch(error){if(!/private_account_owner_required/.test(error.message))throw error;denied=true;}
  if(!denied)throw Error('restored private ledger failed its owner boundary');
 }
 for(const check of checks){
  const value=(await db.query('select public.read_original_side_ledger($1,$2,$3::bigint) value',[check.owner,check.account,check.before??null])).rows[0].value;
  if(!isDeepStrictEqual(value,check.expected))throw Error('restored private ledger read differs from its original response');
 }
 return {accounts:accounts.length,pages,entries,reader_sha256:crypto.createHash('sha256').update(source).digest('hex')};
}
function validateMembership(manifest,packets){
 if(!Array.isArray(manifest.entities)||!Array.isArray(packets)
  ||manifest.entities.length!==Object.keys(ENTITIES).length||packets.length!==manifest.entities.length)
  throw Error('complete private archive table membership required');
 const tables=new Set(),packetMap=new Map();
 for(const packet of packets){
  if(!packet||!Object.hasOwn(ENTITIES,packet.table)||packetMap.has(packet.table)||!Array.isArray(packet.rows))
   throw Error('unexpected or duplicate private archive packet table');
  packetMap.set(packet.table,packet.rows);
 }
 for(const entity of manifest.entities){
  if(!entity||!Object.hasOwn(ENTITIES,entity.table)||tables.has(entity.table)||entity.pk!==ENTITIES[entity.table])
   throw Error('unexpected or duplicate private archive entity');
  tables.add(entity.table);
  const mutable=MUTABLE.has(entity.table),members=mutable?entity.mutable_snapshot:entity.immutable_ids;
  if(!Number.isInteger(entity.rows)||entity.rows<0||entity.rows>(mutable?2000:50000)
   ||!Array.isArray(members)||members.length!==entity.rows
   ||Object.hasOwn(entity,mutable?'immutable_ids':'mutable_snapshot')
   ||!members.every(x=>typeof x==='string'))throw Error('invalid private archive frozen membership');
  if(!mutable&&new Set(members).size!==members.length)throw Error('duplicate private archive membership key');
  if(Object.hasOwn(entity,'immutable_sha256')){
   const hashes=entity.immutable_sha256;
   if(mutable||!hashes||Array.isArray(hashes)||typeof hashes!=='object'
    ||!isDeepStrictEqual(Object.keys(hashes).sort(),[...members].sort())
    ||!Object.values(hashes).every(h=>typeof h==='string'&&/^[a-f0-9]{64}$/.test(h)))
    throw Error('private archive source fingerprints invalid');
  }
  const rows=packetMap.get(entity.table);
  if(!rows||rows.length!==entity.rows||!rows.every(x=>typeof x==='string'))throw Error('private archive entity count mismatch');
 }
 return packetMap;
}
async function restore(document,{ledgerChecks=[],ledgerOutput=null,historyChecks=[],sealed=[]}={}){
 const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
 if(hash(document.payload)!==document.sha256)throw Error('private archive data hash mismatch');
 const data=JSON.parse(document.payload);
 if(hash(data.manifest.payload)!==data.manifest.sha256)throw Error('private archive membership hash mismatch');
 const manifest=JSON.parse(data.manifest.payload);
 if(manifest.schema_version!=='20261111214539')throw Error('private archive schema version mismatch');
 const packetMap=validateMembership(manifest,data.packets);
 const sql=fs.readFileSync(path.join(__dirname,'../supabase/migrations/20261111214539_original_call_side_evidence.sql'),'utf8');
 const ddl=sql.slice(0,sql.indexOf('-- This feature never feeds'));
 const db=new PGlite();let rows=0;
 try{
  await db.exec('create schema arbdesk_private;');await db.exec(ddl);
  if(!Array.isArray(sealed)||sealed.length>5000)throw Error('bounded sealed part list required');
  const parts=[];for(const part of sealed)parts.push(await verifySealedPart(db,part,hash));
  let sealedRows=0;
  for(const entity of manifest.entities){
   if(!/^original_side_[a-z_]+$/.test(entity.table))throw Error('unexpected private archive table');
   const packets=packetMap.get(entity.table);
   if(!packets||packets.length!==entity.rows)throw Error('private archive entity count mismatch');
   const ids=new Map();for(const packet of packets){
    // JSON.parse rounds numeric bigint keys above 2^53. Read those keys
    // from the unchanged JSON text through PostgreSQL, just like insertion.
    const key=await keyOf(db,packet,entity.pk);
    if(ids.has(key))throw Error('duplicate private archive key');ids.set(key,packet);
    if(entity.immutable_ids&&!entity.immutable_ids.includes(key))throw Error('packet outside frozen membership');
    if(entity.immutable_sha256&&entity.immutable_sha256[key]!==hash(packet))throw Error('packet differs from frozen source fingerprint');
    await db.query(`insert into arbdesk_private.${entity.table} overriding system value select * from jsonb_populate_record(null::arbdesk_private.${entity.table},$1::jsonb)`,[packet]);
   }
   // A row held by the rolling bundle and a sealed part, or by two parts,
   // must be the identical text; the restore holds it once.
   const extra=[];
   for(const keys of parts)for(const [key,raw]of keys[entity.table]||[]){
    const seen=ids.get(key);
    if(seen!==undefined){if(seen!==raw)throw Error('sealed and rolling rows differ');continue;}
    ids.set(key,raw);extra.push(raw);
    await db.query(`insert into arbdesk_private.${entity.table} overriding system value select * from jsonb_populate_record(null::arbdesk_private.${entity.table},$1::jsonb)`,[raw]);
   }
   const differences=(await db.query(`select count(*) n from(
    (select to_jsonb(t) packet from arbdesk_private.${entity.table} t except all select value::jsonb from jsonb_array_elements_text($1::jsonb))
    union all (select value::jsonb from jsonb_array_elements_text($1::jsonb) except all select to_jsonb(t) from arbdesk_private.${entity.table} t)
   ) d`,[JSON.stringify([...packets,...extra])])).rows[0].n;
   if(Number(differences)!==0)throw Error('restored private receipt differs');rows+=packets.length+extra.length;sealedRows+=extra.length;
   if(MUTABLE.has(entity.table)){
    const frozenDifferences=(await db.query(`select count(*) n from(
     (select to_jsonb(t) packet from arbdesk_private.${entity.table} t except all select value::jsonb from jsonb_array_elements_text($1::jsonb))
     union all (select value::jsonb from jsonb_array_elements_text($1::jsonb) except all select to_jsonb(t) from arbdesk_private.${entity.table} t)
    ) d`,[JSON.stringify([...entity.mutable_snapshot,...extra])])).rows[0].n;
    if(Number(frozenDifferences)!==0)throw Error('restored private mutable projection differs from frozen snapshot');
   }
  }
  const unbalanced=(await db.query(`select count(*) n from arbdesk_private.original_side_accounts a
   left join lateral (select coalesce(sum(cash_delta),0) cash,
    coalesce(sum(reserved_delta),0) reserved from arbdesk_private.original_side_ledger l
    where l.account_id=a.account_id) ledger on true
   where a.cash is distinct from ledger.cash or a.reserved_cash is distinct from ledger.reserved`)).rows[0].n;
  if(Number(unbalanced)!==0)throw Error('restored private account does not reconcile with immutable ledger');
  const assets=ledgerOutput?[]:null;
  const ledger_reads=await verifyLedgerReads(db,sql,ledgerChecks,assets);
  const history_reads=data.history?await require('./restore_original_side_history.cjs').verifyHistoryReads(db,data.history,manifest,sql,historyChecks):null;
  if(historyChecks.length&&!history_reads)throw Error('private history dependencies required for read checks');
  // Only the exact canonical SQL projection leaves this credential-free
  // process. Private row bodies go to a new mode-0600 file, never stdout.
  if(ledgerOutput)fs.writeFileSync(ledgerOutput,JSON.stringify({schema:1,
   reader_sha256:ledger_reads.reader_sha256,snapshot_at:manifest.snapshot_at,
   membership_sha256:data.manifest.sha256,accounts:assets}),{flag:'wx',mode:0o600});
  return {verified:true,tables:manifest.entities.length,rows,sha256:document.sha256,ledger_reads,...(history_reads?{history_reads}:{}),...(parts.length?{sealed_parts:parts.length,sealed_rows:sealedRows}:{})};
 }finally{await db.close();}
}
module.exports={restore};
if(require.main===module){
 // <bundle> [--ledger-output <file>] [--sealed <part.json.gz>]...
 const args=process.argv.slice(2);let ledgerOutput=null;const sealed=[];
 if(args.length<1||args.length%2!==1)throw Error('bounded offline restore arguments required');
 for(let i=1;i<args.length;i+=2){
  if(args[i]==='--ledger-output'&&ledgerOutput===null)ledgerOutput=args[i+1];
  else if(args[i]==='--sealed')sealed.push(JSON.parse(require('node:zlib').gunzipSync(fs.readFileSync(args[i+1]),{maxOutputLength:32*1024*1024}).toString()));
  else throw Error('bounded offline restore arguments required');
 }
 restore(JSON.parse(fs.readFileSync(args[0],'utf8')),{ledgerOutput,sealed}).then(r=>console.log(JSON.stringify(r))).catch(e=>{console.error(e.message);process.exit(1);});
}
