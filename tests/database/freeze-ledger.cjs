// FreezeLedger (freeze-ledger-v1): the database enforces the d1_eve freeze and window, the slots, the $30
// bankroll with open entries at cost, settlement arithmetic from the winning token, one report per kind and
// Beirut date, append-only rows and service-only access. The $5 daily cap and the slot constraints (slot 1 at
// most $5, slot 2 only $2.50 after a $2.50 slot 1) guard the same day from two sides: the entry trigger runs
// first, so an oversized slot 2 meets the cap.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const migration=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261224120000_freeze_ledger.sql'),'utf8');
const bookToken=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261227090000_the_freeze_ledger_book_carries_the_token.sql'),'utf8');

// A fixed-offset zone in which the local hour is now `hour`, so a decision written now is inside (18) or after
// (20) that city's 18:00 freeze window for tomorrow's trade date.
const zoneAt=(hour)=>{let o=hour-new Date().getUTCHours();if(o>14)o-=24;if(o<-12)o+=24;
 return o===0?'UTC':`Etc/GMT${o>0?'-':'+'}${Math.abs(o)}`;};
const TABLES=['freeze_ledger_decisions','freeze_ledger_entries','freeze_ledger_settlements','freeze_ledger_reports'];

(async()=>{
 if(new Date().getUTCMinutes()>=58)await new Promise(r=>setTimeout(r,150000)); // do not straddle an hour
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 const IN=zoneAt(18),LATE=zoneAt(20);
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
  create schema arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
   $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;
  create table public.cities(city_key text primary key,timezone text);grant select on public.cities to service_role;`);
 for(const c of ['a','b','c','d','e','f','g','h'])await q(`insert into cities values($1,$2)`,[c,IN]);
 await q(`insert into cities values('late',$1)`,[LATE]);

 await db.exec(migration);
 const shape=()=>q(`select table_name,column_name,data_type from information_schema.columns
  where table_name like '%freeze_ledger%' order by 1,2`);
 const before=await shape();await db.exec(migration);
 assert.deepEqual(await shape(),before,'the migration is idempotent');
 // 21 Dec: the book view gains token_id (appended last); that migration is idempotent too
 await db.exec(bookToken);const withToken=await shape();await db.exec(bookToken);
 assert.deepEqual(await shape(),withToken,'the book-token migration is idempotent');
 assert.ok(withToken.some(r=>r.table_name==='v_freeze_ledger_book'&&r.column_name==='token_id'));

 const tomorrow=async(tz)=>(await q(`select ((clock_timestamp() at time zone $1)::date+1)::text d`,[tz]))[0].d;
 const day=await tomorrow(IN),lateDay=await tomorrow(LATE);
 const decide=(city,o={})=>q(`insert into freeze_ledger_decisions(policy_version,calibration_version,city_key,
   target_date,station,freeze_at,decided_at,status,reason,model,band_id,bucket,side,quotes,edge)
   select $9,'fl-cal-v1',$1,$2::date,'X',coalesce($3::timestamptz,($2::date-1+time '18:00') at time zone c.timezone),
   '2000-01-01',$4,$5,'ad4-d1_eve','band-'||$1,'32°C',$6,$7::jsonb,$8::numeric from cities c where c.city_key=$1
   returning decision_id,decided_at`,
  [city,o.day||day,o.freeze||null,o.status||'Qualified',o.reason===undefined?'edge 0.08':o.reason,
   o.side===undefined?'YES':o.side,o.quotes===undefined?'{"YES":{"ok":true}}':o.quotes,
   o.edge===undefined?0.08:o.edge,o.policy||'freeze-ledger-v1']);
 const enter=(decision,city,o={})=>q(`insert into freeze_ledger_entries(decision_id,ledger,policy_version,city_key,
   target_date,slot,side,band_id,token_id,stake,shares,cost,fee,cost_per_share,payout_if_win,profit_if_win,
   loss_if_lose,edge,snapshot_id)
   values($1,$2,$9,$3,$4::date,$5::int,'YES','band-'||$3,'tok-'||$3,$6::numeric,$7::numeric,$8::numeric,0.03,0.30,
   $7::numeric,$7::numeric-$8::numeric,-$8::numeric,0.08,'snap')
   returning entry_id`,
  [decision,o.ledger||'qualified',city,o.day||day,o.slot||1,o.stake||2.50,o.shares||8,o.cost||2.40,
   o.policy||'freeze-ledger-v1']);

 await db.exec('set role service_role');
 // decisions: the freeze is the city's D-1 18:00, an entry decision is written inside its 75 minutes,
 // decided_at is the database's receipt, and a missed city is still recorded as Blocked
 await assert.rejects(decide('a',{freeze:'2020-01-01T00:00:00Z'}),/not the city-local d1_eve freeze/);
 await assert.rejects(decide('late',{day:lateDay}),/outside the city-local d1_eve window/,'a late run cannot qualify');
 await assert.rejects(decide('late',{day:lateDay,status:'Fallback'}),/outside the city-local d1_eve window/);
 const missed=(await decide('late',{day:lateDay,status:'Blocked',reason:'missed: no run inside the window',
  side:null,quotes:null,edge:null}))[0];
 assert.ok(missed.decision_id,'a missed city is recorded as Blocked, not backdated');
 await assert.rejects(decide('b',{status:'Fallback',side:null}),/freeze_ledger_decisions_entered_is_priced/);
 await assert.rejects(decide('b',{reason:''}),/check constraint/);
 const a=(await decide('a'))[0];
 assert.ok(new Date(a.decided_at).getUTCFullYear()>2000,'decided_at is the receipt, not the caller\'s');
 await assert.rejects(decide('a'),/duplicate key/,'one decision per city and trade date');

 // the qualified ledger's day: slot 1, then slot 2 only at $2.50 after a $2.50 slot 1
 const fb=(await decide('b',{status:'Fallback'}))[0].decision_id;
 await assert.rejects(enter(fb,'b'),/does not enter this ledger/,'a Fallback decision never enters the qualified ledger');
 await assert.rejects(enter(missed.decision_id,'late',{day:lateDay,ledger:'fallback'}),/does not enter this ledger/);
 await assert.rejects(enter(a.decision_id,'b'),/does not match its decision/);
 await assert.rejects(enter(a.decision_id,'a',{slot:2}),/slot 2 needs a \$2.50 slot 1/);
 await assert.rejects(enter(a.decision_id,'a',{stake:3}),/check constraint/);
 await assert.rejects(enter(a.decision_id,'a',{cost:2.6}),/check constraint/,'cost with fees stays within the stake');
 const eA=(await enter(a.decision_id,'a'))[0].entry_id;
 await assert.rejects(enter(a.decision_id,'a',{slot:2}),/duplicate key/,'one entry per decision and ledger');
 const c=(await decide('c'))[0].decision_id;
 // the entry trigger runs before the check constraints, so the $5 daily cap refuses this first
 await assert.rejects(enter(c,'c',{slot:2,stake:5,cost:4.9,shares:16}),/the \$5 daily cap/,'slot 2 is $2.50');
 const eC=(await enter(c,'c',{slot:2,cost:2.50,shares:7}))[0].entry_id;
 assert.ok(eC);
 const d=(await decide('d'))[0].decision_id;
 await assert.rejects(enter(d,'d',{slot:2}),/the \$5 daily cap/,'$4.90 spent: $2.40 more breaks the cap');
 await assert.rejects(enter(d,'d',{slot:2,stake:2.5,cost:0.05,shares:1}),/duplicate key/,'two slots at most');
 // a $5 single entry in slot 1 leaves no slot 2 (another policy version is another ledger day)
 const s1=(await decide('e',{policy:'p2'}))[0].decision_id,s2=(await decide('f',{policy:'p2'}))[0].decision_id;
 await enter(s1,'e',{policy:'p2',stake:5,cost:4.9,shares:15});
 await assert.rejects(enter(s2,'f',{policy:'p2',slot:2}),/slot 2 needs a \$2.50 slot 1/);

 // the fallback ledger has one slot a day
 const eB=(await enter(fb,'b',{ledger:'fallback'}))[0].entry_id;
 const h=(await decide('h',{status:'Fallback'}))[0].decision_id;
 await assert.rejects(enter(h,'h',{ledger:'fallback',slot:2}),/check constraint/);

 // the bankroll: $30 counting open entries at cost; settling a winner frees its cost and adds its profit.
 // Earlier days cannot be decided inside their windows now, so the owner writes them with the rules off.
 await db.exec('reset role');
 await db.exec(`alter table freeze_ledger_decisions disable trigger freeze_ledger_decisions_on_time;
  alter table freeze_ledger_entries disable trigger freeze_ledger_entries_rules`);
 const history=[];
 for(let i=1;i<=6;i++){
  const t=new Date(Date.parse(day)-i*86400000).toISOString().slice(0,10);
  const id=(await q(`insert into freeze_ledger_decisions(policy_version,calibration_version,city_key,target_date,
   freeze_at,status,reason,band_id,side,quotes,edge) values('p3','fl-cal-v1','hist'||$1,$2,clock_timestamp(),
   'Fallback','history','band-hist'||$1,'YES','{}',0.08) returning decision_id`,[i,t]))[0].decision_id;
  history.push((await q(`insert into freeze_ledger_entries(decision_id,ledger,policy_version,city_key,target_date,
   slot,side,band_id,token_id,stake,shares,cost,fee,cost_per_share,payout_if_win,profit_if_win,loss_if_lose,edge,
   snapshot_id) values($1,'fallback','p3','hist'||$2,$3,1,'YES','band-hist'||$2,'tok-hist'||$2,5.00,9,4.50,0,0.5,9,
   4.5,-4.5,0.08,'s') returning entry_id`,[id,i,t]))[0].entry_id);
 }
 await db.exec(`alter table freeze_ledger_decisions enable trigger freeze_ledger_decisions_on_time;
  alter table freeze_ledger_entries enable trigger freeze_ledger_entries_rules`);
 await db.exec('set role service_role');
 const balance=async(ledger,policy)=>(await q(`select * from v_freeze_ledger_balance where ledger=$1 and policy_version=$2`,
  [ledger,policy]))[0];
 assert.equal(Number((await balance('fallback','p3')).available),3.00,'$30 - 6 open entries at $4.50');
 const today=(await decide('g',{status:'Fallback',policy:'p3'}))[0].decision_id;
 await assert.rejects(enter(today,'g',{ledger:'fallback',policy:'p3',stake:5,cost:4.00,shares:8}),
  /the \$30 bankroll, counting open entries/);
 await q(`insert into freeze_ledger_settlements(entry_id,winning_token,payout_per_share,pnl) values($1,'tok-hist1',1,4.50)`,
  [history[0]]);
 assert.equal(Number((await balance('fallback','p3')).available),12.00,'30 + 4.50 won - 5 open x 4.50');
 assert.ok((await enter(today,'g',{ledger:'fallback',policy:'p3',stake:5,cost:4.00,shares:8}))[0].entry_id);

 // settlement: the payout follows the winning token and P&L is shares x payout - cost
 const settle=(id,token,payout,pnl)=>q(`insert into freeze_ledger_settlements(entry_id,winning_token,payout_per_share,pnl)
   values($1,$2,$3,$4)`,[id,token,payout,pnl]);
 await assert.rejects(settle(eA,'tok-a',0,-2.40),/payout does not follow the winning token/);
 await assert.rejects(settle(eA,'tok-other',1,5.60),/payout does not follow the winning token/);
 await assert.rejects(settle(eA,'tok-a',1,5.00),/shares x payout - cost/);
 await settle(eA,'tok-a',1,5.60);
 await settle(eB,'tok-other',0,-2.40);
 await assert.rejects(settle(eA,'tok-a',1,5.60),/duplicate key/,'one settlement per entry');
 const book=Object.fromEntries((await q(`select entry_id,state,pnl from v_freeze_ledger_book`)).map(r=>[r.entry_id,r]));
 assert.equal(book[eA].state,'won');assert.equal(Number(book[eA].pnl),5.60);
 assert.equal(book[eB].state,'lost');assert.equal(book[eC].state,'open');
 // the settler (scripts/freeze_ledger/reports.py settle) reads these from the book; 21 Dec it found no token_id
 const open=(await q(`select entry_id,band_id,token_id,shares,cost,state from v_freeze_ledger_book where entry_id=$1`,[eC]))[0];
 assert.equal(open.state,'open');assert.equal(open.token_id,'tok-c','the book carries the entry token');
 assert.equal(open.band_id,'band-c');assert.equal(Number(open.shares),7);assert.equal(Number(open.cost),2.50);
 const qualified=await balance('qualified','freeze-ledger-v1');
 assert.equal(Number(qualified.realized_pnl),5.60);assert.equal(Number(qualified.open_cost),2.50);
 assert.equal(Number(qualified.available),33.10);assert.equal(qualified.won,1);assert.equal(qualified.open,1);

 // reports: one per kind and Beirut date
 const report=(kind,date,sha='a'.repeat(64))=>q(`insert into freeze_ledger_reports(kind,report_date,trade_date,
   policy_version,payload,payload_sha256) values($1,$2,$2,'freeze-ledger-v1','{}',$3)`,[kind,date,sha]);
 await report('asia_2300','2026-12-19');await report('recap_0800','2026-12-19');
 await assert.rejects(report('asia_2300','2026-12-19'),/duplicate key/,'no duplicate report');
 await assert.rejects(report('weekly','2026-12-20'),/check constraint/);
 await assert.rejects(report('recap_0800','2026-12-20','not-a-hash'),/check constraint/);

 // append-only: the service role cannot change a row, and the owner meets the immutability trigger
 await assert.rejects(q(`update freeze_ledger_entries set cost=1`),/permission denied/);
 await assert.rejects(q(`delete from freeze_ledger_decisions`),/permission denied/);
 await db.exec('reset role');
 const column={freeze_ledger_decisions:'reason',freeze_ledger_entries:'cost',freeze_ledger_settlements:'pnl',
  freeze_ledger_reports:'payload'};
 for(const t of TABLES){
  await assert.rejects(q(`update ${t} set ${column[t]}=${column[t]}`),/Append-only/,`${t} update`);
  await assert.rejects(q(`delete from ${t}`),/Append-only/,`${t} delete`);
  await assert.rejects(q(`truncate ${t} cascade`),/Append-only/,`${t} truncate`);
 }
 // service-only: the browser roles read nothing
 for(const role of ['anon','authenticated']){
  await db.exec(`set role ${role}`);
  for(const t of [...TABLES,'v_freeze_ledger_book','v_freeze_ledger_balance'])
   await assert.rejects(q(`select * from ${t}`),/permission denied/,`${role} reads ${t}`);
  await assert.rejects(q(`insert into freeze_ledger_reports(kind,report_date,trade_date,policy_version,payload,payload_sha256)
    values('asia_2300','2026-12-21','2026-12-21','x','{}',repeat('a',64))`),/permission denied/);
  await db.exec('reset role');
 }
 console.log('freeze ledger contracts passed');
})().catch(e=>{console.error(e.message,e.actual&&e.actual.message);process.exit(1);});
