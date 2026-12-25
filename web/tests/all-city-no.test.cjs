const {test}=require('node:test'),assert=require('node:assert/strict');
const auth=require('../.route-test/lib/operatorAuth.js');
const route=require('../.route-test/app/api/all-city-no/route.js');
const lib=require('../.route-test/lib/allCityNo.js');
const site='https://desk.example',owner='f0000000-0000-0000-0000-000000000001',token='b'.repeat(64);
const request=(authorized=false)=>new Request(site+'/api/all-city-no',{headers:authorized?{cookie:'ad4-original-side-owner='+token}:{}});

const row=(date,extra={})=>({decision_id:`d-${date}`,target_date:date,status:'entered',reason:'first qualifier by quote-pair clock',
 evidence_complete:true,city_key:'istanbul',bucket:'14°C',shares:'11.14',all_in:'4.99663',p_no:'0.646503',edge:'0.197972',
 entered_at:`${date}T15:38:10Z`,cash_before:'30',decided_at:`${date}T03:36:00Z`,state:'open',payout:null,pnl:null,verified_at:null,
 detail:{calls:47,passing:16,missing_cities:[]},...extra});

// A read-only stand-in for the service client: records every table and filter, and refuses any write.
function fakeClient(rows,{fail}={}){
 const seen=[];
 const builder=(table)=>{const q={table,filters:[]};seen.push(q);
  const chain={select(){return chain;},eq(c,v){q.filters.push(['eq',c,v]);return chain;},order(){return chain;},
   limit(n){q.limit=n;return chain;},range(a,b){q.range=[a,b];return chain;},
   insert(){throw Error('write');},update(){throw Error('write');},upsert(){throw Error('write');},delete(){throw Error('write');},
   then(res,rej){const page=q.range?rows.slice(q.range[0],q.range[1]+1):q.limit?rows.slice(0,q.limit):rows;
    return Promise.resolve(fail?{data:null,error:{message:'boom'}}:{data:page,error:null}).then(res,rej);}};
  return chain;};
 return {seen,client:{from:builder,rpc:async(name,args)=>{seen.push({rpc:name});
  return name==='verify_original_side_session'&&args.p_token===token?{data:owner,error:null}:{data:null,error:{message:'no'}};}}};
}
async function withClient(fake,fn){const prior=auth.serviceClient;auth.serviceClient=()=>fake.client;try{return await fn();}finally{auth.serviceClient=prior;}}

test('with sign-in required, no owner session, no All-City NO; with it off, the ledger reads',async()=>{
 const fake=fakeClient([row('2026-12-19')]);
 await withClient(fake,async()=>{
  process.env.OPERATOR_SIGN_IN='required';
  try{const r=await route.GET(request());assert.equal(r.status,401);
   assert.equal(r.headers.get('cache-control'),'private, no-store, max-age=0');
   assert.equal((await route.GET(request(true))).status,200);}finally{delete process.env.OPERATOR_SIGN_IN;}
  assert.equal((await route.GET(request())).status,200);
 });
});

test('the route reads only the strategy\'s book view, writes nothing, and says when the read failed',async()=>{
 const fake=fakeClient([row('2026-12-19')]);
 const r=await withClient(fake,()=>route.GET(request()));
 assert.equal(r.status,200);
 const tables=fake.seen.filter(q=>q.table).map(q=>q.table);
 assert.deepEqual(tables,['v_all_city_no_book','v_all_city_no_book','all_city_no_cards','v_all_city_no_picks'],
  'the cards shown, the whole ledger for the balance, and which dates have an 08:00 card');
 assert.ok(fake.seen[2].filters.some(([op,c,v])=>op==='eq'&&c==='strategy_id'&&v==='ALL_CITY_NO_PRICE_FILTER_PAPER'));
 assert.ok(fake.seen[0].filters.some(([op,c,v])=>op==='eq'&&c==='strategy_id'&&v==='ALL_CITY_NO_PRICE_FILTER_PAPER'));
 const failed=await withClient(fakeClient([],{fail:true}),()=>route.GET(request()));
 assert.equal(failed.status,503);
 assert.match((await failed.json()).error,/Nothing was substituted/);
});

