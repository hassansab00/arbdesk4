import {NextResponse} from 'next/server';
import * as auth from '../../../lib/operatorAuth';
import {projectAllCityNo,ACN_STRATEGY} from '../../../lib/allCityNo';
export const runtime='nodejs';
export const dynamic='force-dynamic';
export const maxDuration=30;
const headers={'Cache-Control':'private, no-store, max-age=0',Vary:'Cookie, Authorization'};
const ROWS=366,PAGE=1000,MAX_PAGES=20;
// PostgREST stops at 1,000 rows without saying so. The balance counts every entry and settlement ever made
// (Codex on #610), read in pages of the narrow columns until a short page; only the cards shown are capped.
type Page={data:unknown[]|null;error:unknown};
async function everyRow(page:(from:number,to:number)=>PromiseLike<Page>):Promise<{rows:unknown[];error:unknown;complete:boolean}>{
 const rows:unknown[]=[];
 for(let i=0;i<MAX_PAGES;i++){
  const {data,error}=await page(i*PAGE,i*PAGE+PAGE-1);
  if(error)return {rows,error,complete:false};
  rows.push(...(data??[]));
  if((data??[]).length<PAGE)return {rows,error:null,complete:true};
 }
 return {rows,error:null,complete:false};
}

// All-City NO follows the platform's sign-in switch, as FreezeLedger does. Read-only: this route writes nothing and
// has no order route; the ledger is written only by scripts/all_city_no_run.py with the service key.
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

export async function GET(request:Request){
 if(auth.signInRequired()&&!await owner(request))return NextResponse.json({error:'Private owner session required for All-City NO.'},{status:401,headers});
 const client=auth.serviceClient();
 if(!client)return NextResponse.json({error:'All-City NO reader is not configured.'},{status:503,headers});
 try{
  const [book,whole,cards,picks]=await Promise.all([
   client.from('v_all_city_no_book').select('decision_id,target_date,status,reason,evidence_complete,city_key,bucket,shares,all_in,p_no,edge,entered_at,cash_before,decided_at,state,payout,pnl,verified_at,detail')
    .eq('strategy_id',ACN_STRATEGY).order('target_date',{ascending:false}).limit(ROWS),
   everyRow((from,to)=>client.from('v_all_city_no_book').select('decision_id,target_date,status,all_in,state,pnl,decided_at,city_zone:detail->entry->>zone')
    .eq('strategy_id',ACN_STRATEGY).order('target_date',{ascending:false}).range(from,to)),
   // the 08:00 Beirut cards (docs/ALL_CITY_NO.md): which dates have one, when, and its digest
   client.from('all_city_no_cards').select('report_date,written_at,payload_sha256')
    .eq('strategy_id',ACN_STRATEGY).order('report_date',{ascending:false}).limit(ROWS),
   // the main, secondary and tertiary picks, recorded as cities qualify: three a date at most
   everyRow((from,to)=>client.from('v_all_city_no_picks').select('target_date,rank,city_key,bucket,shares,all_in,p_no,edge,quote_pair_at,recorded_at,detail,state,pnl,pick_id')
    .eq('strategy_id',ACN_STRATEGY).order('pick_id').range(from,to)),
  ]);
  if(book.error||whole.error||cards.error||picks.error)return NextResponse.json({error:'All-City NO could not be read. Nothing was substituted.'},{status:503,headers});
  if(!whole.complete||!picks.complete)return NextResponse.json({error:'All-City NO ledger is longer than this reader pages through; its balance would be incomplete, so none is shown.'},{status:503,headers});
  return NextResponse.json({...projectAllCityNo((book.data??[]) as never[],new Date().toISOString(),whole.rows as never[],(cards.data??[]) as never[],picks.rows as never[]),truncated:(book.data??[]).length>=ROWS},{headers});
 }catch{
  return NextResponse.json({error:'All-City NO could not be read. Nothing was substituted.'},{status:503,headers});
 }
}
