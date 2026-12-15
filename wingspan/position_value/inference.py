"""Predict how many more points a player will score, from the coefficients that fit.py wrote.

    model = PositionValueModel.from_file()
    model.expected_final_score(player_state, round_number=2)  # a position at the end of round 2

Plain Python, so it is cheap to call from inside a rollout.
"""

from __future__ import annotations

import json
import typing as ty
from pathlib import Path

from wingspan.position_value.features import (
    COLUMNS,
    DEFAULT_COEFFICIENTS_PATH,
    FITTED_ROUNDS,
    design_row,
    features,
)

if ty.TYPE_CHECKING:
    from wingspan.board import PlayerState


class PositionValueModel:
    def __init__(self, coefficients_by_round: dict[int, list[float]]):
        for round_number in FITTED_ROUNDS:
            if round_number not in coefficients_by_round:
                raise ValueError(f"No coefficients for round {round_number}")
            if len(coefficients_by_round[round_number]) != len(COLUMNS):
                raise ValueError(f"Round {round_number} has the wrong number of coefficients")
        self.coefficients_by_round = coefficients_by_round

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

    def expected_gain(self, player_state: PlayerState, round_number: int) -> float:
        """Points the player is expected to add between the end of `round_number` and the end of the game"""
        if round_number < 1:
            raise ValueError("The model describes positions at the end of a round, starting from round 1")
        if round_number not in self.coefficients_by_round:
            return 0.0  # the game is over after round 4
        row = design_row(features(player_state))
        return sum(coefficient * value for coefficient, value in zip(self.coefficients_by_round[round_number], row))

    def expected_final_score(self, player_state: PlayerState, round_number: int) -> float:
        """The score if the game ended now, plus the expected gain"""
        return player_state.end_of_game_score() + self.expected_gain(player_state, round_number)
