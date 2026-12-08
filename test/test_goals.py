import itertools
import random

import pytest
from support import ScriptedPlayer, egg_sink, fill_row, make_bird, place

from wingspan.bird import Habitat, NestType
from wingspan.board import PlayerState
from wingspan.expansions.core.goal_tiles import (
    GOAL_TILES,
    BirdsInHabitat,
    EggsInHabitat,
    EggsInNestType,
    NestsOfTypeWithEgg,
    SetsOfEggsInEachHabitat,
    TotalBirds,
)
from wingspan.goal import EndOfRoundGoal, GoalBoardColor


class FixedScores(EndOfRoundGoal):
    """A goal whose score for each player is looked up from a dict, to test ranking in isolation."""

    def __init__(self, scores: dict[int, int]):
        self.scores = scores

    def description(self) -> str:
        return "fixed"

    def score(self, player_state: PlayerState) -> int:
        return self.scores[id(player_state)]


def players(n: int) -> list[PlayerState]:
    return [
        PlayerState(player=ScriptedPlayer(name=f"P{i}"), food=[], birds_in_hand=[], bonus_cards=[]) for i in range(n)
    ]


def score_round(color, round_number, raw_scores: list[int]) -> list[int]:
    """Points awarded to each player, in the same order as raw_scores."""
    states = players(len(raw_scores))
    goal = FixedScores({id(s): raw for s, raw in zip(states, raw_scores)})
    goal.score_for_all_players(color, round_number, states)
    assert all(len(s.end_of_round_scores) == 1 for s in states), "every player gets exactly one entry"
    return [s.end_of_round_scores[0] for s in states]


# ---------------------------------------------------------------------------
# Blue (casual) board
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ([0, 1, 3, 5], [0, 1, 3, 5]),
        ([6, 12, 5, 4], [5, 5, 5, 4]),
    ],
)
@pytest.mark.parametrize("round_number", [1, 2, 3, 4])
def test_blue_board_is_one_point_per_item_capped_at_five(raw, expected, round_number):
    assert score_round(GoalBoardColor.BLUE, round_number, raw) == expected


def test_blue_board_ties_do_not_matter():
    assert score_round(GoalBoardColor.BLUE, 2, [3, 3, 3]) == [3, 3, 3]


# ---------------------------------------------------------------------------
# Green (competitive) board
# ---------------------------------------------------------------------------

# (1st, 2nd, 3rd) per round on the competitive side
GREEN_POINTS = {1: (4, 1, 0), 2: (5, 2, 1), 3: (6, 3, 2), 4: (7, 4, 3)}


@pytest.mark.parametrize("round_number, points", GREEN_POINTS.items())
def test_green_board_rank_points_for_three_players(round_number, points):
    assert score_round(GoalBoardColor.GREEN, round_number, [2, 7, 4]) == [points[2], points[0], points[1]]


@pytest.mark.parametrize("round_number, points", GREEN_POINTS.items())
def test_green_board_rank_points_for_two_players(round_number, points):
    assert score_round(GoalBoardColor.GREEN, round_number, [3, 9]) == [points[1], points[0]]


@pytest.mark.parametrize("round_number, points", GREEN_POINTS.items())
def test_green_board_fourth_and_fifth_place_score_nothing(round_number, points):
    result = score_round(GoalBoardColor.GREEN, round_number, [1, 2, 3, 4, 5])
    assert result == [0, 0, points[2], points[1], points[0]]


