# Original-side archive continuity

The immutable ledger stays in Postgres. Balance reconciliation, settlement
corrections, event-key uniqueness and duplicate fill/release protection retain
their existing append-only ledger inputs. This build changes none of those
functions and does not permit retiring ledger entries.

The producer uses `begin_original_side_continuity_archive_v1` to freeze current
immutable source hashes alongside the existing history snapshot. Reusing an
earlier packet requires the exact current hash, not merely the same record ID.
Fresh pages must also match the frozen hashes. Missing unexplained source
membership still fails before publishing a new snapshot.

After the archive commit is pushed, fetched and verified, the writer reconstructs
the pinned bundle and independently restores it in credential-free PostgreSQL.
Only then does it register bounded evaluation identities and hashes through
`register_original_side_preservation_v1`. Direct service-role writes to the
receipt table are denied. Retries agree with existing hashes; conflicting
registrations and unpreserved missing identities fail. Partial registration
leaves the remote bundle intact and yields an unsuccessful overall run.

Previously registered evaluation identities can remain in later producer
membership even if their live duplicate is absent. Their exact packet bytes
must still be present in the pinned private archive. This is limited to leaf
evaluation evidence: calls, books, stage summaries, accounts, orders and the
ledger still require their live operational rows. The independent restore
checks each declared source fingerprint and the original financial contracts.

Registration does not permit pruning, bypass immutable triggers, establish
complete legacy table recovery, or enable any capacity/retirement flag. Actual
retirement still requires its consumer and idempotency acceptance. Recovery
coverage and physical storage reduction remain separate build steps.
