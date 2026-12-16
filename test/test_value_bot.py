import collections
import random

import pytest
from support import fill_row, hand, make_bird, make_game

from wingspan.bird import Habitat
from wingspan.board import Action
from wingspan.bots import value_bot
from wingspan.bots.random_bot import RandomBot
from wingspan.bots.value_bot import ValueBot
from wingspan.expansions import core
from wingspan.food import Food, SumFoodCost
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.player import BinaryAnswer
from wingspan.position_value.features import COLUMNS
from wingspan.position_value.inference import PositionValueModel


def model_valuing(**values: float) -> PositionValueModel:
    """A model in which only the named columns are worth anything, e.g. model_valuing(food=3, **{"sqrt(hand)": 2})"""
    coefficients = [0.0] * len(COLUMNS)
    for name, value in values.items():
        coefficients[COLUMNS.index(name)] = value
    return PositionValueModel({1: list(coefficients), 2: list(coefficients), 3: list(coefficients)})


def bot_in_a_game(model: PositionValueModel):
    bot = ValueBot(model=model)
    game, (player_state,) = make_game(bot)
    bot.attach_game_state(game)
    return bot, game, player_state


ALL_ACTIONS = [Action.PLAY_A_BIRD, Action.GAIN_FOOD, Action.LAY_EGGS, Action.DRAW_BIRD_CARDS]


@pytest.mark.parametrize(
    "valued, expected",
    [("food", Action.GAIN_FOOD), ("hand", Action.DRAW_BIRD_CARDS)],
)
def test_it_picks_the_action_that_adds_the_most_of_what_the_model_values(valued, expected):
    bot, _, player_state = bot_in_a_game(model_valuing(**{valued: 10}))
    fill_row(player_state, Habitat.GRASSLAND, 2)  # three eggs' worth of points for laying
    hand(player_state, make_bird(points=1))
    assert bot.decide("Choose an action", ALL_ACTIONS) == expected


def test_an_egg_is_worth_a_point_even_to_a_model_that_values_nothing():
    bot, _, player_state = bot_in_a_game(model_valuing())
    fill_row(player_state, Habitat.GRASSLAND, 2)
    assert (
        bot.decide("Choose an action", [Action.GAIN_FOOD, Action.LAY_EGGS, Action.DRAW_BIRD_CARDS]) == Action.LAY_EGGS
    )


def test_a_high_scoring_bird_beats_a_model_that_values_nothing():
    bot, _, player_state = bot_in_a_game(model_valuing())
    hand(player_state, make_bird(points=6))
    assert bot.decide("Choose an action", ALL_ACTIONS) == Action.PLAY_A_BIRD


def test_playing_a_bird_costs_the_food_and_the_card_it_uses():
    bird = make_bird(points=2, cost=SumFoodCost(Food.WORM, Food.SEED))
    bot, _, player_state = bot_in_a_game(model_valuing(food=2, hand=2))
    hand(player_state, bird)
    player_state.food.extend([Food.WORM, Food.SEED])
    # +2 points for the bird, but -2 food and -1 card at 2 each is -6 in expected future points
    assert bot.decide("Choose an action", [Action.PLAY_A_BIRD, Action.GAIN_FOOD]) == Action.GAIN_FOOD
    cheap = make_bird(points=9, cost=SumFoodCost())
    hand(player_state, cheap)
    assert bot.decide("Choose an action", [Action.PLAY_A_BIRD, Action.GAIN_FOOD]) == Action.PLAY_A_BIRD


def test_laying_eggs_is_limited_by_the_room_for_them():
    bot, _, player_state = bot_in_a_game(model_valuing(food=2))
    fill_row(player_state, Habitat.GRASSLAND, 2, nest_size=0)  # three eggs wanted but nowhere to put them
    assert bot.decide("Choose an action", [Action.GAIN_FOOD, Action.LAY_EGGS]) == Action.GAIN_FOOD


def test_it_plays_the_bird_worth_the_most_and_in_the_habitat_that_helps_most():
    bot, _, player_state = bot_in_a_game(model_valuing(birds_grassland=5))
    flexible = make_bird("FLEX", habitats=[Habitat.FOREST, Habitat.GRASSLAND], points=1)
    poor = make_bird("POOR", habitats=[Habitat.FOREST], points=0)
    hand(player_state, flexible, poor)
    assert bot.decide("Choose a bird to play", [flexible, poor]) is flexible
    assert bot.decide("Choose a habitat to play FLEX in", [Habitat.FOREST, Habitat.GRASSLAND]) == Habitat.GRASSLAND


