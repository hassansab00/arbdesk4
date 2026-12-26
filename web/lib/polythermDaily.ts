import {cityInstant} from './time';
// The PolyTherm fitted-weather model ArbDesk4 runs itself (ad4-ptw-d1eve-v1): one call a city at 18:00 local the
// evening before, scored against the venue's winner. ArbDesk4's own call and the market favourite are counted on
// the same city-days only. Nothing is recomputed: a missing score stays missing.
export const PTW_POLICY='ad4-ptw-d1eve-v1';
export const DAYS_SHOWN=14;
export const WINDOW_MIN=75; // ptw_forecast_on_time refuses a call written later than this after 18:00 city time
export type PtwCity={city_key:string;timezone:string|null};
export type PtwForecast={forecast_id:string;city_key:string;target_date:string;station:string|null;model:string;pick_band_id:string|null;
 pick_prob:number|string|null;raw08_band_id:string|null;frozen_at:string;block_reason:string|null;ladder:Array<{band_id:string;bucket:string}>|null};
export type PtwMade={target_date:string;model:string;city_key:string};
export type PtwScore={forecast_id:string;target_date:string;city_key:string;winner_band_id:string;hit:boolean;ad4_hit:boolean|null;market_hit:boolean|null;market_complete:boolean|null};
export type PtwRow={city:string;station:string|null;pick:string|null;prob:number|null;raw:string|null;winner:string|null;
 result:'hit'|'miss'|'pending'|'no call'|'not due';ad4Hit:boolean|null;marketHit:boolean|null;frozenAt:string|null;reason:string|null};
export type PtwDay={date:string;cities:number;made:number;scored:number;hits:number;ad4Scored:number;ad4Hits:number;ptwOnAd4:number;marketScored:number;marketHits:number;ptwOnMarket:number};
export type PtwDaily={date:string|null;rows:PtwRow[];days:PtwDay[];total:Omit<PtwDay,'date'|'cities'>;capturedAt:string};

export function askedDate(params:URLSearchParams):string|null|{error:string}{
 const v=params.get('date');
 if(!v)return null;
 return /^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T00:00:00Z'))?v:{error:'date must be YYYY-MM-DD.'};
}
const tally=(scores:PtwScore[])=>{
 const ad4=scores.filter(s=>s.ad4_hit!==null),market=scores.filter(s=>s.market_complete&&s.market_hit!==null);
 return {scored:scores.length,hits:scores.filter(s=>s.hit).length,ad4Scored:ad4.length,ad4Hits:ad4.filter(s=>s.ad4_hit).length,ptwOnAd4:ad4.filter(s=>s.hit).length,
  marketScored:market.length,marketHits:market.filter(s=>s.market_hit).length,ptwOnMarket:market.filter(s=>s.hit).length};
};
/** Active cities with no saved row for the date: missed once the window has closed, otherwise not due yet. */
export function unsaved(date:string,cities:PtwCity[],saved:Set<string>,now:Date):Array<{city:string;missed:boolean}>{
 const eve=new Date(Date.parse(date+'T00:00:00Z')-86400000).toISOString().slice(0,10);
 return cities.filter(c=>!saved.has(c.city_key)).map(c=>{const at=c.timezone?cityInstant(eve,18,c.timezone):null;
  return {city:c.city_key,missed:!at||now.getTime()>at.getTime()+WINDOW_MIN*60000};});
}
export function projectPtwDaily(input:{date:string|null;forecasts:PtwForecast[];made:PtwMade[];scores:PtwScore[];cities:PtwCity[];capturedAt:string}):PtwDaily{
 const scoreOf=new Map(input.scores.map(s=>[s.forecast_id,s]));
 const rows=input.forecasts.map((f):PtwRow=>{
  const s=scoreOf.get(f.forecast_id),label=(id:string|null|undefined)=>(f.ladder??[]).find(b=>b.band_id===id)?.bucket??null;
  const p=f.pick_prob===null?null:Number(f.pick_prob);
  return {city:f.city_key,station:f.station,pick:label(f.pick_band_id),prob:p!==null&&Number.isFinite(p)?p:null,raw:label(f.raw08_band_id),
   winner:s?label(s.winner_band_id):null,result:f.model==='missing'?'no call':!s?'pending':s.hit?'hit':'miss',
   ad4Hit:s?.ad4_hit??null,marketHit:s?.market_complete?s.market_hit:null,frozenAt:f.frozen_at,reason:f.block_reason};
 });
 const now=new Date(input.capturedAt),last=(x:PtwRow)=>x.result==='not due'?2:x.result==='no call'?1:0;
 if(input.date)for(const u of unsaved(input.date,input.cities,new Set(input.forecasts.map(f=>f.city_key)),now))
  rows.push({city:u.city,station:null,pick:null,prob:null,raw:null,winner:null,result:u.missed?'no call':'not due',ad4Hit:null,marketHit:null,
   frozenAt:null,reason:u.missed?'nothing was saved in this city\'s evening window':'due at 18:00 city time the evening before'});
 rows.sort((a,b)=>last(a)-last(b)||a.city.localeCompare(b.city));
 const dates=[...new Set(input.made.map(m=>m.target_date))].sort().reverse();
 const days=dates.map((date):PtwDay=>{const on=input.made.filter(m=>m.target_date===date);
  const missed=unsaved(date,input.cities,new Set(on.map(m=>m.city_key)),now).filter(u=>u.missed).length;
  return {date,cities:on.length+missed,made:on.filter(m=>m.model!=='missing').length,...tally(input.scores.filter(s=>s.target_date===date))};});
 return {date:input.date,rows,days,total:{made:days.reduce((n,d)=>n+d.made,0),...tally(input.scores.filter(s=>dates.includes(s.target_date)))},capturedAt:input.capturedAt};
}
