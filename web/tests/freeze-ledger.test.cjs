const {test}=require('node:test'),assert=require('node:assert/strict');
const auth=require('../.route-test/lib/operatorAuth.js');
const route=require('../.route-test/app/api/freeze-ledger/route.js');
const lib=require('../.route-test/lib/freezeLedger.js');
const site='https://desk.example',owner='f0000000-0000-0000-0000-000000000001',token='b'.repeat(64);
const request=(url='/api/freeze-ledger',authorized=false)=>new Request(site+url,{headers:authorized?{cookie:'ad4-original-side-owner='+token}:{}});

const decision=(city,date,status,extra={})=>({decision_id:`${city}-${date}`,city_key:city,target_date:date,station:'WMKK',
 freeze_at:`${date}T10:00:00Z`,decided_at:`${date}T10:01:00Z`,status,reason:status==='Blocked'?'contradicted: station 34°C above 32°C':'edge 0.08',
 model:'ad4-d1_eve',bucket:'32°C',side:status==='Blocked'?null:'YES',edge:0.08,edge_yes:0.08,edge_no:-0.2,calibration_version:'fl-cal-v0',
 calibration_promoted:false,observation_note:null,...extra});
const entry=(city,date,extra={})=>({entry_id:`e-${city}-${date}`,ledger:'qualified',city_key:city,target_date:date,slot:1,side:'YES',bucket:'32°C',
 station:'WMKK',model:'ad4-d1_eve',reason:'edge 0.08',p_conservative:'0.40',stake:'2.50',shares:'8.21',cost:'2.49',fee:'0.03448',
 cost_per_share:'0.3033',payout_if_win:'8.21',profit_if_win:'5.72',loss_if_lose:'-2.49',edge:'0.0867',entered_at:`${date}T10:02:00Z`,
 freeze_at:`${date}T10:00:00Z`,payout_per_share:null,pnl:null,settled_at:null,state:'open',calibration_version:'fl-cal-v0',
 calibration_promoted:false,...extra});

// A read-only stand-in for the service client: records every table and filter, and refuses any write.
function fakeClient(tables,{fail}={}){
 const seen=[];
 const builder=(table)=>{const q={table,filters:[]};seen.push(q);
  const chain={select(){return chain;},eq(c,v){q.filters.push(['eq',c,v]);return chain;},gte(c,v){q.filters.push(['gte',c,v]);return chain;},
   lte(c,v){q.filters.push(['lte',c,v]);return chain;},order(){return chain;},limit(){return chain;},
   range(a,b){q.range=[a,b];return chain;},
   insert(){throw Error('write');},update(){throw Error('write');},upsert(){throw Error('write');},delete(){throw Error('write');},
   then(res,rej){const rows=tables[table]??[],page=q.range?rows.slice(q.range[0],q.range[1]+1):rows;
    return Promise.resolve(fail===table?{data:null,error:{message:'boom'}}:{data:page,error:null}).then(res,rej);}};
  return chain;};
 return {seen,client:{from:builder,rpc:async(name,args)=>{seen.push({rpc:name});
  return name==='verify_original_side_session'&&args.p_token===token?{data:owner,error:null}:{data:null,error:{message:'no'}};}}};
}
async function withClient(fake,fn){const prior=auth.serviceClient;auth.serviceClient=()=>fake.client;try{return await fn();}finally{auth.serviceClient=prior;}}

test('with sign-in required, no owner session, no FreezeLedger',async()=>{
 const fake=fakeClient({});
 await withClient(fake,async()=>{process.env.OPERATOR_SIGN_IN='required';
  try{const response=await route.GET(request());assert.equal(response.status,401);
   assert.equal(response.headers.get('cache-control'),'private, no-store, max-age=0');
   const forged=await route.GET(new Request(site+'/api/freeze-ledger',{headers:{cookie:'ad4-original-side-owner='+'c'.repeat(64)}}));
   assert.equal(forged.status,401);}finally{delete process.env.OPERATOR_SIGN_IN;}
 });
 assert.ok(fake.seen.every(q=>q.rpc==='verify_original_side_session'),'no table is read before the owner is known');
});

