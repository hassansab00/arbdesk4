"use client";
import {useQuery} from '../lib/useQuery';
import {operatorFetch} from '../lib/operator';
import {fmtPct} from '../lib/format';
import {MAX_PICKS,pickKey,type HeadingPick,type HeadingView,type HeadingWord} from '../lib/pickHeading';

/** Read again every 2 minutes while the page is open and visible. */
export const HEADING_MS=120000;
const SHOW:Record<HeadingWord,{icon:string;text:string;tone:string}>={
 winning:{icon:'▲',text:'Heading for a win',tone:'text-good'},
 'leaning-win':{icon:'▲',text:'Leaning to a win',tone:'text-good'},
 close:{icon:'●',text:'Too close to call',tone:'text-warn'},
 'leaning-loss':{icon:'▼',text:'Leaning to a loss',tone:'text-bad'},
 losing:{icon:'▼',text:'Heading for a loss',tone:'text-bad'},
 unclear:{icon:'–',text:'No clear live price',tone:'text-muted'}};

// never 100% or 0%: only the official payout is certain
const odds=(c:number)=>c>0.99?'over 99%':c<0.01?'under 1%':fmtPct(c,0);

export type Headings={data:HeadingView|null;error:string|null};
/** One live read for every open pick on the page; settled picks show their official result instead. */
export function useHeadings(picks:HeadingPick[]):Headings{
 const keys=[...new Set(picks.map(pickKey))].sort().slice(0,MAX_PICKS),ask=keys.map(k=>'pick='+encodeURIComponent(k)).join('&');
 const q=useQuery<HeadingView>(async()=>{
  if(!ask)return {data:{headings:{},readAt:''},error:null};
  const response=await operatorFetch('/api/pick-heading?'+ask);const data=await response.json();
  return response.ok?{data,error:null}:{data:null,error:{message:data.error||'The live market could not be read.'}};
 },[ask],HEADING_MS);
 return {data:q.data,error:q.error};
}

export default function PickHeading({pick,open,live}:{pick:HeadingPick|null;open:boolean;live:Headings}){
 if(!open||!pick)return null;
 if(live.error)return <p className="mt-1 text-muted">Live direction not available right now</p>;
 const h=live.data?.headings[pickKey(pick)];
 if(!h||!live.data)return null;
 const s=SHOW[h.word],at=new Date(live.data.readAt).toLocaleTimeString('en-GB',{timeZone:'Asia/Beirut',hour:'2-digit',minute:'2-digit'});
 return <p className={`mt-1 font-medium ${s.tone}`} title="From the live market. The official result comes later.">
  <span aria-hidden="true">{s.icon}</span> {s.text}{h.chance===null?'':` · ${odds(h.chance)} chance now`} <span className="font-normal text-muted">· {at} Beirut, not official</span></p>;
}
