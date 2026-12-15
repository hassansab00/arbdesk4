// Stage C of sealing old original-side calls
// (supabase/migrations/20261215100000_original_side_continuity_v2.sql), run on
// the real original-side fixture after the v1 continuity checks. Proves that v2
// equals v1 while nothing is registered; that a registered call's rows leave
// the rolling membership except a row a rolling row still references; that no
// kept row references a row outside the membership; that a part whose live
// rows changed stays rolling; that v1 is unchanged; and that the rolling rows
// plus the sealed part restore offline to the complete source. Everything runs
// in a transaction that is rolled back; no live row is removed.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const MIG=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261215100000_original_side_continuity_v2.sql'),'utf8');
module.exports=async function(db){
 const q=async(s,p)=>(await db.query(s,p)).rows;
 const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
 const body=MIG.replace(/--[^\n]*/g,'');
 for(const re of [/\bdelete\s+from\b/i,/\btruncate\b/i,/\bdrop\s/i,/\binsert\s+into\b/i,/\bupdate\s+arbdesk_private\./i,
  /function\s+public\.begin_original_side_continuity_archive_v1\s*\(/i,/function\s+arbdesk_private\./i])
  assert.ok(!re.test(body),'v2 migration stays one new read-only function: '+re);
 // Both in one statement, so both read the same snapshot and timestamp.
 const both=async()=>{const r=(await q('select public.begin_original_side_continuity_archive_v1() a,public.begin_original_side_continuity_archive_v2() b'))[0];
  for(const x of [r.a,r.b])assert.equal(hash(x.original.payload),x.original.sha256);
  return {v1:r.a,v2:r.b,m1:JSON.parse(r.a.original.payload),m2:JSON.parse(r.b.original.payload)};};
 const keysOf=e=>e.mutable_snapshot?e.mutable_snapshot.map(raw=>String(JSON.parse(raw)[e.pk])):e.immutable_ids;
 const kept=m=>Object.fromEntries(m.entities.map(e=>[e.table,new Set(keysOf(e))]));
 await db.exec('begin');
 try{
  // A captured quote of another call that shares the sealed call's book.
  const sealed=(await q(`select c.call_id::text id,q.snapshot_id from arbdesk_private.original_side_calls c
   join arbdesk_private.original_side_quotes q on q.call_id=c.call_id and q.snapshot_id is not null
   where exists(select 1 from arbdesk_private.original_side_orders o where o.call_id=c.call_id)
   order by c.call_id limit 1`))[0];
  assert.ok(sealed,'fixture has a call with an order and a captured book');
  const sharer='f5555555-0000-4000-8000-0000000000c2';
  await q(`insert into arbdesk_private.original_side_calls(call_id,city_key,target_date,checkpoint,source_kind,frozen_at,source,identity,eligibility,cutoff_at,registered_at)
   select $1::uuid,city_key||'_sharer',target_date,checkpoint,source_kind,frozen_at,source,identity,eligibility,cutoff_at,registered_at
   from arbdesk_private.original_side_calls where call_id=$2`,[sharer,sealed.id]);
  await q(`insert into arbdesk_private.original_side_quotes(attempt_id,call_id,side,quote_kind,status,requested_at,snapshot_id)
   values(gen_random_uuid(),$1,'YES','direct','captured',now(),$2)`,[sharer,sealed.snapshot_id]);

  const plain=await both();
  assert.equal(plain.v2.original.payload,plain.v1.original.payload,'nothing registered: v2 is v1 byte for byte');
  assert.deepEqual(plain.v2.sealed,{applied:[],changed:[]});

  const members=(await q('select arbdesk_private.original_side_seal_members(array[$1::uuid]) m',[sealed.id]))[0].m;
  const tables=Object.fromEntries(Object.entries(members).map(([t,v])=>[t,{rows:v.rows,digest:v.digest}]));
  const register=async(sha,call,claimed)=>{
   await q(`insert into arbdesk_private.private_original_side_sealed_parts(part_sha256,period,part_number,sealed_before,file,bytes,call_count,tables)
    select $1,to_char(date_trunc('week',target_date),'IYYY-"W"IW'),$4,date_trunc('week',target_date)::date+7,'data/original_sides/sealed/'||$1||'.json.gz',1,1,$3
    from arbdesk_private.original_side_calls where call_id=$2`,[sha,call,claimed,sha==='a'.repeat(64)?1:2]);
   await q('insert into arbdesk_private.private_original_side_sealed_calls(call_id,part_sha256) values($1,$2)',[call,sha]);
  };
  await register('a'.repeat(64),sealed.id,tables);
  // A second registered call whose live rows no longer match its registration.
  const other=(await q(`select call_id::text id from arbdesk_private.original_side_calls where call_id<>all($1::uuid[]) order by call_id limit 1`,[[sealed.id,sharer]]))[0].id;
  const otherMembers=(await q('select arbdesk_private.original_side_seal_members(array[$1::uuid]) m',[other]))[0].m;
  const stale=Object.fromEntries(Object.entries(otherMembers).map(([t,v])=>[t,{rows:v.rows,digest:t==='original_side_calls'?'0'.repeat(64):v.digest}]));
  await register('b'.repeat(64),other,stale);

  const after=await both();
  assert.deepEqual(after.m1.entities,plain.m1.entities,'v1 ignores the registry');
  assert.deepEqual(after.v2.history,after.v1.history,'history dependencies stay complete');
  assert.deepEqual(after.v2.sealed.changed,['b'.repeat(64)]);
  assert.deepEqual(after.v2.sealed.applied.map(p=>p.part_sha256),['a'.repeat(64)]);
  assert.deepEqual(after.v2.sealed.applied[0].tables,tables);
  const k1=kept(after.m1),k2=kept(after.m2);
  // Members another (rolling) row still references, read independently of v2.
  const ids=t=>members[t].ids;
  const referenced={
   original_side_books:(await q(`select distinct snapshot_id v from arbdesk_private.original_side_quotes
    where snapshot_id=any($1) and attempt_id::text<>all($2)`,[ids('original_side_books'),ids('original_side_quotes')])).map(r=>r.v),
   original_side_resolution_receipts:(await q(`select distinct proof_hash v from arbdesk_private.original_side_settlements
    where proof_hash=any($1) and settlement_id::text<>all($2)`,[ids('original_side_resolution_receipts'),ids('original_side_settlements')])).map(r=>r.v),
   original_side_settlements:(await q(`select distinct settlement_id::text v from arbdesk_private.original_side_ledger
    where settlement_id::text=any($1) and entry_id::text<>all($2)`,[ids('original_side_settlements'),ids('original_side_ledger')])).map(r=>r.v)};
  assert.ok(referenced.original_side_books.includes(sealed.snapshot_id));
  let left=0;
  for(const e of after.m2.entities){
   const out=[...k1[e.table]].filter(id=>!k2[e.table].has(id)).sort();
   const expected=(members[e.table]?.ids??[]).filter(id=>!(referenced[e.table]??[]).includes(id)).sort();
   assert.deepEqual(out,expected,e.table+': exactly the registered members leave, except referenced ones');
   assert.ok([...k2[e.table]].every(id=>k1[e.table].has(id)),'v2 adds nothing');
   assert.equal(e.rows,k2[e.table].size);
   if(e.immutable_sha256){
    assert.deepEqual(Object.keys(e.immutable_sha256).sort(),[...e.immutable_ids].sort());
    const v1e=after.m1.entities.find(x=>x.table===e.table);
    for(const id of e.immutable_ids)assert.equal(e.immutable_sha256[id],v1e.immutable_sha256[id]);
   }
   if(e.preserved_ids)assert.ok(e.preserved_ids.every(id=>k2[e.table].has(id)));
   left+=out.length;
  }
  assert.ok(left>5,'the sealed call, its quote, order, settlement and ledger rows leave');
  assert.ok(k2.original_side_books.has(sealed.snapshot_id),'a book another rolling quote reads stays rolling');
  assert.ok(k2.original_side_calls.has(other),'a changed part stays rolling');
  // No kept row references a row outside the kept membership.
  const fks=await q(`select cl.relname child,a.attname col,pl.relname parent from pg_constraint k
   join pg_class cl on cl.oid=k.conrelid join pg_class pl on pl.oid=k.confrelid join pg_namespace ns on ns.oid=cl.relnamespace
   join pg_attribute a on a.attrelid=k.conrelid and a.attnum=k.conkey[1]
   where k.contype='f' and ns.nspname='arbdesk_private' and cl.relname like 'original_side_%' and pl.relname like 'original_side_%' and cl.relname<>'original_side_sessions'`);
  assert.ok(fks.length>=10);
  const pk=Object.fromEntries(after.m2.entities.map(e=>[e.table,e.pk]));
  for(const fk of fks){
   const refs=(await q(`select distinct x.${fk.col}::text v from arbdesk_private.${fk.child} x where x.${pk[fk.child]}::text=any($1) and x.${fk.col} is not null`,[[...k2[fk.child]]])).map(r=>r.v);
   const dangling=refs.filter(v=>!k2[fk.parent].has(v));
   assert.deepEqual(dangling,[],`${fk.child}.${fk.col} -> ${fk.parent} has no dangling reference`);
  }

  // Rolling rows (v2) plus the sealed part restore offline to every source row.
  const rowsOf=async(e,ids)=>{
   if(e.mutable_snapshot)return null;
   const out=[];for(let i=0;i<ids.length;i+=25)out.push(...(await q('select public.read_original_side_archive_rows($1,$2) r',[e.table,ids.slice(i,i+25)]))[0].r);
   return out;
  };
  const packets=[];
  for(const e of after.m2.entities)packets.push({table:e.table,rows:e.mutable_snapshot??await rowsOf(e,e.immutable_ids)});
  const part={schema:1,period:(await q(`select to_char(target_date,'IYYY-"W"IW') p from arbdesk_private.original_side_calls where call_id=$1`,[sealed.id]))[0].p,
   part:1,calls:[sealed.id],rows:{},manifest:members};
  for(const [t,m]of Object.entries(members)){
   const e=after.m1.entities.find(x=>x.table===t);
   part.rows[t]=e.mutable_snapshot?e.mutable_snapshot.filter(raw=>m.ids.includes(String(JSON.parse(raw)[e.pk]))):await rowsOf(e,m.ids);
  }
  const payload=JSON.stringify({manifest:after.v2.original,packets,history:after.v2.history});
  const document={payload,sha256:hash(payload)};
  const {restore}=require('../../tools/restore_original_sides.cjs');
  const restored=await restore(document,{sealed:[part]});
  const total=after.m1.entities.reduce((n,e)=>n+e.rows,0);
  assert.equal(restored.rows,total,'rolling plus part restore exactly the v1 rows');
  assert.equal(restored.sealed_parts,1);assert.ok(restored.sealed_rows>0&&restored.history_reads.calls>0);
  const changedPart=structuredClone(part),call=JSON.parse(changedPart.rows.original_side_calls[0]);
  call.city_key='changed';changedPart.rows.original_side_calls[0]=JSON.stringify(call);
  await assert.rejects(()=>restore(document,{sealed:[changedPart]}),/sealed part digest differs/);
  // A part that re-states a rolling row with other bytes is refused.
  const book=part.rows.original_side_books.find(raw=>JSON.parse(raw).snapshot_id===sealed.snapshot_id);
  const otherBook=structuredClone(part),changedBook=JSON.parse(book);changedBook.depth_hash='changed';
  otherBook.rows.original_side_books=otherBook.rows.original_side_books.map(raw=>raw===book?JSON.stringify(changedBook):raw);
  otherBook.manifest.original_side_books=(await q(`select arbdesk_private.original_side_seal_members(array[$1::uuid])->'original_side_books' m`,[sealed.id]))[0].m;
  const lines=otherBook.rows.original_side_books.map(raw=>JSON.parse(raw).snapshot_id+':'+hash(raw)).sort((a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b)));
  otherBook.manifest.original_side_books.digest=hash(lines.join('\n'));
  await assert.rejects(()=>restore(document,{sealed:[otherBook]}),/sealed and rolling rows differ/);

  for(const role of ['anon','authenticated']){
   await db.exec('savepoint denied');await db.exec('set role '+role);
   await assert.rejects(()=>q('select public.begin_original_side_continuity_archive_v2()'),/permission denied/);
   await db.exec('rollback to savepoint denied');
  }
 }finally{await db.exec('rollback');}
 console.log('original-side continuity v2: equal to v1 until registration, registered rows leave except referenced ones, no dangling reference, changed parts stay rolling, v1 unchanged, rolling plus part restore every row; nothing removed');
};
