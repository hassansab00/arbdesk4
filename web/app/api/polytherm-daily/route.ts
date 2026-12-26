import {NextResponse} from 'next/server';
import * as auth from '../../../lib/operatorAuth';
import {askedDate,projectPtwDaily,PTW_POLICY,DAYS_SHOWN,type PtwForecast,type PtwMade,type PtwCity,type PtwScore} from '../../../lib/polythermDaily';
import {check,readAgain} from '../../../lib/readAgain';
export const runtime='nodejs';
export const dynamic='force-dynamic';
export const maxDuration=30;
const headers={'Cache-Control':'private, no-store, max-age=0',Vary:'Cookie, Authorization'};

// Follows the platform's sign-in switch like /api/freeze-ledger. The tables are service-role only, so the browser
// reads them here and never with the public key. Read-only: this route writes nothing.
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

// 14 days x 47 cities is 658 rows, under PostgREST's 1,000; a full page is refused, not shown as a total.
const ROWS=1000;
export async function GET(request:Request){
 if(auth.signInRequired()&&!await owner(request))return NextResponse.json({error:'Private owner session required for PolyTherm.'},{status:401,headers});
 const asked=askedDate(new URL(request.url).searchParams);
 if(asked&&typeof asked!=='string')return NextResponse.json({error:asked.error},{status:400,headers});
 const client=auth.serviceClient();
 if(!client)return NextResponse.json({error:'PolyTherm reader is not configured.'},{status:503,headers});
 try{return await readAgain('/api/polytherm-daily',async()=>{
  const latest=await client.from('ptw_forecasts').select('target_date').eq('policy_version',PTW_POLICY).order('target_date',{ascending:false}).limit(1);
  check({latest});
  const last=(latest.data??[])[0]?.target_date as string|undefined;
  const date=typeof asked==='string'?asked:last??null;
  if(!last||!date)return NextResponse.json(projectPtwDaily({date:null,forecasts:[],made:[],scores:[],cities:[],capturedAt:new Date().toISOString()}),{headers});
  const from=new Date(Date.parse(last+'T00:00:00Z')-(DAYS_SHOWN-1)*86400000).toISOString().slice(0,10);
  const [forecasts,made,scores,own,cities]=await Promise.all([
   client.from('ptw_forecasts').select('forecast_id,city_key,target_date,station,model,pick_band_id,pick_prob,raw08_band_id,frozen_at,block_reason,ladder')
    .eq('policy_version',PTW_POLICY).eq('target_date',date).order('city_key').limit(ROWS),
   client.from('ptw_forecasts').select('target_date,model,city_key').eq('policy_version',PTW_POLICY).gte('target_date',from).order('target_date',{ascending:false}).limit(ROWS),
   client.from('ptw_scores').select('forecast_id,target_date,city_key,winner_band_id,hit,ad4_hit,market_hit,market_complete').eq('policy_version',PTW_POLICY).gte('target_date',from).order('target_date',{ascending:false}).limit(ROWS),
   client.from('ptw_scores').select('forecast_id,target_date,city_key,winner_band_id,hit,ad4_hit,market_hit,market_complete').eq('policy_version',PTW_POLICY).eq('target_date',date).limit(ROWS),
   client.from('cities').select('city_key,timezone').eq('status','active').limit(ROWS),
  ]);
  check({forecasts,made,scores,own,cities});
  if([made,scores].some(r=>(r.data??[]).length>=ROWS))throw Error('row limit reached');
  const seen=new Set((scores.data??[]).map(s=>s.forecast_id));
  return NextResponse.json(projectPtwDaily({date,forecasts:(forecasts.data??[]) as PtwForecast[],made:(made.data??[]) as PtwMade[],cities:(cities.data??[]) as PtwCity[],
   scores:[...(scores.data??[]),...(own.data??[]).filter(s=>!seen.has(s.forecast_id))] as PtwScore[],capturedAt:new Date().toISOString()}),{headers});
 });}catch{
  return NextResponse.json({error:'PolyTherm could not be read. Nothing was substituted.'},{status:503,headers});
 }
}
