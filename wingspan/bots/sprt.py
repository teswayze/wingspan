"""A sequential probability ratio test (SPRT) for "is bot A better than bot B?".

Each sample is a score in [0, 1]: for one game, 1 for a win, 0.5 for a tie and 0 for a loss; for a pair of games played
from the same seed with the seats swapped, the mean of the two. The test compares H0: the mean score is `p0` against
H1: it is `p1`, and stops as soon as the evidence is strong enough either way, so a bot that is clearly better (or
clearly not) needs far fewer games than a fixed-size test.

The log-likelihood ratio uses a normal approximation with the sample's own variance (the "GSPRT" used by chess engine
testing). Using the empirical variance of pair scores means the correlation between the two games of a pair is accounted
for, instead of being assumed away. The approximation is poor for very few samples, hence `min_samples`.
"""

import math
from dataclasses import dataclass
from enum import Enum


class Verdict(Enum):
    CONTINUE = "keep playing"
    H0 = "no evidence A beats B by the margin (H0 accepted)"
    H1 = "A beats B by at least the margin (H1 accepted)"


@dataclass
class Sprt:
    p0: float = 0.50
    p1: float = 0.51
    alpha: float = 0.05  # chance of accepting H1 when H0 is true
    beta: float = 0.05  # chance of accepting H0 when H1 is true
    min_samples: int = 30
    n: int = 0
    total: float = 0.0
    total_squares: float = 0.0

    def add(self, score: float):
        self.n += 1
        self.total += score
        self.total_squares += score * score

    @property
    def mean(self) -> float:
        return self.total / self.n if self.n else 0.5

    @property
    def variance(self) -> float:
        if self.n < 2:
            return 0.25
        mean = self.mean
        # Floored, so that a run of identical samples can't produce a division by zero
        return max((self.total_squares / self.n - mean * mean) * self.n / (self.n - 1), 1e-3)

    @property
    def llr(self) -> float:
        """Log-likelihood ratio of H1 to H0 given everything added so far"""
        if self.n == 0:
            return 0.0
        return self.n * (self.p1 - self.p0) * (2 * self.mean - self.p0 - self.p1) / (2 * self.variance)

    @property
    def lower_bound(self) -> float:
        return math.log(self.beta / (1 - self.alpha))

    @property
    def upper_bound(self) -> float:
        return math.log((1 - self.beta) / self.alpha)

    @property
    def verdict(self) -> Verdict:
        if self.n < self.min_samples:
            return Verdict.CONTINUE
        if self.llr >= self.upper_bound:
            return Verdict.H1
        if self.llr <= self.lower_bound:
            return Verdict.H0
        return Verdict.CONTINUE
