const assert=require('node:assert/strict'),fs=require('node:fs');
const {PGlite}=require('@electric-sql/pglite');
(async()=>{
 const db=new PGlite();
 try{
  await db.exec('create role anon; create role authenticated; create role service_role; create schema arbdesk_private; create table arbdesk_private.original_side_fixture(id int); insert into arbdesk_private.original_side_fixture values(1);');
  const sql=fs.readFileSync(require('node:path').join(__dirname,'../../sql/ad4_original_side_paid_recovery.sql'),'utf8');
  await db.exec(sql);await db.exec(sql);
  // The live migration is the same text as the install file (13 Dec, 96 MiB bridge).
  const live=fs.readFileSync(require('node:path').join(__dirname,'../../supabase/migrations/20261213213000_original_side_headroom_96.sql'),'utf8');
  assert.equal(live,sql);
  const c=(await db.query('select arbdesk_private.original_side_capacity() c')).rows[0].c;
  assert.equal(c.limit_bytes,100663296);assert.equal(c.capture_allowed,c.bytes<c.limit_bytes);
  assert.equal(c.cold_tier_ready,false);assert.equal(c.temporary_bridge,true);
  assert.equal((await db.query('select count(*) n from arbdesk_private.original_side_fixture')).rows[0].n,1);
  const p=(await db.query("select has_function_privilege('anon','arbdesk_private.original_side_capacity()','execute') a,has_function_privilege('authenticated','arbdesk_private.original_side_capacity()','execute') b,has_function_privilege('service_role','arbdesk_private.original_side_capacity()','execute') c")).rows[0];
  assert.deepEqual(p,{a:false,b:false,c:true});
  assert.equal((await db.query("select prosecdef from pg_proc where oid='arbdesk_private.original_side_capacity()'::regprocedure")).rows[0].prosecdef,false);
  console.log('private headroom: measured limit, retained rows, no cold-tier claim, private invoker grants and repeat install passed');
 }finally{await db.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
