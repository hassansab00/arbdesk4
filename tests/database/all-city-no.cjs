// All-City NO (ALL_CITY_NO_PRICE_FILTER_PAPER): the database keeps one immutable decision per target date,
// refuses an earlier date after a later one, an entry outside $4.97-$5.00 or under 6c of edge, and an entry
// whose recorded cash differs from the ledger's own count or that cash cannot cover. Settlements are
// shares x (1 if the NO token won), at most one per entry (a replay is ignored), and credit cash only for
// entries made after they were verified. The inputs read is service-only and writes nothing.
// Not covered here: two writers at once (PGlite has one connection); the trigger takes an advisory lock.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const migration=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261226090000_all_city_no.sql'),'utf8');
const cards=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261227100000_all_city_no_cards.sql'),'utf8');

(async()=>{
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
  create schema arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
   $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;
  create table arbdesk_private.original_side_calls(call_id uuid primary key,city_key text not null,target_date date not null,
   checkpoint text not null,source_kind text not null,frozen_at timestamptz,source jsonb not null,identity jsonb not null,
   eligibility text not null,cutoff_at timestamptz,registered_at timestamptz not null default clock_timestamp());
  create table arbdesk_private.original_side_books(snapshot_id text primary key,depth_hash text not null,token_id text not null,
   observed_at timestamptz not null,received_at timestamptz not null default clock_timestamp(),payload jsonb not null);
  create table arbdesk_private.original_side_quotes(attempt_id uuid primary key,call_id uuid not null references arbdesk_private.original_side_calls,
   side text not null,quote_kind text not null,status text not null,reason text,requested_at timestamptz not null,
   received_at timestamptz not null default clock_timestamp(),receipt jsonb not null default '{}',
   snapshot_id text references arbdesk_private.original_side_books);`);
 await db.exec(migration);await db.exec(cards);
 const shape=()=>q(`select table_name,column_name,data_type from information_schema.columns
  where table_name like '%all_city_no%' order by 1,2`);
 const before=await shape();await db.exec(migration);await db.exec(cards);
 assert.deepEqual(await shape(),before,'the migrations are idempotent');

 // the inputs read: one target's d1_eve calls, their receipts and captured books, nothing else
 await db.exec(`insert into arbdesk_private.original_side_calls values
  ('00000000-0000-0000-0000-000000000001','istanbul','2026-12-19','d1_eve','prediction_checkpoints','2026-12-18T15:37:35Z','{}','{"station":"LTFM"}','eligible',null,now()),
  ('00000000-0000-0000-0000-000000000002','istanbul','2026-12-19','d0_morning','prediction_checkpoints','2026-12-19T05:37:35Z','{}','{}','eligible',null,now()),
  ('00000000-0000-0000-0000-000000000003','tokyo','2026-12-20','d1_eve','prediction_checkpoints','2026-12-19T09:37:00Z','{}','{}','eligible',null,now());
  insert into arbdesk_private.original_side_books values('snap-no','h','istanbul-no','2026-12-18T15:38:08Z','2026-12-18T15:38:10Z','{"fee_rate":"0.01"}');
  insert into arbdesk_private.original_side_quotes values
  ('10000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000001','NO','direct','captured',null,'2026-12-18T15:38:09Z','2026-12-18T15:38:10Z','{}','snap-no'),
  ('10000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000001','YES','missing','failed','timeout','2026-12-18T15:38:09Z','2026-12-18T15:38:11Z','{}',null);`);
 await db.exec('set role anon');
 await assert.rejects(q(`select public.all_city_no_inputs('2026-12-19')`),/permission denied/,'anon cannot read the receipts');
 await assert.rejects(q('select * from public.all_city_no_decisions'),/permission denied/);
 await db.exec('reset role;set role service_role');
 const got=(await q(`select public.all_city_no_inputs('2026-12-19') j`))[0].j;
 assert.deepEqual(got.calls.map(c=>c.call_id),['00000000-0000-0000-0000-000000000001'],'only that date, only d1_eve');
 assert.equal(got.quotes.length,2);
 assert.deepEqual(Object.keys(got.books),['snap-no']);
 assert.deepEqual(got.books['snap-no'],{fee_rate:'0.01'});
 const empty=(await q(`select public.all_city_no_inputs('2026-12-25') j`))[0].j;
 assert.deepEqual([empty.calls,empty.quotes,empty.books],[[],[],{}]);

 const decide=(day,o={})=>q(`insert into all_city_no_decisions(strategy_id,record_type,version,target_date,status,reason,
   evidence_complete,city_key,call_id,band_id,token_yes,token_no,shares,all_in,p_no,edge,entered_at,cash_before,detail)
   values('ALL_CITY_NO_PRICE_FILTER_PAPER','all_city_no_price_filter_daily','acn-price-filter-v1',$1::date,$2,'r',true,
   $3,$4::uuid,$5,$6,$7,$8::numeric,$9::numeric,$10::numeric,$11::numeric,$12::timestamptz,$13::numeric,'{}')
   returning decision_id`,
  o.none?[day,'no_entry',null,null,null,null,null,null,null,null,null,null,o.cash||'30']:
  [day,'entered','istanbul',o.call||'00000000-0000-0000-0000-000000000001','b-'+day,'yes-'+day,'no-'+day,
   o.shares||'11.14',o.all_in||'4.99663','0.646503',o.edge||'0.197972',o.at||`${day}T00:00:00Z`,o.cash||'30']);

 await assert.rejects(decide('2026-12-18'),/check/,'no target before the first one activation admits');
 await assert.rejects(decide('2026-12-19',{all_in:'5.01'}),/check/,'over $5.00 all-in');
 await assert.rejects(decide('2026-12-19',{all_in:'4.96'}),/check/,'under $4.97 all-in');
 await assert.rejects(decide('2026-12-19',{edge:'0.0599'}),/check/,'under 6c of edge');
 await assert.rejects(decide('2026-12-19',{cash:'29'}),/all_city_no_cash_mismatch/,'the recorded cash is the ledger\'s');
 const d19=(await decide('2026-12-19'))[0].decision_id;
 await assert.rejects(decide('2026-12-19',{none:true}),/all_city_no_out_of_order|duplicate/,'one decision per date');
 await assert.rejects(q(`update all_city_no_decisions set reason='x'`),/permission denied/,'the service role may only insert');
 await assert.rejects(q(`delete from all_city_no_decisions`),/permission denied/);
 await db.exec('reset role');
 await assert.rejects(q(`update all_city_no_decisions set reason='x'`),/Append-only/,'even the owner cannot rewrite one');
 await assert.rejects(q(`delete from all_city_no_decisions`),/Append-only/);
 await db.exec('set role service_role');

 // settlement: the arithmetic, one per entry, a replay ignored
 const settle=(id,o={})=>q(`insert into all_city_no_settlements(decision_id,outcome,winning_token,payout_per_share,payout,pnl,verified_at)
   values($1,$2,$3,$4::numeric,$5::numeric,$6::numeric,$7::timestamptz) on conflict (decision_id) do nothing returning settlement_id`,
  [id,o.outcome||'won',o.token||'no-2026-12-19',o.pps??1,o.payout||'11.14',o.pnl||'6.14337',o.at||'2026-12-20T06:00:00Z']);
 await assert.rejects(settle(d19,{token:'someone-else'}),/all_city_no_settlement_token/);
 await assert.rejects(settle(d19,{pnl:'6.14'}),/all_city_no_settlement_arithmetic/);
 await assert.rejects(settle(d19,{outcome:'lost'}),/all_city_no_settlement_arithmetic/);
 await assert.rejects(settle(d19,{token:'yes-2026-12-19'}),/all_city_no_settlement_arithmetic/,'YES won: payout 0, not 1');
 assert.equal((await settle(d19)).length,1);
 assert.equal((await settle(d19)).length,0,'a replayed settlement is ignored');
 assert.equal((await q('select count(*)::int n from all_city_no_settlements'))[0].n,1);

 // cash: 20 Dec entered before 19 Dec's payout was verified, so the payout is not borrowed against
 await assert.rejects(decide('2026-12-20',{at:'2026-12-20T00:00:00Z',cash:'36.14337'}),/all_city_no_cash_mismatch/);
 const d20=(await decide('2026-12-20',{at:'2026-12-20T00:00:00Z',cash:'25.00337'}))[0].decision_id;
 // 21 Dec entered after it: the payout counts, once
 const d21=(await decide('2026-12-21',{at:'2026-12-21T00:00:00Z',cash:String(30-2*4.99663+11.14)}))[0].decision_id;
 await assert.rejects(decide('2026-12-20',{none:true}),/all_city_no_out_of_order/,'no backfill behind a later decision');

 const none=(await decide('2026-12-22',{none:true}))[0].decision_id;
 await assert.rejects(settle(none),/all_city_no_settlement_needs_an_entry/);

 // the 08:00 Beirut card: one per date, from 08:00 Beirut, for that date's own decision, append-only
 const card=(date,decision,at,o={})=>q(`insert into all_city_no_cards(strategy_id,kind,report_date,target_date,decision_id,
   payload,payload_sha256,written_at) values('ALL_CITY_NO_PRICE_FILTER_PAPER','card_0800',$1::date,$2::date,$3::uuid,
   '{"kind":"card_0800"}',$4,$5::timestamptz) on conflict (strategy_id,report_date) do nothing returning card_id`,
  [date,o.target||date,decision,o.sha||'a'.repeat(64),at]);
 // 21 Dec, December: Beirut is UTC+2, so 08:00 Beirut is 06:00Z
 await assert.rejects(card('2026-12-21',d21,'2026-12-21T05:59:59Z'),/before 08:00 Beirut/,'not before 08:00 Beirut');
 await assert.rejects(card('2026-12-21',d19,'2026-12-21T06:00:00Z'),/another date/,'its own date\'s decision only');
 await assert.rejects(card('2026-12-21',d21,'2026-12-21T06:00:00Z',{target:'2026-12-22'}),/check|another date/,'target is the card date');
 await assert.rejects(card('2026-12-20',d20,'2026-12-20T06:00:00Z'),/check/,'no card before 21 Dec');
 await assert.rejects(card('2026-12-21',d21,'2026-12-21T06:00:00Z',{sha:'xyz'}),/check/,'a sha-256 digest');
 assert.equal((await card('2026-12-21',d21,'2026-12-21T06:00:00Z')).length,1);
 assert.equal((await card('2026-12-21',d21,'2026-12-21T07:00:00Z',{sha:'b'.repeat(64)})).length,0,'a rerun leaves the first card');
 assert.equal((await card('2026-12-22',none,'2026-12-22T06:36:00Z')).length,1,'a no-entry day gets its card');
 await assert.rejects(q(`update all_city_no_cards set payload='{}'`),/permission denied/,'the service role may only insert');
 await db.exec('reset role');
 await assert.rejects(q(`update all_city_no_cards set payload='{}'`),/Append-only/,'even the owner cannot rewrite one');
 await assert.rejects(q(`truncate all_city_no_cards`),/Append-only/);
 await db.exec('set role anon');
 await assert.rejects(q('select * from all_city_no_cards'),/permission denied/,'the browser roles read nothing');
 await db.exec('reset role;set role service_role');

 // the ceiling: with 0.02 left after six unsettled entries, a seventh $4.99663 is refused
 await db.exec('reset role');
 const db2=new PGlite();const q2=async(s,p)=>(await db2.query(s,p)).rows;
 await db2.exec(`create role anon;create role authenticated;create role service_role bypassrls;create schema arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as $$begin raise exception 'Append-only'; end$$;
  create table arbdesk_private.original_side_calls(call_id uuid primary key,city_key text,target_date date,checkpoint text,frozen_at timestamptz);
  create table arbdesk_private.original_side_books(snapshot_id text primary key,payload jsonb);
  create table arbdesk_private.original_side_quotes(attempt_id uuid primary key,call_id uuid,received_at timestamptz,snapshot_id text);`);
 await db2.exec(migration);
 let cash=30;
 for(let i=0;i<7;i++){
  const day=`2026-12-${String(19+i).padStart(2,'0')}`;
  const ins=q2(`insert into all_city_no_decisions(strategy_id,record_type,version,target_date,status,reason,evidence_complete,
    city_key,call_id,band_id,token_yes,token_no,shares,all_in,p_no,edge,entered_at,cash_before,detail)
    values('ALL_CITY_NO_PRICE_FILTER_PAPER','all_city_no_price_filter_daily','v',$1::date,'entered','r',true,'x',gen_random_uuid(),
    'b','y','n',11.14,4.99663,0.65,0.2,$2::timestamptz,$3::numeric,'{}')`,[day,`${day}T00:00:00Z`,cash.toFixed(5)]);
  if(i<6){await ins;cash-=4.99663;}else await assert.rejects(ins,/all_city_no_cash_ceiling/,'no borrowing past $30');
 }
 // picks: three a date, ranked in turn, settled by the same arithmetic, append-only, service role only
 const picksSql=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261228100000_all_city_no_picks.sql'),'utf8');
 await db.exec('reset role');await db.exec(picksSql);await db.exec(picksSql);await db.exec('set role service_role');
 const pick=(rank,city,o={})=>q(`insert into all_city_no_picks(strategy_id,version,target_date,rank,city_key,call_id,band_id,
   token_yes,token_no,shares,all_in,p_no,edge,quote_pair_at,detail)
   values('ALL_CITY_NO_PRICE_FILTER_PAPER','v',$1::date,$2,$3,gen_random_uuid(),'b','yes','no',11.14,4.99663,0.65,$4::numeric,
   now(),'{}') on conflict (strategy_id,target_date,city_key) do nothing returning pick_id`,
   [o.date||'2026-12-23',rank,city,o.edge||'0.2']);
 await assert.rejects(pick(1,'a',{date:'2026-12-22'}),/check/,'no pick for a date before the picks existed');
 await assert.rejects(pick(2,'a'),/all_city_no_pick_rank/,'ranks in turn');
 await assert.rejects(pick(1,'a',{edge:'0.0599'}),/check/);
 const p1=(await pick(1,'a'))[0].pick_id;
 assert.equal((await pick(1,'a')).length,0,'a replay is ignored');
 await pick(2,'b');await pick(3,'c');
 await assert.rejects(pick(4,'d'),/all_city_no_pick_rank|check/,'no fourth pick');
 await assert.rejects(q(`update all_city_no_picks set city_key='z'`),/permission denied/);
 const paid=(o={})=>q(`insert into all_city_no_pick_settlements(pick_id,outcome,winning_token,payout_per_share,payout,pnl,verified_at)
   values($1,'won','no',1,11.14,$2::numeric,now())`,[p1,o.pnl||'6.14337']);
 await assert.rejects(paid({pnl:'6.14'}),/all_city_no_settlement_arithmetic/);await paid();
 assert.deepEqual((await q(`select rank,state from v_all_city_no_picks order by rank`)).map(r=>r.rank+r.state),['1won','2open','3open']);
 // market-bar-v1: ranks 2 and 3 from 27 Dec, 75% likely at least, never above their own chance; the 6c floor stays for the rest
 const barSql=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261231070000_picks_may_use_the_market_bar.sql'),'utf8');
 await db.exec('reset role');await db.exec(barSql);await db.exec(barSql);await db.exec('set role service_role');
 const bar=(rank,city,o={})=>q(`insert into all_city_no_picks(strategy_id,version,target_date,rank,city_key,call_id,band_id,
   token_yes,token_no,shares,all_in,p_no,edge,quote_pair_at,detail)
   values('ALL_CITY_NO_PRICE_FILTER_PAPER',$5,$1::date,$2,$3,gen_random_uuid(),'b','yes','no',5.9,4.99663,$6::numeric,$4::numeric,now(),'{}')`,
   [o.date||'2026-12-27',rank,city,o.edge||'0.01',o.version||'market-bar-v1',o.p||'0.86']);
 await assert.rejects(bar(1,'a'),/edge_check/,'never the main pick');
 await assert.rejects(bar(1,'a',{version:'v',edge:'0.0599'}),/edge_check/);
 await bar(1,'a',{version:'v',edge:'0.2'});
 await assert.rejects(bar(2,'b',{edge:'-0.001'}),/edge_check/);await assert.rejects(bar(2,'b',{p:'0.7499'}),/edge_check/);
 await bar(2,'b');await bar(3,'c',{edge:'0'});
 await bar(1,'a',{date:'2026-12-26',version:'v',edge:'0.2'});
 await assert.rejects(bar(2,'b',{date:'2026-12-26'}),/edge_check/,'not before 27 Dec');
 await db.exec('reset role;set role anon');
 await assert.rejects(q('select * from v_all_city_no_picks'),/permission denied/);
 await db.exec('reset role');
 await assert.rejects(q(`delete from all_city_no_picks`),/Append-only/);
 console.log('all city no contracts passed');
})().catch(e=>{console.error(e);process.exit(1);});