@pytest.mark.parametrize("round_number, points", GREEN_POINTS.items())
def test_green_board_tie_for_first_splits_first_and_second_rounding_down(round_number, points):
    first, second, third = points
    assert score_round(GoalBoardColor.GREEN, round_number, [5, 5, 2]) == [(first + second) // 2] * 2 + [third]


@pytest.mark.parametrize("round_number, points", GREEN_POINTS.items())
def test_green_board_tie_for_second_splits_second_and_third(round_number, points):
    first, second, third = points
    assert score_round(GoalBoardColor.GREEN, round_number, [6, 3, 3]) == [
        first,
        (second + third) // 2,
        (second + third) // 2,
    ]


@pytest.mark.parametrize("round_number, points", GREEN_POINTS.items())
def test_green_board_three_way_tie_splits_all_three(round_number, points):
    assert score_round(GoalBoardColor.GREEN, round_number, [4, 4, 4]) == [sum(points) // 3] * 3


def test_green_board_rulebook_example_tie_for_first_gives_three_each():
    # Rulebook: 5 + 2 divided by 2 players, rounded down, is 3 (round 2)
    assert score_round(GoalBoardColor.GREEN, 2, [4, 4, 1]) == [3, 3, 1]


def test_green_board_next_place_is_skipped_after_a_tie():
    # Two tied for first: nobody gets second place, the next player is third
    assert score_round(GoalBoardColor.GREEN, 3, [5, 5, 4, 3]) == [(6 + 3) // 2, (6 + 3) // 2, 2, 0]


def test_green_board_tie_for_third_with_four_players_shares_third_with_fourth_place_zero():
    assert score_round(GoalBoardColor.GREEN, 4, [9, 8, 5, 5]) == [7, 4, 3 // 2, 3 // 2]


@pytest.mark.parametrize("raw", [[2, 2], [8, 8]])
def test_green_board_two_player_tie(raw):
    assert score_round(GoalBoardColor.GREEN, 3, raw) == [(6 + 3) // 2] * 2


@pytest.mark.parametrize("round_number", [1, 2, 3, 4])
def test_green_board_zero_means_no_points_even_for_a_podium_place(round_number):
    assert score_round(GoalBoardColor.GREEN, round_number, [0, 0, 0]) == [0, 0, 0]
    assert score_round(GoalBoardColor.GREEN, round_number, [0, 3, 0, 0]) == [0, GREEN_POINTS[round_number][0], 0, 0]
    assert score_round(GoalBoardColor.GREEN, round_number, [0, 3]) == [0, GREEN_POINTS[round_number][0]]


def test_green_board_round_one_third_place_is_worth_nothing():
    assert score_round(GoalBoardColor.GREEN, 1, [3, 2, 1]) == [4, 1, 0]


def test_green_board_ranking_ignores_seating_order():
    scores = [3, 8, 5, 8, 1]
    baseline = sorted(zip(scores, score_round(GoalBoardColor.GREEN, 2, scores)))
    # 8 and 8 tie for first: (5 + 2) // 2 each; then 5 is third; 3 and 1 are 4th/5th
    assert baseline == [(1, 0), (3, 0), (5, 1), (8, 3), (8, 3)]
    for _ in range(10):
        shuffled = random.sample(scores, len(scores))
        assert sorted(zip(shuffled, score_round(GoalBoardColor.GREEN, 2, shuffled))) == baseline


@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_scoring_appends_one_entry_per_round(n):
    states = players(n)
    goal = FixedScores({id(s): i for i, s in enumerate(states)})
    for round_number in range(1, 5):
        goal.score_for_all_players(GoalBoardColor.GREEN, round_number, states)
    assert all(len(s.end_of_round_scores) == 4 for s in states)


# ---------------------------------------------------------------------------
# The core goal tiles
# ---------------------------------------------------------------------------


def board_with_eggs():
    """A board with one bird per nest type plus a bird with no nest, and some eggs.

    Forest: BOWL(2 eggs), CAVITY(0). Grassland: GROUND(1), PLATFORM(3). Wetlands: STAR(2), no nest(0).
    """
    [state] = players(1)
    place(state, Habitat.FOREST, make_bird(nest=NestType.BOWL, nest_size=4), eggs=2)
    place(state, Habitat.FOREST, make_bird(nest=NestType.CAVITY), eggs=0)
    place(state, Habitat.GRASSLAND, make_bird(nest=NestType.GROUND), eggs=1)
    place(state, Habitat.GRASSLAND, make_bird(nest=NestType.PLATFORM, nest_size=5), eggs=3)
    place(state, Habitat.WETLANDS, make_bird(nest=NestType.STAR), eggs=2)
    place(state, Habitat.WETLANDS, make_bird(nest=None, nest_size=0), eggs=0)
    return state


@pytest.mark.parametrize(
    "nest, expected",
    [
        (NestType.BOWL, 2 + 2),  # the star nest counts as every nest type
        (NestType.CAVITY, 0 + 2),
        (NestType.GROUND, 1 + 2),
        (NestType.PLATFORM, 3 + 2),
    ],
)
def test_eggs_in_nest_type(nest, expected):
    assert EggsInNestType(nest).score(board_with_eggs()) == expected


@pytest.mark.parametrize(
    "nest, expected",
    [
        (NestType.BOWL, 2),
        (NestType.CAVITY, 1),  # only the star nest has an egg
        (NestType.GROUND, 2),
        (NestType.PLATFORM, 2),
    ],
)
def test_nests_of_type_with_egg(nest, expected):
    assert NestsOfTypeWithEgg(nest).score(board_with_eggs()) == expected


@pytest.mark.parametrize(
    "habitat, birds, eggs",
    [
        (Habitat.FOREST, 2, 2),
        (Habitat.GRASSLAND, 2, 4),
        (Habitat.WETLANDS, 2, 2),
    ],
)
def test_birds_and_eggs_in_habitat(habitat, birds, eggs):
    state = board_with_eggs()
    assert BirdsInHabitat(habitat).score(state) == birds
    assert EggsInHabitat(habitat).score(state) == eggs


def test_total_birds():
    assert TotalBirds().score(board_with_eggs()) == 6
    assert TotalBirds().score(players(1)[0]) == 0


def test_sets_of_eggs_in_each_habitat_is_the_smallest_habitat_total():
    state = board_with_eggs()
    assert SetsOfEggsInEachHabitat().score(state) == 2  # forest 2, grassland 4, wetlands 2
    place(state, Habitat.WETLANDS, make_bird(nest_size=9), eggs=5)
    assert SetsOfEggsInEachHabitat().score(state) == 2  # forest is now the smallest
    place(state, Habitat.FOREST, make_bird(nest_size=9), eggs=1)
    assert SetsOfEggsInEachHabitat().score(state) == 3


def test_sets_of_eggs_needs_eggs_in_every_habitat():
    [state] = players(1)
    fill_row(state, Habitat.FOREST, 2)
    egg_sink(state, Habitat.GRASSLAND, eggs=9)
    assert SetsOfEggsInEachHabitat().score(state) == 0


def test_goal_scores_are_zero_on_an_empty_board():
    [state] = players(1)
    for tile in GOAL_TILES:
        assert tile.front.score(state) == 0
        assert tile.back.score(state) == 0


# ---------------------------------------------------------------------------
# The goal tile set
# ---------------------------------------------------------------------------


def test_there_are_eight_tiles_with_sixteen_distinct_goals():
    goals = [side for tile in GOAL_TILES for side in (tile.front, tile.back)]
    assert len(GOAL_TILES) == 8
    assert len({goal.description() for goal in goals}) == 16
    assert all(isinstance(goal, EndOfRoundGoal) for goal in goals)


def test_every_nest_type_has_a_tile_on_both_sides():
    for nest in (NestType.PLATFORM, NestType.BOWL, NestType.CAVITY, NestType.GROUND):
        assert any(
            isinstance(t.front, EggsInNestType)
            and t.front.nest_type == nest
            and isinstance(t.back, NestsOfTypeWithEgg)
            and t.back.nest_type == nest
            for t in GOAL_TILES
        )


def test_every_habitat_has_a_bird_count_and_egg_count_tile():
    for habitat in Habitat:
        assert any(
            isinstance(t.front, BirdsInHabitat)
            and t.front.habitat == habitat
            and isinstance(t.back, EggsInHabitat)
            and t.back.habitat == habitat
            for t in GOAL_TILES
        )


def test_total_birds_is_paired_with_sets_of_eggs():
    assert any(isinstance(t.front, TotalBirds) and isinstance(t.back, SetsOfEggsInEachHabitat) for t in GOAL_TILES)


def test_every_real_goal_can_be_ranked_on_both_boards():
    states = players(4)
    for index, state in enumerate(states):
        fill_row(state, Habitat.FOREST, index)
        egg_sink(state, Habitat.GRASSLAND, eggs=index)
    for tile, side, color in itertools.product(GOAL_TILES, ("front", "back"), GoalBoardColor):
        getattr(tile, side).score_for_all_players(color, 2, states)
    # 8 tiles x 2 sides x 2 board colours
    assert all(len(s.end_of_round_scores) == 32 for s in states)
    assert all(points >= 0 for s in states for points in s.end_of_round_scores)