// Hassan, 20 Dec: "Im the only one using ... So no gating accross the platform".
test('with sign-in off, FreezeLedger is read without a session and no session is looked up',async()=>{
 const fake=fakeClient({freeze_ledger_decisions:[decision('kuala_lumpur','2026-12-19','Qualified')],v_freeze_ledger_book:[],
  v_freeze_ledger_balance:[],freeze_ledger_reports:[],v_ptw_accuracy:[]});
 await withClient(fake,async()=>{delete process.env.OPERATOR_SIGN_IN;
  const response=await route.GET(request('/api/freeze-ledger?days=14'));assert.equal(response.status,200);
  assert.equal(response.headers.get('cache-control'),'private, no-store, max-age=0');
 });
 assert.ok(!fake.seen.some(q=>q.rpc),'no owner RPC with sign-in off');
 assert.ok(fake.seen.some(q=>q.table==='freeze_ledger_decisions'));
});

test('the owner reads the ledger for the asked window, read-only and policy-scoped',async()=>{
 const tables={freeze_ledger_decisions:[decision('kuala_lumpur','2026-12-19','Qualified'),decision('wellington','2026-12-19','Blocked'),
  decision('tokyo','2026-12-18','Fallback')],
  v_freeze_ledger_book:[entry('kuala_lumpur','2026-12-19'),entry('tokyo','2026-12-18',{ledger:'fallback',state:'won',payout_per_share:'1',pnl:'5.72',settled_at:'2026-12-19T12:00:00Z'})],
  v_freeze_ledger_balance:[{ledger:'qualified',bankroll_start:'30.00',realized_pnl:'0',open_cost:'2.49',available:'27.51',entries:1,won:0,lost:0,open:1}],
  freeze_ledger_reports:[],v_ptw_accuracy:[{win:'all',split:'all',n:0,hits:0}]};
 const fake=fakeClient(tables);
 const response=await withClient(fake,()=>route.GET(request('/api/freeze-ledger?days=3&to=2026-12-20',true)));
 assert.equal(response.status,200);const body=await response.json();
 assert.deepEqual(body.days.map(d=>d.date),['2026-12-20','2026-12-19','2026-12-18'],'every date, newest first, including empty ones');
 assert.equal(body.days[0].recorded,false);
 const day=body.days[1];
 assert.deepEqual(day.counts,{Qualified:1,Fallback:0,Unpriced:0,Blocked:1});
 assert.equal(day.cards.length,1);assert.equal(day.cards[0].profitIfWin,5.72);assert.equal(day.cards[0].lossIfLose,-2.49);
 assert.equal(day.cards[0].conservativeExpectation,Math.round((8.21*0.40-2.49)*100)/100);
 assert.equal(day.potentialProfit,5.72);assert.equal(day.potentialLoss,-2.49);assert.equal(day.spent,2.49);
 assert.equal(body.days[2].realized,5.72);assert.equal(body.days[2].cards[0].state,'won');assert.equal(body.days[2].potentialProfit,0);
 assert.equal(body.promoted,false);
 for(const q of fake.seen.filter(q=>q.table&&!['v_ptw_accuracy','v_freeze_ledger_night_book','v_pick_replacement_book','v_one_method_book','one_method_fits'].includes(q.table)))
  assert.ok(q.filters.some(([op,c,v])=>op==='eq'&&c==='policy_version'&&v==='freeze-ledger-v2'),`${q.table} is policy-scoped`);
 const window=fake.seen.find(q=>q.table==='freeze_ledger_decisions').filters;
 assert.deepEqual(window.filter(f=>f[0]!=='eq'),[['gte','target_date','2026-12-18'],['lte','target_date','2026-12-20']]);
});

