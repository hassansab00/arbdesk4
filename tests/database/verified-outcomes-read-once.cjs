// The calibration refresh reads the verified outcomes in one pass
// (20270104100000): the same rows as the view, and the same corrections.
const {PGlite}=require('@electric-sql/pglite');
const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path');
const root=path.join(__dirname,'../..'),read=p=>fs.readFileSync(path.join(root,p),'utf8');
(async()=>{
 const db=new PGlite();const q=async(sql,args=[])=>(await db.query(sql,args)).rows;
 const cut=(file,from,to)=>{const s=read(file),a=s.indexOf(from);assert.ok(a>=0,from);const b=s.indexOf(to,a);assert.ok(b>a,to);return s.slice(a,b);};
 await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
 create table cities(city_key text primary key,status text);
 create table derived_forecast_skill(city_key text,mae_c numeric,n_days int,evidence_scope text,computed_at timestamptz);
 create table markets(market_id uuid primary key,city_key text,resolution_date date);
 create table bands(band_id uuid primary key,market_id uuid,condition_id text,token_yes text,token_no text);
 create index idx_bands_token on bands using hash(token_yes);
 create table resolution_verdicts(proof_id text,condition_id text,token_yes text,token_no text,winning_token text,captured_at timestamptz,primary key(condition_id,token_yes,token_no,captured_at));
 create table resolution_verdict_tallies(band_id uuid,settled_yes boolean,captured_ats timestamptz[],primary key(band_id,settled_yes));
 create table fact_band_outcome(band_id uuid primary key,city_key text,for_date date,band_lo numeric,band_hi numeric,open_low boolean,open_high boolean,
  model_prob numeric,sigma_c numeric,confidence text,regime_label text,forecast_max_c numeric,market_price numeric,edge_net_pp numeric,volume_usd numeric,
  depth_5c numeric,priced_at timestamptz,observed_max_c numeric,settled_yes boolean,captured_at timestamptz,obs_source text);
 create table fact_band_outcome_exclusions(band_id uuid primary key);
 create table fact_band_outcome_venue_rebuilt(band_id uuid primary key,settled_yes boolean);`);
 // The live definitions, from the files that install them.
 const shrink=read('sql/ad4_shrink_without_removing.sql');
 for(const v of ['v_venue_band_resolution','v_venue_market_resolution']){
  const a=shrink.indexOf('create or replace view public.'+v);assert.ok(a>=0,v);await db.exec(shrink.slice(a,shrink.indexOf('$view$',a)));
 }
 const coherent=read('supabase/migrations/20260922120000_a_ladder_cannot_resolve_to_nothing.sql'),at=coherent.indexOf('create or replace view public.v_band_outcome_coherence');
 await db.exec(coherent.slice(at,coherent.indexOf('comment on view public.v_band_outcome_coherence',at)));
 const early='supabase/migrations/20260924010000_quarantine_the_early_record.sql';
 await db.exec(cut(early,'create or replace view public.v_fact_band_outcome_clean','comment on view'));
 await db.exec(cut(early,'create or replace view public.v_verified_fact_band_outcome','create or replace view public.v_signal_outcome'));

 // Three cities by 70 days, three bands a day. Some days are disputed,
 // partial, missing, two-winner, mismatched, excluded or early.
 const start=Date.now()-75*864e5;let n=0;
 const id=(k,i)=>`${k}0000000-0000-4000-8000-${String(i).padStart(12,'0')}`;
 for(const [c,city] of ['wide','narrow','honest'].entries())for(let d=0;d<70;d++){
  const m=id('a',c*1000+d),day=new Date(start+d*864e5).toISOString().slice(0,10);
  await q('insert into markets values($1,$2,$3)',[m,city,day]);
  for(let j=0;j<3;j++){
   const b=id('b',++n),win=j===d%3,cond='c'+n,yes='y'+n,no='n'+n;
   await q('insert into bands values($1,$2,$3,$4,$5)',[b,m,cond,yes,no]);
   const z=[2.2,.5,1][c]*Math.sin(d*2.399+c)*1.41;
   await q(`insert into fact_band_outcome(band_id,city_key,for_date,sigma_c,forecast_max_c,observed_max_c,settled_yes,captured_at) values($1,$2,$3,$4,10,$5,$6,$7)`,
    [b,city,day,d===7?0:1.5,10+1.5*z,d===9&&j<2?true:win,d===11?'2026-09-01':day+'T20:00:00Z']);
   if(d===11&&j<2)await q('insert into fact_band_outcome_venue_rebuilt values($1,$2)',[b,win]);
   if(d===13&&j===0)await q('insert into fact_band_outcome_exclusions values($1)',[b]);
   if(d===3||(d===5&&j===1))continue;                       // no verdict; a partial market
   const yesWins=d===15?!win:win;                            // the venue disagrees
   if(d%2)await q('insert into resolution_verdict_tallies values($1,$2,$3)',[b,yesWins,[day+'T22:00:00Z',day+'T23:00:00Z']]);
   else await q(`insert into resolution_verdicts values($1,$2,$3,$4,$5,$6)`,['p'+n,cond,yes,no,yesWins?yes:no,day+'T22:00:00Z']);
   if(d===17&&j===2)await q('insert into resolution_verdict_tallies values($1,$2,$3)',[b,!yesWins,[day+'T23:30:00Z']]); // disputed
  }
 }
 await db.exec('analyze');
 // The refresh as sql/ installs it, reading the view.
 const old0=Date.now();await db.exec(read('sql/ad4_45_calibration_feedback.sql'));const oldMs=Date.now()-old0;
 const stored=()=>q('select city_key,n_days,z_sd,z_mean,sigma_multiplier,applied,evidence_scope,reason from derived_calibration_adjustment order by city_key');
 const before=await stored();
 assert.equal(before.length,3);assert.ok(before.some(r=>r.applied)&&before.some(r=>!r.applied),'one city is corrected and one is not');
 const def=async()=>(await q(`select pg_get_functiondef('public.refresh_calibration_adjustment(integer,integer,numeric,numeric)'::regprocedure) d`))[0].d;
 const old=await def();

 const migration=read('supabase/migrations/20270104100000_verified_outcomes_are_read_once.sql');
 assert.equal(read('sql/ad4_verified_outcomes_read_once.sql'),migration,'the sql/ copy is the migration');
 await db.exec(migration);const now=await def();
 await db.exec(migration);assert.equal(await def(),now,'a second run changes nothing');
 assert.equal(now.replace('from public.verified_band_outcome_rows() b','from v_verified_fact_band_outcome b'),old,'only the FROM changed');

 const count=(await q('select count(*)::int n from v_verified_fact_band_outcome'))[0].n,all=(await q('select count(*)::int n from fact_band_outcome'))[0].n;
 assert.ok(count>0&&count<all);
 for(const [a,b] of [['v_verified_fact_band_outcome','verified_band_outcome_rows()'],['verified_band_outcome_rows()','v_verified_fact_band_outcome']])
  assert.equal((await q(`select count(*)::int n from(select * from ${a} except all select * from ${b})x`))[0].n,0,`${a} minus ${b}`);

 await db.exec('delete from derived_calibration_adjustment;set role service_role');
 const t0=Date.now();const answer=(await q('select public.refresh_calibration_adjustment() r'))[0].r;const newMs=Date.now()-t0;
 await db.exec('begin');await q('select public.refresh_calibration_adjustment()');await q('select public.refresh_calibration_adjustment()');await db.exec('commit;reset role');
 assert.equal(answer.ok,true);assert.deepEqual(await stored(),before,'the same corrections');
 for(const role of ['anon','authenticated']){
  await db.exec('set role '+role);await assert.rejects(()=>q('select * from public.verified_band_outcome_rows()'),/permission denied/);await db.exec('reset role');
 }
 // A refresh that does not read the view once is left alone, loudly.
 await db.exec(`create or replace function public.refresh_calibration_adjustment(p_min_days int default 30,p_lookback int default 365,p_floor numeric default .75,p_ceiling numeric default 2.5) returns jsonb language sql as 'select ''{}''::jsonb'`);
 await assert.rejects(()=>db.exec(migration),/exactly once/);
 await db.close();console.log(`PASS verified outcomes read once: ${count} of ${all} rows equal both ways, same corrections; ${oldMs} ms before, ${newMs} ms after`);
})().catch(e=>{console.error(e);process.exit(1)});
