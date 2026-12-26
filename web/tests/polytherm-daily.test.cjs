const {test}=require('node:test'),assert=require('node:assert/strict');
const auth=require('../.route-test/lib/operatorAuth.js');
const route=require('../.route-test/app/api/polytherm-daily/route.js');
const lib=require('../.route-test/lib/polythermDaily.js');
const ladder=[{band_id:'a',bucket:'10°C'},{band_id:'b',bucket:'11°C'}];
const call=(city,date,extra={})=>({forecast_id:`${city}-${date}`,city_key:city,target_date:date,station:'XXXX',model:'fitted-weather',pick_band_id:'a',
 pick_prob:'0.41',raw08_band_id:'b',frozen_at:`${date}T09:00:00Z`,block_reason:null,ladder,policy_version:lib.PTW_POLICY,...extra});
const score=(city,date,hit,ad4,market)=>({forecast_id:`${city}-${date}`,city_key:city,target_date:date,winner_band_id:hit?'a':'b',hit,ad4_hit:ad4,market_hit:market,market_complete:market!==null,policy_version:lib.PTW_POLICY});
const tables=()=>({ptw_forecasts:[call('tokyo','2026-12-24'),call('busan','2026-12-24'),call('tokyo','2026-12-25'),
  call('busan','2026-12-25',{model:'missing',pick_band_id:null,pick_prob:null,ladder:null,block_reason:'zero valid weather families'})],
 ptw_scores:[score('tokyo','2026-12-24',true,false,null),score('busan','2026-12-24',false,true,true)],
 cities:['tokyo','busan'].map(city_key=>({city_key,timezone:'Asia/Tokyo',status:'active'}))});
function fake(t,{fail}={}){
 const seen=[];
 return {seen,client:{from(table){const q={table,f:[]};seen.push(q);let rows=t[table],n=Infinity;
  const c={select(){return c;},eq(k,v){q.f.push(['eq',k,v]);rows=rows.filter(r=>r[k]===v);return c;},gte(k,v){q.f.push(['gte',k,v]);rows=rows.filter(r=>r[k]>=v);return c;},
   order(k,o){rows=[...rows].sort((a,b)=>String(a[k]).localeCompare(String(b[k]))*(o?.ascending===false?-1:1));return c;},limit(v){n=v;return c;},
   insert(){throw Error('write');},update(){throw Error('write');},upsert(){throw Error('write');},delete(){throw Error('write');},
   then(ok,no){return Promise.resolve(fail===table?{data:null,error:{message:'boom'}}:{data:rows.slice(0,n),error:null}).then(ok,no);}};
  return c;}}};
}
async function get(f,url='/api/polytherm-daily'){const prior=auth.serviceClient;auth.serviceClient=()=>f.client;
 try{const r=await route.GET(new Request('https://desk.example'+url));return {status:r.status,body:await r.json(),cache:r.headers.get('cache-control')};}finally{auth.serviceClient=prior;}}

test('the newest date is shown, and a city with no call says why and is never a miss',async()=>{
 const f=fake(tables()),r=await get(f);
 assert.equal(r.status,200);assert.equal(r.cache,'private, no-store, max-age=0');assert.equal(r.body.date,'2026-12-25');
 assert.deepEqual(r.body.rows.map(x=>[x.city,x.result,x.pick,x.reason]),[['tokyo','pending','10°C',null],['busan','no call',null,'zero valid weather families']]);
 assert.deepEqual(r.body.days.map(d=>[d.date,d.cities,d.made,d.scored,d.hits]),[['2026-12-25',2,1,0,0],['2026-12-24',2,2,2,1]]);
 assert.deepEqual(r.body.total,{made:3,scored:2,hits:1,ad4Scored:2,ad4Hits:1,ptwOnAd4:1,marketScored:1,marketHits:1,ptwOnMarket:0});
 assert.ok(f.seen.filter(q=>q.table!=='cities').every(q=>q.f.some(([,k,v])=>k==='policy_version'&&v==='ad4-ptw-d1eve-v1')));
});
test('a chosen date shows its own winners, even one older than the table of dates',async()=>{
 const r=await get(fake(tables()),'/api/polytherm-daily?date=2026-12-24');
 assert.deepEqual(r.body.rows.map(x=>[x.city,x.result,x.winner,x.ad4Hit,x.marketHit]),[['busan','miss','11°C',true,true],['tokyo','hit','10°C',false,null]]);
 const t=tables();t.ptw_forecasts.push(call('tokyo','2026-11-20'));t.ptw_scores.push(score('tokyo','2026-11-20',true,true,true));
 const older=await get(fake(t),'/api/polytherm-daily?date=2026-11-20');
 assert.equal(older.body.rows[0].result,'hit');assert.equal(older.body.total.scored,2,'the older date stays out of the 14-day total');
});
test('a bad date, a failed read and a full page are refused, and no calls is said plainly',async()=>{
 assert.equal((await get(fake(tables()),'/api/polytherm-daily?date=soon')).status,400);
 assert.equal((await get(fake(tables(),{fail:'ptw_scores'}))).status,503);
 const t=tables();t.ptw_scores=Array.from({length:1000},(_,i)=>({...score('tokyo','2026-12-24',true,null,null),forecast_id:'s'+i}));
 assert.equal((await get(fake(t))).status,503);
 assert.equal((await get(fake({ptw_forecasts:[],ptw_scores:[],cities:[]}))).body.date,null);
});
test('with sign-in required and no session nothing is read',async()=>{
 const f=fake(tables());process.env.OPERATOR_SIGN_IN='required';
 try{assert.equal((await get(f)).status,401);assert.equal(f.seen.length,0);}finally{delete process.env.OPERATOR_SIGN_IN;}
});
test('a city whose window passed with nothing saved is a no call, and one not due yet is not',()=>{
 const cities=[{city_key:'tokyo',timezone:'Asia/Tokyo'},{city_key:'london',timezone:'Europe/London'},{city_key:'paris',timezone:'Europe/Paris'}];
 const input={date:'2026-12-27',forecasts:[call('tokyo','2026-12-27')],made:[{target_date:'2026-12-27',model:'fitted-weather',city_key:'tokyo'}],scores:[],cities};
 // Paris's window closed at 18:15 UTC and London's at 19:15 UTC
 const v=lib.projectPtwDaily({...input,capturedAt:'2026-12-26T18:20:00Z'});
 assert.deepEqual(v.rows.map(r=>[r.city,r.result]),[['tokyo','pending'],['paris','no call'],['london','not due']]);
 assert.deepEqual([v.days[0].made,v.days[0].cities],[1,2]);
 assert.equal(lib.projectPtwDaily({...input,capturedAt:'2026-12-26T19:16:00Z'}).days[0].cities,3);
});
