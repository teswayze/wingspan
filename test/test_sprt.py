import math
import random

import pytest

from wingspan.bots.sprt import Sprt, Verdict


def run(true_p: float, rng: random.Random, max_pairs: int = 200_000) -> tuple[Verdict, int]:
    """Feed pair scores (the mean of two independent games that A wins with probability true_p) until it decides"""
    sprt = Sprt()
    for _ in range(max_pairs):
        sprt.add(((rng.random() < true_p) + (rng.random() < true_p)) / 2)
        if sprt.verdict != Verdict.CONTINUE:
            break
    return sprt.verdict, sprt.n


def test_bounds_for_five_percent_errors():
    sprt = Sprt()
    assert sprt.lower_bound == pytest.approx(math.log(0.05 / 0.95))
    assert sprt.upper_bound == pytest.approx(math.log(0.95 / 0.05))


def test_it_never_decides_before_min_samples():
    sprt = Sprt(min_samples=30)
    for _ in range(29):
        sprt.add(1.0)
    assert sprt.verdict == Verdict.CONTINUE
    sprt.add(1.0)
    assert sprt.verdict == Verdict.H1


def test_llr_is_zero_halfway_between_the_hypotheses_and_grows_with_evidence():
    sprt = Sprt()
    for score in [0.505, 0.505]:
        sprt.add(score)
    assert sprt.llr == pytest.approx(0.0)
    better = Sprt()
    for score in [1, 0, 1, 1, 0.5, 1]:
        better.add(score)
    assert better.llr > 0


def test_identical_samples_dont_divide_by_zero():
    sprt = Sprt()
    for _ in range(100):
        sprt.add(0.5)
    assert sprt.verdict == Verdict.H0


def test_a_clearly_better_bot_is_accepted_quickly():
    verdict, pairs = run(0.60, random.Random(1))
    assert verdict == Verdict.H1 and pairs < 1000


def test_a_clearly_worse_bot_is_rejected_quickly():
    verdict, pairs = run(0.40, random.Random(2))
    assert verdict == Verdict.H0 and pairs < 1000


def test_error_rates_are_roughly_as_advertised():
    rng = random.Random(3)
    false_positives = sum(run(0.50, rng)[0] == Verdict.H1 for _ in range(300))
    false_negatives = sum(run(0.51, rng)[0] == Verdict.H0 for _ in range(300))
    # alpha = beta = 0.05, and the normal approximation is a little loose, so allow plenty of slack
    assert false_positives / 300 < 0.10
    assert false_negatives / 300 < 0.12
