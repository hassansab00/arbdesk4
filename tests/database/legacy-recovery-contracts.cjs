const assert=require('node:assert/strict');
module.exports=async function(db){
 const q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec('begin');
 try{
  await db.exec("alter table public.paper_orders add column recovery_numeric numeric not null default 9007199254740993.00000000001,add column recovery_bigint bigint not null default 9007199254740993,add column recovery_unicode text default 'é🧊',add column recovery_sql_null jsonb,add column recovery_json_null jsonb default 'null'::jsonb;");
  const before=(await q('select public.legacy_recovery_manifest_v1() r'))[0].r;
  assert.equal(Object.keys(before.tables).length,8);
  const tables={};
  for(const name of Object.keys(before.tables)){
   const first=(await q('select public.legacy_recovery_table_v1($1) r',[name]))[0].r;
   const metadata={...first};delete metadata.records;
   assert.deepEqual(metadata,before.tables[name]);
   assert.equal(first.rows,Number((await q('select count(*) n from public."'+name+'"'))[0].n));
   const known=Object.fromEntries(first.records.map(r=>[r.record_id,r.sha256]));
   const repeat=(await q('select public.legacy_recovery_table_v1($1,$2,true) r',[name,known]))[0].r;
   assert.ok(repeat.records.every(r=>r.payload===null),'repeat fingerprint transfer contains no duplicate raw payloads');
   tables[name]=first;
  }
  assert.ok(tables.paper_orders.records.some(r=>r.payload.includes('9007199254740993.00000000001')));
  const restore=require('../../tools/restore_legacy_tables.cjs').restore;
  console.log('legacy recovery fixture types: '+JSON.stringify([...new Set(Object.values(tables).flatMap(t=>t.columns.map(c=>c.type)))].sort()));
  const proof=await restore({schema:2,tables});
  assert.equal(proof.jsonb_sql_null_bitmap_verified,true);
  assert.equal(proof.verified,true);assert.equal(proof.tables,8);
  assert.equal(proof.rows,Object.values(tables).reduce((n,t)=>n+t.rows,0));
  const corrupt=structuredClone(tables);corrupt.paper_orders.records[0].payload=corrupt.paper_orders.records[0].payload.replace('9007199254740993.00000000001','1');
  await assert.rejects(()=>restore({schema:2,tables:corrupt}),/hash invalid/);
  const wrongType=structuredClone(tables);wrongType.paper_orders.columns.find(c=>c.name==='recovery_numeric').type='text';
  await assert.rejects(()=>restore({schema:2,tables:wrongType}),/typed full recovery rows differ/);
  const unknown=structuredClone(tables);unknown.paper_orders.columns[0].type='text); drop schema public cascade;--';
  await assert.rejects(()=>restore({schema:2,tables:unknown}),/type.*invalid/);
  assert.deepEqual((await q('select public.legacy_recovery_manifest_v1() r'))[0].r.tables,before.tables);
 }finally{await db.exec('rollback');}
 await assert.rejects(()=>q('select public.legacy_recovery_table_v1($1)',['original_side_sessions']),/bounded_legacy/);
 await assert.rejects(()=>q('select public.legacy_recovery_table_v1($1,$2)',['paper_accounts',[]]),/bounded_legacy/);
 for(const role of ['anon','authenticated']){
  await db.exec('set role '+role);
  await assert.rejects(()=>q('select public.legacy_recovery_manifest_v1()'),/permission denied/);
  await assert.rejects(()=>q("select public.legacy_recovery_table_v1('paper_accounts')"),/permission denied/);
  await db.exec('reset role');
 }
 console.log('legacy recovery: eight full retained tables, complete columns, unchanged source, numeric/bigint/Unicode fidelity, duplicate-free delta transfer, typed bidirectional equality and private grants passed');
};
