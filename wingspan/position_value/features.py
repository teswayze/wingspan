"""What the position-value model looks at: the resources a player has, and how they become a row of the model.

Shared by fit.py (which learns the coefficients) and inference.py (which uses them), and free of numpy so that a bot
can import it.

Every resource enters twice, linearly and as its square root, so that the first food or card is worth more than the
fifth. The exception is the number of bonus cards, which is almost always 1 and so can only carry a linear term.
"""

from __future__ import annotations

import math
import typing as ty
from pathlib import Path

from wingspan.ability import AbilityColor
from wingspan.bird import Habitat

if ty.TYPE_CHECKING:
    from wingspan.board import PlayerState

LINEAR_FEATURES = [
    "food",
    "hand",
    "bonus_cards",
    "birds_forest",
    "birds_grassland",
    "birds_wetlands",
    "brown_or_pink_birds",  # the birds whose power keeps paying out, as opposed to white ones that act once
    "free_nest_space",
    "eggs",
]
SQRT_FEATURES = [name for name in LINEAR_FEATURES if name != "bonus_cards"]
COLUMNS = ["intercept"] + LINEAR_FEATURES + [f"sqrt({name})" for name in SQRT_FEATURES]

# Where fit.py writes the coefficients and inference.py reads them by default
DEFAULT_COEFFICIENTS_PATH = Path(__file__).with_name("coefficients.json")

# The model is fitted at the end of rounds 1, 2 and 3. After round 4 the game is over and there is nothing left to gain.
FITTED_ROUNDS = (1, 2, 3)


def features(player_state: PlayerState) -> dict[str, float]:
    """The resources the model uses, for one player"""
    board = player_state.board
    birds = board.all_birds()
    colors = [bird_state.bird.ability.ability_color() for bird_state in birds]
    return {
        "food": len(player_state.food),
        "hand": len(player_state.birds_in_hand),
        "bonus_cards": len(player_state.bonus_cards),
        "birds_forest": len(board.rows[Habitat.FOREST]),
        "birds_grassland": len(board.rows[Habitat.GRASSLAND]),
        "birds_wetlands": len(board.rows[Habitat.WETLANDS]),
        "brown_or_pink_birds": colors.count(AbilityColor.BROWN) + colors.count(AbilityColor.PINK),
        "free_nest_space": sum(b.bird.nest_size - b.eggs for b in birds),
        "eggs": board.num_eggs(),
    }


def design_row(feats: dict[str, float]) -> list[float]:
    """One value per entry of COLUMNS: the intercept, each feature, then the square root of each but bonus_cards"""
    return [1.0] + [feats[name] for name in LINEAR_FEATURES] + [math.sqrt(feats[name]) for name in SQRT_FEATURES]
