from __future__ import annotations

import typing as ty
from abc import ABC, abstractmethod
from dataclasses import dataclass

if ty.TYPE_CHECKING:
    from wingspan.board import BirdState, PlayerState


@dataclass
class BonusCard(ABC):
    name: str

    @abstractmethod
    def description(self) -> str:
        pass

    @abstractmethod
    def score(self, player_state: PlayerState) -> int:
        pass


def count_birds(player_state: PlayerState, predicate: ty.Callable[[BirdState], bool]) -> int:
    return sum(1 for bird_state in player_state.board.all_birds() if predicate(bird_state))


def points_for_tiers(count: int, tiers: ty.Sequence[tuple[int, int]]) -> int:
    """`tiers` is (minimum count, points) pairs. The highest tier reached is the one that scores."""
    return next((points for minimum, points in sorted(tiers, reverse=True) if count >= minimum), 0)


def _birds(count: int) -> str:
    return f"{count} bird{'s' if count != 1 else ''}"


def describe_tiers(tiers: ty.Sequence[tuple[int, int]], max_count: int | None = None) -> str:
    """Card text for the tiers, e.g. '2 to 3 birds: 3 points' then '4+ birds: 7 points'.

    `max_count` is the most birds that can ever count (5 for a single habitat row). A top tier at that number
    is printed as '5 birds' rather than '5+ birds', as it is on the cards.
    """
    ordered = sorted(tiers)
    lines = []
    for i, (minimum, points) in enumerate(ordered):
        if i + 1 < len(ordered):
            highest = ordered[i + 1][0] - 1
            birds = _birds(minimum) if highest == minimum else f"{minimum} to {highest} birds"
        else:
            birds = _birds(minimum) if minimum == max_count else f"{minimum}+ birds"
        lines.append(f"{birds}: {points} point{'s' if points != 1 else ''}")
    return "\n".join(lines)


@dataclass
class CountBonusCard(BonusCard):
    """Scores a fixed number of points for each bird on your board that matches."""

    predicate: ty.Callable[[BirdState], bool]
    predicate_str: str
    points_each: int

    def description(self) -> str:
        return f"{self.predicate_str}\n{self.points_each} point{'s' if self.points_each != 1 else ''} per bird"

    def score(self, player_state: PlayerState) -> int:
        return count_birds(player_state, self.predicate) * self.points_each


@dataclass
class TieredBonusCard(BonusCard):
    """Scores by how many birds on your board match: the points of the highest tier reached.

    `tiers` is (minimum count, points) pairs in any order. `max_count` only affects the description.
    """

    predicate: ty.Callable[[BirdState], bool]
    predicate_str: str
    tiers: list[tuple[int, int]]
    max_count: int | None = None

    def description(self) -> str:
        return f"{self.predicate_str}\n{describe_tiers(self.tiers, self.max_count)}"

    def score(self, player_state: PlayerState) -> int:
        return points_for_tiers(count_birds(player_state, self.predicate), self.tiers)
