from __future__ import annotations

import logging
import typing as ty
from abc import ABC, abstractmethod

if ty.TYPE_CHECKING:
    from wingspan.bird import Bird
    from wingspan.game import PlayerView

_LOGGER = logging.getLogger(__name__)


class Player(ABC):
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    def decide(self, prompt: str, options: list[str]) -> str:
        pass

    def decide_if_multiple(self, prompt: str, options: list[str]) -> str:
        assert len(options) > 0
        if len(options) == 1:
            self.receive_whisper(f'{prompt} Only option: {options[0]}')
            return options[0]
        return self.decide(prompt, options)

    def decide_on_bird_to_remove(self, prompt: str, birds: list[Bird]) -> Bird:
        bird_name = self.decide_if_multiple(prompt, [bird.name for bird in birds])
        bird = next(bird for bird in birds if bird.name == bird_name)
        birds.remove(bird)
        return bird

    def decide_yes_no(self, prompt: str) -> bool:
        return self.decide(prompt, ["YES", "NO"]) == "YES"

    def receive_whisper(self, message: str):
        """A user player should hear this message but bots won't care"""

    def set_game_view_handle(self, view_handle: ty.Callable[[Player], PlayerView]):
        """If the player wants to look at the games state they should record it here"""
