"""Predict how many more points a player will score, from the coefficients that fit.py wrote.

    model = PositionValueModel.from_file()
    model.value(Resources.of(player_state), round_number=2)  # a position at the end of round 2
    model.delta(resources, 2, food=+2, hand=-1)  # what gaining two food and discarding a card would change

Plain Python, so it is cheap to call from inside a rollout. `delta` only touches the terms of the resources that
change, so comparing a handful of possible moves costs about as much as evaluating one position.
"""

from __future__ import annotations

import json
import math
import typing as ty
from dataclasses import dataclass
from pathlib import Path

from wingspan.position_value.features import (
    COLUMNS,
    DEFAULT_COEFFICIENTS_PATH,
    FITTED_ROUNDS,
    LINEAR_FEATURES,
    SQRT_FEATURES,
    Resources,
)

if ty.TYPE_CHECKING:
    from wingspan.board import PlayerState


@dataclass(frozen=True)
class _RoundTerms:
    """One round's coefficients, indexed by resource name"""

    intercept: float
    linear: dict[str, float]
    root: dict[str, float]  # no entry for a resource without a square-root term

    @classmethod
    def from_coefficients(cls, coefficients: list[float]) -> _RoundTerms:
        by_column = dict(zip(COLUMNS, coefficients, strict=True))
        return cls(
            by_column["intercept"],
            {name: by_column[name] for name in LINEAR_FEATURES},
            {name: by_column[f"sqrt({name})"] for name in SQRT_FEATURES},
        )


class PositionValueModel:
    def __init__(self, coefficients_by_round: dict[int, list[float]]):
        for round_number in FITTED_ROUNDS:
            if round_number not in coefficients_by_round:
                raise ValueError(f"No coefficients for round {round_number}")
            if len(coefficients_by_round[round_number]) != len(COLUMNS):
                raise ValueError(f"Round {round_number} has the wrong number of coefficients")
        self.coefficients_by_round = coefficients_by_round
        self._terms = {r: _RoundTerms.from_coefficients(c) for r, c in coefficients_by_round.items()}

    @classmethod
    def from_file(cls, path: Path | str = DEFAULT_COEFFICIENTS_PATH) -> PositionValueModel:
        with open(path) as file:
            data = json.load(file)
        if data["columns"] != COLUMNS:
            raise ValueError(
                f"{path} was fitted with different features ({data['columns']}) than features.py now has; "
                "run `python -m wingspan.position_value.fit` again"
            )
        return cls({int(round_number): fit["coefficients"] for round_number, fit in data["rounds"].items()})

    def _terms_for(self, round_number: int) -> _RoundTerms | None:
        if round_number < 1:
            raise ValueError("The model describes positions at the end of a round, starting from round 1")
        return self._terms.get(round_number)  # None after the last round: the game is over, nothing is left to gain

    def value(self, resources: Resources, round_number: int) -> float:
        """Points expected to be added between the end of `round_number` and the end of the game"""
        terms = self._terms_for(round_number)
        if terms is None:
            return 0.0
        total = terms.intercept
        for name, coefficient in terms.linear.items():
            total += coefficient * getattr(resources, name)
        for name, coefficient in terms.root.items():
            total += coefficient * math.sqrt(getattr(resources, name))
        return total

    def delta(self, resources: Resources, round_number: int, **changes: int) -> float:
        """How much `value` would change if the named resources changed by the given amounts (negative to lose some)"""
        terms = self._terms_for(round_number)
        after = resources.plus(**changes)  # also checks the names and that nothing goes below zero
        if terms is None:
            return 0.0
        total = 0.0
        for name, change in changes.items():
            total += terms.linear[name] * change
            if name in terms.root:
                total += terms.root[name] * (math.sqrt(getattr(after, name)) - math.sqrt(getattr(resources, name)))
        return total

    def expected_gain(self, player_state: PlayerState, round_number: int) -> float:
        """`value` of a player's actual position"""
        return self.value(Resources.of(player_state), round_number)

    def expected_final_score(self, player_state: PlayerState, round_number: int) -> float:
        """The score if the game ended now, plus the expected gain"""
        return player_state.end_of_game_score() + self.expected_gain(player_state, round_number)
