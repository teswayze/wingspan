"""Data integrity for the core set's 180 birds and their powers."""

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
