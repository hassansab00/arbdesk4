// WHERE AN OPEN PICK IS HEADING (Hassan, 28 Dec). Read from the venue's live market, only to show on a card. It is an
// indication and never a result: a pick is won or lost only by the verified venue payout, and nothing here is saved,
// used as a fill, or read by any model.
export type HeadingPick={city:string;date:string;side:'YES'|'NO';bucket:string};
export type HeadingWord='winning'|'leaning-win'|'close'|'leaning-loss'|'losing'|'unclear';
export type Heading={word:HeadingWord;chance:number|null};
export type HeadingView={headings:Record<string,Heading>;readAt:string};
export const MAX_PICKS=40;
/** A wider gap between the best bid and ask than this says too little to call. */
export const MAX_SPREAD=0.1;
const MONTHS=['january','february','march','april','may','june','july','august','september','october','november','december'];

export const pickKey=(p:HeadingPick)=>[p.city,p.date,p.side,p.bucket].join('|');
export const eventSlug=(city:string,date:string)=>{const [y,m,d]=date.split('-').map(Number);
 return `highest-temperature-in-${city.replace(/_/g,'-')}-on-${MONTHS[m-1]}-${d}-${y}`;};

export function parsePicks(values:string[]):HeadingPick[]|{error:string}{
 if(!values.length||values.length>MAX_PICKS)return {error:`Ask for 1 to ${MAX_PICKS} picks.`};
 const out:HeadingPick[]=[];
 for(const v of values){
  const [city,date,side,bucket,...rest]=v.split('|');
  const day=/^\d{4}-\d{2}-\d{2}$/.test(date??'')?new Date(date+'T00:00:00Z'):null;
  if(rest.length||!/^[a-z_]{2,40}$/.test(city??'')||!day||Number.isNaN(day.getTime())||day.toISOString().slice(0,10)!==date
   ||(side!=='YES'&&side!=='NO')||!bucket||bucket.length>40)return {error:'A pick is city|date|YES or NO|temperature.'};
  out.push({city,date,side,bucket});
 }
 return out;
}

type Market={groupItemTitle?:unknown;bestBid?:unknown;bestAsk?:unknown;closed?:unknown;outcomes?:unknown;outcomePrices?:unknown};
export type VenueEvent={slug?:unknown;markets?:Market[]};
const price=(v:unknown,empty:number)=>{if(v===null||v===undefined)return empty;const n=Number(v);return n>=0&&n<=1?n:NaN;};

/** The market's chance that YES wins: the middle of the live bid and ask, or a closed market's own final price. */
export function yesChance(m:Market):number|null{
 if(m.closed===true)try{
  const names=JSON.parse(String(m.outcomes)),prices=JSON.parse(String(m.outcomePrices)),i=names.indexOf('Yes'),n=Number(prices[i]);
  return i>=0&&prices[i]!==''&&n>=0&&n<=1?n:null;
 }catch{return null;}
 if(m.bestBid==null&&m.bestAsk==null)return null;
 const bid=price(m.bestBid,0),ask=price(m.bestAsk,1);
 return ask>=bid&&ask-bid<=MAX_SPREAD+1e-9?(bid+ask)/2:null;
}

export function heading(chance:number|null):Heading{
 if(chance===null)return {word:'unclear',chance};
 return {chance,word:chance>=0.85?'winning':chance>=0.6?'leaning-win':chance>0.4?'close':chance>0.15?'leaning-loss':'losing'};
}

export function readHeadings(picks:HeadingPick[],events:VenueEvent[]):Record<string,Heading>{
 const bySlug=new Map(events.map(e=>[e.slug,e]));
 return Object.fromEntries(picks.map(p=>{
  const found=(bySlug.get(eventSlug(p.city,p.date))?.markets??[]).filter(m=>m.groupItemTitle===p.bucket);
  const yes=found.length===1?yesChance(found[0]):null;
  return [pickKey(p),heading(yes===null?null:p.side==='YES'?yes:1-yes)];
 }));
}
