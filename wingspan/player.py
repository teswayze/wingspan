from __future__ import annotations

import typing as ty
from abc import ABC, abstractmethod
from enum import Enum

if ty.TYPE_CHECKING:
    from wingspan.bird import Bird
    from wingspan.board import BirdState, PlayerState
    from wingspan.bonus import BonusCard
    from wingspan.game import PlayerView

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
