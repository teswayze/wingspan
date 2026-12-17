"""What the position-value model looks at: the resources a player has, and how they become a row of the model.

Shared by fit.py (which learns the coefficients) and inference.py (which uses them), and free of numpy so that a bot
can import it.

Every resource enters twice, linearly and as its square root, so that the first food or card is worth more than the
fifth. The exception is the number of bonus cards, which is almost always 1 and so can only carry a linear term.

`Resources` is a plain value, not a view of a PlayerState, so a bot can ask about a position that doesn't exist yet:
`resources.plus(food=2, hand=-1)` is what the player would have after gaining two food and discarding a card.
"""

from __future__ import annotations

import dataclasses
import math
import typing as ty
from dataclasses import dataclass
from pathlib import Path

from wingspan.ability import AbilityColor
from wingspan.bird import Habitat

if ty.TYPE_CHECKING:
    from wingspan.bird import Bird
    from wingspan.board import Board, PlayerState, PublicPlayerState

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

HABITAT_FEATURE = {
    Habitat.FOREST: "birds_forest",
    Habitat.GRASSLAND: "birds_grassland",
    Habitat.WETLANDS: "birds_wetlands",
}

# Where fit.py writes the coefficients and inference.py reads them by default
DEFAULT_COEFFICIENTS_PATH = Path(__file__).with_name("coefficients.json")

# The model is fitted at the end of rounds 1, 2 and 3. After round 4 the game is over and there is nothing left to gain.
FITTED_ROUNDS = (1, 2, 3)


def is_repeating_power(bird: Bird) -> bool:
    """Brown and pink powers keep paying out; white ones act once when the bird is played"""
    return bird.ability.ability_color() in (AbilityColor.BROWN, AbilityColor.PINK)


@dataclass(frozen=True)
class Resources:
    food: int = 0
    hand: int = 0
    bonus_cards: int = 0
    birds_forest: int = 0
    birds_grassland: int = 0
    birds_wetlands: int = 0
    brown_or_pink_birds: int = 0
    free_nest_space: int = 0
    eggs: int = 0

    @classmethod
    def of(cls, player_state: PlayerState) -> Resources:
        return cls._from_board(
            player_state.board,
            food=len(player_state.food),
            hand=len(player_state.birds_in_hand),
            bonus_cards=len(player_state.bonus_cards),
        )

    @classmethod
    def of_public(cls, public: PublicPlayerState) -> Resources:
        """An opponent's resources as far as anyone can see them: the sizes of the hidden hands, and the whole board"""
        return cls._from_board(
            public.board, food=len(public.food), hand=public.num_birds_in_hand, bonus_cards=public.num_bonus_cards
        )

    @classmethod
    def _from_board(cls, board: Board, food: int, hand: int, bonus_cards: int) -> Resources:
        birds = board.all_birds()
        return cls(
            food=food,
            hand=hand,
            bonus_cards=bonus_cards,
            birds_forest=len(board.rows[Habitat.FOREST]),
            birds_grassland=len(board.rows[Habitat.GRASSLAND]),
            birds_wetlands=len(board.rows[Habitat.WETLANDS]),
            brown_or_pink_birds=sum(is_repeating_power(bird_state.bird) for bird_state in birds),
            free_nest_space=sum(b.bird.nest_size - b.eggs for b in birds),
            eggs=board.num_eggs(),
        )

    def can_change(self, **changes: int) -> bool:
        """Whether `plus` would accept these changes"""
        return all(getattr(self, name) + change >= 0 for name, change in changes.items())

    def plus(self, **changes: int) -> Resources:
        """These resources with each named one changed by the given amount (negative to lose some)"""
        unknown = set(changes) - set(LINEAR_FEATURES)
        if unknown:
            raise ValueError(f"Not resources: {sorted(unknown)}")
        result = dataclasses.replace(self, **{name: getattr(self, name) + change for name, change in changes.items()})
        negative = [name for name in changes if getattr(result, name) < 0]
        if negative:
            raise ValueError(f"Can't have fewer than 0 of {negative} (from {self} changed by {changes})")
        return result

    def design_row(self) -> list[float]:
        """One value per entry of COLUMNS: the intercept, each feature, then the square root of each but bonus_cards"""
        return (
            [1.0]
            + [getattr(self, name) for name in LINEAR_FEATURES]
            + [math.sqrt(getattr(self, name)) for name in SQRT_FEATURES]
        )
