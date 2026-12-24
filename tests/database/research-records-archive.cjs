// The paused research panels' calls leave with their scores (23 Dec).
const { PGlite } = require('@electric-sql/pglite');
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');

const SQL = fs.readFileSync(path.join(__dirname, '..', '..', 'supabase', 'migrations',
  '20261231000000_research_records_leave.sql'), 'utf-8');

(async () => {
  const db = new PGlite();
  const tables = ['temperature', 'shared_weather'];
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema arbdesk_private;`);
  for (const k of tables) {
    await db.exec(`
      create table public.${k}_calls (call_id int primary key, frozen_at timestamptz,
        model_sha256 text, city_key text, target_date date, market_id int, checkpoint text,
        decided_at timestamptz, record jsonb, prediction jsonb, comparisons jsonb,
        source_checkpoint_id int, probs jsonb, incumbent jsonb, market jsonb,
        top_band_id text, incumbent_top text, context jsonb);
      create table public.${k}_scores (call_id int primary key references public.${k}_calls,
        scored_at timestamptz);
      create function arbdesk_private.${k}_immutable() returns trigger language plpgsql as
        $$begin raise exception 'immutable';end$$;
      create trigger t before update or delete on public.${k}_calls for each row execute function arbdesk_private.${k}_immutable();
      create trigger t before update or delete on public.${k}_scores for each row execute function arbdesk_private.${k}_immutable();
      insert into public.${k}_calls (call_id, frozen_at) values
        (1, now()-interval '20 days'), (2, now()-interval '19 days'), (3, now()-interval '2 days');
      insert into public.${k}_scores values (1, now()-interval '18 days'), (3, now()-interval '1 hour');
    `);
  }
  await db.exec(SQL);
  await db.exec(SQL); // re-runnable

  const q = async (sql) => (await db.query(sql)).rows;
  for (const k of tables) {
    const call = async (args) => (await q(`select prune_${k}_calls(${args}) r`))[0].r;
    const count = async (t) => (await q(`select count(*)::int n from ${k}_${t}`))[0].n;
    const view = await q(`select call_id, score is not null scored from v_prunable_${k}_calls order by 1`);
    assert.deepEqual(view.map((r) => r.scored), [true, false, true]);
    await assert.rejects(q(`delete from ${k}_scores`), /immutable/);
    assert.equal((await call('6')).ok, false, 'the floor holds');
    assert.equal((await call('7, false')).ok, false, 'a commit needs the count');
    assert.equal((await call('7, false, null, 3')).ok, false, 'a wrong count deletes nothing');
    assert.equal((await call('7')).would_delete, 2);
    const done = await call('7, false, null, 2');
    assert.equal(done.deleted, 2);
    assert.equal(done.scores_deleted, 1);
    assert.equal(await count('calls'), 1);
    assert.equal(await count('scores'), 1);
    await assert.rejects(q(`delete from ${k}_calls`), /immutable/);
    assert.equal((await q(`select has_function_privilege('anon','prune_${k}_calls(integer,boolean,timestamptz,bigint)','execute') x`))[0].x, false);
    assert.equal((await q(`select has_table_privilege('anon','v_prunable_${k}_calls','select') x`))[0].x, false);
  }
  console.log('research records archive contracts passed');
  await db.close();
})().catch((e) => { console.error(e); process.exit(1); });
