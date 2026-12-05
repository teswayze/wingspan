import logging
import random
import typing as ty
from abc import ABC, abstractmethod
from enum import Enum

from wingspan.player import Player

_LOGGER = logging.getLogger(__name__)


class Food(Enum):
    """Enum class representing different types of food in the Wingspan game."""
    WORM = 1
    SEED = 2
    FRUIT = 3
    FISH = 4
    MOUSE = 5


class FoodDie(Enum):
    """Enum class representing the faces of a food die in the Wingspan game."""
    WORM = Food.WORM
    SEED = Food.SEED
    FRUIT = Food.FRUIT
    FISH = Food.FISH
    MOUSE = Food.MOUSE
    WORM_OR_SEED = (Food.WORM, Food.SEED)

    def meets_restriction(self, restriction: list[Food] | None) -> bool:
        return (
            restriction is None or
            self.value in restriction or
            (isinstance(self.value, tuple) and len(set(self.value).intersection(restriction)) > 0)
        )


class Birdfeeder:
    def __init__(self):
        """Initialize the Birdfeeder with a random set of food dice."""
        self.reset()

    def reset(self):
        self.dice = [random.choice(list(FoodDie)) for _ in range(5)]
        _LOGGER.info(f"Birdfeeder reset: {' '.join([die.name for die in self.dice])}")

    def can_reset(self) -> bool:
        """Possible if all die are showing the same face"""
        return len(set(self.dice)) == 1

    @ty.overload
    def gain_food(self, player: Player, restriction: None = None) -> Food:
        ...

    def gain_food(self, player: Player, restriction: list[Food] | None = None) -> Food | None:
        """Gain food from the birdfeeder based on the player's choice."""
        options = [die.name for die in set(self.dice) if die.meets_restriction(restriction)]
        question = "Choose a food type to gain"
        if self.can_reset():
            if len(options) > 0:
                question = f"Gain {options[0]} or reset the birdfeeder"
                options.append("RESET")
            else:
                self.reset()
                return self.gain_food(player, restriction=restriction)

        if len(options) == 0:
            assert restriction is not None, "No restriction but also no food options"
            _LOGGER.info(f"No food available matching {'/'.join(food.name for food in restriction)}")
            return None
        decision = player.decide_if_multiple(question, options)

        if decision == "RESET":
            self.reset()
            return self.gain_food(player, restriction=restriction)

        chosen_die = FoodDie[decision]
        self.dice.remove(chosen_die)
        if len(self.dice) == 0:
            self.reset()

        if isinstance(chosen_die.value, tuple):
            if restriction is None:
                options = [food.name for food in chosen_die.value]
            else:
                options = [food.name for food in set(chosen_die.value).intersection(restriction)]
            decision = player.decide_if_multiple(f"Choose a food type from {', '.join(options)}", options)

        _LOGGER.info(f"{player.name()} gained {decision} from the birdfeeder")
        return Food[decision]

    def gain_all_matching(self, player: Player, food: Food) -> int:
        if self.can_reset():
            if not self.dice[0].meets_restriction([food]):
                # nothing to take, so reroll for free
                self.reset()
                return self.gain_all_matching(player, food)
            
            # Take what you have or try to reroll for more?
            if player.decide(f"Gain {len(self.dice)} {food.name} or reset?", [f"Gain {len(self.dice)}", "RESET"]) == "RESET":
                self.reset()
                return self.gain_all_matching(player, food)

        num_gained = 0
        for die in list(self.dice):
            if die.meets_restriction([food]):
                self.dice.remove(die)
                num_gained += 1

        if len(self.dice) == 0:
            self.reset()

        return num_gained


class FoodCost(ABC):
    @abstractmethod
    def description(self) -> str:
        pass

    @abstractmethod
    def can_pay(self, available_food: list[Food]) -> bool:
        pass

    @abstractmethod
    def pay(self, available_food: list[Food], player: Player):
        pass


class SumFoodCost(FoodCost):
    def __init__(self, *food_costs: Food | ty.Literal['WILD']):
        self.food_costs = food_costs

    def description(self) -> str:
        return '+'.join([f.name if isinstance(f, Food) else 'WILD' for f in self.food_costs])

    def _match_common(self, food_list: list[Food]) -> tuple[list[Food], int]:
        """Helper function to match common food types between the cost and available food."""
        matched = []
        unmatched_wilds = 0
        for cost in self.food_costs:
            if cost == 'WILD':
                unmatched_wilds += 1
            elif cost in food_list:
                food_list.remove(cost)
                matched.append(cost)
            else:
                # Use two of any food to make up for one we don't have
                unmatched_wilds += 2
        return matched, unmatched_wilds

    def can_pay(self, available_food: list[Food]) -> bool:
        available_food_copy = available_food.copy()
        _, unmatched_wilds = self._match_common(available_food_copy)
        return len(available_food_copy) >= unmatched_wilds

    def pay(self, available_food: list[Food], player: Player):
        paid, unmatched_wilds = self._match_common(available_food)
        if len(available_food) == unmatched_wilds:
            # Only one way to pay
            for _ in range(unmatched_wilds):
                paid.append(available_food.pop())
        else:
            # Ask the player to choose which food to use
            for i in range(unmatched_wilds):
                options = [f.name for f in set(available_food)]
                food = Food[player.decide_if_multiple(f"Choose a food type to pay ({unmatched_wilds - i} left)", options)]
                available_food.remove(food)
                paid.append(food)
        _LOGGER.info(f"{player.name()} paid {self.description()} food cost with {'+'.join([f.name for f in paid])}")


class UnionFoodCost(FoodCost):
    def __init__(self, *food_costs: Food):
        self.food_costs = food_costs

    def description(self) -> str:
        return '/'.join([f.name for f in self.food_costs])

    def can_pay(self, available_food: list[Food]) -> bool:
        if len(available_food) == 0:
            return False
        if len(available_food) >= 2:
            return True
        return available_food[0] in self.food_costs

    def pay(self, available_food: list[Food], player: Player):
        paid = []
        options = [f.name for f in set(available_food) if f in self.food_costs]
        if len(options) > 0:
            food = Food[player.decide_if_multiple("Choose a food type to pay", options)]
            available_food.remove(food)
            paid.append(food)
        # Cases where we need to pay with two non-matching food types
        elif len(available_food) == 2:
            # Only one way to pay
            paid.append(available_food.pop())
            paid.append(available_food.pop())
        else:
            # Ask the player to choose which food to use
            for i in range(2):
                options = [f.name for f in set(available_food)]
                food = Food[player.decide_if_multiple(f"Choose a food type to pay ({2 - i} left)", options)]
                available_food.remove(food)
                paid.append(food)

        _LOGGER.info(f"{player.name()} paid {self.description()} food cost with {'+'.join([f.name for f in paid])}")