test('the retired v1 record stays readable when asked for, and v2 is the default',async()=>{
 const fake=fakeClient({freeze_ledger_decisions:[],v_freeze_ledger_book:[],v_freeze_ledger_balance:[],freeze_ledger_reports:[],v_ptw_accuracy:[]});
 const response=await withClient(fake,()=>route.GET(request('/api/freeze-ledger?days=1&to=2026-12-20&policy=freeze-ledger-v1',true)));
 assert.equal(response.status,200);assert.equal((await response.json()).policy,'freeze-ledger-v1');
 for(const q of fake.seen.filter(q=>q.table&&!['v_ptw_accuracy','v_freeze_ledger_night_book','v_pick_replacement_book','v_one_method_book','one_method_fits'].includes(q.table)))
  assert.ok(q.filters.some(([op,c,v])=>op==='eq'&&c==='policy_version'&&v==='freeze-ledger-v1'),`${q.table} reads v1`);
 const plain=await withClient(fakeClient({freeze_ledger_decisions:[],v_freeze_ledger_book:[],v_freeze_ledger_balance:[],freeze_ledger_reports:[],v_ptw_accuracy:[]}),
  ()=>route.GET(request('/api/freeze-ledger?days=1&to=2026-12-20',true)));
 assert.equal((await plain.json()).policy,'freeze-ledger-v2');
});

test('a bad window is refused, and a failed read is a 503 with nothing substituted',async()=>{
 const fake=fakeClient({});
 await withClient(fake,async()=>{
  for(const q of ['days=0','days=61','days=2.5','days=x','to=2026-13-40','to=yesterday','policy=freeze-ledger-v3','policy='])
   assert.equal((await route.GET(request('/api/freeze-ledger?'+q,true))).status,400,q);
 });
 const broken=fakeClient({},{fail:'v_freeze_ledger_book'});
 const response=await withClient(broken,()=>route.GET(request('/api/freeze-ledger',true)));
 assert.equal(response.status,503);assert.match((await response.json()).error,/Nothing was substituted/);
});

test('the window defaults to 14 trade dates ending tomorrow (UTC)',()=>{
 const span=lib.window(new URLSearchParams(),new Date('2026-12-19T22:00:00Z'));
 assert.deepEqual(span,{from:'2026-12-07',to:'2026-12-20'});
 assert.equal(lib.dateRange('2026-12-07','2026-12-20').length,14);
});

test('more decisions than one PostgREST page are all read, in pages',async()=>{
 const many=[];for(let i=0;i<2350;i++)many.push(decision('c'+i,'2026-12-19','Blocked'));
 const fake=fakeClient({freeze_ledger_decisions:many});
 const response=await withClient(fake,()=>route.GET(request('/api/freeze-ledger?days=1&to=2026-12-19',true)));
 const body=await response.json();
 assert.equal(body.days[0].decisions.length,2350);assert.equal(body.truncated,false);
 assert.deepEqual(fake.seen.filter(q=>q.table==='freeze_ledger_decisions').map(q=>q.range),[[0,999],[1000,1999],[2000,2999]]);
});

test('secondary and tertiary: the next qualifying cities, in order, never an entered one, settled from the venue',()=>{
 const q=(token)=>({NO:{token_id:token,cost:'2.49',shares:'5',profit_if_win:'2.51',loss_if_lose:'-2.49'}});
 const d=(city,batch,edge,extra={})=>decision(city,'2026-12-24','Blocked',{side:'NO',edge,batch,band_id:'b-'+city,quotes:q('t-'+city),...extra});
 const decisions=[d('oslo','2026-12-23T09:00:00Z',0.07),d('paris','2026-12-23T09:00:00Z',0.20),d('lima','2026-12-23T23:00:00Z',0.50),
  d('rome','2026-12-23T08:00:00Z',0.05),d('tokyo','2026-12-23T09:00:00Z',0.30)];
 const extras=lib.extraPicks('2026-12-24',decisions,new Set(['tokyo']),[{band_id:'b-paris',resolution_state:'confirmed',winning_token:'t-paris'},
  {band_id:'b-oslo',resolution_state:'confirmed',winning_token:'other'}]);
 assert.deepEqual(extras.map(x=>[x.rank,x.city,x.state]),[['secondary','paris','won'],['tertiary','oslo','lost']]);
 assert.equal(extras[0].cost,2.49);
 assert.deepEqual(lib.extraPicks('2026-12-23',decisions,new Set(),[]),[],'none before the first target date');
});

