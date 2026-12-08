from __future__ import annotations

import logging
import typing as ty
from abc import ABC, abstractmethod
from enum import Enum

if ty.TYPE_CHECKING:
    from wingspan.board import BirdState, PlayerState
    from wingspan.game import GameState

_LOGGER = logging.getLogger(__name__)


class AbilityType(Enum):
    FLOCK = 1
    HUNT = 2


class AbilityColor(Enum):
    BROWN = 1
    PINK = 2
    WHITE = 3


class Ability(ABC):
    @abstractmethod
    def description(self) -> str:
        pass

    def ability_type(self) -> AbilityType | None:
        return None

    @abstractmethod
    def ability_color(self) -> AbilityColor:
        pass

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        """
        Players are never offered a power that can't do anything, such as laying an egg when every nest is full or
        tucking a card from an empty hand.
        """
        return True

    @abstractmethod
    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        pass


class Trigger:
    def __init__(self):
        self.registered_birds: list[tuple[BirdState, PlayerState]] = []

    def register(self, bird_state: BirdState, player_state: PlayerState):
        assert bird_state.bird.ability.ability_color() == AbilityColor.PINK, (
            "Only pink abilities can be registered for triggers"
        )
        self.registered_birds.append((bird_state, player_state))

    def __call__(self, game_state: GameState):
        for bird_state, player_state in self.registered_birds:
            if (
                bird_state.pink_available
                and bird_state.bird.ability.can_activate(bird_state, player_state, game_state)
                and player_state.player.decide_yes_no(f"Activate {bird_state.bird.name} ability?")
            ):
                _LOGGER.info(f"Activating {bird_state.bird.name} ability for {player_state.player.name()}")
                bird_state.bird.ability.activate(bird_state, player_state, game_state)
                bird_state.pink_available = False  # Only activate once between turns


class PinkAbility(Ability, ABC):
    def ability_color(self) -> AbilityColor:
        return AbilityColor.PINK

    @abstractmethod
    def trigger(self, game_state: GameState) -> Trigger:
        pass