test('the projection: newest first, cash counts open entries at cost and only settled P&L',async()=>{
 const v=lib.projectAllCityNo([
  row('2026-12-19',{state:'won',payout:'11.14',pnl:'6.14337',verified_at:'2026-12-20T06:00:00Z'}),
  row('2026-12-20',{city_key:'tokyo',bucket:'10°C',shares:'10.15',all_in:'4.99886',state:'open'}),
  row('2026-12-21',{status:'no_entry',reason:'no qualifier: 30 priced, none at edge >= 0.06',city_key:null,bucket:null,shares:null,
   all_in:null,p_no:null,edge:null,entered_at:null,state:null,evidence_complete:false,detail:{calls:44,passing:0,missing_cities:['oslo_x','lima_y']}}),
 ],'2026-12-21T06:00:00Z');
 assert.deepEqual(v.days.map(d=>d.date),['2026-12-21','2026-12-20','2026-12-19']);
 assert.deepEqual(v.balance,{start:30,available:31.14451,openCost:4.99886,realized:6.14337,entries:2,won:1,lost:0,open:1});
 const ist=v.days[2];
 assert.equal(ist.profitIfWin,6.14337);
 assert.ok(Math.abs(ist.costPerShare-4.99663/11.14)<1e-12);
 const none=v.days[0];
 assert.equal(none.entered,false);assert.equal(none.shares,null);assert.equal(none.evidenceComplete,false);
 assert.deepEqual(none.missingCities,['oslo_x','lima_y']);
});

test('the balance counts every decision, not only the cards shown (Codex on #610)',async()=>{
 // 400 days: one open entry and 399 settled wins; the cards stop at 366, the balance does not
 const rows=[];
 for(let i=0;i<400;i++){const d=new Date(Date.UTC(2027,0,1)+i*86400000).toISOString().slice(0,10);
  rows.push(row(d,i===399?{}:{state:'won',payout:'11.14',pnl:'6.14337',verified_at:d+'T06:00:00Z'}));}
 rows.reverse();
 const r=await withClient(fakeClient(rows),()=>route.GET(request()));
 const v=await r.json();
 assert.equal(v.days.length,366);assert.equal(v.truncated,true);
 assert.equal(v.balance.entries,400);assert.equal(v.balance.won,399);assert.equal(v.balance.open,1);
 assert.equal(v.balance.realized,Math.round(399*6.14337*1e5)/1e5);
});

test('each day shows its city-time freeze, saved NO ask, why the others were not taken, and its 08:00 card',async()=>{
 const v=lib.projectAllCityNo([
  row('2026-12-19',{detail:{calls:47,passing:16,missing_cities:[],reject_breakdown:{'no direct YES receipt':3,'book older than 120 s':9,'x':0},
   entry:{local_freeze:'2026-12-18T18:37:35+03:00',zone:'Europe/Istanbul',station:'LTFM',start_ask:'0.44'}}}),
  row('2026-12-20',{detail:{calls:47,passing:16}}),
 ],'2026-12-21T06:00:00Z',undefined,[{report_date:'2026-12-19',written_at:'2026-12-19T06:36:00Z',payload_sha256:'c'.repeat(64)},
  {report_date:null,written_at:null,payload_sha256:null}]);
 const ist=v.days.find(d=>d.date==='2026-12-19');
 assert.equal(ist.localFreeze,'2026-12-18T18:37:35+03:00');assert.equal(ist.cityZone,'Europe/Istanbul');
 assert.equal(ist.station,'LTFM');assert.equal(ist.startAsk,0.44);
 assert.deepEqual(ist.rejects,[['book older than 120 s',9],['no direct YES receipt',3]],'most common first, zeros dropped');
 assert.deepEqual(ist.card,{writtenAt:'2026-12-19T06:36:00Z',sha256:'c'.repeat(64)});
 const tok=v.days.find(d=>d.date==='2026-12-20');
 assert.equal(tok.card,null);assert.deepEqual(tok.rejects,[]);assert.equal(tok.localFreeze,null);assert.equal(tok.startAsk,null);
});


test('picks are labelled main, secondary and tertiary, tomorrow is always listed, and extras stay off the balance',()=>{
 const pick=(rank,city,extra={})=>({target_date:'2026-12-23',rank,city_key:city,bucket:'14°C',shares:'11.14',all_in:'4.99663',
  p_no:'0.65',edge:'0.2',quote_pair_at:'2026-12-22T05:38:00Z',recorded_at:'2026-12-22T05:39:00Z',detail:{start_ask:'0.44'},state:'open',pnl:null,...extra});
 const v=lib.projectAllCityNo([],'2026-12-22T21:30:00Z',[],[],[pick(2,'tokyo',{state:'won',pnl:'6.14337'}),pick(1,'wellington'),pick(3,'busan')]);
 assert.deepEqual(v.pickDays.map(d=>d.date),['2026-12-23']);
 assert.deepEqual(v.pickDays[0].picks.map(p=>[p.label,p.city]),[['Main','wellington'],['Secondary','tokyo'],['Tertiary','busan']]);
 assert.equal(v.extras.realized,6.14337);assert.equal(v.extrasBar.picks,0);
 // from 27 Dec the second and third picks follow another rule and are counted apart
 const w=lib.projectAllCityNo([],'2026-12-27T21:30:00Z',[],[],[pick(2,'tokyo',{state:'won',pnl:'6.14337'}),
  pick(1,'oslo',{target_date:'2026-12-27'}),pick(2,'paris',{target_date:'2026-12-27',state:'lost',pnl:'-4.99663'})]);
 assert.deepEqual(w.extras,{picks:1,won:1,lost:0,open:0,realized:6.14337});
 assert.deepEqual(w.extrasBar,{picks:1,won:0,lost:1,open:0,realized:-4.99663});
 assert.equal(v.balance.available,30);
 // after Beirut midnight the next day is listed, empty until a city qualifies
 assert.deepEqual(lib.projectAllCityNo([],'2026-12-22T22:30:00Z').pickDays,[{date:'2026-12-24',picks:[],decided:false}]);
});

