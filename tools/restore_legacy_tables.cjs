/* Credential-free typed validation of complete retained legacy table rows.
 * Source schema migrations remain the deployment authority; these data packets
 * do not claim to recreate triggers, grants, defaults or unrelated tables. */
const fs=require('node:fs'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {PGlite}=require('../tests/database/node_modules/@electric-sql/pglite');
const TABLES=['day_max_prediction_entries','paper_orders','paper_accounts','paper_position_settlements','paper_trades','bands','markets','resolution_verdicts'];
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
const identifier=s=>{if(typeof s!=='string'||!/^[a-z_][a-z0-9_]*$/.test(s))throw Error('recovery column identifier invalid');return '"'+s+'"';};
const TYPES=new Set(['boolean','smallint','integer','bigint','numeric','text','jsonb','uuid','date','timestamp with time zone','timestamp without time zone']);
async function restore(document){
 if(document?.schema!==2||!document.tables||typeof document.tables!=='object'||Array.isArray(document.tables)
  ||JSON.stringify(Object.keys(document.tables).sort())!==JSON.stringify([...TABLES].sort()))throw Error('complete legacy recovery tables required');
 const db=new PGlite();let rows=0;
 try{
  await db.exec("set timezone='UTC'; create schema recovery; create temp table source_rows(record_id text primary key,payload text not null);");
  for(const name of TABLES){
   const table=document.tables[name];
   if(table.table!==name||table.row_encoding!=='typed_jsonb_nulls_v1'||!Array.isArray(table.columns)||!table.columns.length||!Array.isArray(table.primary_key)||!table.primary_key.length
    ||!Number.isInteger(table.rows)||table.rows<0||table.rows>200000||!Array.isArray(table.records)||table.records.length!==table.rows)
    throw Error('full legacy recovery schema or membership invalid');
   const columns=new Set(),definitions=[];
   for(const c of table.columns){
    if(columns.has(c.name)||!TYPES.has(c.type)||typeof c.not_null!=='boolean')throw Error('recovery type or duplicate column invalid');
    columns.add(c.name);definitions.push(identifier(c.name)+' '+c.type+(c.not_null?' not null':''));
   }
   if(new Set(table.primary_key).size!==table.primary_key.length||!table.primary_key.every(k=>columns.has(k)))throw Error('recovery primary key invalid');
   const hashes=[];let prior=null;
   for(const r of table.records){
    if(typeof r.record_id!=='string'||typeof r.payload!=='string'||hash(r.payload)!==r.sha256
     ||prior!==null&&Buffer.compare(Buffer.from(prior),Buffer.from(r.record_id))>=0)throw Error('recovery packet identity/hash invalid');
    const packet=JSON.parse(r.payload),parsed=packet.row,nulls=packet.jsonb_sql_nulls;
    if(JSON.stringify(Object.keys(packet).sort())!==JSON.stringify(['jsonb_sql_nulls','row'])
     ||!parsed||Array.isArray(parsed)||JSON.stringify(Object.keys(parsed).sort())!==JSON.stringify([...columns].sort())
     ||!Array.isArray(nulls)||new Set(nulls).size!==nulls.length
     ||!nulls.every(k=>table.columns.some(c=>c.name===k&&c.type==='jsonb')&&parsed[k]===null))throw Error('recovery packet columns or SQL null bitmap invalid');
    if(!/^[a-f0-9]{64}$/.test(r.record_id))throw Error('recovery primary key fingerprint invalid');
    prior=r.record_id;hashes.push(r.sha256);
   }
   if(hash(hashes.join('\n'))!==table.source_sha256)throw Error('recovery complete source fingerprint invalid');
   const target='recovery.'+identifier(name);
   await db.exec('create table '+target+'('+definitions.join(',')+',primary key('+table.primary_key.map(identifier).join(',')+'));');
   await db.exec('begin');
   try{
    for(let i=0;i<table.records.length;i+=250){
     await db.query('insert into source_rows select value->>\'record_id\',value->>\'payload\' from jsonb_array_elements($1::jsonb)',[JSON.stringify(table.records.slice(i,i+250))]);
    }
    const values=table.columns.map(c=>c.type==='jsonb'
     ?'case when (s.payload::jsonb->\'jsonb_sql_nulls\') ? \''+c.name+'\' then null::jsonb else s.payload::jsonb->\'row\'->\''+c.name+'\' end'
     :'p.'+identifier(c.name));
    await db.exec('insert into '+target+' select '+values.join(',')+' from source_rows s cross join lateral jsonb_populate_record(null::'+target+',s.payload::jsonb->\'row\') p;');
    const key='encode(sha256(convert_to(jsonb_build_array('+table.primary_key.map(k=>'t.'+identifier(k)+'::text').join(',')+')::text,\'UTF8\')),\'hex\')';
    const nullCases=table.columns.filter(c=>c.type==='jsonb').map(c=>'case when t.'+identifier(c.name)+' is null then \''+c.name+'\' end');
    const packet='jsonb_build_object(\'row\',to_jsonb(t),\'jsonb_sql_nulls\',array_remove(array['+nullCases.join(',')+']::text[],null))';
    const differences=(await db.query('select count(*) n from ((select '+key+' as record_id,'+packet+' packet from '+target+' t except all select record_id,payload::jsonb from source_rows) union all (select record_id,payload::jsonb from source_rows except all select '+key+','+packet+' from '+target+' t)) d')).rows[0].n;
    assert.equal(Number(differences),0,'typed full recovery rows differ from exact source packets');
    await db.exec('commit');
   }catch(error){await db.exec('rollback');throw error;}
   rows+=table.rows;
   await db.exec('truncate source_rows; drop table '+target+';');
  }
  return {verified:true,tables:TABLES.length,rows,typed_bidirectional_differences:0,jsonb_sql_null_bitmap_verified:true,live_retirement_allowed:false};
 }finally{await db.close();}
}
module.exports={restore};
if(require.main===module){
 const input=process.argv[2];if(process.argv.length!==3||fs.statSync(input).size>256*1024*1024)throw Error('bounded private recovery document required');
 restore(JSON.parse(fs.readFileSync(input,'utf8'))).then(r=>console.log(JSON.stringify(r))).catch(()=>{console.error('Independent full legacy typed restore refused');process.exitCode=1;});
}
