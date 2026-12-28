const {test}=require('node:test'),assert=require('node:assert/strict');
const lib=require('../.route-test/lib/pickHeading.js');
const route=require('../.route-test/app/api/pick-heading/route.js');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const Badge=require('../.route-test/components/PickHeading.js').default;
const pick=(city,side,bucket,date='2026-12-28')=>({city,date,side,bucket});
const live=(title,bestBid,bestAsk)=>({groupItemTitle:title,bestBid,bestAsk,closed:false,outcomes:'["Yes", "No"]',outcomePrices:'["0.5", "0.5"]'});
const event=(city,...markets)=>({slug:lib.eventSlug(city,'2026-12-28'),markets});
// the live markets of 28 Dec, 09:46Z
const events=[event('busan',live('8°C',0.999,1)),event('seoul',live('4°C',null,0.004)),event('paris',live('12°C',0.69,0.74)),event('nyc',live('40°F to 41°F',0.45,0.47),live('42°F to 43°F',0.2,0.5))];

test('the direction is the picked side\'s own chance: a NO wins when its temperature does not',()=>{
 const h=lib.readHeadings([pick('busan','NO','8°C'),pick('seoul','NO','4°C'),pick('paris','NO','12°C'),pick('busan','YES','8°C'),pick('nyc','NO','40°F to 41°F')],events);
 assert.deepEqual(Object.values(h).map(x=>x.word),['losing','winning','leaning-loss','winning','close']);
 assert.ok(Math.abs(h['paris|2026-12-28|NO|12°C'].chance-0.285)<1e-9);
});

test('no market, no price, a wide gap or an unknown temperature says unclear, never a direction',()=>{
 const h=lib.readHeadings([pick('nyc','YES','42°F to 43°F'),pick('tokyo','NO','11°C'),pick('busan','NO','30°C')],[...events]);
 assert.ok(Object.values(h).every(x=>x.word==='unclear'&&x.chance===null));
 assert.equal(lib.yesChance(live('x',null,null)),null);
});

test('a closed market is read from its final price, and an unreadable one is unclear',()=>{
 assert.equal(lib.yesChance({closed:true,outcomes:'["Yes", "No"]',outcomePrices:'["0", "1"]',bestBid:0.999,bestAsk:1}),0);
 assert.equal(lib.yesChance({closed:true,outcomes:'["Yes", "No"]',outcomePrices:null}),null);
});

test('the bands',()=>{
 assert.deepEqual([0.85,0.84,0.6,0.59,0.41,0.4,0.16,0.15].map(x=>lib.heading(x).word),
  ['winning','leaning-win','leaning-win','close','close','leaning-loss','leaning-loss','losing']);
});

test('the route asks the venue once for the picks named, and refuses anything else',async()=>{
 const real=global.fetch,asked=[];
 global.fetch=async url=>{asked.push(String(url));return Response.json(events);};
 const ask=(...p)=>route.GET(new Request('https://desk.example/api/pick-heading?'+p.map(x=>'pick='+encodeURIComponent(x)).join('&')));
 try{
  const ok=await ask('busan|2026-12-28|NO|8°C','busan|2026-12-28|YES|8°C');
  assert.equal(ok.status,200);assert.equal((await ok.json()).headings['busan|2026-12-28|NO|8°C'].word,'losing');
  assert.deepEqual(asked,['https://gamma-api.polymarket.com/events?slug=highest-temperature-in-busan-on-december-28-2026&limit=20']);
  for(const bad of [[],['busan|2026-02-30|NO|8°C'],['../x|2026-12-28|NO|8°C'],['busan|2026-12-28|MAYBE|8°C'],Array(41).fill('busan|2026-12-28|NO|8°C')])assert.equal((await ask(...bad)).status,400);
  assert.equal(asked.length,1);
  global.fetch=async()=>new Response('no',{status:500});
  assert.equal((await ask('busan|2026-12-28|NO|8°C')).status,503);
 }finally{global.fetch=real;}
});

test('the card: up for a win, down for a loss, nothing once settled, and a failed read says so',()=>{
 const headings=lib.readHeadings([pick('busan','NO','8°C'),pick('seoul','NO','4°C')],events),data={headings,readAt:'2026-12-28T09:46:00Z'};
 const show=(p,open=true,l={data,error:null})=>renderToStaticMarkup(React.createElement(Badge,{pick:p,open,live:l}));
 const lost=show(pick('busan','NO','8°C')),won=show(pick('seoul','NO','4°C'));
 assert.match(lost,/text-bad/);assert.match(lost,/▼.*Heading for a loss/);assert.match(lost,/11:46 Beirut, not official/);
 assert.match(lost,/under 1% chance now/);assert.match(won,/over 99% chance now/);
 assert.match(won,/text-good/);assert.match(won,/▲.*Heading for a win/);
 assert.equal(show(pick('busan','NO','8°C'),false),'');
 assert.match(show(pick('busan','NO','8°C'),true,{data,error:'x'}),/not available/);
});
