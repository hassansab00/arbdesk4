# Original-side sealed parts

Stage B of the lasting fix for the original-call YES/NO paper desk. Stage A
(`supabase/migrations/20261213230000_original_side_sealed_registry.sql`) added
the registry and `original_side_seal_members()`. This stage teaches the web
reader to read sealed parts. Stage C (last section) writes them, off by
default, and no live row is retired (stage D, which needs Hassan's yes). While the archive manifest lists
no sealed part, the reader does exactly what it did before.

## The part file

`data/original_sides/sealed/<sha256 of the gzip file>.json.gz` in the private
archive repository, immutable. Decoded, it is one JSON object:

```json
{"schema": 1,
 "period": "2026-W49",
 "part": 1,
 "calls": ["<call_id>", "..."],
 "rows": {"original_side_calls": ["<row text>", "..."], "...": []},
 "manifest": {"original_side_calls": {"ids": ["..."], "rows": 3, "digest": "<hex>"}, "...": {}}}
```

- `period` is the calls' ISO week, `to_char(target_date,'IYYY-"W"IW')`. Every
  call's `target_date` falls in that week. Since
  25 Dec 2026 a day old enough is sealed before its week is whole
  (20261231050000), at least 5 days old since 26 Dec 2026 (20261231110000); its later days follow in later parts. `part` numbers the parts of a week
  from 1. `calls` lists 1 to 500 distinct lower-case call ids.
- `rows` and `manifest` have exactly the eleven member tables of
  `original_side_seal_members()`: calls, quotes, evaluations, books, decisions,
  orders, execution_events, settlements, resolution_receipts, ledger and
  stage_events. Accounts, allocations, plans, policies and owners stay in the
  rolling bundle.
- A row is the exact text `to_jsonb(row)::text`, as in the rolling bundle's
  packets. At most 50,000 rows per table.
- `manifest[table]` is the stage A registry entry: `ids` (sorted in C
  collation), `rows` (count) and `digest`, plus `pk` if present. The digest is
  sha256 hex over the lines `<id>:<sha256(row text)>`, sorted in C collation and
  joined with `\n`, no trailing newline; an empty table hashes the empty string.
  This is what `original_side_seal_members()` returns, and
  `tests/database/original-side-runtime-contracts.cjs` checks that the reader's
  digest equals that function's for every table.

## The manifest entry

The archive manifest (`data/mirror/manifest.json`) lists each part in
`tables.original_side_evidence.sealed[]`:

```json
{"period": "2026-W49", "part": 1,
 "file": "data/original_sides/sealed/<sha256>.json.gz", "sha256": "<sha256>",
 "bytes": 1234, "uncompressed_bytes": 5678,
 "calls": ["<call_id>", "..."],
 "rows": {"<table>": 3},
 "digests": {"<table>": "<hex>"}}
```

`calls`, `rows` and `digests` must equal what the part itself states, and the
file must also be in the committed receipt `data/private_archive_snapshot.json`
with the same sha256 and size. A part's `(period, part)`, its sha256 and each of
its calls appear in only one entry.

## How the reader uses them

`web/lib/privateHistory.ts` reads only the parts a request can need: for one
call, the part that lists it; for a history page or for resolving rows, the
parts whose ISO week overlaps the requested dates. Each part is fetched at the
pinned commit, checked against the receipt and its entry, decoded within its
bound and verified against its own digests before use. A missing, changed,
misdescribed or oversized part refuses the whole read; it never returns a
partial page and never falls back to another source.

`web/lib/server/originalSideEngine.cjs` reads the rolling bundle and the parts
as one document. A key present in two documents, in any table, must carry the
identical row text, or the engine refuses.

Bounds (design constants in `privateHistory.ts`, not measurements): a part is at
most 8 MiB compressed and 32 MiB decoded; one request reads at most 64 parts and
at most 192 MiB decoded including the rolling bundle; the decoded bundle and
parts kept between requests are an LRU cache by content hash within the same
192 MiB.

## Stage C: nightly sealing (off by default)

`scripts/private_original_sides.py` seals only when the repository variable
`AD4_ORIGINAL_SIDE_SEALING` is `on` and reaches the job's environment. After the
nightly export has committed and restored the rolling bundle, `seal()`:

1. registers again every listed part (an identical registration is a no-op),
   which finishes a part whose registration failed on an earlier run;
2. asks `plan_original_side_seal_v1(today - 8 days, 500)` for the oldest
   sealable week, halving the call limit until the part fits the bounds above;
3. builds the part from the rows the rolling export already verified, which
   must reproduce the plan's ids, counts and digests exactly;
4. writes `data/original_sides/sealed/<sha256>.json.gz` immutably, adds the
   `sealed[]` entry, restores the rolling bundle with every part offline
   (`tools/restore_original_sides.cjs --sealed`), commits, pushes, checks the
   remote commit and reads the parts back at that commit;
5. only then calls `register_original_side_sealed_v1`.

At most two parts a run (a design choice, not a measurement). Without the
stage A functions it reports `sealing_unavailable` and changes nothing.

From the next run, `begin_original_side_continuity_archive_v2()`
(`20261215100000_original_side_continuity_v2.sql`) leaves the rows of registered
calls out of the rolling membership, except rows a rolling row still references
(a shared book or resolution receipt) and every row of a part whose live rows no
longer match its registration. The exporter accepts a row leaving the rolling
membership only when a committed part whose registration matches holds the
same bytes, restores the rolling bundle together with every listed part, and
publishes the ledger pages from both. A rolling row and a part row with the same
key must be identical, or the restore refuses. No live row is removed.

## Source parts (17 Dec)

First calls that predate the original-side record are never registered, so
the checkpoint prune's guard would hold them for good. `freeze_sources()`
writes them, one ISO week at a time, to
`data/original_sides/sources/<sha256>.json.gz` in the private archive and
lists them under `source_parts` in the manifest's `original_side_evidence`
state. A part holds `kind: original_side_sources`, the week, its calls, the
exact `original_side_calls` row the projection would write for each
(`registered_at` null), the calls the projection refuses with their error, and
the same per-table digest as a sealed part. It is pushed and read back before
`register_original_side_source_v1` records it, and the prune passes a call
only once it is registered (migration `20261217100000`). The reader loads a
source part only for one call or exact rows; a row from the rolling bundle or
a sealed part wins, and a call in both a sealed and a source part is refused.

## Retiring sealed calls' live rows (stage D, 18 Dec)

Once a sealed part has been registered for at least 12 hours,
`retire_sealed()` (run by the nightly private preservation job after
`freeze_sources()`, only while both `AD4_ORIGINAL_SIDE_SEALING` and
`AD4_PRIVATE_RETIREMENT` are `on`) asks
`retire_original_side_sealed_v1` (migration `20261218120000`) to remove the
part's observation-only calls from the live original-side tables. A call is
observation-only when no decision, order, ledger row (by call or by one of its
settlements) or account-tied stage event names it. Traded calls stay live, and
so does any book or resolution receipt still referenced by a remaining quote or
settlement.

The function refuses unless the part's live rows still match its registered
digests, deletes under the archive exemption, checks the deleted counts
against the part's members and the kept calls' digests against their values
before the delete, and records the part in
`private_original_side_retired_parts` and each call in
`private_original_side_retired_calls` (both append-only). A retired part is
never retired twice. At most 8 parts are retired a night.

Since 27 Dec 2026 (20270102090000) the settlement worker no longer asks about a
sealed call. Attempts it recorded after a part's registration move whole to
`private_original_side_late_events` (append-only) before the digest check; any
other change still refuses the part. Attempts the rolling bundle had already
archived leave it at the next export only when
`original_side_late_event_hashes` returns the sha256 of the archived bytes
(20270104090000, 29 Dec; the 29 Dec export refused 557 of them before that).

What still reads the same after retirement:

- continuity v2 compares a retired part's kept calls with the digests stored
  at retirement and treats its retired evaluations as archived, so the rolling
  bundle does not try to re-export them;
- `begin_original_side_history_archive` keeps retired calls in its
  dependency snapshot, so the history archive's dependencies do not change;
- `register_original_side_call` returns `eligibility: retired` for a retired
  call rather than registering it again;
- the runtime, the unregistered-first-calls list and the checkpoint prune
  leave sealed calls out.

The site's private paper history reads the archive when
`AD4_PRIVATE_ARCHIVE_READ_TOKEN` is set. Without it, once any part has been
retired (`original_side_live_reads_complete()` false), the live history
routes answer 503 rather than a partial history.