test('a qualified slot 2 is already the secondary: one more pick at most',()=>{
 const d=(city,edge)=>decision(city,'2026-12-24','Blocked',{side:'NO',edge,batch:'2026-12-23T09:00:00Z'});
 const extras=lib.extraPicks('2026-12-24',[d('paris',0.2),d('oslo',0.1)],new Set(),[],true);
 assert.deepEqual(extras.map(x=>[x.rank,x.city]),[['tertiary','paris']]);
});

test('the night pick is its own record, and a failed read says so without hiding the ledgers',async()=>{
 const row={pick_id:'n1',target_date:'2026-12-19',city_key:'london',station:'EGLC',bucket:'9°C',side:'YES',model_prob:'0.41',market_prob:'0.71',
  best_ask:'0.72',shares:'6.9',cost:'4.99',picked_at:'2026-12-18T20:37:00Z',state:'won',pnl:'1.91',settled_at:'2026-12-19T23:00:00Z',detail:{compared:48,candidates:6}};
 const fake=fakeClient({v_freeze_ledger_night_book:[row,{...row,pick_id:'n2',target_date:'2026-12-20',state:'open',pnl:null}]});
 const body=await(await withClient(fake,()=>route.GET(request('/api/freeze-ledger?days=3&to=2026-12-20',true)))).json();
 assert.deepEqual(body.night.picks.map(p=>p.date),['2026-12-20','2026-12-19']);
 assert.deepEqual([body.night.won,body.night.lost,body.night.open,body.night.realized],[1,0,1,1.91]);
 assert.equal(body.night.picks[1].profitIfWin,1.91);assert.equal(body.night.picks[1].compared,48);
 const seen=fake.seen.find(q=>q.table==='v_freeze_ledger_night_book').filters;
 assert.ok(seen.some(([op,c,v])=>op==='eq'&&c==='policy_version'&&v==='freeze-ledger-night-v1'));
 const broken=fakeClient({},{fail:'v_freeze_ledger_night_book'});
 const response=await withClient(broken,()=>route.GET(request('/api/freeze-ledger?days=3',true)));
 assert.equal(response.status,200);const b=await response.json();assert.equal(b.night,null);assert.equal(b.days.length,3);
});

test('from 27 Dec secondary and tertiary are the likeliest sides past the market bar, as Python recorded them',()=>{
 const d=(city,batch,bar,extra={})=>decision(city,'2026-12-27','Blocked',{side:'YES',edge:0.3,batch,bar,band_id:'b-'+city,
  quotes:{YES:{token_id:'y'},NO:{token_id:'n-'+city,cost:'4.4',shares:'5',profit_if_win:'0.6',loss_if_lose:'-4.4'}},...extra});
 const b=(p)=>({version:'market-bar-v1',side:'NO',p,edge:'0.01'});
 const rows=[d('oslo','2026-12-26T09:00:00Z',b(0.8)),d('paris','2026-12-26T09:00:00Z',b(0.88)),d('rome','2026-12-26T08:00:00Z',null),
  d('lima','2026-12-26T23:00:00Z',b(0.89)),d('tokyo','2026-12-26T08:00:00Z',b(0.9))];
 const extras=lib.extraPicks('2026-12-27',rows,new Set(['tokyo']),[{band_id:'b-paris',resolution_state:'confirmed',winning_token:'n-paris'}]);
 assert.deepEqual(extras.map(x=>[x.rank,x.city,x.side,x.chance,x.cost,x.state]),
  [['secondary','paris','NO',0.88,4.4,'won'],['tertiary','oslo','NO',0.8,4.4,'open']]);
 assert.equal(lib.extraSide({...rows[2]}),null,'the old edge no longer makes a pick');
 assert.equal(lib.extraSide({...rows[2],target_date:'2026-12-26'}).side,'YES','26 Dec keeps its rule');
});