def test_trade_ins_are_taken_only_when_what_is_gained_beats_what_is_given_up():
    bot, _, player_state = bot_in_a_game(model_valuing(food=3, hand=1))
    hand(player_state, make_bird())
    assert bot.decide("Discard a bird to gain an extra food?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.YES

    bot, _, player_state = bot_in_a_game(model_valuing(food=1, hand=3))
    hand(player_state, make_bird())
    assert bot.decide("Discard a bird to gain an extra food?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.NO


def test_it_pays_a_food_for_an_egg_only_with_room_for_the_egg():
    bot, _, player_state = bot_in_a_game(model_valuing())
    fill_row(player_state, Habitat.GRASSLAND, 1, nest_size=1)
    player_state.food.append(Food.SEED)
    prompt = "Discard a food to lay an extra egg?"
    assert bot.decide(prompt, [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.YES  # an egg is a point
    player_state.board.rows[Habitat.GRASSLAND][0].eggs = 1  # now the nest is full
    assert bot.decide(prompt, [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.NO


def test_it_pays_an_egg_for_a_card_only_when_the_card_is_worth_more_than_the_egg():
    prompt = "Discard an egg to draw an extra bird card?"
    for hand_value, expected in [(5, BinaryAnswer.YES), (0.5, BinaryAnswer.NO)]:
        bot, _, player_state = bot_in_a_game(model_valuing(hand=hand_value))
        fill_row(player_state, Habitat.WETLANDS, 1, nest_size=2)
        player_state.board.rows[Habitat.WETLANDS][0].eggs = 1
        assert bot.decide(prompt, [BinaryAnswer.YES, BinaryAnswer.NO]) == expected


def test_it_discards_the_lowest_scoring_bird():
    bot, _, player_state = bot_in_a_game(model_valuing())
    birds = hand(player_state, make_bird(points=5), make_bird(points=0), make_bird(points=3))
    assert bot.decide("Choose a bird to discard", list(birds)) is birds[1]


def test_decisions_it_does_not_value_are_left_to_chance():
    bot, _, _ = bot_in_a_game(model_valuing())
    seen = {bot.decide("Activate something?", [BinaryAnswer.YES, BinaryAnswer.NO]) for _ in range(50)}
    assert seen == {BinaryAnswer.YES, BinaryAnswer.NO}


def test_it_needs_the_game_state():
    with pytest.raises(AssertionError, match="attach_game_state"):
        ValueBot(model=model_valuing()).decide("Choose an action", ALL_ACTIONS)


class CountingValueBot(ValueBot):
    handled: collections.Counter[str]

    def __init__(self, name: str):
        super().__init__(name)
        self.handled = collections.Counter()

    def _decide_by_value(self, prompt, options):
        choice = super()._decide_by_value(prompt, options)
        if choice is not None:
            self.handled[prompt if not prompt.startswith(value_bot.CHOOSE_HABITAT_PREFIX) else "habitat"] += 1
        return choice


def play(seed: int, *bots) -> dict[str, int]:
    random.seed(seed)
    game = GameState()
    game.setup(list(bots), [core], GoalBoardColor.GREEN)
    return game.play_game()


def test_every_kind_of_decision_it_handles_really_comes_up_in_games():
    """If the engine changes one of its prompts, the bot would silently stop valuing that decision"""
    bots = [CountingValueBot(f"V{i}") for i in range(2)]
    for seed in range(40):
        play(seed, *bots, RandomBot())
    handled = sum((bot.handled for bot in bots), collections.Counter())
    expected = {
        value_bot.CHOOSE_ACTION,
        value_bot.CHOOSE_BIRD_TO_PLAY,
        "habitat",
        value_bot.DISCARD_BIRD_FOR_FOOD,
        value_bot.DISCARD_FOOD_FOR_EGG,
        value_bot.DISCARD_EGG_FOR_CARD,
        value_bot.CHOOSE_BIRD_TO_DISCARD,
    }
    assert expected <= set(handled), expected - set(handled)


def test_it_plays_whole_games_against_random_bots_and_keeps_its_clock():
    bot = ValueBot("Value")
    for seed in range(15):
        scores = play(seed, bot, RandomBot("R1"), RandomBot("R2"))
        assert set(scores) == {"Value", "R1", "R2"}
    assert bot.total_time() > 0


def test_it_beats_random_players_most_of_the_time():
    wins = 0
    for seed in range(60):
        scores = play(seed, ValueBot("Value"), RandomBot("Random"))
        wins += scores["Value"] > scores["Random"]
    assert wins >= 45, wins
