// The one daily method: a pick needs a fit that has not seen its date, a city that locked this hour, 50c-90c, $5 and at
// most ten a date, five of them extras; settlement follows the winning token; rows are append-only and service-only.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const file=fs.readFileSync(path.join(__dirname,'../../supabase/migrations/20270108140000_one_daily_method.sql'),'utf8')
 .replace("date '2027-01-01'","date '2026-01-01'");   // so the contract runs on any day

(async()=>{
 const db=new PGlite();const q=async(s,p)=>(await db.query(s,p)).rows;
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;create schema arbdesk_private;
  create table clock_expected_jobs(file text,job text,within_minutes int,note text,primary key(file,job));
  create function arbdesk_private.immutable_record() returns trigger language plpgsql set search_path='' as
   $$begin raise exception 'Append-only record; write a linked correction instead'; end$$;`);
 await db.exec(file);await db.exec(file);
 assert.equal((await q("select within_minutes w from clock_expected_jobs where job='tick'"))[0].w,35);
 await db.exec('set role service_role');
 const fit=async back=>(await q(`insert into one_method_fits(policy_version,through,learned,state)
  values('one-method-v1',(now() at time zone 'UTC')::date-$1::int,40,'{"w":[0]}') returning fit_id`,[back]))[0].fit_id;
 const good=await fit(2),early=await fit(0);
 await assert.rejects(fit(2),/duplicate key/,'one fit a date');
 const insert=(o={})=>{const v={city:'london',days:1,fit:good,p:0.84,ask:0.78,shares:6.1,cost:4.84,lock:'5 minutes',tier:'strong',...o};
  return q(`insert into one_method_picks(policy_version,target_date,city_key,market_id,band_id,side,tier,token_id,checkpoint_id,
   call_decided_at,fit_id,win_chance,market_prob,model_prob,best_ask,shares,cost,fee,snapshot_id)
   values('one-method-v1',(now() at time zone 'UTC')::date+$1::int,$2,'m','b','NO',$9,'no','c',now()-$3::interval,$4,$5,0.2,0.2,$6,$7,$8,0.05,'s')
   returning pick_id`,[v.days,v.city,v.lock,v.fit,v.p,v.ask,v.shares,v.cost,v.tier]);};
 for(const [bad,why] of [[{cost:5.01,shares:6.5},'$5'],[{shares:5,cost:4.6,p:0.99},'90c after fees'],[{shares:10,cost:4.9},'50c after fees'],
  [{p:0.79},'the chance beats the cost']]) await assert.rejects(insert(bad),/check constraint/,why);
 await assert.rejects(insert({fit:early}),/fit has seen this date/);
 await assert.rejects(insert({lock:'3 hours'}),/did not lock this hour/);
 await assert.rejects(insert({days:-1}),/not open now/);await assert.rejects(insert({days:3}),/not open now/);
 const id=(await insert())[0].pick_id;
 await assert.rejects(insert(),/duplicate key/,'one pick a city');
 await assert.rejects(insert({city:'z',tier:'maybe'}),/check constraint/);
 for(const city of ['a','b','c','d','e']) await insert({city,tier:'extra'});
 await assert.rejects(insert({city:'f',tier:'extra'}),/five extras/,'extras leave room for strong picks');
 for(const city of ['g','h','i','j']) await insert({city});
 await assert.rejects(insert({city:'k'}),/already has ten/);
 const settle=(token,payout,pnl)=>q(`insert into one_method_settlements(pick_id,winning_token,payout_per_share,pnl)
   values($1,$2,$3,$4)`,[id,token,payout,pnl]);
 await assert.rejects(settle('yes',1,1.26),/does not follow the winning token/);
 await assert.rejects(settle('no',1,2),/shares x payout - cost/);
 await settle('no',1,1.26);
 const got=(await q("select state,pnl from v_one_method_book where city_key='london'"))[0];
 assert.deepEqual([got.state,Number(got.pnl)],['won',1.26]);
 await db.exec('reset role');
 for(const t of ['one_method_fits','one_method_picks','one_method_settlements']){
  await assert.rejects(q(`delete from ${t}`),/Append-only/);await assert.rejects(q(`truncate ${t} cascade`),/Append-only/);
  await db.exec('set role anon');await assert.rejects(q(`select 1 from ${t}`),/permission denied/);await db.exec('reset role');}
 await db.exec('set role anon');await assert.rejects(q('select 1 from v_one_method_book'),/permission denied/);
 console.log('PASS: one-method');
})().catch(e=>{console.error(e);process.exit(1);});
