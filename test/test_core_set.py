"""Data integrity for the core set's 180 birds and their powers."""

from collections import defaultdict

import pytest

from wingspan.ability import Ability, AbilityColor, AbilityType, PinkAbility, Trigger
from wingspan.bird import Bird, Habitat, NestType
from wingspan.expansions.core import BIRDS
from wingspan.food import Food, SumFoodCost, UnionFoodCost
from wingspan.game import GameState


def test_there_are_180_birds_with_unique_names():
    assert len(BIRDS) == 180
    assert len({bird.name for bird in BIRDS}) == 180


@pytest.mark.parametrize("bird", BIRDS, ids=lambda b: b.name)
def test_bird_fields_are_sensible(bird: Bird):
    assert bird.name == bird.name.upper() and bird.name.strip() == bird.name
    assert bird.habitats and len(set(bird.habitats)) == len(bird.habitats)
    assert all(isinstance(h, Habitat) for h in bird.habitats)
    assert 0 <= bird.points <= 9
    assert bird.wingspan > 0
    assert (bird.nest_type is None) == (bird.nest_size == 0)
    assert bird.nest_type is None or isinstance(bird.nest_type, NestType)
    assert isinstance(bird.ability, Ability)


@pytest.mark.parametrize("bird", BIRDS, ids=lambda b: b.name)
def test_food_costs_are_well_formed(bird: Bird):
    cost = bird.food_cost
    assert isinstance(cost, (SumFoodCost, UnionFoodCost))
    assert all(item in Food or item == "WILD" for item in cost.food_costs)
    assert len(cost.food_costs) <= 5
    if isinstance(cost, UnionFoodCost):
        assert len(cost.food_costs) >= 2 and "WILD" not in cost.food_costs
    assert bool(cost.description()) == bool(cost.food_costs)


@pytest.mark.parametrize("bird", BIRDS, ids=lambda b: b.name)
def test_every_power_describes_itself_and_has_a_valid_type(bird: Bird):
    ability = bird.ability
    description = ability.description()
    assert isinstance(description, str)
    assert ".." not in description, description
    assert ability.ability_color() in AbilityColor
    assert ability.ability_type() in (None, AbilityType.FLOCK, AbilityType.HUNT)
    if type(ability).__name__ != "NoAbility":
        assert description


@pytest.mark.parametrize("bird", BIRDS, ids=lambda b: b.name)
def test_pink_powers_have_triggers_and_others_do_not(bird: Bird):
    ability = bird.ability
    if ability.ability_color() == AbilityColor.PINK:
        assert isinstance(ability, PinkAbility)
        assert isinstance(ability.trigger(GameState()), Trigger)
        assert ability.description().startswith("ONCE BETWEEN TURNS")
    else:
        assert not isinstance(ability, PinkAbility)


def test_brown_powers_say_when_activated_and_white_powers_say_when_played():
    for bird in BIRDS:
        text = bird.ability.description()
        color = bird.ability.ability_color()
        if color == AbilityColor.BROWN:
            assert text.startswith("WHEN ACTIVATED"), bird.name
        elif color == AbilityColor.WHITE and text:
            assert text.startswith("WHEN PLAYED"), bird.name


# Handshakes against results from https://navarog.github.io/wingsearch/


def test_correct_habitat_counts():
    counts = defaultdict(lambda: 0)
    for bird in BIRDS:
        counts[frozenset(bird.habitats)] += 1
    assert counts == {
        frozenset({Habitat.FOREST}): 44,
        frozenset({Habitat.GRASSLAND}): 33,
        frozenset({Habitat.WETLANDS}): 48,
        frozenset({Habitat.FOREST, Habitat.GRASSLAND}): 14,
        frozenset({Habitat.FOREST, Habitat.WETLANDS}): 2,
        frozenset({Habitat.GRASSLAND, Habitat.WETLANDS}): 11,
        frozenset({Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS}): 28,
    }


def test_correct_ability_type_counts():
    counts = defaultdict(lambda: 0)
    for bird in BIRDS:
        counts[bird.ability.ability_color()] += 1
    assert counts == {AbilityColor.BROWN: 125, AbilityColor.PINK: 12, AbilityColor.WHITE: 43}


def test_correct_food_cost_counts():
    by_food = defaultdict(lambda: 0)
    by_number = defaultdict(lambda: 0)
    for bird in BIRDS:
        if isinstance(bird.food_cost, SumFoodCost):
            by_number[len(bird.food_cost.food_costs)] += 1
        elif isinstance(bird.food_cost, UnionFoodCost):
            by_number[1] += 1
        else:
            raise TypeError(bird.food_cost)
        for f in set(bird.food_cost.food_costs):
            by_food[f] += 1
    assert by_food == {Food.WORM: 111, Food.SEED: 78, Food.FRUIT: 38, Food.FISH: 31, Food.MOUSE: 26, 'WILD': 31}
    assert by_number == {0: 3, 1: 56, 2: 71, 3: 50}


def test_correct_nest_counts():
    by_type = defaultdict(lambda: 0)
    by_size = defaultdict(lambda: 0)
    for bird in BIRDS:
        by_type[bird.nest_type] += 1
        by_size[bird.nest_size] += 1
    assert by_type == {
        NestType.BOWL: 40,
        NestType.CAVITY: 40,
        NestType.GROUND: 42,
        NestType.PLATFORM: 39,
        NestType.STAR: 17,
        None: 2,
    }
    assert by_size == {0: 2, 1: 12, 2: 69, 3: 46, 4: 33, 5: 13, 6: 5}


def test_correct_point_counts():
    counts = defaultdict(lambda: 0)
    for bird in BIRDS:
        counts[bird.points] += 1
    assert counts == {0: 7, 1: 13, 2: 22, 3: 35, 4: 37, 5: 34, 6: 12, 7: 7, 8: 8, 9: 5}
