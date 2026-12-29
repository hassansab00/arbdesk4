// Replacement picks: the database holds the 20% trigger, one per fallen pick and per city, the 75% / 90c / $5 limits,
// settlement arithmetic from the winning token, append-only rows and service-only access.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const file=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20270103090000_pick_replacements.sql'),'utf8');

(async()=>{
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;create schema arbdesk_private;
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
   $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;`);
 await db.exec(file);await db.exec(file);
 await db.exec('set role service_role');
 const insert=(o={})=>{const v={lost:'busan',city:'london',chance:0.08,seen:'10 minutes',p:0.84,ask:0.80,shares:6.1,cost:4.94,days:0,...o};
  return q(`insert into pick_replacements(policy_version,target_date,for_city,for_side,for_band_id,for_strategies,for_chance,for_seen_at,
   city_key,market_id,band_id,side,token_id,checkpoint_id,call_decided_at,bar_version,win_chance,yes_ask,best_ask,shares,cost,fee,snapshot_id)
   values('pick-replacement-v1',(now() at time zone 'UTC')::date+$1::int,$2,'NO','b-'||$2,'{All-City NO}',$3,now()-$4::interval,
    $5,'m','b','NO','no','c',now()-interval '2 hours','market-bar-v1',$6,0.2,$7,$8,$9,0.05,'s') returning pick_id`,
   [v.days,v.lost,v.chance,v.seen,v.city,v.p,v.ask,v.shares,v.cost]);};
 for(const [bad,why] of [[{chance:0.2},'20% is not under 20%'],[{p:0.74},'75% at least'],[{ask:0.91},'90c at most'],[{cost:5.01},'$5 at most'],
  [{shares:5,cost:4.6},'90c all-in at most'],[{city:'busan'},'never the same city']])
  await assert.rejects(insert(bad),/check constraint/,why);
 await assert.rejects(insert({seen:'3 hours'}),/not from before the pick/);
 await assert.rejects(insert({days:3}),/not open now/);await assert.rejects(insert({days:-3}),/not open now/);
 const id=(await insert())[0].pick_id;
 await assert.rejects(insert({city:'paris'}),/duplicate key/,'one replacement for a fallen pick');
 await assert.rejects(insert({lost:'tokyo'}),/duplicate key/,'one pick a city');
 const settle=(token,payout,pnl)=>q(`insert into pick_replacement_settlements(pick_id,winning_token,payout_per_share,pnl)
   values($1,$2,$3,$4)`,[id,token,payout,pnl]);
 await assert.rejects(settle('yes',1,1.16),/does not follow the winning token/);
 await assert.rejects(settle('no',1,2),/shares x payout - cost/);
 assert.equal((await q('select state from v_pick_replacement_book'))[0].state,'open');
 await settle('no',1,1.16);
 const row=(await q('select state,pnl,for_city from v_pick_replacement_book'))[0];
 assert.deepEqual([row.state,Number(row.pnl),row.for_city],['won',1.16,'busan']);
 await db.exec('reset role');
 for(const t of ['pick_replacements','pick_replacement_settlements']){
  await assert.rejects(q(`delete from ${t}`),/Append-only/);await assert.rejects(q(`truncate ${t} cascade`),/Append-only/);
  await db.exec('set role anon');await assert.rejects(q(`select 1 from ${t}`),/permission denied/);await db.exec('reset role');}
 await db.exec('set role anon');await assert.rejects(q('select 1 from v_pick_replacement_book'),/permission denied/);
 console.log('PASS: pick-replacements');
})().catch(e=>{console.error(e);process.exit(1);});
