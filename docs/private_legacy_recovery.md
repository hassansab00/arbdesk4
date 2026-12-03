# Full retained legacy data recovery

Original-side history projections intentionally contain selected read fields.
They are not full source-table backups. The separate private recovery namespace
preserves full retained rows and column types from prediction entries, paper
accounts, orders, position settlements, trades, bands, markets and resolution
verdicts. The market, band and verdict tables are the inputs to the existing
venue-resolution view.

A stable service-only manifest fingerprints every complete table. Bounded delta
reads return changed row bytes and all row identities/hashes; unchanged payloads
can be reused only from the verified pinned private snapshot. Every captured
table must match its initial manifest. A complete unchanged table fingerprint
can reuse its verified packet without downloading any row metadata or payload.
A second stable manifest must agree
across all tables before publication. Source drift refuses the capture, retaining
the previous remote snapshot. UTC key-tuple fingerprints and source JSON text remain exact.

The independent credential-free PostgreSQL verifier recreates typed data tables
with the declared primary keys, inserts every packet and checks EXCEPT ALL in
both directions against the full source JSON. It rejects missing/extra columns,
duplicate identities, unsupported types and changed row bytes. Numeric/bigint
payloads enter PostgreSQL as their original text, without JavaScript arithmetic.
A JSONB null bitmap preserves the difference between SQL NULL and JSON null.
The packets provide data recovery; existing schema migrations remain responsible
for deployment constraints, defaults, triggers, grants and unlisted tables.

Compressed packets and source manifests are immutable and content addressed.
The mutable index advances only after typed verification. Publication uses the
existing approved private destination, committed-file receipts, remote fetch
comparison and private reader checks. Prior versions remain in the private
repository. This namespace is excluded from generic application archive catalogs
by staying outside both mirror and public archive catalogs.

The existing nightly private-preservation job opts into this bounded stage using
its already serialized private checkout. The four complete paper-table snapshots
then reuse the verified rows for their existing generic mirrors, avoiding a
second raw-table fetch. Nested decimal JSON values retain their numeric text.
There is no new schedule. Source
tables are never modified, and retirement flags remain false. These packets do
not establish whole-project recovery, recovery of records already absent before
capture, current consumer retirement readiness, physical headroom or cancellation
readiness.
