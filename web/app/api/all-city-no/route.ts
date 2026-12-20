import {NextResponse} from 'next/server';
import * as auth from '../../../lib/operatorAuth';
import {projectAllCityNo,ACN_STRATEGY} from '../../../lib/allCityNo';
export const runtime='nodejs';
export const dynamic='force-dynamic';
export const maxDuration=30;
const headers={'Cache-Control':'private, no-store, max-age=0',Vary:'Cookie, Authorization'};
const ROWS=366;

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
  const book=await client.from('v_all_city_no_book').select('decision_id,target_date,status,reason,evidence_complete,city_key,bucket,shares,all_in,p_no,edge,entered_at,cash_before,decided_at,state,payout,pnl,verified_at,detail')
   .eq('strategy_id',ACN_STRATEGY).order('target_date',{ascending:false}).limit(ROWS);
  if(book.error)return NextResponse.json({error:'All-City NO could not be read. Nothing was substituted.'},{status:503,headers});
  return NextResponse.json({...projectAllCityNo((book.data??[]) as never[],new Date().toISOString()),truncated:(book.data??[]).length>=ROWS},{headers});
 }catch{
  return NextResponse.json({error:'All-City NO could not be read. Nothing was substituted.'},{status:503,headers});
 }
}
