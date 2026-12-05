from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from wingspan.ability import Ability
from wingspan.food import FoodCost


class Habitat(Enum):
    FOREST = 1
    GRASSLAND = 2
    WETLANDS = 3


class NestType(Enum):
    PLATFORM = 1
    BOWL = 2
    CAVITY = 3
    GROUND = 4
    STAR = 5


@dataclass
class Bird:
    name: str
    habitats: list[Habitat]
    food_cost: FoodCost
    points: int
    nest_type: NestType | None
    nest_size: int
    wingspan: int
    ability: Ability
