# Private original-call application reader

With the private read token configured, the existing call, history, export
and exact-row resolution endpoints use the verified original-side input
bundle. Owner sessions remain mandatory. The live service authorizes the
owner/account before any GitHub request and again when taking the scoped
input snapshot. An expired or unrelated account cannot gain access from an
old archive snapshot. Transport failures are distinct from access denial.

Each read verifies active private repository identity, pins one commit,
checks the committed manifest/file receipt and checks the compressed and
decoded identities. A process may reuse decoded input by hash, size and
snapshot; it never caches a result or authorization. All-owner packets stay
inside the server and remain excluded from generic archive catalogs.
Immutable identity/hash indexes are built once per decoded snapshot. Full
book packets remain unchanged raw strings and are not reparsed on every read.

The service selects exact registered calls and supplies current pagination,
current owner accounts/orders, current legacy read projections and current
immutable receipt hashes in one stable statement. Byte-identical archived
calls, quotes, settlements, allocations and direct books are reused only
against those hashes. Newly received evidence is included. Conflicting
immutable identities fail explicitly. Mutable legacy inputs refresh in full.

The Node-only PGlite dependency executes the original six PostgreSQL
declarations, including numeric finance and stake-specific quote selection.
Their bodies, defaults, return declarations and execution settings must match
the live fingerprints. `tools/gen_original_side_reader.py` packages the exact
source. JavaScript merges identities and pagination, not financial arithmetic.
Unregistered native/day-ahead source lookups retain the original exact-source
live fallback, explicitly identified in response provenance.

Reads retain the existing 31-day difference, 100-call page, 300-row resolution
and stake limits. Archive input is bounded to 32 MiB compressed /128 MiB
decoded. The process runs one engine, allows at most three waiting reads and
expires a wait after ten seconds. Live RPC and GitHub transports are bounded;
failed published inputs never silently return older results or public data.
The initialized PostgreSQL engine is reused, while every request's local input
rows, owner and capacity are cleared before it is released. Financial reads
run in their own read-only transaction. A failed load/read/cleanup discards
the engine; no prior owner's inputs can be reused as current evidence.

This reader does not authorize retirement. Account balance guards still need
the live ledger; legacy projections are not complete table backups. Source
producer membership, all other reader gates and physical capacity acceptance
remain separate. Monthly billable egress is not inferred from payload sizes.