test('a position booked after the city\'s own day began is a retrospective simulation, counted apart',()=>{
 const entry=(zone)=>({calls:47,passing:12,missing_cities:[],entry:{zone}});
 const v=lib.projectAllCityNo([
  // the live 25 Dec Tokyo record: booked 12:37 in Tokyo on the trade date, its pick 19:39 the evening before
  row('2026-12-25',{city_key:'tokyo',decided_at:'2026-12-25T03:37:39Z',detail:entry('Asia/Tokyo')}),
  row('2026-12-26',{city_key:'busan',decided_at:'2026-12-25T09:39:00Z',state:'won',pnl:'2.5',detail:{...entry('Asia/Seoul'),booked:'as_qualified'}}),
  row('2026-12-19',{state:'won',pnl:'6.14337',decided_at:'2026-12-20T22:38:05Z',detail:entry('Europe/Istanbul')}),
 ],'2026-12-26T06:00:00Z',undefined,[],[{target_date:'2026-12-25',rank:1,city_key:'tokyo',bucket:'10°C',shares:'9.14',all_in:'4.99967',
  p_no:'0.68',edge:'0.13',quote_pair_at:'2026-12-24T09:38:13Z',recorded_at:'2026-12-24T10:39:18Z',detail:{zone:'Asia/Tokyo'},state:'open',pnl:null}]);
 const [busan,tokyo]=v.days;
 assert.equal(tokyo.bookedInTime,false);assert.equal(tokyo.pickInTime,true);assert.equal(tokyo.pickRecordedAt,'2026-12-24T10:39:18Z');
 assert.equal(busan.bookedInTime,true);assert.equal(busan.bookedAsQualified,true);assert.equal(busan.pickRecordedAt,null);
 assert.deepEqual(v.record.inTime,{entries:1,won:1,lost:0,open:0,realized:2.5});
 assert.deepEqual(v.record.retrospective,{entries:2,won:1,lost:0,open:1,realized:6.14337});
 assert.deepEqual(v.record.mainPicksInTime,{entries:1,won:0,lost:0,open:1,realized:0});
 // no zone, no claim; and the city's own midnight decides, not Beirut's or UTC's
 assert.equal(lib.beforeDay('2026-12-24T10:00:00Z',null,'2026-12-25'),false);
 assert.equal(lib.beforeDay('2026-12-24T14:59:59Z','Asia/Tokyo','2026-12-25'),true);
 assert.equal(lib.beforeDay('2026-12-24T15:00:00Z','Asia/Tokyo','2026-12-25'),false);
});

test('the ledger-wide read carries each booking time and zone, so the counts cover every date',async()=>{
 const fake=fakeClient([row('2026-12-25',{decided_at:'2026-12-24T10:00:00Z',city_zone:'Asia/Tokyo',detail:undefined})]);
 const v=await (await withClient(fake,()=>route.GET(request()))).json();
 assert.equal(v.record.inTime.entries,1);
});

test('a read that fails once is tried again and logged with the database\'s own message; twice is still a 503',async()=>{
 const {readAgain,check}=require('../.route-test/lib/readAgain.js');
 const said=[],real={error:console.error,warn:console.warn};console.error=m=>said.push(m);console.warn=m=>said.push(m);
 try{
  let n=0;
  const once=async()=>{n++;check({book:{error:null},picks:{error:n===1?{code:'57014',message:'canceling statement'}:null}});return 'rows';};
  assert.equal(await readAgain('/api/x',once,0),'rows');assert.equal(n,2);
  assert.match(said[0],/picks: 57014 canceling statement/);
  let m=0;await assert.rejects(readAgain('/api/x',async()=>{m++;check({book:{error:{message:'down'}}});},0),/book: down/);
  assert.equal(m,2,'two reads, never more');
 }finally{Object.assign(console,real);}
});
