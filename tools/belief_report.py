"""Fit the belief map on every call settled before today and print the pooled bins.

Was belief.py's __main__ report. It moved here on 23 Dec because it reads
every call's ladder, and the older ladders now come from the private
archive's call_record files (scripts/call_record_history.py): a module that
reads the archive makes every job that imports it a reader, and the hourly
tick imports belief.

  PYTHONPATH=scripts:tools python tools/belief_report.py

With the archive pruned below the calls asked for, it needs the private
mount (private_capture_prepare --with-history call_record), or it refuses
rather than print a fit over part of the history.
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import belief  # noqa: E402
import call_record_history  # noqa: E402


def main():
    from common import rest, rest_all
    today = dt.datetime.now(dt.timezone.utc).date()
    # Every call: the call record's rows and the archive's for the calls it
    # no longer holds.
    cps = call_record_history.read(
        "checkpoint_call_record",
        {"select": "checkpoint_id,city_key,target_date,checkpoint,probs",
         "target_date": f"lt.{today}"}, rest_fn=rest, rest_all_fn=rest_all, order="checkpoint_id.asc")
    outs = rest_all("fact_checkpoint_outcome",
                    {"select": "checkpoint_id,winner_band_id,ladder_has_winner"},
                    order="checkpoint_id.asc")
    table = belief.fit(cps, outs, today)
    print(f"{table['version']}: {table['n']} settled buckets from "
          f"{len(cps)} checkpoints before {today}, {len(outs)} outcomes")
    for k, (w, n) in sorted(table["bins"].get("pooled", {}).items(), key=lambda x: int(x[0])):
        lo = int(k) * belief.BIN_WIDTH
        print(f"  p_model {lo:.2f}-{lo + belief.BIN_WIDTH:.2f}: won {w:.0f}/{n}"
              f"{'' if n >= belief.N_MIN else '  (under N_MIN, stays on the prior)'}")


if __name__ == "__main__":
    main()
