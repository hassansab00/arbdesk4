"""The day's old rows leave at 14:36 and 20:36 UTC too (2 Jan), by the same verified path as at night."""
import re
from pathlib import Path

import yaml

import archive_observations as ao
import private_retirement as pr

ROOT = Path(__file__).resolve().parents[1]
JOB = yaml.safe_load((ROOT / ".github/workflows/pipeline_intraday.yml").read_text())["jobs"]["daytime_retirement"]
RUN = JOB["steps"][-1]["run"]
OFF_HOURS = {"pipeline_daily.yml", "backtest.yml", "private_history_proof.yml"}
NAMES = re.search(r"--tables (\S+)", RUN).group(1).split(",")


def test_it_retires_only_after_the_cycle_and_only_while_the_switch_is_on():
    assert JOB["needs"] == "intraday"
    assert "vars.AD4_PRIVATE_RETIREMENT == 'on'" in JOB["if"] and "dry_run != 'true'" in JOB["if"]
    assert JOB["concurrency"] == {"group": "ad4-private-archive-writer", "cancel-in-progress": False}
    assert "private_retirement.py retire" in RUN and "--keep-days" not in RUN


def test_the_night_and_monday_hours_are_left_alone():
    gate = JOB["steps"][0]
    assert gate["id"] == "hour" and "14|20)" in gate["run"]
    assert all(s["if"] == "${{ !cancelled() && steps.hour.outputs.due == 'yes' }}" for s in JOB["steps"][1:])


def test_every_dataset_has_an_hourly_window_and_no_clocked_job_reads_it():
    """A whole-day dataset has nothing new to give up at 14:36; a read one would need its readers to re-mount."""
    for name in NAMES:
        spec = ao.TABLES[name]
        assert not spec.get("whole_utc_days") and not spec.get("cutoff_is_date"), name
        assert spec["keep_days"] >= 1, name
    assert pr.retirable(NAMES) == dict.fromkeys(NAMES)
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        mounted = set(",".join(pr.HISTORY_ARG.findall(path.read_text())).split(","))
        # Each of these ends hours before 14:36 or runs only on demand; the
        # backtest in them refuses a date the cut moved under.
        assert path.name in OFF_HOURS or not mounted & set(NAMES), path.name


def test_the_prunes_keep_their_order():
    assert pr.prune_order(NAMES)[:3] == ["ladders", "books", "edges"]
