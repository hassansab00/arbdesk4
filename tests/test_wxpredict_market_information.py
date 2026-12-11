"""A served call is credited only with what the prices did not already know.

tools/wxpredict/market_information.py replays saved first calls: every date is
scored with exponents fitted on earlier dates only (rule 11), and a call that
copies the book, or guesses, is not reported as adding information.
"""
import math
import pathlib
import random
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from wxpredict import market_information as mi  # noqa: E402

BANDS = [f"b{i}" for i in range(5)]


def ladder(weights):
    total = sum(weights.values())
    return {k: v / total for k, v in weights.items()}


def synthetic(model_skill, market_skill, dates=16, per_date=8, seed=5):
    """{date: [(market, model, winner)]} where each side puts `skill` on the winner."""
    rng = random.Random(seed)
    out = {}
    for d in range(dates):
        rows = []
        for _ in range(per_date):
            winner = rng.choice(BANDS)
            market = ladder({k: rng.uniform(.5, 1.5) + (market_skill if k == winner else 0) for k in BANDS})
            model = ladder({k: rng.uniform(.5, 1.5) + (model_skill if k == winner else 0) for k in BANDS})
            rows.append((market, model, winner))
        out[f"2026-10-{d + 1:02d}"] = rows
    return out


def test_a_call_that_knows_nothing_beyond_the_price_is_not_credited():
    r = mi.replay(synthetic(model_skill=0.0, market_skill=3.0))
    assert r["scored_dates"] == 16 - mi.MIN_FIT_DATES
    assert r["verdict"] == "no measured information beyond the price"
    assert r["model_adds_over_market"]["ci90"][0] <= 0


def test_a_call_that_knows_more_than_the_price_is_credited():
    r = mi.replay(synthetic(model_skill=6.0, market_skill=0.5))
    assert r["verdict"] == "call adds information beyond the price"
    assert r["model_adds_over_market"]["ci90"][0] > 0
    assert r["fitted_last"]["b"] > 0
    assert r["nll"]["fused"] < r["nll"]["tempered_market"]


def test_a_date_is_scored_only_with_exponents_fitted_before_it():
    data = synthetic(model_skill=2.0, market_skill=2.0, dates=13)
    before = mi.replay(data)
    later = dict(data)
    # A later date that would pull every fit toward the model changes nothing
    # already scored.
    later["2026-10-30"] = [(ladder({k: 1 for k in BANDS}), ladder({k: 50 if k == "b0" else 1 for k in BANDS}), "b0")] * 40
    after = mi.replay(later)
    assert after["scored_dates"] == before["scored_dates"] + 1
    assert after["fitted_first"] == before["fitted_first"]
    assert mi.replay({d: data[d] for d in sorted(data)[:mi.MIN_FIT_DATES]})["verdict"] == "insufficient dates"


def test_the_fused_score_is_a_proper_renormalised_ladder():
    q = ladder({"a": 1, "b": 3})
    p = ladder({"a": 3, "b": 1})
    assert mi.nll(q, p, "b", 1.0, 0.0) == pytest.approx(-math.log(.75))
    assert mi.nll(q, p, "b", 0.0, 1.0) == pytest.approx(-math.log(.25))
    assert mi.nll(q, p, "a", 1.0, 1.0) == pytest.approx(-math.log(.5))


def test_a_call_that_copies_the_price_is_not_credited_for_tempering_it():
    copied = ladder({"a": .55, "b": .45})
    data = {f"2026-10-{d + 1:02d}": [(copied, copied, "a")] for d in range(16)}
    r = mi.replay(data)
    assert r["model_adds_over_market"]["mean"] == pytest.approx(0, abs=1e-9)
    assert r["verdict"] == "no measured information beyond the price"


def test_prices_are_the_banked_book_mark_and_never_call_a_bucket_impossible():
    book = {"a": {"bid": .2, "ask": .3, "last": .9},       # two-sided: the mid
            "b": {"bid": .9, "ask": None, "last": .5},     # bid only: max(last, bid)
            "c": {"bid": None, "ask": .05, "last": .2}}    # ask only: min(last, ask)
    q = mi.mid_prices(book, {"a", "b", "c"})
    assert sum(q.values()) == pytest.approx(1)
    assert q["b"] / q["a"] == pytest.approx(.9 / .25) and q["c"] / q["a"] == pytest.approx(.05 / .25)
    tiny = mi.mid_prices({"a": {"bid": .99, "ask": 1}, "b": {"bid": 0, "ask": 0, "last": None}}, {"a", "b"})
    assert tiny["b"] > 0
    assert mi.mid_prices(book, {"a", "b"}) is None          # a different ladder
    assert mi.mid_prices({"a": {"ask": .5}, "b": {"bid": .4, "ask": .5}}, {"a", "b"}) is None  # unpriced


def test_only_settled_first_calls_with_a_complete_book_are_read():
    book = {"a": {"bid": .5, "ask": .6}, "b": {"bid": .3, "ask": .4}}
    base = {"city_key": "london", "target_date": "2026-10-13", "checkpoint": "d1_eve",
            "probs": {"a": .7, "b": .3}, "market": book}
    first = dict(base, checkpoint_id="1", decided_at="2026-10-12T16:00:00Z")
    later = dict(base, checkpoint_id="2", decided_at="2026-10-12T17:00:00Z", probs={"a": .1, "b": .9})
    other = dict(base, checkpoint_id="3", decided_at="2026-10-12T16:00:00Z", city_key="paris")
    unsettled = dict(base, checkpoint_id="4", decided_at="2026-10-12T16:00:00Z", city_key="rome")
    off_ladder = dict(base, checkpoint_id="5", decided_at="2026-10-12T16:00:00Z", city_key="oslo",
                      market={"a": {"bid": .5}})
    outcomes = [{"checkpoint_id": "1", "winner_band_id": "a", "market_complete": "True"},
                {"checkpoint_id": "2", "winner_band_id": "a", "market_complete": "True"},
                {"checkpoint_id": "3", "winner_band_id": "a", "market_complete": "False"},
                {"checkpoint_id": "4", "winner_band_id": "", "market_complete": "True"},
                {"checkpoint_id": "5", "winner_band_id": "a", "market_complete": "True"}]
    data, excluded = mi.calls([later, first, other, unsettled, off_ladder], outcomes)
    (rows,) = data["d1_eve"].values()
    assert len(rows) == 1 and rows[0][1]["a"] == pytest.approx(.7) and rows[0][2] == "a"
    assert excluded == {"market_incomplete": 1, "not_settled": 1, "no_matching_book": 1}


def test_the_report_is_never_written_into_the_repository(tmp_path):
    with pytest.raises(SystemExit):
        mi.main(["--root", str(tmp_path), "--out", str(ROOT / "data" / "eval" / "x.json")])
    out = tmp_path / "report.json"
    assert mi.main(["--root", str(tmp_path), "--out", str(out)]) == 0
    assert out.exists()
