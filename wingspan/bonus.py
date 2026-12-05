from __future__ import annotations

import typing as ty
from abc import ABC, abstractmethod

if ty.TYPE_CHECKING:
    from wingspan.board import PlayerState


class BonusCard(ABC):
    @property
    def name(self) -> str:
        return type(self).__name__

    @abstractmethod
    def description(self) -> str:
        pass

    @abstractmethod
    def score(self, player_state: PlayerState) -> int:
        pass
