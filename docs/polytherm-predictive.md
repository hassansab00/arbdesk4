# PolyTherm in Predictive

Predictive → PolyTherm is a separate paper-model panel. It reads the exact saved outputs of the existing private PolyTherm daily runner. It does not replace the incumbent city cards, feed ArbDesk4 predictions back into PolyTherm, run another competing scheduler, or promote a challenger.

## Data and access

The main repository is public. Do not copy PolyTherm engine source, raw history, fitted coefficients, credentials or actual forecast fixtures into it. The model still executes and learns in its established private runner. Only generic reader/UI/export code is public.

The approved private archive is `hassansab00/Arbdesk4-archive-001`. Its separate `data/polytherm/index.json` points to immutable content-addressed snapshots in `data/polytherm/snapshots/`. Existing mirror/snapshot receipts and unrelated ledgers stay unchanged. Server reads require the existing `AD4_PRIVATE_ARCHIVE_READ_TOKEN`, verify active private repository metadata, pin the commit, enforce compressed/decoded size bounds and SHA256 hashes, and refuse redirects. No Sites service credential reaches ArbDesk4 or GitHub. `/api/polytherm` is GET-only and requires the existing strict private owner session, including in legacy single-user mode.

## Daily publishing

After the existing runner freezes and exact-ID/stage reads back its original calls and appends settlement evaluations:

1. Read complete dated `/api/polytherm?date=YYYY-MM-DD&limit=200` responses from the exact authorized Sites origin. Preserve source JSON privately, source revision and receipt with origin, project ID, actual readAt, dates and SHA256 of each original response file. Refuse truncated responses; do not reconstruct inputs or forecasts.
2. Restore the current private feed index and referenced snapshot into a private checkout. Run `python scripts/polytherm_export.py --input-dir PRIVATE_DATED_READS --archive-root PRIVATE_ARCHIVE_CHECKOUT` using this release's script. It projects only frozen output/evaluation fields, keeps original record hashes, and refuses changed/removed original forecasts. All-bucket market comparisons retain the final saved path point at/before each call's exact cutoff.
3. Verify the destination is still the exact active private repository. Publish only the new content-addressed snapshot and `data/polytherm/index.json`, preserving all prior snapshots and unrelated files. Use a parent-tree commit and expected-head fast-forward update. On a concurrent head change, re-read it and recreate the two-file commit over that head; never force push. Read back the exact index/blob IDs and hash before claiming synchronization succeeded.
4. A sync failure must be reported independently from computation/publication and leave the prior index intact. The UI shows capture time, missing expected target and stale snapshots rather than inventing a forecast. The existing23:30 Asia/Beirut schedule remains the sole model-run schedule.

The receipt schema is `{origin,projectId,readAt,dates,files:{"YYYY-MM-DD.json":"SHA256"}}`; each dated file is the original API JSON response with records, roster, revision and complete filtered count. The exporter never fetches credentials, fits or publishes anything itself.

## Provenance and verification

Original scheduled identities are the default. The known November24 original session is retained as its actual legacy point call; missing combined fitting is explicit. Later manual/session calls need a separate view. Replays never enter original-call accuracy. Legacy raw selectors remain their original primary. New combined policies show the saved calibrated mixture argmax regardless of research validation warnings; no weather substitution or minimum weather percentage is applied.

Every row preserves the native listed bucket/range/tail, independent weather mode, raw0.8 comparison, pattern mode, last saved same-cutoff market favourite, issue/publication/cutoff, model version, hashes and direct-side quote identity status. Missing stages stay visible. Probabilities are copied, not recalibrated in the web application. No quote is called a fill. No P&L is fabricated.

Only exact original-call venue evaluations with receipt/identity proof count in accuracy, separated by model version and test cohort. Conflicting winners are held. No legacy proper scores are invented, and late/unknown timing counts are disclosed. Reading frozen calls is not proof of original raw-checkpoint completeness. Base, weight-fitting and calibration dates are displayed separately.

Checks: `python -m unittest discover -s tests -p test_polytherm_export.py`, `cd web && npm run test:polytherm`, existing route/private-access tests, full typecheck and production build. Real private fixture checks must stay outside the public repository.

## Active-window continuation and missing-call detection

The active UI feed contains up to31 dated reads; this is a display/transfer bound, not a model training-window change. Each advancing snapshot keeps a verified predecessor pointer, and no prior content-addressed file is removed or overwritten. Exact source forecast hashes must remain unchanged on overlapping dates. Older historical accuracy is not silently folded into active-window statistics; the panel labels the actual displayed accuracy dates. A 367th source date can advance normally.

`latestForecastDate` means a date containing original saved forecasts, not just a dated API response. Expected-target warnings inspect that date’s original IDs and primary selections. Empty, run-only, manual-only and incomplete roster responses cannot be reported as a complete current run.
