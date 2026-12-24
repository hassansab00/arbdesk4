// FreezeLedger's night pick: the database holds the 20:00-22:00 UTC window, one pick a night, the 75c and $5
// limits, settlement arithmetic from the winning token, append-only rows and service-only access.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const file=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20261231020000_freeze_ledger_night_pick.sql'),'utf8');

(async()=>{
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;create schema arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
   $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;`);
 await db.exec(file);
 // the refusal outside the window is checked on the real clock, unless this runs inside it
 const insert=(o={})=>q(`insert into freeze_ledger_night_picks(policy_version,target_date,city_key,market_id,band_id,token_id,
   checkpoint_id,call_decided_at,market_prob,market_seen_at,best_ask,shares,cost,fee,snapshot_id)
   values('freeze-ledger-night-v1',coalesce($1::date,(now() at time zone 'UTC')::date+1),'london','m','b','yes','c',
    now()-interval '2 hours',0.7,coalesce($2::timestamptz,now()-interval '10 minutes'),$3,$4,$5,0.05,'s') returning pick_id`,
  [o.day||null,o.seen||null,o.ask||0.70,o.shares||6.9,o.cost||4.95]);
 const hour=new Date().getUTCHours();
 await assert.rejects(insert({day:'2020-01-01'}),/outside 20:00-22:00 UTC/);
 if(hour<19||hour>22)await assert.rejects(insert(),/outside 20:00-22:00 UTC/);
 // the same rules with the window moved to the hour this test runs in
 const open=file.replace("(new.target_date - 1 + time '20:00') at time zone 'UTC'","date_trunc('hour', receipt)");
 assert.notEqual(open,file);await db.exec(open);await db.exec(open);
 await db.exec('set role service_role');
 await assert.rejects(insert({ask:0.76}),/check constraint/,'75c at most');
 await assert.rejects(insert({cost:5.01}),/check constraint/,'$5 at most');
 await assert.rejects(insert({seen:'2020-01-01T00:00:00Z'}),/not from before the pick/);
 const id=(await insert())[0].pick_id;
 await assert.rejects(insert(),/duplicate key/,'one pick a night');
 const settle=(token,payout,pnl)=>q(`insert into freeze_ledger_night_settlements(pick_id,winning_token,payout_per_share,pnl)
   values($1,$2,$3,$4)`,[id,token,payout,pnl]);
 await assert.rejects(settle('no',1,1.95),/does not follow the winning token/);
 await assert.rejects(settle('yes',1,2),/shares x payout - cost/);
 assert.equal((await q('select state from v_freeze_ledger_night_book'))[0].state,'open');
 await settle('yes',1,1.95);
 const row=(await q('select state,pnl from v_freeze_ledger_night_book'))[0];
 assert.deepEqual([row.state,Number(row.pnl)],['won',1.95]);
 await db.exec('reset role');
 for(const t of ['freeze_ledger_night_picks','freeze_ledger_night_settlements']){
  await assert.rejects(q(`delete from ${t}`),/Append-only/);await assert.rejects(q(`truncate ${t} cascade`),/Append-only/);
  await db.exec('set role anon');await assert.rejects(q(`select 1 from ${t}`),/permission denied/);await db.exec('reset role');}
 await db.exec('set role anon');await assert.rejects(q('select 1 from v_freeze_ledger_night_book'),/permission denied/);
 console.log('PASS: freeze-ledger-night');
})().catch(e=>{console.error(e);process.exit(1);});
