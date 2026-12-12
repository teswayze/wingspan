from __future__ import annotations

import typing as ty
from abc import ABC, abstractmethod
from enum import Enum

if ty.TYPE_CHECKING:
    from wingspan.bird import Bird
    from wingspan.board import BirdState, PlayerState
    from wingspan.bonus import BonusCard
    from wingspan.game import GameState, PlayerView

    # All these types have a 'name' attribute
    TypeWithName = ty.TypeVar("TypeWithName", bound=Bird | BonusCard | BirdState | PlayerState | Enum)


class BinaryAnswer(Enum):
    YES = 1
    NO = 2


class Player(ABC):
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    def decide(self, prompt: str, options: list[TypeWithName]) -> TypeWithName:
        pass

    def total_time(self) -> float:
        return -1

    def decide_if_multiple(self, prompt: str, options: list[TypeWithName]) -> TypeWithName:
        assert len(options) > 0
        if len(options) == 1:
            self.receive_whisper(f"{prompt} Only option: {options[0].name}")
            return options[0]
        return self.decide(prompt, options)

    def decide_on_item_to_remove(self, prompt: str, items: list[TypeWithName]) -> TypeWithName:
        item = self.decide_if_multiple(prompt, items)
        items.remove(item)
        return item

    def decide_yes_no(self, prompt: str) -> bool:
        return self.decide(prompt, [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.YES

    def receive_whisper(self, message: str):
        """A user player should hear this message but bots won't care"""

    def set_game_view_handle(self, view_handle: ty.Callable[[Player], PlayerView]):
        """If the player wants to look at the games state they should record it here"""

    def attach_game_state(self, game_state: GameState):
        """The real game state, including hidden information. Only for bots that simulate the game (e.g. by forking
        the process); honest players should use the view handle above."""

    def game_over(self, final_scores: list[tuple[Player, int]]):
        """Called on every player when the game ends normally, with every player's final score"""

    def game_aborted(self, error: BaseException):
        """Called on every player if the game ends with an exception (which is then re-raised)"""
