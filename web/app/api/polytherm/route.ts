import {NextResponse} from 'next/server';
import {privateOperatorOwner,serviceClient,signInRequired} from '../../../lib/operatorAuth';
import {readPolytherm} from '../../../lib/polythermArchive';
export const runtime='nodejs';
export const dynamic='force-dynamic';
export const maxDuration=30;
const headers={'Cache-Control':'private, no-store, max-age=0',Vary:'Cookie, Authorization'};
export async function GET(request:Request){
 // Follows the platform's sign-in switch (Hassan, 20 Dec: "no gating accross the platform"): open with
 // sign-in off, an owner session or the strict private operator with OPERATOR_SIGN_IN=required.
 let owner:string|null=null;
 try{
  const cookie=request.headers.get('cookie')?.split(';').map(x=>x.trim()).find(x=>x.startsWith('ad4-original-side-owner='))?.slice('ad4-original-side-owner='.length);
  if(cookie&&/^[a-f0-9]{64}$/.test(cookie)){
   const client=serviceClient();if(client){const {data,error}=await client.rpc('verify_original_side_session',{p_token:cookie});if(!error&&typeof data==='string')owner=data;}
  }
  if(!owner)owner=await privateOperatorOwner(request);
 }catch{owner=null;}
 if(signInRequired()&&!owner)return NextResponse.json({error:'Private owner session required for PolyTherm forecasts.'},{status:401,headers});
 try{return NextResponse.json(await readPolytherm(new URL(request.url).searchParams,process.env.AD4_PRIVATE_ARCHIVE_READ_TOKEN||''),{headers});}
 catch(error){const message=error instanceof Error?error.message:'';
  return NextResponse.json({error:message.startsWith('PolyTherm ')?message:'PolyTherm snapshot could not be verified. No substitute forecast was used.'},{status:503,headers});}
}
