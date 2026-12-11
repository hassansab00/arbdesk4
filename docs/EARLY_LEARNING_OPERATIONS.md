# Early learning and candidate registration handoff

## Weather evidence source checkpoint — deployed in PR #470

`weather_evidence_review.review` audits retained AWC envelopes against their
own saved publication replies. Its dispute builder preserves original identity
and proposes a superseding `disputed` record with a fresh database receipt;
it does not write to production or recover an original maximum. Passing that
narrow review does not establish full-day completeness. Review live changes
and verify subsequent actual reader/learner runs separately.

A day the collector cannot read because a routine report's clock is
unreadable (a valid station prefix with a broken time token, as
`clock_defects` proves it) fails the daily job the first time. The failure
names those reports by fingerprint. A later attempt that stops on exactly
the same reports, which an earlier attempt's own retained replies prove,
is counted as `known_clock_defects` and attention, not as a failure.
Collection carries on every run, so a repaired source still becomes
verified, and no maximum is recorded for the day meanwhile. A different
report, a conflicting version, a SPECI, another station or source, or a
history that cannot be read still fails the job.

The collector's bounded-window proof is retained in the new evidence schema.
It distinguishes successful empty windows from failed, stale, conflicting or
unparseable retrievals, without assuming one report cadence for every airport.
Post-processing reports how many verified facts were accepted as point labels
or excluded for bucket-only/missing truth or mismatched readings. Historical
facts and predictions stay immutable. The shared-weather candidate experiment
and promotion gates remain unchanged.

Private registration completed on 3 Nov. The existing bounded Tick step now
has a registered candidate; capture receipts and prospective scores still
require actual subsequent decisions and settlements. Registration does not
change the production predictor or activate a paper/portfolio strategy.
The operator registration command validates the private artifact before
registration and validates the actual database-reader artifact afterward.
It rejects numeric encoding changes that preserve equality but alter the
fingerprint, mismatched registration receipts and changed cohorts. It never
freezes a historical call or activates a production/paper model.

## Early correction learning evidence — 3 Nov

Early-strength fitting now reports exclusions for original comparison
availability, legacy recipes, incompatible model recipes, morning peak proof,
input/freeze/label chronology, future fits and later duplicates. The counts
travel with each fitted state into the existing validation reports. No new
database reads, schedules, training thresholds, learned weights or serving
rules are introduced. Unknown legacy grids are not reconstructed for learning.

The live saved-comparison replay returns identical eligible rows and fitted
states before and after this diagnostic addition (apart from the new evidence
counts). Controlled tests account for rejected records and verify that legacy
or incompatible comparisons cannot approve an adjustment. Historical calls
remain unchanged. The broader correction review and fitted artifact remain
private; retrospective attribution is not prospective model validation.


# Separate temperature candidate

The direct temperature/uncertainty candidate is documented in
`docs/TEMPERATURE_CANDIDATE.md`. Its capture, eligibility reports, private staged
fits and future validation are separate from production and the existing fixed
shared-weather experiment. An unfitted reference is never labeled learned.

