import {NextResponse} from 'next/server';
import {eventSlug,parsePicks,readHeadings,type VenueEvent} from '../../../lib/pickHeading';
export const runtime='nodejs';
export const dynamic='force-dynamic';
export const maxDuration=20;
const headers={'Cache-Control':'private, no-store, max-age=0'};
const VENUE='https://gamma-api.polymarket.com/events',PER_CALL=20;

// Public market prices only, for the picks the page names: no database, no key, nothing written. A market that cannot
// be read is an error, so the cards say so instead of showing an old direction.
export async function GET(request:Request){
 const picks=parsePicks(new URL(request.url).searchParams.getAll('pick'));
 if('error' in picks)return NextResponse.json({error:picks.error},{status:400,headers});
 const slugs=[...new Set(picks.map(p=>eventSlug(p.city,p.date)))];
 try{
  const groups=[];for(let i=0;i<slugs.length;i+=PER_CALL)groups.push(slugs.slice(i,i+PER_CALL));
  const events=(await Promise.all(groups.map(async g=>{
   const q=new URLSearchParams(g.map(s=>['slug',s]));q.set('limit',String(PER_CALL));
   const r=await fetch(`${VENUE}?${q}`,{cache:'no-store',signal:AbortSignal.timeout(8000)});
   if(!r.ok)throw new Error(`venue answered ${r.status}`);
   const body=await r.json();if(!Array.isArray(body))throw new Error('venue answer is not a list');
   return body as VenueEvent[];
  }))).flat();
  return NextResponse.json({headings:readHeadings(picks,events),readAt:new Date().toISOString()},{headers});
 }catch(e){
  console.error(`/api/pick-heading: ${e instanceof Error?e.message:String(e)}`);
  return NextResponse.json({error:'The live market could not be read.'},{status:503,headers});
 }
}
