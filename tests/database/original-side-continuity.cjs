const assert=require('node:assert/strict'),crypto=require('node:crypto');
module.exports=async function(db){
 const q=async(s,p)=>(await db.query(s,p)).rows;
 const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
 const freeze=async()=>{
  const result=(await q('select public.begin_original_side_continuity_archive_v1() r'))[0].r;
  assert.equal(hash(result.original.payload),result.original.sha256);
  return JSON.parse(result.original.payload);
 };
 const row=(await q('select evaluation_id::text id,to_jsonb(e)::text raw from arbdesk_private.original_side_evaluations e limit 1'))[0];
 assert.ok(row,'real financial fixture has an evaluation');
 const proof={repo:'hassansab00/Arbdesk4-archive-001',entity:'original_side_evaluations',private_commit:'a'.repeat(40),snapshot_sha256:'b'.repeat(64)};
 const record={record_id:row.id,source_sha256:hash(row.raw)};
 const register=(p=proof,rows=[record])=>q('select public.register_original_side_preservation_v1($1,$2) r',[p,rows]);
 const baseline=(await q('select public.begin_original_side_archive() r'))[0].r;
 const actual=await freeze();
 for(const entity of actual.entities){
  const expected=JSON.parse(baseline.payload).entities.find(e=>e.table===entity.table);
  assert.equal(entity.rows,expected.rows);
  if(entity.immutable_ids){
   assert.deepEqual([...entity.immutable_ids].sort(),[...expected.immutable_ids].sort());
   const rows=entity.immutable_ids.length?(await q('select public.read_original_side_archive_rows($1,$2) r',[entity.table,entity.immutable_ids.slice(0,100)]))[0].r:[];
   for(const raw of rows){const key=Object.keys(entity.immutable_sha256).find(k=>entity.immutable_sha256[k]===hash(raw));assert.ok(key,'fingerprints match original canonical JSON bytes');}
  }else assert.deepEqual(entity.mutable_snapshot,expected.mutable_snapshot);
 }
 assert.deepEqual((await register())[0].r,{verified_rows:1,live_retirement_allowed:false});
 await register();
 assert.equal((await q('select count(*) n from arbdesk_private.private_evaluation_preservation'))[0].n,1);
 for(const p of [{...proof,repo:'hassansab00/arbdesk4'},{...proof,entity:'original_side_ledger'},{...proof,private_commit:'bad'}])
  await assert.rejects(()=>register(p),/preservation_proof_required/);
 for(const records of [[],[record,record]])await assert.rejects(()=>register(proof,records),/distinct_bounded/);
 await assert.rejects(()=>register(proof,[{...record,source_sha256:'c'.repeat(64)}]),/hash_differs/);
 await assert.rejects(()=>register(proof,[{...record,record_id:'00000000-0000-0000-0000-000000000001'}]),/member_missing/);
 const frozen=await freeze(),evaluations=frozen.entities.find(e=>e.table===proof.entity);
 assert.ok(evaluations.preserved_ids.includes(row.id));assert.equal(evaluations.immutable_sha256[row.id],record.source_sha256);
 await assert.rejects(()=>q('delete from arbdesk_private.original_side_evaluations where evaluation_id=$1',[row.id]),/immutable|append-only/i,'registration never enables retirement');
 // Only in this rolled-back fixture, model the absent live duplicate. The
 // archive retains its original identity and fingerprint without live bytes.
 await db.exec('begin');
 try{
  await db.exec('alter table arbdesk_private.original_side_evaluations disable trigger original_side_immutable');
  await q('delete from arbdesk_private.original_side_evaluations where evaluation_id=$1',[row.id]);
  const next=await freeze(),entity=next.entities.find(e=>e.table===proof.entity);
  assert.deepEqual(entity,evaluations,'certified archived-only membership is preserved');
  await register();
 }finally{await db.exec('rollback');}
 for(const role of ['anon','authenticated']){
  await db.exec('set role '+role);
  await assert.rejects(()=>q('select public.begin_original_side_continuity_archive_v1()'),/permission denied/);
  await assert.rejects(()=>register(),/permission denied/);
  await db.exec('reset role');
 }
 await db.exec('set role service_role');
 await assert.rejects(()=>q('insert into arbdesk_private.private_evaluation_preservation values($1,$2,$3,$4,$5,now())',[proof.entity,'new',record.source_sha256,proof.private_commit,proof.snapshot_sha256]),/permission denied/);
 await db.exec('reset role');
 // No account, ledger or original read declaration is rewritten by continuity.
 const difference=(await q(`select count(*) n from arbdesk_private.original_side_accounts a where
  a.cash is distinct from (select coalesce(sum(cash_delta),0) from arbdesk_private.original_side_ledger l where l.account_id=a.account_id)
  or a.reserved_cash is distinct from (select coalesce(sum(reserved_delta),0) from arbdesk_private.original_side_ledger l where l.account_id=a.account_id)`))[0].n;
 assert.equal(Number(difference),0);
 await require('./original-side-continuity-v2.cjs')(db);
 await require('./original-side-retire-sealed.cjs')(db);
 console.log('original-side continuity: canonical hashes, exact committed receipt registration, idempotent retry, preserved leaf membership, mandatory live ledger, denied direct writes and no retirement passed');
};
