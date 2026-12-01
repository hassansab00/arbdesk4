const {PGlite}=require('@electric-sql/pglite');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
(async()=>{
 const db=new PGlite(),q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
 create table book_snapshots(snapshot_id bigint primary key,observed_at timestamptz,band_id text,bid_levels jsonb,ask_levels jsonb,extra jsonb);
 grant select on book_snapshots to service_role;
 insert into book_snapshots select x,current_date-2+interval '4 hours','synthetic',jsonb_build_array(jsonb_build_object('price','0.2200','size','1.25')),null,jsonb_build_object('key',x) from generate_series(1,270) x;
 insert into book_snapshots values(999,clock_timestamp(),'current',null,null,null);`);
 const sql=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261201151128_raw_book_archive_reads.sql'),'utf8');
 await db.exec(sql);await db.exec(sql);
 const before=(await q('select to_jsonb(b) doc from book_snapshots b order by snapshot_id')).map(x=>x.doc);
 const day=(await q('select (current_date-2)::text as "day",current_date::text as cut'))[0];
 const manifest=async()=>(await q('select raw_book_archive_manifest_v1($1) doc',[day.cut]))[0].doc;
 const m=await manifest();assert.equal(m.unassigned_rows,0);assert.equal(m.windows.length,1);assert.equal(m.windows[0].rows,270);
 const narrow=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261201151516_raw_book_manifest_narrow_sort.sql'),'utf8');
 await db.exec(narrow);await db.exec(narrow);assert.deepEqual(await manifest(),m);
 const bounded=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261201151936_raw_book_archive_day_fingerprints.sql'),'utf8');
 await db.exec(bounded);await db.exec(bounded);
 const overview=(await q('select raw_book_archive_days_v1($1) doc',[day.cut]))[0].doc;
 for(let i=0;i<overview.windows.length;i++)overview.windows[i]=(await q('select raw_book_archive_day_v1($1) doc',[overview.windows[i].day]))[0].doc;
 assert.deepEqual(overview,m);
 await db.exec('set role service_role');
 const rows=[];let after=null;
 while(true){
  const page=(await q('select raw_book_archive_page_v1($1,270,$2,100) doc',[day.day,after]))[0].doc;
  if(!page.length)break;
  for(const row of page){
   assert.equal(crypto.createHash('sha256').update(row.payload).digest('hex'),row.sha256);
   assert.equal(JSON.parse(row.payload).bid_levels[0].price,'0.2200');
  }
  rows.push(...page);after=page.at(-1).snapshot_id;
 }
 assert.equal(rows.length,270);
 assert.equal(crypto.createHash('sha256').update(rows.map(x=>x.sha256).join('\n')).digest('hex'),m.windows[0].source_sha256);
 await assert.rejects(q('select raw_book_archive_page_v1($1,999,null,251)',[day.day]));
 await assert.rejects(q('select raw_book_archive_page_v1($1,999,null,250)',[day.cut]));
 await db.exec('reset role');
 for(const role of ['anon','authenticated']){
  await db.exec('set role '+role);
  await assert.rejects(q('select raw_book_archive_manifest_v1($1)',[day.cut]));
  await assert.rejects(q('select raw_book_archive_days_v1($1)',[day.cut]));
  await assert.rejects(q('select raw_book_archive_day_v1($1)',[day.day]));
  await assert.rejects(q('select raw_book_archive_page_v1($1,270,null,100)',[day.day]));
  await db.exec('reset role');
 }
 assert.deepEqual((await q('select to_jsonb(b) doc from book_snapshots b order by snapshot_id')).map(x=>x.doc),before);
 await db.exec("update book_snapshots set extra=jsonb_build_object('changed','synthetic') where snapshot_id=3");
 assert.notEqual((await manifest()).windows[0].source_sha256,m.windows[0].source_sha256);
 await db.exec("insert into book_snapshots values(1001,current_date-2+interval '5 hours','late',null,null,null)");
 assert.equal((await manifest()).windows[0].rows,271);
 await db.exec("insert into book_snapshots values(1002,null,'unknown',null,null,null)");
 assert.equal((await manifest()).unassigned_rows,1);
 await db.exec("insert into book_snapshots values(2000,current_date-3,'large',null,null,jsonb_build_object('body',repeat('x',1100000)))");
 assert.equal((await q('select raw_book_archive_page_v1(($1::date-1),2000,null,250) doc',[day.day]))[0].doc.length,0);
 console.log('raw book archive: exact complete pages, source hashes, late/change detection, byte/UTC bounds, private invoker permissions and no source mutations passed');
 await db.close();
})().catch(e=>{console.error(e);process.exit(1)});
