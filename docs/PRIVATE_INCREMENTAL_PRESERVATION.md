# Private incremental preservation

The existing Archive Observations clock now runs the private preservation
runner. The legacy job is disabled, so its historical `commit=true` clock
input cannot run public exports, retirement or maintenance. Its unrelated
training/enrichment steps are also paused while its consumers are migrated;
this must not be represented as full platform recovery.

The runner checks the approved private destination and a clean, current Git
checkout before reading Supabase. It starts from the private snapshot's
committed mirror manifest, verifies that manifest against its receipt, and
continues the established append/closed windows. Mutable snapshot tables
retain changed versions. Old payload files and old receipt entries remain.
No prune, delete, SQL migration, compaction or source-data push is performed.

Each new file is parsed and checked against its row count and hash. Exact
PostgREST counts must match the paginated read before a window advances.
A failed table retains its previous window; successful tables may be committed
with a private failure receipt, and the overall run still fails. The manifest,
new files and updated snapshot inventory are committed together. After push,
the runner fetches the exact remote commit and exercises the pinned private
reader on the manifest and every new file. A failed push or reader check
cannot report a verified run. The shared writer concurrency group serializes
bootstrap and incremental jobs.

A manual `tables` input chooses distinct supported mirror table names or
`all`. The bounded operations-branch proof uses ingest_log,
prediction_checkpoints and resolution_verdicts. The normal existing clock
selects all supported mirror tables. No new cron is introduced, and no payload
is uploaded as an Actions artifact.

## Limits and remaining gates

- Time windows inherit the existing mirror semantics. They do not capture
  every UPDATE, late backdated INSERT or correction to a closed window.
  Explicit reconciliation is still needed for those cases.
- The book mirror covers the kept-book view, not every raw book captured by
  the separate cold exporter. Disabling that exporter leaves live records
  intact; it does not establish complete new cold-history coverage.
- Advancing a private mirror is preservation, not an application reader switch.
  Deployed owner access and each production worker need separate proofs.
- The snapshot continues to say `private_readers_verified=false` and
  `live_retirement_allowed=false`. No capacity reduction is claimed.
- First-run failures, provider quota errors and missing tables remain failures;
  they are never replaced with invented data or successful empty results.
