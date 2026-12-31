import {NextResponse} from 'next/server';
import * as auth from '../../../lib/operatorAuth';
import {projectFreezeLedger,window,policyParam,extraSide,NIGHT_POLICY,nightView,REPLACEMENT_POLICY,replacementView,ONE_METHOD_POLICY,oneMethodView,type FlOneRow,type FlNightRow,type FlReplacementRow,type FlDecision,type FlResolution} from '../../../lib/freezeLedger';
import {check,readAgain} from '../../../lib/readAgain';
export const runtime='nodejs';
export const dynamic='force-dynamic';
export const maxDuration=30;
const headers={'Cache-Control':'private, no-store, max-age=0',Vary:'Cookie, Authorization'};

// FreezeLedger follows the platform's sign-in switch (Hassan, 20 Dec: "Im the only one using ... So no gating
// accross the platform"). With sign-in off it is read like every other page; with OPERATOR_SIGN_IN=required it
// needs an owner session or the strict private operator. Read-only: this route writes nothing.
async function owner(request:Request):Promise<string|null>{
 try{
  const cookie=request.headers.get('cookie')?.split(';').map(x=>x.trim()).find(x=>x.startsWith('ad4-original-side-owner='))?.slice('ad4-original-side-owner='.length);
  if(cookie&&/^[a-f0-9]{64}$/.test(cookie)){
   const client=auth.serviceClient();
   if(client){const {data,error}=await client.rpc('verify_original_side_session',{p_token:cookie});if(!error&&typeof data==='string')return data;}
  }
  return await auth.privateOperatorOwner(request);
 }catch{return null;}
}

// PostgREST returns at most 1,000 rows without saying it cut the answer, so the decisions (up to 60 trade dates
// x every city) are read in pages until a short page; the book is at most 3 entries a day (180 in 60 days).
const PAGE=1000,MAX_PAGES=10,BOOK_ROWS=500;
type Page={data:unknown[]|null;error:unknown};
async function everyRow(page:(from:number,to:number)=>PromiseLike<Page>):Promise<{rows:unknown[];error:unknown;truncated:boolean}>{
 const rows:unknown[]=[];
 for(let i=0;i<MAX_PAGES;i++){
  const {data,error}=await page(i*PAGE,i*PAGE+PAGE-1);
  if(error)return {rows,error,truncated:false};
  rows.push(...(data??[]));
  if((data??[]).length<PAGE)return {rows,error:null,truncated:false};
 }
 return {rows,error:null,truncated:true};
}

export async function GET(request:Request){
 if(auth.signInRequired()&&!await owner(request))return NextResponse.json({error:'Private owner session required for FreezeLedger.'},{status:401,headers});
 const params=new URL(request.url).searchParams;
 const span=window(params,new Date());
 if('error' in span)return NextResponse.json({error:span.error},{status:400,headers});
 const FREEZE_LEDGER_POLICY=policyParam(params);
 if(typeof FREEZE_LEDGER_POLICY!=='string')return NextResponse.json({error:FREEZE_LEDGER_POLICY.error},{status:400,headers});
 const client=auth.serviceClient();
 if(!client)return NextResponse.json({error:'FreezeLedger reader is not configured.'},{status:503,headers});
 try{return await readAgain('/api/freeze-ledger',async()=>{
  const [decisions,book,balances,reports,accuracy,night,replaced,one,fit]=await Promise.all([
   everyRow((from,to)=>client.from('freeze_ledger_decisions').select('decision_id,city_key,target_date,station,freeze_at,decided_at,status,reason,model,bucket,side,edge,edge_yes,edge_no,calibration_version,calibration_promoted,observation_note,selection,calibration,quotes,band_id,batch:detail->>decided_at,bar:detail->market_bar')
    .eq('policy_version',FREEZE_LEDGER_POLICY).gte('target_date',span.from).lte('target_date',span.to)
    .order('target_date',{ascending:false}).order('city_key').order('decision_id').range(from,to)),
   client.from('v_freeze_ledger_book').select('*').eq('policy_version',FREEZE_LEDGER_POLICY).gte('target_date',span.from).lte('target_date',span.to)
    .order('target_date',{ascending:false}).order('entry_id').limit(BOOK_ROWS),
   client.from('v_freeze_ledger_balance').select('*').eq('policy_version',FREEZE_LEDGER_POLICY),
   client.from('freeze_ledger_reports').select('kind,report_date,trade_date,built_at,payload_sha256').eq('policy_version',FREEZE_LEDGER_POLICY).order('report_date',{ascending:false}).limit(20),
   client.from('v_ptw_accuracy').select('*'),
   client.from('v_freeze_ledger_night_book').select('pick_id,target_date,city_key,station,bucket,side,model_prob,market_prob,best_ask,shares,cost,picked_at,state,pnl,settled_at,detail')
    .eq('policy_version',NIGHT_POLICY).gte('target_date',span.from).lte('target_date',span.to).order('target_date',{ascending:false}).limit(60),
   client.from('v_pick_replacement_book').select('pick_id,target_date,for_city,for_side,for_bucket,for_strategies,for_chance,city_key,station,bucket,side,win_chance,best_ask,shares,cost,picked_at,state,pnl')
    .eq('policy_version',REPLACEMENT_POLICY).gte('target_date',span.from).lte('target_date',span.to).order('target_date',{ascending:false}).limit(200),
   client.from('v_one_method_book').select('pick_id,target_date,city_key,station,bucket,side,tier,win_chance,market_prob,model_prob,best_ask,shares,cost,picked_at,state,pnl,detail')
    .eq('policy_version',ONE_METHOD_POLICY).gte('target_date',span.from).lte('target_date',span.to).order('target_date',{ascending:false}).limit(300),
   client.from('one_method_fits').select('through').eq('policy_version',ONE_METHOD_POLICY).order('through',{ascending:false}).limit(1),
  ]);
  check({decisions,book,balances,reports,accuracy});
  // the venue's verdict for the bands a secondary or tertiary pick could be on; entries settle from the book
  const wanted=[...new Set((decisions.rows as FlDecision[]).filter(d=>d.band_id&&extraSide(d)).map(d=>d.band_id as string))];
  const resolutions:FlResolution[]=[];
  for(let i=0;i<wanted.length;i+=100){
   const got=await client.from('v_venue_band_resolution').select('band_id,resolution_state,winning_token').in('band_id',wanted.slice(i,i+100));
   check({resolutions:got});
   resolutions.push(...(got.data??[]) as FlResolution[]);
  }
  const truncated=decisions.truncated||(book.data??[]).length>=BOOK_ROWS;
  return NextResponse.json({...projectFreezeLedger({from:span.from,to:span.to,decisions:decisions.rows as never[],book:book.data??[],
   balances:balances.data??[],reports:reports.data??[],accuracy:accuracy.data??[],capturedAt:new Date().toISOString(),policy:FREEZE_LEDGER_POLICY,resolutions}),
   night:night.error?null:nightView((night.data??[]) as FlNightRow[]),
   replacements:replaced.error?null:replacementView((replaced.data??[]) as FlReplacementRow[]),
   one:one.error||fit.error?null:oneMethodView((one.data??[]) as FlOneRow[],(fit.data?.[0] as {through:string}|undefined)?.through??null),truncated},{headers});
 });}catch{
  return NextResponse.json({error:'FreezeLedger could not be read. Nothing was substituted.'},{status:503,headers});
 }
}
