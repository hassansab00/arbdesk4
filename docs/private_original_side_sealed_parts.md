# Original-side sealed parts

Stage B of the lasting fix for the original-call YES/NO paper desk. Stage A
(`supabase/migrations/20261213230000_original_side_sealed_registry.sql`) added
the registry and `original_side_seal_members()`. This stage teaches the web
reader to read sealed parts. Nothing writes them yet (stage C), and no live row
is retired (stage D, which needs Hassan's yes). While the archive manifest lists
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
  call's `target_date` falls in that week. `part` numbers the parts of a week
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

## What stage C must keep

The rolling bundle and the parts are read together, so a row may be in both
only with the same text. In particular an order (a mutable snapshot in the
rolling bundle) must not differ from its sealed copy: stage C should drop a
sealed call's rows from the rolling bundle, or take both from one snapshot.
The offline restore (`tools/restore_original_sides.cjs`) does not read parts
yet; stage C adds that before any part is published.
