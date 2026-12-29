// Old market rule texts leave through the archive; one a saved call reaches stays (29 Dec).
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.join(__dirname,'..','..'),read=f=>fs.readFileSync(path.join(root,f),'utf8');
const SQL=read('supabase/migrations/20270108093000_market_rule_receipts_leave.sql');
assert.equal(read('sql/ad4_market_rule_receipts_archive.sql'),SQL,'the sql/ file is the migration');
(async()=>{
 const bare=new PGlite();await bare.exec('create role anon;create role authenticated;create role service_role;create schema arbdesk_private');
 await bare.exec(SQL);await bare.close();
 const db=new PGlite(),q=async s=>(await db.query(s)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role;create schema arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql as $$begin raise exception 'Append-only record';end$$;
  create table markets(market_id uuid primary key,event_slug text,rules_text text,rules_fetched_at timestamptz);
  create table bands(band_id uuid primary key default gen_random_uuid(),market_id uuid);
  create table prediction_checkpoints(checkpoint_id uuid default gen_random_uuid(),top_band_id text);
  create table day_max_day_ahead_calls(call_id uuid default gen_random_uuid(),record jsonb);
  create table temperature_calls(call_id uuid default gen_random_uuid(),market_id uuid);`);
 await db.exec(read('supabase/migrations/20261030170827_initial_market_rule_receipts.sql'));
 const id=n=>`00000000-0000-0000-0000-00000000000${n}`;
 for(const n of [1,2,3,4,5,6]){
  await db.exec(`insert into markets values('${id(n)}','m${n}');insert into bands(market_id) values('${id(n)}');
   insert into market_rule_receipts(market_id,event_slug,received_at,rules_text,source_url)
    values('${id(n)}','m${n}',now()-interval '${n===6?3:40} days','rules ${n}','u')`);
 }
 // 2, 3 and 4 are reached by a saved call; 6 is young; 1 and 5 may go.
 await db.exec(`insert into prediction_checkpoints(top_band_id) select band_id::text from bands where market_id='${id(2)}';
  insert into day_max_day_ahead_calls(record) select jsonb_build_object('top_band_id',band_id) from bands where market_id='${id(3)}';
  insert into temperature_calls(market_id) values('${id(4)}')`);
 await db.exec(SQL);await db.exec(SQL);
 const call=async a=>(await q(`select prune_market_rule_receipts(${a}) r`))[0].r;
 const left=async()=>(await q('select event_slug s from market_rule_receipts order by 1')).map(r=>r.s);
 assert.equal((await call('13')).ok,false,'the floor holds');
 assert.equal((await call('14,false')).ok,false,'a commit needs the count');
 assert.equal((await call('14,false,null,3')).ok,false,'a wrong count removes nothing');
 assert.equal((await call('14')).would_delete,2);assert.equal((await left()).length,6);
 await assert.rejects(q('delete from market_rule_receipts'),/immutable/);
 await assert.rejects(q("update market_rule_receipts set rules_text='x'"),/immutable/);
 assert.equal((await call('14,false,null,2')).deleted,2);
 assert.deepEqual(await left(),['m2','m3','m4','m6']);
 await assert.rejects(q('delete from market_rule_receipts'),/immutable/,'the guard is back');
 const p=(await q(`select has_table_privilege('anon','v_prunable_market_rule_receipts','select') v,
  has_function_privilege('anon','prune_market_rule_receipts(integer,boolean,timestamptz,bigint)','execute') f`))[0];
 assert.deepEqual(p,{v:false,f:false});
 await db.close();console.log('PASS: old market rule texts leave by exact count; every rule a saved call reaches stays');
})().catch(e=>{console.error(e.message.slice(0,600));process.exit(1)});
