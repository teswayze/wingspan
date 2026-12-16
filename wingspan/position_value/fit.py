"""Fit a model of a position's value: how many more points will this player score from here?

    python -m wingspan.position_value.fit --games 100000 --players 2

At the end of rounds 1, 2 and 3 of each random-vs-random game, every player's resources are recorded together with the
points they went on to gain (final score minus the score they would have if the game ended right now). One ordinary
least squares fit per round then says what a card in hand, a food, an egg, a bird in each habitat... is worth.

The model's features are in features.py. The coefficients are written to a JSON file (coefficients.json next to this
file, unless --output says otherwise), which inference.py reads.

The values describe the future under *random* play, so they undersell things a good player makes use of. They are a
starting point for a rollout evaluation, not a strategy guide.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import multiprocessing
import os
import random
import sys
import typing as ty
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from wingspan.bots.random_bot import RandomBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.position_value.features import (
    COLUMNS,
    DEFAULT_COEFFICIENTS_PATH,
    FITTED_ROUNDS,
    LINEAR_FEATURES,
    Resources,
)

if ty.TYPE_CHECKING:
    from wingspan.board import PlayerState

Row = tuple[int, Resources, float]  # (round, resources, points gained from here to the end of the game)


def play_and_record(seed: int, num_players: int) -> list[Row]:
    random.seed(seed)
    game = GameState()
    game.setup([RandomBot(f"r{i}") for i in range(num_players)], [core], GoalBoardColor.GREEN)
    snapshots: list[tuple[int, PlayerState, Resources, int]] = []
    for round_number in range(1, 5):
        game.play_round()
        if round_number < 4:
            for player_state in game.player_states:
                snapshots.append(
                    (round_number, player_state, Resources.of(player_state), player_state.end_of_game_score())
                )
    return [
        (round_number, feats, player_state.end_of_game_score() - score_now)
        for round_number, player_state, feats, score_now in snapshots
    ]


def _collect_chunk(args: tuple[int, int, int]) -> list[Row]:
    first_seed, count, num_players = args
    logging.disable(logging.CRITICAL)
    return [row for seed in range(first_seed, first_seed + count) for row in play_and_record(seed, num_players)]


def collect(num_games: int, num_players: int, first_seed: int = 0, chunk: int = 500) -> list[Row]:
    chunks = [(first_seed + start, min(chunk, num_games - start), num_players) for start in range(0, num_games, chunk)]
    with multiprocessing.Pool(os.cpu_count()) as pool:
        return [row for rows in pool.imap(_collect_chunk, chunks) for row in rows]


@dataclass
class Fit:
    round_number: int
    coefficients: np.ndarray  # one per entry of COLUMNS
    standard_errors: np.ndarray
    samples: int
    gain_mean: float
    gain_sd: float
    residual_sd: float
    r_squared: float
    r_squared_held_out: float


def fit_round(rows: list[Row], round_number: int) -> Fit:
    selected = [(feats, gain) for r, feats, gain in rows if r == round_number]
    x = np.array([feats.design_row() for feats, _ in selected])
    y = np.array([gain for _, gain in selected])
    # Train on the first 80% of games and score on the rest (rows are in game order)
    split = int(len(y) * 0.8)
    beta, *_ = np.linalg.lstsq(x[:split], y[:split], rcond=None)
    r2_out = 1 - (y[split:] - x[split:] @ beta).var() / y[split:].var()
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    residual = y - x @ beta
    sigma2 = residual @ residual / (len(y) - x.shape[1])
    # pinv, because bonus_cards is almost always 1 and so nearly collinear with the intercept
    stderr = np.sqrt(np.diag(sigma2 * np.linalg.pinv(x.T @ x)))
    return Fit(
        round_number,
        beta,
        stderr,
        len(y),
        float(y.mean()),
        float(y.std()),
        float(residual.std()),
        float(1 - residual.var() / y.var()),
        float(r2_out),
    )


def marginal_values(fit: Fit, up_to: int = 6) -> dict[str, list[float]]:
    """What the n-th unit of each feature is worth (n = 1..up_to), holding everything else fixed"""
    coefficients = dict(zip(COLUMNS, fit.coefficients))
    result = {}
    for name in LINEAR_FEATURES:
        linear, root = float(coefficients[name]), float(coefficients.get(f"sqrt({name})", 0.0))
        result[name] = [linear + root * (math.sqrt(n) - math.sqrt(n - 1)) for n in range(1, up_to + 1)]
    return result


def fit_report(rows: list[Row]) -> str:
    lines = []
    for round_number in FITTED_ROUNDS:
        fit = fit_round(rows, round_number)
        lines.append(
            f"Round {round_number}: {fit.samples} samples; gain mean {fit.gain_mean:.1f}, sd {fit.gain_sd:.1f}; "
            f"residual sd {fit.residual_sd:.1f}; R^2 {fit.r_squared:.3f} (held out {fit.r_squared_held_out:.3f})"
        )
        for name, coefficient, error in zip(COLUMNS, fit.coefficients, fit.standard_errors):
            lines.append(f"    {name:26s} {coefficient:+8.3f}  (+/- {error:.3f})")
        lines.append("    Value of the 1st, 2nd, 3rd... unit:")
        for name, values in marginal_values(fit).items():
            lines.append(f"      {name:24s} " + " ".join(f"{v:+6.2f}" for v in values))
    return "\n".join(lines)


def write_coefficients(rows: list[Row], num_games: int, num_players: int, path: Path | str) -> None:
    fits = [fit_round(rows, round_number) for round_number in FITTED_ROUNDS]
    data = {
        "columns": COLUMNS,
        "num_games": num_games,
        "num_players": num_players,
        "rounds": {
            str(fit.round_number): {
                "coefficients": [float(c) for c in fit.coefficients],
                "samples": fit.samples,
                "r_squared": fit.r_squared,
                "r_squared_held_out": fit.r_squared_held_out,
            }
            for fit in fits
        },
    }
    with open(path, "w") as file:
        json.dump(data, file, indent=2)
        file.write("\n")


def main(argv: list[str]):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=10_000)
    parser.add_argument("--players", type=int, default=2)
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_COEFFICIENTS_PATH, help="where to write the coefficients"
    )
    args = parser.parse_args(argv)
    rows = collect(args.games, args.players)
    print(fit_report(rows))
    write_coefficients(rows, args.games, args.players, args.output)
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main(sys.argv[1:])
