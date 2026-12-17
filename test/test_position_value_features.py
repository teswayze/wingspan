import dataclasses

import pytest
from support import player_state_after_a_round

from wingspan.position_value.features import COLUMNS, LINEAR_FEATURES, SQRT_FEATURES, Resources
from wingspan.position_value.inference import PositionValueModel  # noqa: F401  (imports must not need numpy)


def test_every_feature_but_bonus_cards_also_gets_a_square_root():
    assert "bonus_cards" not in SQRT_FEATURES
    assert COLUMNS == ["intercept"] + LINEAR_FEATURES + [f"sqrt({name})" for name in SQRT_FEATURES]
    assert len(COLUMNS) == 1 + 9 + 8


def test_resources_have_exactly_the_linear_features():
    assert [field.name for field in dataclasses.fields(Resources)] == LINEAR_FEATURES


def test_design_row_lines_up_with_the_columns():
    row = Resources(**{name: 4 for name in LINEAR_FEATURES}).design_row()
    assert len(row) == len(COLUMNS)
    assert row[0] == 1.0
    assert row[COLUMNS.index("food")] == 4.0
    assert row[COLUMNS.index("sqrt(food)")] == 2.0


def test_resources_of_a_real_player():
    player_state = player_state_after_a_round()
    resources = Resources.of(player_state)
    assert resources.hand == len(player_state.birds_in_hand)
    assert resources.food == len(player_state.food)
    assert resources.bonus_cards == len(player_state.bonus_cards)
    assert resources.eggs == player_state.board.num_eggs()
    assert resources.birds_forest + resources.birds_grassland + resources.birds_wetlands == len(
        player_state.board.all_birds()
    )
    assert resources.brown_or_pink_birds <= len(player_state.board.all_birds())


def test_plus_changes_only_what_is_named_and_leaves_the_original_alone():
    before = Resources(food=2, hand=3)
    after = before.plus(food=2, hand=-1)
    assert after == Resources(food=4, hand=2)
    assert before == Resources(food=2, hand=3)


def test_plus_rejects_unknown_resources_and_negative_amounts():
    with pytest.raises(ValueError, match="Not resources"):
        Resources().plus(gold=1)
    with pytest.raises(ValueError, match="fewer than 0"):
        Resources(food=1).plus(food=-2)


def test_resources_are_immutable():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Resources().food = 3  # ty: ignore[invalid-assignment]


def test_resources_of_an_opponent_are_read_from_what_everyone_can_see():
    from support import egg_sink, hand, make_game

    from wingspan.bots.random_bot import RandomBot
    from wingspan.food import Food

    game, (mine, theirs) = make_game(RandomBot("A"), RandomBot("B"))
    egg_sink(theirs, eggs=2)
    hand(theirs, "x", "y")
    theirs.food.append(Food.SEED)
    view = game.view_from_perspective(mine.player)
    assert Resources.of_public(view.other_player_states[0]) == Resources.of(theirs)
