# Preservation-only outage recovery

The manual intraday recovery flag previously refitted MOS alone. After an
extended outage, the source corrections were still stale and recent station
labels were absent. The forward refresh correctly refused to manufacture
corrected forecasts, and the probability stage produced no priced bands.

The opt-in recovery chain now ingests three recent days of real station
observations, refreshes five days of feature cache, refits source corrections
and widths, then refits MOS. Each recovery stage depends on its predecessor's
success. A failed recovery fit cannot advance the forward-refresh step.
The normal clock cadence and model formulas, fit bounds, validation rules,
frozen calls and strategy configuration remain unchanged. A recovery dry run
does not execute the observation/cache/refit writes.

The private evidence capacity migration gives collection a bounded temporary
64 MiB ceiling after private preservation and offline restore verification.
It changes no rows or authorization boundary. The capacity function remains
an invoker function, service-only, and explicitly reports temporary_bridge=true
and cold_tier_ready=false. This is continuity headroom, not a completed cold
reader, database compaction or evidence of free-tier readiness.