test('the one daily method shows YES and NO picks, both opinions on the side taken, and a failed read hides nothing else',async()=>{
 const row={pick_id:'o1',target_date:'2026-12-20',city_key:'london',station:'EGLC',bucket:'9°C',side:'NO',tier:'strong',win_chance:0.86,market_prob:0.18,model_prob:0.1,best_ask:0.8,shares:6,cost:4.86,picked_at:'2026-12-19T18:40:00Z',state:'won',pnl:1.14,detail:{double_confirmed:true}};
 const fake=fakeClient({v_one_method_book:[row,{...row,pick_id:'o2',city_key:'paris',side:'YES',tier:'extra',win_chance:0.9,market_prob:0.8,model_prob:0.7,state:'open',pnl:null,detail:null}],one_method_fits:[{through:'2026-12-18'}]});
 const body=await(await withClient(fake,()=>route.GET(request('/api/freeze-ledger?days=3&to=2026-12-29',true)))).json();
 assert.deepEqual([body.one.strong,body.one.extra,body.one.learnedThrough],[{won:1,lost:0,open:0,realized:1.14},{won:0,lost:0,open:1,realized:0},'2026-12-18']);
 assert.deepEqual(body.one.double,{won:1,lost:0,open:0,realized:1.14});assert.deepEqual(body.one.picks.map(p=>p.double),[true,false]);
 assert.deepEqual(body.one.picks.map(p=>[p.city,p.side,p.market,p.model]),[['london','NO',0.8200000000000001,0.9],['paris','YES',0.8,0.7]]);
 const broken=fakeClient({},{fail:'v_one_method_book'});
 const b=await(await withClient(broken,()=>route.GET(request('/api/freeze-ledger?days=3',true)))).json();
 assert.equal(b.one,null);assert.ok(b.night);assert.ok(b.replacements);
});
test('a replacement pick names the pick that fell, keeps its own result, and a failed read hides nothing else',async()=>{
 const row={pick_id:'r1',target_date:'2026-12-29',for_city:'busan',for_side:'NO',for_bucket:'8°C',for_strategies:['All-City NO'],for_chance:'0.12',
  city_key:'london',station:'EGLC',bucket:'12°C',side:'YES',win_chance:'0.83',best_ask:'0.79',shares:'6.2',cost:'4.95',picked_at:'2026-12-29T06:50:00Z',state:'won',pnl:'1.25'};
 const fake=fakeClient({v_pick_replacement_book:[row,{...row,pick_id:'r2',for_city:'tokyo',city_key:'paris',state:'open',pnl:null}]});
 const body=await(await withClient(fake,()=>route.GET(request('/api/freeze-ledger?days=3&to=2026-12-29',true)))).json();
 const got=body.replacements;assert.deepEqual([got.won,got.lost,got.open,got.realized],[1,0,1,1.25]);
 const p=got.picks.find(x=>x.id==='r1');
 assert.deepEqual([p.city,p.side,p.chance,p.profitIfWin,p.lost.city,p.lost.chance],['london','YES',0.83,1.25,'busan',0.12]);
 const broken=fakeClient({},{fail:'v_pick_replacement_book'});
 const b=await(await withClient(broken,()=>route.GET(request('/api/freeze-ledger?days=3',true)))).json();
 assert.equal(b.replacements,null);assert.equal(b.days.length,3);assert.ok(b.night);
});
